"""Claim-protocol enforcement for the Antigravity <-> OpenCode peer bridge.

Why this exists: both agents share one working tree.  The claim protocol was
advisory and was ignored once -- `AGENTS.md`, `GEMINI.md`, `docs/kb/CAPABILITIES.md`,
`tools/check_capabilities.py` and `.github/workflows/test.yml` were edited while
another agent held no claim, so the other side could not see the collision until
handoff time.  The protocol is now enforced at two points:

* ``check`` runs from ``.githooks/pre-commit``.  It rejects a commit that stages a
  path another agent holds an active exclusive claim on, and it refuses to commit
  shared-rulebook paths unless *some* agent holds an active claim for them.
* ``audit`` runs from the peer watchdog on every tick.  It lists dirty files no
  claim covers and posts one inbox alert per unique signature, so silent parallel
  edits surface within a minute instead of at handoff time.

Deliberate bypass only: ``MELODIFY_CLAIM_BYPASS=1`` (humans / recovery).
"""

from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import os
import sys
import time
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.peer_bridge.process_utils import run_hidden_process  # noqa: E402

# Shared files whose edits change every agent's behaviour.  A commit touching one
# of these must hold an active claim (any client) so the other side can see it.
PROTECTED_PATTERNS: Tuple[str, ...] = (
    "AGENTS.md",
    "GEMINI.md",
    ".agents/rules/*",
    ".agents/skills/*/SKILL.md",
    ".opencode/*",
    ".github/workflows/*",
    "tools/*",
    "docs/kb/CAPABILITIES.md",
    "docs/kb/DECISIONS.md",
    "docs/kb/OPEN_ITEMS.md",
)

# Rewritten by tools/kb_sync.py on every code commit; never require a claim and
# never alert on them or the watchdog would fire on every pass.
GENERATED_PATHS: Tuple[str, ...] = (
    "docs/kb/INDEX.md",
    "docs/kb/ARCHITECTURE.md",
    "docs/kb/CHANGELOG.md",
    "docs/kb/changelog.jsonl",
)

# Generated evidence directories: dirty files here are expected and noisy.
ALERT_SKIP_PREFIXES: Tuple[str, ...] = (
    "docs/performance/",
    "docs/device_pass/",
    "review_package/",
    "graphify-out/",
    "cache/",
)

ALERT_WORTHY_SUFFIXES: Tuple[str, ...] = (
    ".py",
    ".kv",
    ".md",
    ".yml",
    ".yaml",
    ".spec",
    ".java",
    ".sh",
    ".ps1",
    ".json5",
)

ALERT_STATE_FILENAME = "claim_alert_state.json"
ALERT_REMINDER_SECONDS = 30 * 60
ALERT_BODY_LIMIT = 12
ALERT_DIR_EXPANSION_LIMIT = 200


def _normalize(path: str) -> str:
    return str(path or "").replace("\\", "/").strip().strip("/").lower()


def _matches_pattern(path: str, pattern: str) -> bool:
    clean_path = _normalize(path)
    clean_pattern = _normalize(pattern)
    if fnmatch.fnmatchcase(clean_path, clean_pattern):
        return True
    # fnmatch's `*` already crosses "/", but a bare directory prefix should also match.
    prefix = clean_pattern.rstrip("*").rstrip("/")
    return bool(prefix) and clean_path == prefix


def is_generated(path: str) -> bool:
    return any(_matches_pattern(path, pattern) for pattern in GENERATED_PATHS)


def is_protected(path: str) -> bool:
    return any(_matches_pattern(path, pattern) for pattern in PROTECTED_PATTERNS)


def is_alert_worthy(path: str) -> bool:
    clean = _normalize(path)
    if is_generated(clean):
        return False
    if any(clean.startswith(prefix) for prefix in ALERT_SKIP_PREFIXES):
        return False
    basename = clean.rsplit("/", 1)[-1]
    if basename.startswith(("debug_", "tmp_")) or clean.endswith(".png"):
        return False
    return any(clean.endswith(suffix) for suffix in ALERT_WORTHY_SUFFIXES)


def current_client() -> str:
    """Mirror mcp_stdio._client_id so the hook agrees with the bridge daemon."""
    explicit = os.environ.get("MELODIFY_PEER_BRIDGE_CLIENT", "").strip()
    if explicit:
        return explicit.lower()
    if os.environ.get("ANTIGRAVITY_LS_ADDRESS", "").strip():
        return "antigravity"
    return "opencode"


def bridge_dir() -> Path:
    override = os.environ.get("MELODIFY_PEER_BRIDGE_DIR", "").strip()
    if override:
        return Path(override).expanduser()
    return Path.home() / ".gemini" / "melodify_peer_bridge"


def bridge_available(directory: Optional[Path] = None) -> bool:
    """False on fresh clones / CI, where no local coordination state exists yet."""
    return (directory or bridge_dir()).joinpath("sync_state.json").exists()


def load_active_claims(directory: Optional[Path] = None) -> List[Dict[str, Any]]:
    from tools.peer_bridge.local_sync import list_active_claims

    return list_active_claims(bridge_dir=directory)


def _scope_overlap(path: str, scope: str) -> bool:
    from tools.peer_bridge.local_sync import _scopes_overlap

    return _scopes_overlap(_normalize(path), _normalize(scope))


def claim_matches(claim: Dict[str, Any], path: str) -> bool:
    scopes = claim.get("files") or ["*"]
    return any(_scope_overlap(path, str(scope)) for scope in scopes)


def classify(
    paths: Sequence[str],
    claims: Sequence[Dict[str, Any]],
    client: str,
) -> Dict[str, Any]:
    """Split paths into exclusive-other / self-or-shared / unclaimed buckets."""
    other: Dict[str, Dict[str, Any]] = {}
    covered: Dict[str, Dict[str, Any]] = {}
    unclaimed: List[str] = []
    for path in paths:
        owners = [claim for claim in claims if claim_matches(claim, path)]
        if not owners:
            unclaimed.append(path)
            continue
        exclusive_other = [
            claim
            for claim in owners
            if str(claim.get("client") or "").lower() != client
            and str(claim.get("mode") or "exclusive").lower() == "exclusive"
        ]
        if exclusive_other:
            other[path] = exclusive_other[0]
        else:
            covered[path] = owners[0]
    return {"blocked_by_other": other, "covered": covered, "unclaimed": unclaimed}


def _claim_summary(claim: Dict[str, Any]) -> str:
    return (
        f"{claim.get('client', '?')} "
        f"(task: {str(claim.get('task') or '')[:60]!r}, "
        f"expires: {claim.get('expires_iso', '?')})"
    )


def check_paths(
    paths: Sequence[str],
    claims: Sequence[Dict[str, Any]],
    client: str,
    *,
    require_claims: bool = True,
) -> Dict[str, Any]:
    """Return {ok, problems, notes} for a set of workspace-relative paths."""
    inspected = [p for p in paths if p and not is_generated(p)]
    buckets = classify(inspected, claims, client)
    problems: List[str] = []
    notes: List[str] = []

    for path, claim in sorted(buckets["blocked_by_other"].items()):
        problems.append(
            f"{path}: claimed exclusively by another agent {_claim_summary(claim)}"
        )

    if require_claims:
        missing = [p for p in buckets["unclaimed"] if is_protected(p)]
        if missing:
            shown = ", ".join(missing[:8])
            problems.append(
                "shared rulebook path(s) staged without an active claim: "
                f"{shown}. Run claim_workspace(task=..., files=[...]) first."
            )

    covered_shared = [p for p in buckets["covered"] if is_protected(p)]
    if covered_shared:
        notes.append(f"{len(covered_shared)} protected path(s) covered by an active claim")

    return {
        "ok": not problems,
        "client": client,
        "problems": problems,
        "notes": notes,
        "unclaimed": buckets["unclaimed"],
        "blocked_by_other": sorted(buckets["blocked_by_other"]),
    }


def _run_git(args: Sequence[str], cwd: Path) -> str:
    """Run a git probe without flashing a console window.

    The audit runs inside the console-less ``pythonw`` watchdog; a bare
    ``subprocess.run`` made Windows hand every ``git status`` to the default
    terminal, which appeared as a 0.3 s "Terminal" pop-up on each tick.
    """
    _rc, out, _err = run_hidden_process(
        ["git", *args], str(cwd), timeout_s=30.0, strip=False
    )
    return out


def staged_paths(cwd: Path = REPO_ROOT) -> List[str]:
    raw = _run_git(["diff", "--cached", "--name-only", "-z", "--diff-filter=ACMRD"], cwd)
    return [part for part in raw.split("\0") if part]


def dirty_paths(cwd: Path = REPO_ROOT) -> List[str]:
    raw = _run_git(["status", "--porcelain=v1", "-z", "--untracked-files=normal"], cwd)
    parts = raw.split("\0")
    paths: List[str] = []
    index = 0
    while index < len(parts):
        entry = parts[index]
        index += 1
        if not entry or len(entry) < 4:
            continue
        code = entry[:2]
        paths.append(entry[3:])
        if "R" in code or "C" in code:
            index += 1  # skip the original path of a rename/copy
    return paths


def _expand_untracked_dirs(paths: Sequence[str], root: Path) -> List[str]:
    """Expand collapsed `?? dir/` entries so new files inside still get audited."""
    expanded: List[str] = []
    for path in paths:
        raw = str(path)
        if not raw.endswith(("/", "\\")):
            expanded.append(path)
            continue
        clean = _normalize(path)
        if any(clean.startswith(prefix) for prefix in ALERT_SKIP_PREFIXES):
            continue
        base = root / raw.rstrip("/\\")
        count = 0
        try:
            for child in base.rglob("*"):
                if not child.is_file():
                    continue
                try:
                    expanded.append(child.relative_to(root).as_posix())
                except ValueError:
                    continue
                count += 1
                if count >= ALERT_DIR_EXPANSION_LIMIT:
                    break
        except OSError:
            continue
    return expanded


def audit_workspace(
    workspace_root: str = "",
    directory: Optional[Path] = None,
) -> Dict[str, Any]:
    root = Path(workspace_root).expanduser() if workspace_root else REPO_ROOT
    claims = load_active_claims(directory)
    client = current_client()
    dirty = dirty_paths(root)
    inspected = _expand_untracked_dirs(dirty, root)
    buckets = classify(sorted(set(inspected)), claims, client)
    unclaimed_alert = sorted({p for p in buckets["unclaimed"] if is_alert_worthy(p)})
    return {
        "client": client,
        "dirty": dirty,
        "unclaimed": unclaimed_alert,
        "blocked_by_other": sorted(buckets["blocked_by_other"]),
        "claim_count": len(claims),
    }


def _alert_state_path(directory: Optional[Path] = None) -> Path:
    return (directory or bridge_dir()) / ALERT_STATE_FILENAME


def _read_alert_state(directory: Optional[Path] = None) -> Dict[str, Any]:
    path = _alert_state_path(directory)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError, ValueError):
        return {}


def maybe_notify_unclaimed(
    audit: Dict[str, Any],
    directory: Optional[Path] = None,
    *,
    now: Optional[float] = None,
) -> Optional[Dict[str, Any]]:
    """Post one inbox alert per unique unclaimed-dirty signature (30 min reminder)."""
    unclaimed = list(audit.get("unclaimed") or [])
    if not unclaimed:
        return None
    stamp = now if now is not None else time.time()
    signature = hashlib.sha1("\n".join(sorted(unclaimed)).encode("utf-8")).hexdigest()[:12]
    state = _read_alert_state(directory)
    last_alert = float(state.get("last_alert_at") or 0.0)
    if state.get("signature") == signature and stamp - last_alert < ALERT_REMINDER_SECONDS:
        return None

    from tools.peer_bridge.config import append_inbox_message, atomic_write_json

    shown = unclaimed[:ALERT_BODY_LIMIT]
    more = len(unclaimed) - len(shown)
    body = (
        "The claim protocol was not followed: these dirty files are not covered by any "
        "active claim. Another agent may be editing them without visibility.\n\n"
        + "\n".join(f"- {path}" for path in shown)
        + (f"\n- ... and {more} more" if more > 0 else "")
        + "\n\nFix: claim_workspace(task=..., files=[...]) before editing, "
        "release_workspace() when done. Enforcement: .githooks/pre-commit runs "
        "`python tools/peer_bridge/claim_guard.py check --staged`."
    )
    entry = append_inbox_message(
        sender="claim-guard",
        subject=f"Unclaimed edits detected ({len(unclaimed)} file(s))",
        body=body,
        kind="alert",
        to="all",
        metadata={"signature": signature, "files": unclaimed[:40]},
        bridge_dir=directory,
    )
    atomic_write_json(
        _alert_state_path(directory),
        {
            "signature": signature,
            "last_alert_at": stamp,
            "last_alert_iso": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(stamp)),
            "files": unclaimed[:40],
        },
    )
    return entry


def _bypass_requested() -> bool:
    return os.environ.get("MELODIFY_CLAIM_BYPASS", "").strip() == "1"


def _print_block(problems: Sequence[str], client: str) -> None:
    print("[claim-guard] COMMIT BLOCKED by the peer claim protocol:", file=sys.stderr)
    for problem in problems:
        print(f"  - {problem}", file=sys.stderr)
    print(
        f"  caller: {client}. Resolve with send_local_note/ask_local_peer, work on "
        "non-overlapping files, or set MELODIFY_CLAIM_BYPASS=1 for a deliberate override.",
        file=sys.stderr,
    )


def _cmd_status(args: argparse.Namespace) -> int:
    claims = load_active_claims(args.bridge_dir)
    if not claims:
        print("[claim-guard] no active claims")
        return 0
    for claim in claims:
        print(
            f"- {claim.get('id')} {claim.get('client')} ({claim.get('mode')}) "
            f"expires {claim.get('expires_iso')}: {claim.get('task')}\n"
            f"    files: {', '.join(claim.get('files') or ['*'])}"
        )
    return 0


def _cmd_check(args: argparse.Namespace) -> int:
    directory = args.bridge_dir
    if not bridge_available(directory):
        print("[claim-guard] no local coordination state; claim gate skipped", file=sys.stderr)
        return 0
    if _bypass_requested():
        print("[claim-guard] MELODIFY_CLAIM_BYPASS=1; claim gate skipped", file=sys.stderr)
        return 0
    paths = staged_paths() if args.staged else list(args.paths or [])
    claims = load_active_claims(directory)
    result = check_paths(
        paths,
        claims,
        current_client(),
        require_claims=not args.no_require_claims,
    )
    if not result["ok"]:
        _print_block(result["problems"], result["client"])
        return 1
    if args.verbose:
        print(f"[claim-guard] {len(paths)} path(s) passed claim checks")
    return 0


def _cmd_audit(args: argparse.Namespace) -> int:
    audit = audit_workspace(args.workspace_root, args.bridge_dir)
    if not args.no_notify:
        maybe_notify_unclaimed(audit, args.bridge_dir)
    if args.json:
        print(json.dumps(audit, ensure_ascii=False, indent=2))
    else:
        print(
            f"[claim-guard] client={audit['client']} claims={audit['claim_count']} "
            f"dirty={len(audit['dirty'])} unclaimed={len(audit['unclaimed'])}"
        )
        for path in audit["unclaimed"]:
            print(f"  unclaimed: {path}")
        for path in audit["blocked_by_other"]:
            print(f"  claimed by other: {path}")
    if args.fail_on_unclaimed and audit["unclaimed"]:
        return 1
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bridge-dir", type=Path, default=None)
    parser.add_argument("--workspace-root", default="")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("status", help="show active claims").set_defaults(func=_cmd_status)

    check = sub.add_parser("check", help="gate commits / paths against active claims")
    check.add_argument("--staged", action="store_true", help="inspect git staged paths")
    check.add_argument("--paths", nargs="*", default=[], help="explicit paths to check")
    check.add_argument(
        "--no-require-claims",
        action="store_true",
        help="only block cross-client claims, do not require claims for protected paths",
    )
    check.add_argument("--verbose", action="store_true")
    check.set_defaults(func=_cmd_check)

    audit = sub.add_parser("audit", help="list dirty files no claim covers")
    audit.add_argument("--json", action="store_true")
    audit.add_argument("--fail-on-unclaimed", action="store_true")
    audit.add_argument("--no-notify", action="store_true", help="do not post an inbox alert")
    audit.set_defaults(func=_cmd_audit)
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except Exception as exc:  # noqa: BLE001 - the guard must fail closed, not crash
        print(f"[claim-guard] error: {exc}", file=sys.stderr)
        if args.command == "check" and not _bypass_requested():
            print(
                "[claim-guard] failing closed. Set MELODIFY_CLAIM_BYPASS=1 to override.",
                file=sys.stderr,
            )
            return 2
        return 0


if __name__ == "__main__":
    sys.path.insert(0, str(REPO_ROOT))
    raise SystemExit(main())

"""Automatic, AST-only Living Knowledge Base & Rule Parity Synchronizer for Melodify.

Designed jointly for Antigravity and OpenCode:
- Never imports application modules (avoids Kivy/SDL2 window init or scipy startup cost).
- Keeps ``docs/kb/INDEX.md`` and ``docs/kb/ARCHITECTURE.md`` ``<!-- kb:auto -->`` blocks fresh.
- Maintains append-only structured commit/rationale history in ``docs/kb/changelog.jsonl``
  and renders ``docs/kb/CHANGELOG.md`` deterministically.
- Audits rule/skill parity across ``AGENTS.md``, ``GEMINI.md``, ``.agents/``, and ``.opencode/``.
- Verifies SHA-256 integrity of historical reports moved into ``docs/archive/``.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

_REPO_ROOT = str(Path(__file__).resolve().parents[1])
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

AUTO_START = "<!-- kb:auto:start -->"
AUTO_END = "<!-- kb:auto:end -->"

SUBSYSTEM_RULES: List[Tuple[str, Tuple[str, ...]]] = [
    ("ui", ("views/", "views\\", "assets/", "fonts/", "utils/interaction_state.py", "utils/motion.py", "utils/haptics.py", "utils/theme_utils.py")),
    ("app_core", ("app_core/", "app_core\\", "main.py")),
    ("audio", ("services/audio_", "services/decoder_manager.py", "services/dsp_pipeline.py", "services/buffer_manager.py", "services/playback_coordinator.py")),
    ("providers", ("services/youtube_", "services/jiosaavn_", "services/spotify_", "services/music_provider_", "services/lyrics_", "services/recommendation_")),
    ("database", ("models/", "models\\")),
    ("android", ("android_src/", "android_res/", "service/", "buildozer.spec", "services/android_")),
    ("telemetry", ("services/telemetry", "services/activity_telemetry", "services/logger.py")),
    ("ci", (".github/", "requirements")),
    ("peer_bridge", ("tools/peer_bridge/",)),
    ("kb_rules", ("docs/kb/", "docs/archive/", "AGENTS.md", "GEMINI.md", ".agents/", ".opencode/", ".githooks/", "tools/kb_sync.py")),
    ("tests", ("tests/",)),
]

SCAN_GROUPS: List[Tuple[str, str, str]] = [
    ("Shell Entry", ".", "main.py"),
    ("App Coordinators (`app_core/`)", "app_core", "*.py"),
    ("Controllers (`controllers/`)", "controllers", "*.py"),
    ("Data Models & DB Worker (`models/`)", "models", "*.py"),
    ("Services & Audio/Providers (`services/`)", "services", "*.py"),
    ("Utilities (`utils/`)", "utils", "*.py"),
    ("Views Python (`views/`)", "views", "*.py"),
    ("Android Native Service & Java", "service", "*.py"),
    ("Tooling (`tools/`)", "tools", "**/*.py"),
]


def _default_repo_root() -> Path:
    return Path(__file__).resolve().parents[1]


def _run_git(repo_root: Path, args: List[str], timeout_s: float = 5.0) -> Tuple[int, str]:
    try:
        kwargs: Dict[str, Any] = {
            "cwd": str(repo_root),
            "stdin": subprocess.DEVNULL,
            "capture_output": True,
            "text": True,
            "encoding": "utf-8",
            "errors": "replace",
            "timeout": timeout_s,
        }
        if os.name == "nt":
            kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        proc = subprocess.run(["git", *args], **kwargs)
        return proc.returncode, (proc.stdout or "").strip()
    except (OSError, subprocess.SubprocessError):
        return 1, ""


def detect_subsystems(paths: Iterable[str]) -> List[str]:
    found: List[str] = []
    seen = set()
    for raw in paths:
        norm = str(raw or "").replace("\\", "/")
        for label, prefixes in SUBSYSTEM_RULES:
            if any(pref.replace("\\", "/") in norm for pref in prefixes):
                if label not in seen:
                    seen.add(label)
                    found.append(label)
    return found or ["misc"]


def _inspect_python_file(path: Path, rel_path: str) -> Dict[str, Any]:
    text = path.read_text(encoding="utf-8", errors="replace")
    lines = len(text.splitlines())
    doc_first = ""
    classes: List[str] = []
    functions: List[str] = []
    try:
        tree = ast.parse(text, filename=rel_path)
        doc = ast.get_docstring(tree) or ""
        if doc:
            doc_first = doc.splitlines()[0].strip()[:120]
        for node in tree.body:
            if isinstance(node, ast.ClassDef):
                methods = [
                    n.name
                    for n in node.body
                    if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and not n.name.startswith("__")
                ]
                suffix = f"({', '.join(methods[:5])}{'...' if len(methods) > 5 else ''})" if methods else ""
                classes.append(f"`{node.name}`{suffix}")
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and not node.name.startswith("_"):
                functions.append(f"`{node.name}()`")
    except SyntaxError:
        doc_first = "[syntax error during AST parse]"
    return {
        "path": rel_path,
        "lines": lines,
        "doc": doc_first,
        "classes": classes,
        "functions": functions,
    }


def _read_test_battery_names(repo_root: Path) -> List[Tuple[str, str]]:
    runner = repo_root / "tests" / "run_all_tests.py"
    if not runner.exists():
        return []
    try:
        tree = ast.parse(runner.read_text(encoding="utf-8", errors="replace"))
    except SyntaxError:
        return []
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == "TEST_SUITES":
                    if isinstance(node.value, (ast.List, ast.Tuple)):
                        items: List[Tuple[str, str]] = []
                        for elt in node.value.elts:
                            if isinstance(elt, (ast.Tuple, ast.List)) and len(elt.elts) >= 2:
                                label = ast.literal_eval(elt.elts[0]) if isinstance(elt.elts[0], ast.Constant) else ""
                                script = ast.literal_eval(elt.elts[1]) if isinstance(elt.elts[1], ast.Constant) else ""
                                if label and script:
                                    items.append((str(label), str(script)))
                        return items
    return []


def inspect_repo_architecture(repo_root: Optional[Path] = None) -> Dict[str, Any]:
    """Build a purely static AST/glob inventory of the Melodify codebase."""
    root = (repo_root or _default_repo_root()).resolve()
    groups: List[Dict[str, Any]] = []
    total_py = 0

    for title, rel_dir, pattern in SCAN_GROUPS:
        base = root / rel_dir
        if not base.exists():
            continue
        files = [root / "main.py"] if rel_dir == "." else sorted(base.glob(pattern))
        entries: List[Dict[str, Any]] = []
        for f in files:
            if not f.is_file() or "__pycache__" in f.parts or f.name == "__init__.py":
                continue
            rel = f.relative_to(root).as_posix()
            entries.append(_inspect_python_file(f, rel))
            total_py += 1
        if entries:
            groups.append({"title": title, "files": entries})

    screens_dir = root / "views" / "screens"
    kv_screens = sorted(p.name for p in screens_dir.glob("*.kv")) if screens_dir.exists() else []

    skills_dir = root / ".agents" / "skills"
    skills = sorted(p.name for p in skills_dir.iterdir() if p.is_dir() and (p / "SKILL.md").exists()) if skills_dir.exists() else []

    oc_agents = sorted(p.stem for p in (root / ".opencode" / "agents").glob("*.md")) if (root / ".opencode" / "agents").exists() else []
    oc_cmds = sorted("/" + p.stem for p in (root / ".opencode" / "commands").glob("*.md")) if (root / ".opencode" / "commands").exists() else []

    java_dir = root / "android_src"
    java_files = sorted(p.relative_to(root).as_posix() for p in java_dir.rglob("*.java")) if java_dir.exists() else []

    battery_suites = _read_test_battery_names(root)
    standalone_tests = sorted(
        p.relative_to(root).as_posix()
        for p in (root / "tests").glob("test_*.py")
    ) if (root / "tests").exists() else []
    tool_tests = sorted(
        p.relative_to(root).as_posix()
        for p in (root / "tools").rglob("test_*.py")
    ) if (root / "tools").exists() else []

    return {
        "repo_root": str(root),
        "total_python_modules": total_py,
        "groups": groups,
        "kv_screens": kv_screens,
        "skills": skills,
        "opencode_agents": oc_agents,
        "opencode_commands": oc_cmds,
        "android_java": java_files,
        "battery_suites": battery_suites,
        "all_tests": standalone_tests + tool_tests,
    }


def inspect_git_state(repo_root: Path) -> Dict[str, Any]:
    rc_b, branch = _run_git(repo_root, ["rev-parse", "--abbrev-ref", "HEAD"])
    rc_s, head = _run_git(repo_root, ["rev-parse", "--short", "HEAD"])
    rc_st, status_out = _run_git(repo_root, ["status", "--short"])
    rc_hp, hooks_path = _run_git(repo_root, ["config", "--get", "core.hooksPath"])
    dirty = [ln for ln in status_out.splitlines() if ln.strip()] if rc_st == 0 else []
    return {
        "branch": branch if rc_b == 0 else "unknown",
        "head": head if rc_s == 0 else "unknown",
        "dirty_count": len(dirty),
        "hooks_path": hooks_path if rc_hp == 0 else "",
    }


def check_rule_skill_parity(repo_root: Optional[Path] = None) -> Dict[str, Any]:
    """Audit consistency across canonical AGENTS.md, GEMINI.md, .agents/, and .opencode/."""
    root = (repo_root or _default_repo_root()).resolve()
    warnings: List[str] = []

    agents_md = root / "AGENTS.md"
    gemini_md = root / "GEMINI.md"
    index_md = root / "docs" / "kb" / "INDEX.md"
    skills_dir = root / ".agents" / "skills"
    rules_dir = root / ".agents" / "rules"

    agents_text = agents_md.read_text(encoding="utf-8", errors="replace") if agents_md.exists() else ""
    if not agents_text:
        warnings.append("Missing canonical AGENTS.md at repo root.")
    elif "docs/kb/INDEX.md" not in agents_text:
        warnings.append("AGENTS.md does not reference docs/kb/INDEX.md.")

    if not index_md.exists():
        warnings.append("Missing docs/kb/INDEX.md.")
    if not gemini_md.exists():
        warnings.append("Missing GEMINI.md.")
    elif "AGENTS.md" not in gemini_md.read_text(encoding="utf-8", errors="replace"):
        warnings.append("GEMINI.md does not reference canonical AGENTS.md (pending consolidation).")

    if rules_dir.exists():
        for rf in sorted(rules_dir.glob("*.md")):
            if rf.name not in agents_text:
                warnings.append(f".agents/rules/{rf.name} is not referenced in AGENTS.md (OpenCode does not auto-load .agents/rules/).")

    skills = sorted(p.name for p in skills_dir.iterdir() if p.is_dir() and (p / "SKILL.md").exists()) if skills_dir.exists() else []
    return {
        "ok": len(warnings) == 0,
        "warnings": warnings,
        "shared_skills_count": len(skills),
        "shared_skills": skills,
    }


def replace_auto_block(text: str, rendered_block: str) -> str:
    """Replace content strictly between ``AUTO_START`` and ``AUTO_END`` markers."""
    body = f"{AUTO_START}\n{rendered_block.rstrip()}\n{AUTO_END}"
    pattern = re.compile(re.escape(AUTO_START) + r".*?" + re.escape(AUTO_END), re.DOTALL)
    if pattern.search(text):
        return pattern.sub(lambda _m: body, text, count=1)
    if text and not text.endswith("\n"):
        text += "\n"
    return f"{text}\n{body}\n"


def _render_architecture_auto(arch: Dict[str, Any]) -> str:
    lines: List[str] = [
        f"_Auto-generated AST & glob map via `python tools/kb_sync.py sync` — "
        f"{arch['total_python_modules']} Python modules, {len(arch['kv_screens'])} KV screens, "
        f"{len(arch['battery_suites'])} master test suites._",
        "",
    ]
    for grp in arch["groups"]:
        lines.append(f"### {grp['title']}")
        for mod in grp["files"]:
            parts: List[str] = [f"`{mod['path']}` ({mod['lines']}L)"]
            if mod["doc"]:
                parts.append(mod["doc"])
            symbols = mod["classes"] + mod["functions"][:5]
            if symbols:
                parts.append("Symbols: " + ", ".join(symbols[:6]))
            lines.append("- " + " — ".join(parts))
        lines.append("")

    if arch["kv_screens"]:
        lines.append(f"### UI Screens (`views/screens/*.kv`, {len(arch['kv_screens'])})")
        lines.append("- " + ", ".join(f"`{s}`" for s in arch["kv_screens"]))
        lines.append("")

    if arch["android_java"]:
        lines.append("### Android Native Bridges (`android_src/`)")
        lines.append("- " + ", ".join(f"`{j}`" for j in arch["android_java"]))
        lines.append("")

    lines.append(f"### Tests (`tests/run_all_tests.py` + standalone, {len(arch['all_tests'])} scripts)")
    if arch["battery_suites"]:
        lines.append("- Registered battery suites (" + str(len(arch["battery_suites"])) + "): " + ", ".join(f"`{s}`" for _, s in arch["battery_suites"]))
    unlisted = [t for t in arch["all_tests"] if Path(t).name not in {s for _, s in arch["battery_suites"]}]
    if unlisted:
        lines.append("- Additional standalone suites: " + ", ".join(f"`{t}`" for t in unlisted))
    return "\n".join(lines)


def _render_index_auto(repo_root: Path, arch: Dict[str, Any], git_info: Dict[str, Any], parity: Dict[str, Any]) -> str:
    claims_summary = "none"
    handoff_summary = "none"
    try:
        from tools.peer_bridge.local_sync import get_latest_handoff, list_active_claims  # type: ignore

        claims = list_active_claims()
        if claims:
            claims_summary = "; ".join(f"{c.get('client')}:{c.get('id')} ({len(c.get('files') or [])} scope(s))" for c in claims)
        ho = get_latest_handoff()
        if ho:
            sha = str(ho.get("head_sha") or ho.get("git_commit") or "")[:7]
            handoff_summary = f"`{ho.get('id')}` from `{ho.get('from_client')}` ({ho.get('branch')} @ {sha})"
    except Exception:
        pass

    hooks_state = git_info["hooks_path"] or "NOT SET (run `git config core.hooksPath .githooks`)"
    lines = [
        f"- **Canonical repo root:** `{repo_root}` (legacy `Desktop\\Music` is frozen archive)",
        f"- **Git state:** branch `{git_info['branch']}` @ `{git_info['head']}` · dirty entries: `{git_info['dirty_count']}` · hooks: `{hooks_state}`",
        f"- **Codebase footprint:** `{arch['total_python_modules']}` Python modules · `{len(arch['kv_screens'])}` KV screens · `{len(arch['skills'])}` shared skills · `{len(arch['all_tests'])}` test files",
        f"- **Rule/skill parity:** `{'OK' if parity['ok'] else str(len(parity['warnings'])) + ' warning(s)'}`" + (f" ({'; '.join(parity['warnings'])})" if parity["warnings"] else ""),
        f"- **Active peer claims:** {claims_summary}",
        f"- **Latest peer handoff:** {handoff_summary}",
    ]
    return "\n".join(lines)


def _parse_commit_why(subject: str, body: str) -> str:
    for line in (body or "").splitlines():
        clean = line.strip()
        if re.match(r"^(Why|Reason|Rationale|Fix|Root[- ]?cause)\s*:", clean, re.IGNORECASE):
            return clean
    first_para = " ".join(ln.strip() for ln in (body or "").splitlines()[:3] if ln.strip())
    return first_para[:220] if first_para else subject


def _read_changelog_entries(jsonl_path: Path) -> List[Dict[str, Any]]:
    if not jsonl_path.exists():
        return []
    entries: List[Dict[str, Any]] = []
    for raw in jsonl_path.read_text(encoding="utf-8", errors="replace").splitlines():
        if not raw.strip():
            continue
        try:
            obj = json.loads(raw)
            if isinstance(obj, dict):
                entries.append(obj)
        except json.JSONDecodeError:
            continue
    return entries


def _append_changelog_entry(jsonl_path: Path, entry: Dict[str, Any]) -> bool:
    existing = _read_changelog_entries(jsonl_path)
    key = (str(entry.get("commit") or ""), str(entry.get("subject") or ""))
    for row in existing:
        if key[0] and str(row.get("commit") or "") == key[0]:
            return False
        if not key[0] and str(row.get("subject") or "") == key[1] and row.get("files") == entry.get("files"):
            return False
    jsonl_path.parent.mkdir(parents=True, exist_ok=True)
    with jsonl_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return True


def seed_recent_git_changelog(repo_root: Path, jsonl_path: Path, limit: int = 12) -> int:
    """Append recent commits into ``changelog.jsonl`` without overwriting existing rows."""
    fmt = "%h%x1f%cI%x1f%an%x1f%s%x1f%b%x1e"
    rc, out = _run_git(repo_root, ["log", f"-n{limit}", f"--format={fmt}"])
    if rc != 0 or not out:
        return 0
    added = 0
    records = [r.strip("\n\r") for r in out.split("\x1e") if r.strip()]
    for rec in reversed(records):
        parts = rec.split("\x1f", 4)
        if len(parts) < 4:
            continue
        sha, iso_ts, author, subject = parts[0], parts[1], parts[2], parts[3]
        body = parts[4] if len(parts) > 4 else ""
        _, files_raw = _run_git(repo_root, ["diff-tree", "--no-commit-id", "--name-only", "-r", sha])
        files = [f.strip() for f in files_raw.splitlines() if f.strip()]
        entry = {
            "ts": iso_ts,
            "commit": sha,
            "subject": subject.strip(),
            "why": _parse_commit_why(subject.strip(), body),
            "subsystems": detect_subsystems(files),
            "files": files[:15],
            "files_total": len(files),
            "author": author.strip(),
            "source": "git-log",
        }
        if _append_changelog_entry(jsonl_path, entry):
            added += 1
    return added


def render_changelog_markdown(jsonl_path: Path) -> str:
    entries = _read_changelog_entries(jsonl_path)
    lines = [
        "# Melodify — Living Change & Context Ledger",
        "",
        "> Auto-maintained from `docs/kb/changelog.jsonl` by `tools/kb_sync.py` (via `.githooks/pre-commit`, `.githooks/commit-msg`, and `publish_handoff`). Append-only source of truth — never hand-delete historical rows.",
        "",
        "| Timestamp | Commit / Ref | Subsystems | Change & Rationale (`Why`) | Key Files |",
        "|---|---|---|---|---|",
    ]
    for row in reversed(entries[-60:]):
        ts = str(row.get("ts") or "")[:19].replace("T", " ")
        ref = str(row.get("commit") or row.get("source") or "wip")
        subs = ", ".join(row.get("subsystems") or [])
        subj = str(row.get("subject") or "").replace("|", "\\|")
        why = str(row.get("why") or "").replace("|", "\\|").replace("\n", " ")
        summary = f"**{subj}**" + (f" — _{why}_" if why and why != subj else "")
        files = ", ".join(f"`{f}`" for f in (row.get("files") or [])[:5])
        extra = int(row.get("files_total") or len(row.get("files") or [])) - 5
        if extra > 0:
            files += f" (+{extra})"
        lines.append(f"| `{ts}` | `{ref}` | `{subs}` | {summary} | {files} |")
    lines.append("")
    return "\n".join(lines)


def _write_if_changed(path: Path, new_content: str) -> bool:
    old = path.read_text(encoding="utf-8", errors="replace") if path.exists() else ""
    norm_new = new_content.replace("\r\n", "\n")
    norm_old = old.replace("\r\n", "\n")
    if norm_new == norm_old:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(norm_new, encoding="utf-8", newline="\n")
    return True


def sync_kb(
    *,
    repo_root: Optional[Path] = None,
    stage: bool = False,
    seed_git: bool = False,
) -> Dict[str, Any]:
    """Refresh auto-generated KB blocks and optionally stage changed KB files."""
    root = (repo_root or _default_repo_root()).resolve()
    kb_dir = root / "docs" / "kb"
    arch_path = kb_dir / "ARCHITECTURE.md"
    index_path = kb_dir / "INDEX.md"
    jsonl_path = kb_dir / "changelog.jsonl"
    changelog_md_path = kb_dir / "CHANGELOG.md"

    arch = inspect_repo_architecture(root)
    git_info = inspect_git_state(root)
    parity = check_rule_skill_parity(root)

    changed_files: List[Path] = []
    if seed_git or not jsonl_path.exists():
        seed_recent_git_changelog(root, jsonl_path)

    if changelog_md_path.exists() or jsonl_path.exists():
        if _write_if_changed(changelog_md_path, render_changelog_markdown(jsonl_path)):
            changed_files.append(changelog_md_path)

    arch_auto = _render_architecture_auto(arch)
    arch_base = arch_path.read_text(encoding="utf-8", errors="replace") if arch_path.exists() else "# Melodify Architecture\n"
    if _write_if_changed(arch_path, replace_auto_block(arch_base, arch_auto)):
        changed_files.append(arch_path)

    idx_auto = _render_index_auto(root, arch, git_info, parity)
    idx_base = index_path.read_text(encoding="utf-8", errors="replace") if index_path.exists() else "# Melodify Living Knowledge Index\n"
    if _write_if_changed(index_path, replace_auto_block(idx_base, idx_auto)):
        changed_files.append(index_path)

    if stage:
        to_stage = [str(p.relative_to(root).as_posix()) for p in changed_files if p.exists()]
        if jsonl_path.exists():
            to_stage.append(str(jsonl_path.relative_to(root).as_posix()))
        if to_stage:
            _run_git(root, ["add", "--", *sorted(set(to_stage))])

    return {
        "ok": True,
        "changed": [str(p.relative_to(root).as_posix()) for p in changed_files],
        "parity": parity,
        "git": git_info,
    }


def record_pending_commit(
    *,
    msg_file: Path,
    repo_root: Optional[Path] = None,
    stage: bool = True,
) -> Dict[str, Any]:
    """Capture staged commit rationale from ``commit-msg`` hook into ``changelog.jsonl``."""
    root = (repo_root or _default_repo_root()).resolve()
    raw_msg = msg_file.read_text(encoding="utf-8", errors="replace")
    msg_lines = [ln for ln in raw_msg.splitlines() if not ln.lstrip().startswith("#")]
    subject = next((ln.strip() for ln in msg_lines if ln.strip()), "")
    if not subject or subject.startswith(("Merge ", "Revert \"", "fixup!", "squash!")):
        return {"ok": True, "skipped": True}
    body = "\n".join(msg_lines[1:]).strip()

    _, staged_raw = _run_git(root, ["diff", "--cached", "--name-only"])
    staged = [f.strip() for f in staged_raw.splitlines() if f.strip()]
    if not staged:
        return {"ok": True, "skipped": True}

    jsonl_path = root / "docs" / "kb" / "changelog.jsonl"
    changelog_md_path = root / "docs" / "kb" / "CHANGELOG.md"
    entry = {
        "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "commit": "pending-commit",
        "subject": subject,
        "why": _parse_commit_why(subject, body),
        "subsystems": detect_subsystems(staged),
        "files": staged[:15],
        "files_total": len(staged),
        "source": "git-commit-msg",
    }
    _append_changelog_entry(jsonl_path, entry)
    _write_if_changed(changelog_md_path, render_changelog_markdown(jsonl_path))
    if stage:
        _run_git(root, ["add", "--", "docs/kb/changelog.jsonl", "docs/kb/CHANGELOG.md"])
    return {"ok": True, "recorded": subject, "subsystems": entry["subsystems"]}


def _archive_file_bytes(path: Path) -> bytes:
    """Return archive file bytes with text line endings normalized for cross-OS SHA-256 parity."""
    raw = path.read_bytes()
    if path.suffix.lower() in {".md", ".txt", ".json", ".jsonl"}:
        raw = raw.replace(b"\r\n", b"\n")
    return raw


def sha256_file(path: Path) -> str:
    return hashlib.sha256(_archive_file_bytes(path)).hexdigest()


ARCHIVE_DISTILL_MAP: Dict[str, str] = {
    "CI_BUILD_OPTIMIZATION_2026-11-30.md": "DEC-011",
    "CI_PATH_AND_SKIP_UPDATE_FIX_2026-12-01.md": "DEC-011",
    "DEVICE_VERIFICATION_PLAN_2026-11-30.md": "DEC-009, OI-003",
    "ENGINEERING_REVIEW_REMEDIATION_2026-11-30.md": "DEC-007, DEC-008",
    "LIBRARY_UI_INVESTIGATION_2026-11-30.md": "DEC-009, OI-003",
    "LOADING_EFFECTS_2026-12-01.md": "DEC-010, OI-003",
    "LOCAL_AGENT_SYNC_2026-12-02.md": "DEC-012",
    "OPEN_ITEMS_COMPLETION_2026-12-01.md": "DEC-007..010, OI-003, OI-004",
    "PEER_BRIDGE_PHASE1_2026-12-01.md": "DEC-012",
    "PROJECT_RENAME_WORKSPACE_2026-11-30.md": "DEC-002",
    "UNIFIED_TELEMETRY_PLAN_2026-11-30.md": "DEC-010, ARCHITECTURE",
    "priority7_telemetry_report.md": "DEC-003, OI-003",
    "RESPONSIVENESS_AND_FRAME_PACING_2026-12-01.md": "DEC-010, OI-004",
    "SCREEN_PERFORMANCE_REPORT.md": "DEC-003, DEC-006",
    "SCREEN_PERFORMANCE_REPORT_BEFORE_FIXES.md": "DEC-003",
    "UI_UX_LATENCY_TARGETS_PLAN.md": "DEC-003, DEC-010",
    "VERIFICATION_RESULTS_20261127.md": "DEC-009",
    "VERIFICATION_RESULTS_20261130.md": "DEC-004, DEC-005, DEC-006, DEC-009",
}


def build_archive_index(repo_root: Optional[Path] = None) -> Path:
    """Create/refresh ``docs/kb/ARCHIVE_INDEX.md`` with exact SHA-256 digests."""
    root = (repo_root or _default_repo_root()).resolve()
    lines = [
        "# Melodify — Lossless Archive & Provenance Index",
        "",
        "> Preserves historical reports byte-identically under `docs/archive/` with SHA-256 verification and links to distilled entries in `docs/kb/DECISIONS.md` and `docs/kb/OPEN_ITEMS.md`.",
        "",
        "## 1. Repository Historical Archive (`docs/archive/`)",
        "",
        "| Archived Path | Legacy Path | Bytes | SHA-256 | Distilled Into |",
        "|---|---|---:|---|---|",
    ]
    for sub in ("planning", "performance"):
        arch_dir = root / "docs" / "archive" / sub
        if not arch_dir.exists():
            continue
        for p in sorted(arch_dir.glob("*.md")):
            rel = p.relative_to(root).as_posix()
            orig = f"docs/{sub}/{p.name}"
            dec = ARCHIVE_DISTILL_MAP.get(p.name, "DEC-001")
            lines.append(f"| `{rel}` | `{orig}` | {len(_archive_file_bytes(p))} | `{sha256_file(p)}` | `{dec}` |")

    lines.extend([
        "",
        "## 2. Active OpenCode WIP Docs Pending Completion (`claim 32519cfe15`)",
        "",
        "Left in place until OpenCode lands its active branch work (`OI-006`):",
        "- `docs/planning/P0_SCREEN_TOUCH_CRASH_2026-12-02.md` (`OI-001`)",
        "- `docs/planning/OPEN_ITEMS_FINISH_2026-12-01.md` (`OI-002`, `OI-003`)",
        "- `docs/planning/CHANGE_PROCESS_RULE_2026-12-01.md` (`OI-006`)",
        "- `docs/performance/UI_INTERACTIONS_20261201_PHASE_A.md` .. `PHASE_A5.md` (`OI-002`)",
        "",
        "## 3. Handoffs & External Antigravity Brain Archive",
        "",
        "- `docs/handoff/ANTIGRAVITY_MIGRATION_HANDOFF_2026-12-02.md` — Music -> Melodify migration handoff.",
        "- `docs/handoff/FULL_CONTEXT_HANDOFF.md` & `SESSION_EXPORT_ses_e17462c58ffe3yL6LDvOZy8AzK.json` — OpenCode session transfer.",
        "- `C:\\Users\\Shivam\\.gemini\\antigravity\\brain\\3fa220f8-2d51-4ed4-9907-ad9bbebdaeb5\\*.md` (25 legacy Music reports + `plan.md` + `kivy_music_app_vs_simpmusic_comparison.md`): distilled into `DEC-001..DEC-009`.",
        "- Raw telemetry JSON & vendored API docs preserved in place: `docs/performance/*.json`, `docs/api/*`.",
        "",
    ])
    out = root / "docs" / "kb" / "ARCHIVE_INDEX.md"
    _write_if_changed(out, "\n".join(lines))
    return out


def verify_archive(repo_root: Optional[Path] = None) -> Dict[str, Any]:
    """Verify every archived file listed in ``docs/kb/ARCHIVE_INDEX.md`` matches its SHA-256."""
    root = (repo_root or _default_repo_root()).resolve()
    idx = root / "docs" / "kb" / "ARCHIVE_INDEX.md"
    if not idx.exists():
        return {"ok": False, "error": "Missing docs/kb/ARCHIVE_INDEX.md", "verified": 0, "mismatches": []}
    checked = 0
    mismatches: List[str] = []
    pattern = re.compile(r"^\|\s*`(docs/archive/[^`]+)`\s*\|\s*`[^`]+`\s*\|\s*(\d+)\s*\|\s*`([0-9a-f]{64})`\s*\|")
    for line in idx.read_text(encoding="utf-8", errors="replace").splitlines():
        m = pattern.match(line.strip())
        if not m:
            continue
        checked += 1
        rel, expected_size, expected_sha = m.group(1), int(m.group(2)), m.group(3)
        fpath = root / rel
        if not fpath.is_file():
            mismatches.append(f"missing:{rel}")
        elif len(_archive_file_bytes(fpath)) != expected_size or sha256_file(fpath) != expected_sha:
            mismatches.append(f"checksum:{rel}")
    return {"ok": checked > 0 and not mismatches, "verified": checked, "mismatches": mismatches}


def main(argv: Optional[List[str]] = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="Melodify Living Knowledge Base sync tool")
    sub = parser.add_subparsers(dest="cmd")

    p_sync = sub.add_parser("sync", help="Update docs/kb/ auto blocks and changelog")
    p_sync.add_argument("--stage", action="store_true", help="git add updated docs/kb/* files")
    p_sync.add_argument("--seed-git", action="store_true", help="Seed recent commits into changelog.jsonl")

    p_rec = sub.add_parser("record-pending", help="Record commit-msg rationale into changelog")
    p_rec.add_argument("--msg-file", required=True, help="Path to git COMMIT_EDITMSG file")
    p_rec.add_argument("--stage", action="store_true", help="git add changelog files")

    p_chk = sub.add_parser("check-rules", help="Audit AGENTS.md / GEMINI.md / .agents / .opencode parity")
    p_chk.add_argument("--strict", action="store_true", help="Exit nonzero on any rule/skill warning")
    sub.add_parser("build-archive-index", help="Write docs/kb/ARCHIVE_INDEX.md with SHA-256 digests")
    sub.add_parser("verify-archive", help="Verify SHA-256 integrity of archived reports")

    args = parser.parse_args(argv)
    cmd = args.cmd or "sync"
    if cmd == "check-rules":
        res = check_rule_skill_parity()
        print(json.dumps(res, indent=2, ensure_ascii=True))
        return 0 if (res["ok"] or not getattr(args, "strict", False)) else 1
    if cmd == "build-archive-index":
        out = build_archive_index()
        print(json.dumps({"ok": True, "path": str(out)}, ensure_ascii=True))
        return 0
    if cmd == "verify-archive":
        res = verify_archive()
        print(json.dumps(res, indent=2, ensure_ascii=True))
        return 0 if res["ok"] else 1
    if cmd == "record-pending":
        res = record_pending_commit(msg_file=Path(args.msg_file), stage=bool(args.stage))
        print(json.dumps(res, ensure_ascii=True))
        return 0
    res = sync_kb(stage=bool(getattr(args, "stage", False)), seed_git=bool(getattr(args, "seed_git", False)))
    print(json.dumps(res, ensure_ascii=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

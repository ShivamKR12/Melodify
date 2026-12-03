"""Authentication, path allowlisting, prompt framing, and redaction."""

from __future__ import annotations

import hmac
import re
from pathlib import Path
from typing import Any, Dict, Iterable, Optional

_SECRET_PATTERNS = [
    re.compile(r"(?i)(authorization\s*:\s*bearer\s+)([^\s\"']+)"),
    re.compile(r"(?i)(x-(?:antigravity|codeium)-csrf-token\s*:\s*)([^\s\"']+)"),
    re.compile(r"(?i)([?&](?:sig|signature|key|auth)=)([^&\s\"']+)"),
    re.compile(
        r"(?i)(?<![A-Za-z0-9_])((?:token|po_token|api_key|auth_token|csrf_token|secret|password)\s*[:=]\s*)([^\s\"'&,]+)"
    ),
    re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9_]{20,}\b"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b"),
]

_BLOCKED_BASENAME_PATTERNS = [
    re.compile(r"^\.env(\..+)?$", re.IGNORECASE),
    re.compile(r"^cookies\.txt$", re.IGNORECASE),
    re.compile(r"^.*\.cookies$", re.IGNORECASE),
    re.compile(r"^.*\.(?:keystore|jks|pem|key|p12|pfx)$", re.IGNORECASE),
    re.compile(r"^.*\.(?:db|sqlite|sqlite3|db-wal|db-shm|db-journal)$", re.IGNORECASE),
    re.compile(r"^.*(?:token|secret|credential|password).*$", re.IGNORECASE),
]

_BLOCKED_RELATIVE_PARTS = {
    ".git",
    "__pycache__",
    ".buildozer",
    ".buildozer_global",
}


def verify_bearer_token(auth_header: str, expected_token: str) -> bool:
    """Verify an HTTP `Authorization: Bearer <token>` header in constant time."""
    if not expected_token or not auth_header:
        return False
    parts = auth_header.strip().split(None, 1)
    if len(parts) != 2 or parts[0].lower() != "bearer":
        return False
    return hmac.compare_digest(parts[1].encode("utf-8"), expected_token.encode("utf-8"))


def redact_sensitive_text(text: str) -> str:
    """Scrub likely tokens, signed query strings, and auth headers from text."""
    if not text:
        return text
    cleaned = text
    for pattern in _SECRET_PATTERNS:
        if pattern.groups >= 2:
            cleaned = pattern.sub(r"\1[REDACTED]", cleaned)
        else:
            cleaned = pattern.sub("[REDACTED]", cleaned)
    return cleaned


def is_blocked_path(resolved_path: Path) -> bool:
    """Return True if the resolved file path looks like secrets, DBs, or git internals."""
    for part in resolved_path.parts:
        if part in _BLOCKED_RELATIVE_PARTS:
            return True
    name = resolved_path.name
    for pattern in _BLOCKED_BASENAME_PATTERNS:
        if pattern.match(name):
            return True
    return False


def resolve_safe_read_path(
    requested_path: str,
    workspace_root: str,
    allowed_roots: Iterable[str],
) -> Path:
    """Resolve a peer-requested path strictly within allowed read roots."""
    raw = (requested_path or "").strip()
    if not raw:
        raise ValueError("Path must not be empty.")

    candidate = Path(raw)
    if not candidate.is_absolute():
        if not workspace_root:
            raise ValueError("Relative path provided but workspace_root is unset.")
        candidate = Path(workspace_root) / candidate

    resolved = candidate.resolve()
    roots = [Path(r).expanduser().resolve() for r in allowed_roots if str(r).strip()]
    if workspace_root:
        ws_resolved = Path(workspace_root).expanduser().resolve()
        if ws_resolved not in roots:
            roots.append(ws_resolved)

    if not any(resolved == root or resolved.is_relative_to(root) for root in roots):
        raise PermissionError(f"Path '{requested_path}' is outside allowed read roots.")

    if is_blocked_path(resolved):
        raise PermissionError(f"Access to sensitive path '{resolved.name}' is blocked.")

    if not resolved.exists() or not resolved.is_file():
        raise FileNotFoundError(f"File not found: '{requested_path}'")

    return resolved


def frame_peer_prompt(
    *,
    sender: str,
    prompt: str,
    git_context: Optional[Dict[str, Any]] = None,
    history_turns: Optional[list[Dict[str, str]]] = None,
    mode: str = "read_only",
) -> str:
    """Wrap an incoming peer request with provenance, rolling history, and read-only rules."""
    ctx = git_context or {}
    branch = str(ctx.get("branch") or "unknown")
    commit = str(ctx.get("head_sha") or "unknown")[:12]
    safe_prompt = redact_sensitive_text(prompt).strip()

    history_block = ""
    if history_turns:
        lines = ["Prior Peer Bridge History (most recent last):"]
        for idx, turn in enumerate(history_turns, start=1):
            p = redact_sensitive_text(str(turn.get("prompt") or "")).strip().replace("\n", " ")[:240]
            r = redact_sensitive_text(str(turn.get("reply") or "")).strip().replace("\n", " ")[:360]
            lines.append(f"  {idx}. Q: {p}")
            if r:
                lines.append(f"     A: {r}")
        history_block = "\n".join(lines) + "\n\n"

    return (
        f"[PEER AGENT REQUEST]\n"
        f"From: {sender}\n"
        f"Sender Git Context: branch={branch}, commit={commit}\n"
        f"Policy: {mode.upper()} — Answer concisely and accurately using files/state on this PC. "
        f"Do NOT modify, create, or delete files, do NOT run destructive or git-mutating commands, "
        f"and do NOT output credentials, tokens, cookies, or .env contents.\n\n"
        f"{history_block}"
        f"Request:\n{safe_prompt}\n"
    )

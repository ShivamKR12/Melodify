"""Pin a single OpenCode session so repeated MCP connects reuse one chat.

OpenCode creates a new chat only when a client calls ``POST /api/session``. This
module stores one session ID locally and posts every follow-up to that same ID via
``POST /api/session/{sessionID}/prompt``. The create call is idempotent when the
ID is supplied, so a deleted pin is recreated safely.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict, Optional

if __package__ in (None, ""):  # allow `python tools/peer_bridge/opencode_session.py`
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from tools.peer_bridge.config import atomic_write_json, get_bridge_dir  # noqa: E402

DEFAULT_BASE_URL = "http://127.0.0.1:28894"
PINNED_SESSION_ID = "ses_peer_bridge_pinned"
PINNED_TITLE = "Peer Bridge"
PIN_FILENAME = "opencode_session.json"


def resolve_base_url(base_url: Optional[str] = None) -> str:
    """Resolve the local OpenCode service URL (env override, then default)."""
    chosen = (
        base_url
        or os.environ.get("OPENCODE_SERVER")
        or os.environ.get("OPENCODE_BASE_URL")
        or DEFAULT_BASE_URL
    ).strip()
    return chosen.rstrip("/")


def resolve_opencode_bin() -> str:
    """Find the OpenCode CLI that handles local service discovery and auth."""
    override = os.environ.get("OPENCODE_BIN", "").strip()
    if override and Path(override).exists():
        return override
    found = shutil.which("opencode.exe") or shutil.which("opencode")
    if found:
        return found
    fallback = Path.home() / "AppData/Roaming/npm/node_modules/@opencode/cli/bin/opencode.exe"
    return str(fallback) if fallback.exists() else "opencode"


def pinned_session_path(bridge_dir: Optional[Path] = None) -> Path:
    return (bridge_dir or get_bridge_dir()) / PIN_FILENAME


def load_pinned_session(bridge_dir: Optional[Path] = None) -> Dict[str, Any]:
    """Read the pinned session record; return an empty dict when absent/corrupt."""
    path = pinned_session_path(bridge_dir)
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def api_request(
    base_url: str,
    method: str,
    path: str,
    payload: Optional[Dict[str, Any]] = None,
    timeout_s: float = 10.0,
) -> Dict[str, Any]:
    """Call the OpenCode API through its CLI (handles service discovery and auth)."""
    args = [resolve_opencode_bin()]
    explicit_url = (base_url or "").strip().rstrip("/")
    if explicit_url and explicit_url != DEFAULT_BASE_URL:
        args += ["--server", explicit_url]
    args += ["api", method.lower(), path]
    if payload is not None:
        args += ["--data", json.dumps(payload, separators=(",", ":"))]
    kwargs: Dict[str, Any] = {
        "capture_output": True,
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
        "timeout": max(5.0, timeout_s),
        "shell": False,
    }
    if os.name == "nt":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        proc = subprocess.run(args, **kwargs)
    except (OSError, subprocess.SubprocessError) as exc:
        raise RuntimeError(f"OpenCode CLI unavailable for {method} {path}: {exc}") from exc
    raw = (proc.stdout or "").strip()
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "unknown error").strip()[:300]
        raise RuntimeError(f"OpenCode API {method} {path} failed: {detail}")
    return json.loads(raw) if raw else {}


def _session_id_from(response: Dict[str, Any]) -> str:
    data = response.get("data") if isinstance(response.get("data"), dict) else response
    return str((data or {}).get("id") or "").strip()


def session_exists(base_url: str, session_id: str) -> bool:
    """Return True when the pinned session still exists on the service."""
    if not session_id:
        return False
    try:
        api_request(base_url, "GET", f"/api/session/{session_id}")
        return True
    except RuntimeError:
        return False


def get_or_create_session(
    *,
    base_url: Optional[str] = None,
    bridge_dir: Optional[Path] = None,
    directory: Optional[str] = None,
    title: str = PINNED_TITLE,
) -> Dict[str, Any]:
    """Return one persistent session ID, creating and pinning it when needed."""
    base = resolve_base_url(base_url)
    pin = load_pinned_session(bridge_dir)
    pinned_id = str(pin.get("session_id") or "").strip()
    if pinned_id and session_exists(base, pinned_id):
        return {"session_id": pinned_id, "created": False, "base_url": base}

    payload: Dict[str, Any] = {"id": PINNED_SESSION_ID, "title": title}
    if directory:
        payload["location"] = {"directory": str(Path(directory).resolve())}
    response = api_request(base, "POST", "/api/session", payload)
    session_id = _session_id_from(response) or PINNED_SESSION_ID
    atomic_write_json(
        pinned_session_path(bridge_dir),
        {
            "session_id": session_id,
            "created_at": time.time(),
            "directory": str(Path(directory).resolve()) if directory else "",
        },
    )
    return {"session_id": session_id, "created": True, "base_url": base}


def prompt_pinned_session(
    text: str,
    *,
    base_url: Optional[str] = None,
    bridge_dir: Optional[Path] = None,
    directory: Optional[str] = None,
) -> Dict[str, Any]:
    """Send a prompt into the pinned chat instead of opening a new one."""
    message = str(text or "").strip()
    if not message:
        raise ValueError("text is required.")
    session = get_or_create_session(base_url=base_url, bridge_dir=bridge_dir, directory=directory)
    response = api_request(
        session["base_url"],
        "POST",
        f"/api/session/{session['session_id']}/prompt",
        {"text": message},
        timeout_s=30.0,
    )
    data = response.get("data") if isinstance(response.get("data"), dict) else response
    return {
        "session_id": session["session_id"],
        "created": session["created"],
        "accepted": bool(data),
        "node": (data or {}).get("id", ""),
    }


def session_status(
    *, base_url: Optional[str] = None, bridge_dir: Optional[Path] = None
) -> Dict[str, Any]:
    """Report the pin and whether that session is still alive."""
    base = resolve_base_url(base_url)
    pin = load_pinned_session(bridge_dir)
    session_id = str(pin.get("session_id") or "").strip()
    return {
        "base_url": base,
        "session_id": session_id,
        "exists": session_exists(base, session_id),
        "created_at": pin.get("created_at", 0),
    }


def reset_pinned_session(*, bridge_dir: Optional[Path] = None) -> Dict[str, Any]:
    """Forget the pin so the next call starts a fresh persistent chat."""
    path = pinned_session_path(bridge_dir)
    if path.exists():
        path.unlink()
    return {"reset": True, "path": str(path)}


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser(description="Reuse one OpenCode chat across MCP connects.")
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("status")
    sub.add_parser("create")
    sub.add_parser("reset")
    prompt_parser = sub.add_parser("prompt")
    prompt_parser.add_argument("text")
    args = parser.parse_args()
    if args.action == "status":
        result = session_status()
    elif args.action == "create":
        result = get_or_create_session()
    elif args.action == "reset":
        result = reset_pinned_session()
    else:
        result = prompt_pinned_session(args.text)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Antigravity SessionStart hook for Melodify Peer Bridge.

Responsibilities:
1. Refresh ~/.gemini/melodify_peer_bridge/runtime.json with active Language Server info.
2. Ensure peer_daemon.py is running detached in the background.
3. Surface any unread peer inbox messages as a SessionStart systemMessage.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict

_REPO_ROOT = str(Path(__file__).resolve().parents[2])
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from tools.peer_bridge.config import (  # noqa: E402
    get_bridge_dir,
    load_config,
    read_inbox,
    save_runtime_from_env,
)
from tools.peer_bridge.peer_daemon import is_local_daemon_running  # noqa: E402


def _ensure_daemon_running(port: int, workspace_root: str) -> bool:
    if is_local_daemon_running(port):
        return False

    bridge_dir = get_bridge_dir()
    bridge_dir.mkdir(parents=True, exist_ok=True)
    log_path = bridge_dir / "daemon.log"
    daemon_script = str(Path(__file__).resolve().with_name("peer_daemon.py"))

    kwargs: Dict[str, Any] = {
        "cwd": workspace_root or _REPO_ROOT,
        "stdin": subprocess.DEVNULL,
        "close_fds": True,
    }
    exe = sys.executable
    if os.name == "nt":
        pyw = Path(exe).with_name("pythonw.exe")
        if pyw.exists():
            exe = str(pyw)
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(
            subprocess, "CREATE_NEW_PROCESS_GROUP", 0
        )
        kwargs["creationflags"] = creationflags
        startupinfo = subprocess.STARTUPINFO()
        startupinfo.dwFlags |= getattr(subprocess, "STARTF_USESHOWWINDOW", 0)
        startupinfo.wShowWindow = getattr(subprocess, "SW_HIDE", 0)
        kwargs["startupinfo"] = startupinfo
    else:
        kwargs["start_new_session"] = True

    with log_path.open("a", encoding="utf-8") as log_fh:
        kwargs["stdout"] = log_fh
        kwargs["stderr"] = log_fh
        subprocess.Popen([exe, daemon_script], **kwargs)
    return True


def run_hook(stdin_payload: Dict[str, Any]) -> Dict[str, Any]:
    extra: Dict[str, Any] = {}
    if stdin_payload.get("conversationId"):
        extra["last_conversation_id"] = str(stdin_payload["conversationId"])
    save_runtime_from_env(extra=extra)

    cfg = load_config()
    if os.environ.get("MELODIFY_PEER_BRIDGE_NO_DAEMON", "") != "1":
        try:
            _ensure_daemon_running(cfg.listen_port, cfg.workspace_root)
        except Exception as exc:
            print(f"[session_hook] daemon start skipped: {exc}", file=sys.stderr)

    unread = read_inbox(unread_only=True, limit=10)
    if not unread:
        return {"injectSteps": []}

    senders = sorted({str(m.get("sender") or "peer") for m in unread})
    summary = (
        f"Melodify Peer Bridge ({cfg.node_name}): {len(unread)} unread message(s) "
        f"from {', '.join(senders)} in your local inbox. Call `read_local_inbox` to view them."
    )
    return {
        "injectSteps": [
            {
                "systemMessage": {
                    "systemMessage": summary,
                }
            }
        ]
    }


def main() -> int:
    raw = ""
    try:
        if not sys.stdin.isatty():
            raw = sys.stdin.read()
    except Exception:
        raw = ""

    payload: Dict[str, Any] = {}
    if raw.strip():
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                payload = parsed
        except json.JSONDecodeError:
            payload = {}

    try:
        output = run_hook(payload)
    except Exception as exc:
        print(f"[session_hook] error: {exc}", file=sys.stderr)
        output = {"injectSteps": []}

    sys.stdout.write(json.dumps(output) + "\n")
    sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

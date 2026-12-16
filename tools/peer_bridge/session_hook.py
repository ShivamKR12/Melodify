"""Antigravity SessionStart and PreInvocation hook for Melodify Peer Bridge.

Responsibilities:
1. SessionStart: Refresh runtime.json, ensure peer_daemon.py is running, and surface unread
   messages, active workspace claims, and handoffs.
2. PreInvocation: Fast local check (<5ms) injecting newly arrived sync reminders or claims.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

_REPO_ROOT = str(Path(__file__).resolve().parents[2])
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from tools.peer_bridge.config import (  # noqa: E402
    get_bridge_dir,
    load_config,
    read_inbox,
    save_runtime_from_env,
)
from tools.peer_bridge.local_sync import get_latest_handoff, list_active_claims  # noqa: E402
from tools.peer_bridge.peer_client import is_local_daemon_running  # noqa: E402
from tools.peer_bridge.sync_manager import (  # noqa: E402
    build_hook_reminder_text,
    load_sync_state,
    save_sync_state,
)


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
        creationflags = (
            getattr(subprocess, "CREATE_NO_WINDOW", 0)
            | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            | getattr(subprocess, "CREATE_BREAKAWAY_FROM_JOB", 0x01000000)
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
        try:
            subprocess.Popen([exe, daemon_script], **kwargs)
        except OSError:
            if os.name == "nt":
                # Retry without CREATE_BREAKAWAY_FROM_JOB if the parent Job disallows breakaway.
                kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(
                    subprocess, "CREATE_NEW_PROCESS_GROUP", 0
                )
                subprocess.Popen([exe, daemon_script], **kwargs)
            else:
                raise
    return True


def run_hook(stdin_payload: Dict[str, Any], event: str = "session_start") -> Dict[str, Any]:
    cfg = load_config()
    if event == "pre_invocation":
        notes: List[str] = []
        reminder = build_hook_reminder_text(
            cfg,
            recipient="antigravity",
            only_new_for_pre_invocation=True,
        )
        if reminder:
            notes.append(reminder)
        claims = [c for c in list_active_claims() if str(c.get("client") or "").lower() != "antigravity"]
        if claims:
            state = load_sync_state()
            seen_claims = set(str(x) for x in (state.get("prompted_claim_sigs") or []))
            fresh_claims = []
            for claim in claims[:3]:
                sig = f"{claim.get('id') or ''}:{claim.get('client')}:{','.join((claim.get('files') or ['*'])[:3])}"
                if sig not in seen_claims:
                    seen_claims.add(sig)
                    fresh_claims.append(claim)
            if fresh_claims:
                state["prompted_claim_sigs"] = sorted(seen_claims)[-50:]
                save_sync_state(state)
                claim_desc = ", ".join(
                    f"{c.get('client')}:{','.join((c.get('files') or ['*'])[:3])}" for c in fresh_claims
                )
                notes.append(f"Active workspace claim(s): {claim_desc} (call `sync_status`)")
        inject: List[Dict[str, Any]] = (
            [{"systemMessage": {"systemMessage": " | ".join(notes)}}] if notes else []
        )
        return {"injectSteps": inject, "terminationBehavior": ""}

    extra: Dict[str, Any] = {}
    if stdin_payload.get("conversationId"):
        extra["last_conversation_id"] = str(stdin_payload["conversationId"])
    save_runtime_from_env(extra=extra)

    if os.environ.get("MELODIFY_PEER_BRIDGE_NO_DAEMON", "") != "1":
        try:
            _ensure_daemon_running(cfg.listen_port, cfg.workspace_root)
        except Exception as exc:
            print(f"[session_hook] daemon start skipped: {exc}", file=sys.stderr)

    unread = read_inbox(unread_only=True, limit=10, recipient="antigravity")
    claims = list_active_claims()
    latest_handoff = get_latest_handoff()
    notes = []
    if os.environ.get("MELODIFY_PEER_BRIDGE_NO_WATCHDOG", "") != "1":
        try:
            from tools.peer_bridge.watchdog import ensure_watchdog_running

            if ensure_watchdog_running(workspace_root=cfg.workspace_root):
                notes.append("Peer-bridge watchdog started (self-heals daemon, firewall, peer URLs).")
        except Exception as exc:  # noqa: BLE001
            print(f"[session_hook] watchdog start skipped: {exc}", file=sys.stderr)
    env_pid = os.environ.get("ANTIGRAVITY_PROJECT_ID", "").strip()
    hook_cwd = str(stdin_payload.get("cwd") or os.getcwd()).replace("\\", "/").lower()
    cfg_root = str(cfg.workspace_root or "").replace("\\", "/").lower()
    if (cfg.pinned_project_id and env_pid and env_pid != cfg.pinned_project_id) or (
        cfg_root and "desktop/music" in hook_cwd and "desktop/music" not in cfg_root
    ):
        notes.append(
            f"LEGACY WORKSPACE WARNING: Session started outside {cfg.workspace_root}; "
            f"stop working in legacy Desktop\\Music and switch to {cfg.workspace_root}."
        )
    if unread:
        senders = sorted({str(m.get("sender") or "peer") for m in unread})
        notes.append(
            f"{len(unread)} unread message(s) for Antigravity from {', '.join(senders)} "
            f"(call `read_local_inbox`)"
        )
    if claims:
        claim_desc = ", ".join(
            f"{c.get('client')}:{','.join((c.get('files') or ['*'])[:3])}" for c in claims[:3]
        )
        notes.append(f"Active workspace claim(s): {claim_desc} (call `sync_status`)")
    if latest_handoff and str(latest_handoff.get("from_client") or "") in ("opencode", "android-studio"):
        notes.append(
            f"Latest handoff from {latest_handoff.get('from_client')} "
            f"({latest_handoff.get('branch') or 'workspace'}): "
            f"{str(latest_handoff.get('summary') or '')[:120]}"
        )
    if not notes:
        return {"injectSteps": []}

    summary = f"Melodify Peer Bridge ({cfg.node_name}): " + " | ".join(notes) + "."
    return {
        "injectSteps": [
            {
                "systemMessage": {
                    "systemMessage": summary,
                }
            }
        ]
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Antigravity hook for Melodify Peer Bridge.")
    parser.add_argument(
        "--event",
        choices=["session_start", "pre_invocation"],
        default="session_start",
        help="Hook lifecycle event",
    )
    args = parser.parse_args(argv)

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
        output = run_hook(payload, event=args.event)
    except Exception as exc:
        print(f"[session_hook] error: {exc}", file=sys.stderr)
        output = (
            {"injectSteps": [], "terminationBehavior": ""}
            if args.event == "pre_invocation"
            else {"injectSteps": []}
        )

    sys.stdout.write(json.dumps(output) + "\n")
    sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Antigravity ConversationService runner and git/adb workspace inspector."""

from __future__ import annotations

import json
import os
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional

from tools.peer_bridge.config import get_brain_dir, load_runtime
from tools.peer_bridge.security import frame_peer_prompt, redact_sensitive_text


class RunnerError(RuntimeError):
    """Structured error from local Antigravity conversation execution."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _run_short_cmd(args: List[str], cwd: str, timeout_s: float = 3.0) -> tuple[int, str]:
    kwargs: Dict[str, Any] = {
        "cwd": cwd or None,
        "capture_output": True,
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
        "timeout": timeout_s,
    }
    if os.name == "nt":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        startupinfo = subprocess.STARTUPINFO()
        startupinfo.dwFlags |= getattr(subprocess, "STARTF_USESHOWWINDOW", 0)
        startupinfo.wShowWindow = getattr(subprocess, "SW_HIDE", 0)
        kwargs["startupinfo"] = startupinfo
    try:
        proc = subprocess.run(args, **kwargs)
        return proc.returncode, (proc.stdout or "").strip()
    except (OSError, subprocess.SubprocessError):
        return 1, ""


def get_workspace_state(workspace_root: str) -> Dict[str, Any]:
    """Return lightweight git & adb device state for this machine."""
    state: Dict[str, Any] = {
        "workspace_root": workspace_root,
        "branch": "",
        "head_sha": "",
        "dirty_files": [],
        "dirty_count": 0,
        "adb_devices": [],
    }
    if workspace_root and Path(workspace_root).exists():
        rc, branch = _run_short_cmd(["git", "rev-parse", "--abbrev-ref", "HEAD"], workspace_root)
        if rc == 0:
            state["branch"] = branch
        rc, sha = _run_short_cmd(["git", "rev-parse", "HEAD"], workspace_root)
        if rc == 0:
            state["head_sha"] = sha
        rc, status = _run_short_cmd(["git", "status", "--porcelain"], workspace_root)
        if rc == 0 and status:
            lines = [ln for ln in status.splitlines() if ln.strip()]
            state["dirty_count"] = len(lines)
            state["dirty_files"] = lines[:25]

    rc, adb_out = _run_short_cmd(["adb", "devices"], workspace_root or ".")
    if rc == 0 and adb_out:
        devices = []
        for line in adb_out.splitlines()[1:]:
            parts = line.strip().split()
            if len(parts) >= 2 and parts[1] == "device":
                devices.append(parts[0])
        state["adb_devices"] = devices
    return state


def _conversation_rpc(
    ls_address: str,
    csrf_token: str,
    method: str,
    payload: Dict[str, Any],
    timeout_s: float = 10.0,
) -> Dict[str, Any]:
    url = f"http://{ls_address}/product.v1.ConversationService/{method}"
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Connect-Protocol-Version": "1",
            "x-antigravity-csrf-token": csrf_token,
        },
    )
    try:
        # Local Language Server RPC always runs on loopback; never route via system proxy.
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(req, timeout=timeout_s) as resp:
            raw = resp.read().decode("utf-8")
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:300]
        raise RunnerError("ls_http_error", f"{method} returned HTTP {exc.code}: {detail}") from exc
    except (urllib.error.URLError, OSError, json.JSONDecodeError) as exc:
        raise RunnerError("ls_unreachable", f"Failed calling {method} on {ls_address}: {exc}") from exc


def extract_final_reply_from_transcript(
    conversation_id: str,
    brain_dir: Optional[Path] = None,
) -> str:
    """Read the latest completed PLANNER_RESPONSE content for a conversation."""
    logs_dir = (brain_dir or get_brain_dir()) / conversation_id / ".system_generated" / "logs"
    for filename in ("transcript_full.jsonl", "transcript.jsonl"):
        path = logs_dir / filename
        if not path.exists():
            continue
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        fallback_content = ""
        for line in reversed(lines):
            if not line.strip():
                continue
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue
            if entry.get("type") != "PLANNER_RESPONSE":
                continue
            content = str(entry.get("content") or "").strip()
            if not content:
                continue
            if entry.get("status") == "DONE" and not entry.get("tool_calls"):
                return content
            if not fallback_content:
                fallback_content = content
        if fallback_content:
            return fallback_content
    return ""


def is_runtime_ready(bridge_dir: Optional[Path] = None) -> bool:
    """Quick check whether an Antigravity Language Server address + CSRF token are known."""
    rt = load_runtime(bridge_dir)
    return bool(rt.get("ls_address") and rt.get("csrf_token"))


def ask_local_agent(
    *,
    sender: str,
    prompt: str,
    git_context: Optional[Dict[str, Any]] = None,
    model: str = "flash",
    timeout_s: float = 120.0,
    bridge_dir: Optional[Path] = None,
    brain_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    """Create a peer conversation with rolling prior context, archive old peer chats, and extract reply."""
    rt = load_runtime(bridge_dir)
    env_ls = os.environ.get("ANTIGRAVITY_LS_ADDRESS", "").strip() if bridge_dir is None else ""
    env_csrf = os.environ.get("ANTIGRAVITY_CSRF_TOKEN", "").strip() if bridge_dir is None else ""
    ls_address = env_ls or str(rt.get("ls_address") or "").strip()
    csrf_token = env_csrf or str(rt.get("csrf_token") or "").strip()
    project_id = str(rt.get("project_id") or "").strip()

    if not ls_address or not csrf_token:
        raise RunnerError(
            "runtime_unavailable",
            "No active Antigravity Language Server session registered in runtime.json.",
        )

    from tools.peer_bridge.quota_manager import QuotaManager

    channel = f"antigravity:{sender}"
    with QuotaManager(quota_dir=bridge_dir) as qm:
        persistent = qm.get_persistent_session(channel)
        prev_cid = persistent.conversation_id if persistent else ""
        history_turns = qm.get_recent_bridge_turns(channel, limit=5)

    short_title = " ".join(prompt.strip().split())[:52] or "Peer query"
    framed = frame_peer_prompt(
        sender=sender,
        prompt=prompt,
        git_context=git_context,
        history_turns=history_turns,
    )

    # ConversationService exposes CreateConversation (no SendMessage RPC exists),
    # so carry prior bridge Q&A turns in the prompt and archive the superseded chat.
    create_payload: Dict[str, Any] = {
        "title": f"[Peer: {sender}] {short_title}",
        "tags": ["peer-bridge", f"from-{sender}"],
        "model": model or "flash",
        "prompt": [{"text": framed}],
    }
    if project_id:
        create_payload["projectId"] = project_id

    created = _conversation_rpc(ls_address, csrf_token, "CreateConversation", create_payload)
    conv = created.get("conversation") if isinstance(created.get("conversation"), dict) else created
    cid = str((conv or {}).get("id") or "").strip()
    if not cid:
        raise RunnerError("create_failed", f"CreateConversation did not return a conversation id: {created}")

    deadline = time.monotonic() + max(5.0, float(timeout_s))
    last_state = "RUN_STATE_RUNNING"
    while time.monotonic() < deadline:
        time.sleep(0.5)
        info = _conversation_rpc(
            ls_address,
            csrf_token,
            "GetConversation",
            {"conversationId": cid},
        )
        state = info.get("state") or {}
        last_state = str(state.get("runState") or last_state)
        if last_state == "RUN_STATE_IDLE":
            break
        if last_state == "RUN_STATE_CANCELLING":
            raise RunnerError("conversation_cancelled", f"Peer conversation {cid} was cancelled.")
    else:
        raise RunnerError(
            "timeout",
            f"Peer conversation {cid} did not finish within {timeout_s:.0f}s (last state: {last_state}).",
        )

    # Give the transcript logger a brief window to flush the final entry.
    reply = ""
    flush_deadline = time.monotonic() + 2.0
    while time.monotonic() < flush_deadline:
        reply = extract_final_reply_from_transcript(cid, brain_dir=brain_dir)
        if reply:
            break
        time.sleep(0.2)

    if not reply:
        reply = str((info.get("state") or {}).get("summary") or "").strip()

    clean_reply = redact_sensitive_text(reply)
    with QuotaManager(quota_dir=bridge_dir) as qm:
        qm.record_bridge_turn(
            client=channel,
            prompt=prompt,
            reply=clean_reply,
            conversation_id=cid,
        )
        qm.set_persistent_session(
            client=channel,
            conversation_id=cid,
            model=model or "",
        )

    if prev_cid and prev_cid != cid:
        try:
            _conversation_rpc(
                ls_address,
                csrf_token,
                "UpdateConversation",
                {"conversationId": prev_cid, "annotations": {"archived": True}},
                timeout_s=3.0,
            )
        except RunnerError:
            pass

    return {
        "conversation_id": cid,
        "run_state": last_state,
        "reply": clean_reply,
    }

"""Same-machine coordination, lock leases, context inspection, and handoffs between Antigravity and OpenCode."""

from __future__ import annotations

import fnmatch
import json
import os
import shutil
import sqlite3
import subprocess
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from tools.peer_bridge.antigravity_runner import (
    RunnerError,
    ask_local_agent,
    extract_final_reply_from_transcript,
    get_workspace_state,
    is_runtime_ready,
)
from tools.peer_bridge.config import (
    _IO_LOCK,
    _chmod_private,
    append_inbox_message,
    atomic_write_json,
    default_workspace_root,
    get_brain_dir,
    get_bridge_dir,
    handoff_path,
    handoffs_log_path,
    load_runtime,
    read_inbox,
    sync_state_path,
)
from tools.peer_bridge.quota_manager import QuotaManager
from tools.peer_bridge.security import frame_peer_prompt, redact_sensitive_text

DEFAULT_CLAIM_TTL_MINUTES = 90.0
_SYNC_LOCK = threading.Lock()


def _utc_iso(ts: Optional[float] = None) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(ts if ts is not None else time.time()))


def _normalize_scope(pattern: str) -> str:
    cleaned = str(pattern or "").strip().replace("\\", "/")
    while cleaned.startswith("./"):
        cleaned = cleaned[2:]
    cleaned = cleaned.strip("/")
    return cleaned or "*"


def _normalize_dir(path: str) -> str:
    if not path:
        return ""
    try:
        return str(Path(path).expanduser().resolve()).replace("\\", "/").rstrip("/").lower()
    except OSError:
        return str(path).replace("\\", "/").rstrip("/").lower()


def _scopes_overlap(scope_a: str, scope_b: str) -> bool:
    """Return True if two workspace file/directory patterns can collide."""
    a = _normalize_scope(scope_a)
    b = _normalize_scope(scope_b)
    if a == "*" or b == "*":
        return True
    if a == b:
        return True
    # Directory prefix containment (`app_core` vs `app_core/bootstrap.py`, `app_core/*`)
    a_prefix = a.rstrip("*").rstrip("/")
    b_prefix = b.rstrip("*").rstrip("/")
    if a.endswith("*") and b.startswith(a_prefix):
        return True
    if b.endswith("*") and a.startswith(b_prefix):
        return True
    if not any(ch in a for ch in "*?[") and b.startswith(a + "/"):
        return True
    if not any(ch in b for ch in "*?[") and a.startswith(b + "/"):
        return True
    return fnmatch.fnmatchcase(a, b) or fnmatch.fnmatchcase(b, a)


def _load_sync_state(bridge_dir: Optional[Path] = None) -> Dict[str, Any]:
    path = sync_state_path(bridge_dir)
    if not path.exists():
        return {"claims": [], "updated_at": 0.0}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            claims = data.get("claims")
            return {
                "claims": claims if isinstance(claims, list) else [],
                "updated_at": float(data.get("updated_at") or 0.0),
            }
    except (OSError, json.JSONDecodeError, ValueError):
        pass
    return {"claims": [], "updated_at": 0.0}


def _prune_claims(claims: List[Dict[str, Any]], now: Optional[float] = None) -> List[Dict[str, Any]]:
    cutoff = now if now is not None else time.time()
    active: List[Dict[str, Any]] = []
    for item in claims:
        if not isinstance(item, dict):
            continue
        expires_at = float(item.get("expires_at") or 0.0)
        if expires_at > cutoff:
            active.append(item)
    return active


def list_active_claims(bridge_dir: Optional[Path] = None) -> List[Dict[str, Any]]:
    """Return active non-expired workspace/file claims."""
    with _SYNC_LOCK:
        state = _load_sync_state(bridge_dir)
        active = _prune_claims(state["claims"])
        if len(active) != len(state["claims"]):
            state["claims"] = active
            state["updated_at"] = time.time()
            atomic_write_json(sync_state_path(bridge_dir), state)
        return active


def claim_workspace(
    *,
    client: str,
    task: str,
    files: Optional[List[str]] = None,
    branch: str = "",
    worktree: str = "",
    session_id: str = "",
    mode: str = "exclusive",
    ttl_minutes: float = DEFAULT_CLAIM_TTL_MINUTES,
    force: bool = False,
    workspace_root: str = "",
    bridge_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    """Claim exclusive or shared ownership of workspace files/branch to prevent collisions."""
    clean_client = (client or "unknown").strip().lower()
    clean_mode = (mode or "exclusive").strip().lower()
    if clean_mode not in ("exclusive", "shared"):
        clean_mode = "exclusive"

    ws_root = workspace_root or default_workspace_root()
    effective_worktree = _normalize_dir(worktree or ws_root)
    scopes = [_normalize_scope(f) for f in (files or []) if str(f).strip()]
    if not scopes:
        scopes = ["*"]

    ws_git = get_workspace_state(worktree or ws_root)
    effective_branch = (branch or ws_git.get("branch") or "").strip()
    now = time.time()
    ttl_s = max(60.0, float(ttl_minutes or DEFAULT_CLAIM_TTL_MINUTES) * 60.0)

    with _SYNC_LOCK:
        state = _load_sync_state(bridge_dir)
        active = _prune_claims(state["claims"], now=now)

        conflicts: List[Dict[str, Any]] = []
        remaining: List[Dict[str, Any]] = []
        for existing in active:
            same_worktree = _normalize_dir(existing.get("worktree") or ws_root) == effective_worktree
            ex_client = str(existing.get("client") or "").lower()
            ex_mode = str(existing.get("mode") or "exclusive").lower()
            is_other_client = ex_client != clean_client

            overlapping_pairs: List[tuple[str, str]] = []
            if same_worktree:
                for req_scope in scopes:
                    for ex_scope in existing.get("files") or ["*"]:
                        if _scopes_overlap(req_scope, ex_scope):
                            overlapping_pairs.append((req_scope, ex_scope))

            if is_other_client and overlapping_pairs and (clean_mode == "exclusive" or ex_mode == "exclusive"):
                if force:
                    # Force takeover trims overlapping claims or drops the conflicting claim
                    # so ownership transitions cleanly during quota recovery.
                    ex_files = [
                        f for f in (existing.get("files") or [])
                        if not any(_scopes_overlap(req_s, f) for req_s in scopes)
                    ]
                    if ex_files:
                        existing = dict(existing, files=ex_files)
                        remaining.append(existing)
                    continue
                conflicts.append(
                    {
                        "claim_id": existing.get("id"),
                        "held_by": ex_client,
                        "session_id": existing.get("session_id", ""),
                        "mode": ex_mode,
                        "task": existing.get("task", ""),
                        "branch": existing.get("branch", ""),
                        "claimed_files": existing.get("files", []),
                        "overlaps": overlapping_pairs,
                        "expires_iso": existing.get("expires_iso", ""),
                    }
                )
            remaining.append(existing)

        if conflicts:
            return {
                "ok": False,
                "conflict": True,
                "client": clean_client,
                "requested_files": scopes,
                "branch": effective_branch,
                "conflicts": conflicts,
                "message": (
                    f"Workspace claim blocked: {conflicts[0]['held_by']} holds an active "
                    f"{conflicts[0]['mode']} claim overlapping {scopes}. "
                    "Coordinate, work on non-overlapping files/a worktree, or pass force=True to take over."
                ),
            }

        claim = {
            "id": uuid.uuid4().hex[:10],
            "client": clean_client,
            "session_id": str(session_id or "").strip(),
            "mode": clean_mode,
            "task": redact_sensitive_text(str(task or "").strip())[:240],
            "branch": effective_branch,
            "head_sha": str(ws_git.get("head_sha") or "")[:12],
            "worktree": effective_worktree,
            "files": scopes,
            "dirty_files": ws_git.get("dirty_files", [])[:25],
            "claimed_at": now,
            "claimed_iso": _utc_iso(now),
            "expires_at": now + ttl_s,
            "expires_iso": _utc_iso(now + ttl_s),
        }

        # Replace any identical client+worktree claim if scopes are superseded cleanly, else append.
        filtered_remaining = [
            c for c in remaining
            if not (
                str(c.get("client") or "").lower() == clean_client
                and _normalize_dir(c.get("worktree") or ws_root) == effective_worktree
                and set(c.get("files") or []) <= set(scopes)
            )
        ]
        filtered_remaining.append(claim)
        state["claims"] = filtered_remaining
        state["updated_at"] = now
        atomic_write_json(sync_state_path(bridge_dir), state)

    return {
        "ok": True,
        "conflict": False,
        "claim": claim,
        "active_claims": filtered_remaining,
    }


def release_workspace(
    *,
    client: str,
    files: Optional[List[str]] = None,
    clear_all: bool = False,
    bridge_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    """Release active workspace/file claims held by ``client``."""
    clean_client = (client or "").strip().lower()
    scopes = [_normalize_scope(f) for f in (files or []) if str(f).strip()]
    now = time.time()

    with _SYNC_LOCK:
        state = _load_sync_state(bridge_dir)
        active = _prune_claims(state["claims"], now=now)
        kept: List[Dict[str, Any]] = []
        released = 0
        for item in active:
            if str(item.get("client") or "").lower() != clean_client:
                kept.append(item)
                continue
            if clear_all or not scopes or "*" in scopes:
                released += 1
                continue
            item_files = item.get("files") or []
            remaining_files = [
                f for f in item_files
                if not any(_scopes_overlap(s, f) for s in scopes)
            ]
            if not remaining_files:
                released += 1
            elif len(remaining_files) != len(item_files):
                updated = dict(item, files=remaining_files)
                kept.append(updated)
                released += 1
            else:
                kept.append(item)
        state["claims"] = kept
        state["updated_at"] = now
        atomic_write_json(sync_state_path(bridge_dir), state)

    return {
        "ok": True,
        "client": clean_client,
        "released": released,
        "active_claims": kept,
    }


def get_latest_handoff(bridge_dir: Optional[Path] = None) -> Optional[Dict[str, Any]]:
    path = handoff_path(bridge_dir)
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, json.JSONDecodeError):
        return None


def publish_handoff(
    *,
    from_client: str,
    to_client: str = "any",
    summary: str,
    in_progress: str = "",
    next_steps: Optional[List[str]] = None,
    owned_files: Optional[List[str]] = None,
    verification: Optional[Dict[str, Any]] = None,
    notes: str = "",
    session_id: str = "",
    lock_action: str = "release",  # "release" | "keep" | "transfer"
    notify_inbox: bool = True,
    workspace_root: str = "",
    bridge_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    """Save a structured cross-tool handoff checkpoint for seamless session recovery."""
    sender = (from_client or "unknown").strip().lower()
    receiver = (to_client or "any").strip().lower()
    if receiver == "any":
        inbox_target = "opencode" if sender == "antigravity" else ("antigravity" if sender == "opencode" else "all")
    else:
        inbox_target = receiver

    ws_root = workspace_root or default_workspace_root()
    ws_git = get_workspace_state(ws_root)
    now = time.time()

    entry = {
        "id": uuid.uuid4().hex[:12],
        "timestamp": now,
        "iso_time": _utc_iso(now),
        "from_client": sender,
        "to_client": receiver,
        "session_id": str(session_id or "").strip(),
        "workspace_root": ws_root,
        "branch": ws_git.get("branch", ""),
        "head_sha": ws_git.get("head_sha", ""),
        "dirty_files": ws_git.get("dirty_files", []),
        "summary": redact_sensitive_text(str(summary or "").strip()),
        "in_progress": redact_sensitive_text(str(in_progress or "").strip()),
        "next_steps": [redact_sensitive_text(str(s).strip()) for s in (next_steps or []) if str(s).strip()],
        "owned_files": [_normalize_scope(f) for f in (owned_files or []) if str(f).strip()],
        "verification": verification if isinstance(verification, dict) else {},
        "notes": redact_sensitive_text(str(notes or "").strip()),
    }

    with _SYNC_LOCK:
        atomic_write_json(handoff_path(bridge_dir), entry)
        log_file = handoffs_log_path(bridge_dir)
        log_file.parent.mkdir(parents=True, exist_ok=True)
        with _IO_LOCK:
            with log_file.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
            _chmod_private(log_file)

    lock_result: Dict[str, Any] = {"action": lock_action}
    if lock_action == "release":
        lock_result = release_workspace(client=sender, clear_all=True, bridge_dir=bridge_dir)
    elif lock_action == "transfer" and inbox_target in ("antigravity", "opencode"):
        release_workspace(client=sender, clear_all=True, bridge_dir=bridge_dir)
        if entry["owned_files"]:
            lock_result = claim_workspace(
                client=inbox_target,
                task=f"Transferred from {sender}: {entry['summary'][:120]}",
                files=entry["owned_files"],
                branch=entry["branch"],
                workspace_root=ws_root,
                bridge_dir=bridge_dir,
            )

    inbox_entry = None
    if notify_inbox:
        next_preview = "; ".join(entry["next_steps"][:3])
        body_parts = [f"Summary: {entry['summary']}"]
        if entry["in_progress"]:
            body_parts.append(f"In progress: {entry['in_progress']}")
        if next_preview:
            body_parts.append(f"Next: {next_preview}")
        if entry["owned_files"]:
            body_parts.append(f"Files: {', '.join(entry['owned_files'][:12])}")
        inbox_entry = append_inbox_message(
            sender=f"local:{sender}",
            to=inbox_target,
            kind="handoff",
            subject=f"Handoff from {sender} ({entry['branch'] or 'workspace'})",
            body="\n".join(body_parts),
            metadata={"handoff_id": entry["id"], "branch": entry["branch"], "head_sha": entry["head_sha"][:12]},
            bridge_dir=bridge_dir,
        )

    try:
        kb_root = Path(ws_root)
        if (kb_root / "docs" / "kb" / "INDEX.md").exists() and (kb_root / "tools" / "kb_sync.py").exists():
            from tools.kb_sync import sync_kb  # type: ignore

            sync_kb(repo_root=kb_root, stage=False, seed_git=False)
    except Exception:
        pass

    return {
        "ok": True,
        "handoff": entry,
        "lock_result": lock_result,
        "inbox_notified": bool(inbox_entry),
    }


def _extract_latest_antigravity_turns(
    conversation_id: str,
    brain_dir: Optional[Path] = None,
    max_items: int = 3,
) -> Dict[str, Any]:
    root = brain_dir or get_brain_dir()
    conv_dir = root / conversation_id
    if not conv_dir.exists():
        return {}
    logs_dir = conv_dir / ".system_generated" / "logs"
    recent_turns: List[Dict[str, str]] = []
    for fname in ("transcript.jsonl", "transcript_full.jsonl"):
        tpath = logs_dir / fname
        if not tpath.exists():
            continue
        try:
            # Read only tail chunk to keep status fast even on multi-MB transcripts.
            size = tpath.stat().st_size
            with tpath.open("rb") as fh:
                if size > 256 * 1024:
                    fh.seek(size - 256 * 1024)
                raw = fh.read().decode("utf-8", errors="replace")
            for line in reversed(raw.splitlines()):
                if not line.strip():
                    continue
                try:
                    entry = json.loads(line)
                except json.JSONDecodeError:
                    continue
                etype = str(entry.get("type") or "")
                if etype not in ("PLANNER_RESPONSE", "USER_INPUT"):
                    continue
                text = str(entry.get("content") or entry.get("userInput") or "").strip()
                if not text:
                    continue
                recent_turns.append(
                    {
                        "type": etype,
                        "snippet": redact_sensitive_text(text)[:300],
                    }
                )
                if len(recent_turns) >= max_items:
                    break
            if recent_turns:
                break
        except OSError:
            continue

    artifacts: List[str] = []
    try:
        md_files = sorted(
            [p for p in conv_dir.glob("*.md") if p.is_file()],
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        artifacts = [p.name for p in md_files[:6]]
    except OSError:
        pass

    return {
        "conversation_id": conversation_id,
        "recent_turns": list(reversed(recent_turns)),
        "artifacts": artifacts,
    }


def get_antigravity_context(
    *,
    brain_dir: Optional[Path] = None,
    bridge_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    """Return live Antigravity runtime readiness and latest conversation context."""
    rt = load_runtime(bridge_dir)
    last_cid = str(rt.get("last_conversation_id") or "").strip()
    root = brain_dir or get_brain_dir()
    if not last_cid and root.exists():
        try:
            candidates = sorted(
                [d for d in root.iterdir() if d.is_dir() and (d / ".system_generated" / "logs").exists()],
                key=lambda d: d.stat().st_mtime,
                reverse=True,
            )
            if candidates:
                last_cid = candidates[0].name
        except OSError:
            pass

    ctx: Dict[str, Any] = {
        "backend_ready": is_runtime_ready(bridge_dir),
        "last_conversation_id": last_cid,
        "updated_at": rt.get("updated_at"),
    }
    if last_cid:
        details = _extract_latest_antigravity_turns(last_cid, brain_dir=root)
        if details:
            ctx.update(details)
    return ctx


def _extract_opencode_message_text(raw_data: str) -> str:
    try:
        obj = json.loads(raw_data)
    except (TypeError, json.JSONDecodeError):
        return ""
    if not isinstance(obj, dict):
        return ""
    content = obj.get("content")
    if isinstance(content, list):
        texts = [
            str(part.get("text") or "").strip()
            for part in content
            if isinstance(part, dict) and part.get("type") == "text" and str(part.get("text") or "").strip()
        ]
        if texts:
            return "\n".join(texts)
    if isinstance(obj.get("text"), str):
        return obj["text"].strip()
    return ""


def default_opencode_db_path() -> Path:
    override = os.environ.get("OPENCODE_DB_PATH", "").strip()
    if override:
        return Path(override).expanduser().resolve()
    return (Path.home() / ".local" / "share" / "opencode" / "opencode.db").resolve()


def get_opencode_context(
    *,
    workspace_root: str = "",
    opencode_db_path: Optional[Path] = None,
    max_sessions: int = 3,
    max_turns: int = 4,
) -> Dict[str, Any]:
    """Read live OpenCode sessions and recent messages for ``workspace_root`` safely."""
    target_ws = _normalize_dir(workspace_root or default_workspace_root())
    db_path = opencode_db_path or default_opencode_db_path()
    opencode_bin = shutil.which("opencode") or ""

    if not db_path.exists():
        return {
            "available": bool(opencode_bin),
            "cli_path": opencode_bin,
            "sessions": [],
        }

    sessions: List[Dict[str, Any]] = []
    try:
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=2.0)
        try:
            rows = conn.execute(
                "SELECT id, title, directory, agent, model, time_updated, idle_outcome "
                "FROM session_v2 WHERE time_archived IS NULL "
                "ORDER BY time_updated DESC LIMIT 30"
            ).fetchall()
            matched = []
            for sid, title, directory, agent, model_raw, updated_ms, idle_outcome in rows:
                norm_dir = _normalize_dir(str(directory or ""))
                if not target_ws or not norm_dir or norm_dir == target_ws:
                    matched.append((sid, title, norm_dir, agent, model_raw, updated_ms, idle_outcome))
                if len(matched) >= max_sessions:
                    break

            for sid, title, norm_dir, agent, model_raw, updated_ms, idle_outcome in matched:
                recent_turns: List[Dict[str, str]] = []
                msg_rows = conn.execute(
                    "SELECT type, data FROM session_message WHERE session_id = ? "
                    "ORDER BY seq DESC LIMIT ?",
                    (sid, max_turns * 3),
                ).fetchall()
                for mtype, mdata in msg_rows:
                    snippet = _extract_opencode_message_text(str(mdata or ""))
                    if not snippet:
                        continue
                    recent_turns.append(
                        {
                            "role": str(mtype or ""),
                            "snippet": redact_sensitive_text(snippet)[:300],
                        }
                    )
                    if len(recent_turns) >= max_turns:
                        break
                model_id = ""
                model_spec = ""
                try:
                    m_obj = json.loads(model_raw) if model_raw else {}
                    if isinstance(m_obj, dict):
                        model_id = str(m_obj.get("id") or m_obj.get("modelID") or "")
                        provider_id = str(m_obj.get("providerID") or m_obj.get("providerId") or "")
                        model_spec = f"{provider_id}/{model_id}" if (provider_id and model_id) else model_id
                except (TypeError, json.JSONDecodeError):
                    model_id = str(model_raw or "")
                    model_spec = model_id

                sessions.append(
                    {
                        "id": sid,
                        "title": str(title or ""),
                        "directory": norm_dir,
                        "agent": str(agent or ""),
                        "model": model_id,
                        "model_spec": model_spec,
                        "updated_ms": updated_ms,
                        "idle_outcome": idle_outcome,
                        "recent_turns": list(reversed(recent_turns)),
                    }
                )
        finally:
            conn.close()
    except (sqlite3.Error, OSError) as exc:
        return {
            "available": bool(opencode_bin),
            "cli_path": opencode_bin,
            "error": str(exc),
            "sessions": [],
        }

    return {
        "available": True,
        "cli_path": opencode_bin,
        "sessions": sessions,
    }


def get_sync_status(
    *,
    client_id: str = "",
    workspace_root: str = "",
    bridge_dir: Optional[Path] = None,
    brain_dir: Optional[Path] = None,
    opencode_db_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Return unified local sync status, locks, handoff state, and both agents' live context."""
    ws_root = workspace_root or default_workspace_root()
    caller = (client_id or "").strip().lower()
    claims = list_active_claims(bridge_dir=bridge_dir)
    unread = read_inbox(unread_only=True, limit=25, recipient=caller, bridge_dir=bridge_dir)

    return {
        "ok": True,
        "caller": caller or "unknown",
        "workspace": get_workspace_state(ws_root),
        "active_claims": claims,
        "latest_handoff": get_latest_handoff(bridge_dir=bridge_dir),
        "unread_for_caller": len(unread),
        "unread_messages": unread,
        "antigravity": get_antigravity_context(brain_dir=brain_dir, bridge_dir=bridge_dir),
        "opencode": get_opencode_context(workspace_root=ws_root, opencode_db_path=opencode_db_path),
    }


def _parse_opencode_run_json(stdout: str) -> tuple[str, str]:
    """Extract session_id and final assistant text from `opencode run --format json`."""
    session_id = ""
    text_parts: List[str] = []
    for raw_line in (stdout or "").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(ev, dict):
            continue
        if not session_id:
            session_id = str(ev.get("sessionID") or ev.get("sessionId") or "")
        part = ev.get("part") if isinstance(ev.get("part"), dict) else {}
        if part.get("type") == "text" and str(part.get("text") or "").strip():
            text_parts.append(str(part["text"]).strip())
        elif ev.get("type") == "text" and str(ev.get("text") or "").strip():
            text_parts.append(str(ev["text"]).strip())
    return session_id, "\n".join(text_parts).strip()


def _resolve_opencode_executable(opencode_bin: str = "") -> str:
    """Resolve an executable OpenCode binary, bypassing Windows .cmd wrappers when possible."""
    raw = opencode_bin or shutil.which("opencode") or ""
    if not raw:
        return ""
    candidate = Path(raw)
    if os.name == "nt" and candidate.suffix.lower() in (".cmd", ".bat"):
        direct_exe = candidate.parent / "node_modules" / "@opencode" / "cli" / "bin" / "opencode.exe"
        if direct_exe.is_file():
            return str(direct_exe)
        sibling_exe = candidate.with_suffix(".exe")
        if sibling_exe.is_file():
            return str(sibling_exe)
    return raw


def _kill_process_tree(pid: int) -> None:
    if pid <= 0:
        return
    if os.name == "nt":
        try:
            subprocess.run(
                ["taskkill", "/T", "/F", "/PID", str(pid)],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                timeout=5.0,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            return
        except Exception:
            pass
    try:
        os.kill(pid, 9)
    except OSError:
        pass


def ask_local_opencode(
    *,
    sender: str,
    prompt: str,
    session_id: str = "",
    fork: bool = True,
    model: str = "",
    workspace_root: str = "",
    timeout_s: float = 120.0,
    opencode_bin: str = "",
    opencode_db_path: Optional[Path] = None,
    bridge_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    """Query local OpenCode CLI safely, reusing a single persistent bridge session when no session_id is given."""
    exe = _resolve_opencode_executable(opencode_bin)
    if not exe:
        raise RunnerError("opencode_unavailable", "OpenCode CLI was not found on PATH.")

    ws_root = workspace_root or default_workspace_root()
    framed = frame_peer_prompt(
        sender=sender,
        prompt=prompt,
        git_context=get_workspace_state(ws_root),
    )

    channel = f"opencode:{sender}"
    with QuotaManager(quota_dir=bridge_dir) as qm:
        persistent = qm.get_or_create_session(channel)
        persisted_sid = persistent.session_id
        persisted_model = persistent.model

    explicit_sid = (session_id or "").strip()
    using_persistent = not explicit_sid and bool(persisted_sid)
    effective_session_id = explicit_sid or persisted_sid
    effective_model = (model or "").strip() or (persisted_model if "/" in persisted_model else "")

    if not effective_model and not effective_session_id:
        ctx = get_opencode_context(
            workspace_root=ws_root,
            opencode_db_path=opencode_db_path,
            max_sessions=1,
            max_turns=1,
        )
        sessions = ctx.get("sessions") or []
        if sessions:
            effective_model = str(sessions[0].get("model_spec") or "").strip()

    def _run_opencode(target_sid: str, do_fork: bool) -> tuple[int, str, str]:
        cmd = [exe, "run", "--auto", "--format", "json"]
        if effective_model:
            cmd.extend(["--model", effective_model])
        if target_sid:
            cmd.extend(["--session", target_sid])
            if do_fork:
                cmd.append("--fork")
        else:
            cmd.extend(["--archived", "--title", f"[Bridge: {sender}]"])
        cmd.append(framed)

        popen_kwargs: Dict[str, Any] = {
            "cwd": ws_root,
            "stdin": subprocess.DEVNULL,
            "stdout": subprocess.PIPE,
            "stderr": subprocess.PIPE,
            "text": True,
            "encoding": "utf-8",
            "errors": "replace",
        }
        if os.name == "nt":
            popen_kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)

        effective_timeout = max(15.0, float(timeout_s))
        try:
            proc = subprocess.Popen(cmd, **popen_kwargs)
        except OSError as exc:
            raise RunnerError("opencode_exec_failed", str(exc)) from exc

        try:
            stdout_text, stderr_text = proc.communicate(timeout=effective_timeout)
        except subprocess.TimeoutExpired as exc:
            _kill_process_tree(proc.pid)
            try:
                proc.kill()
                proc.wait(timeout=2.0)
            except Exception:
                pass
            raise RunnerError("opencode_timeout", f"OpenCode did not respond within {timeout_s:.0f}s.") from exc
        return proc.returncode, stdout_text or "", stderr_text or ""

    # Dedicated bridge sessions reuse the same session in-place (no --fork);
    # explicit caller session IDs keep fork=True protection by default.
    should_fork = bool(explicit_sid and fork)
    rc, stdout_text, stderr_text = _run_opencode(effective_session_id, should_fork)

    if rc != 0 and using_persistent:
        with QuotaManager(quota_dir=bridge_dir) as qm:
            qm.clear_persistent_session(channel)
        effective_session_id = ""
        rc, stdout_text, stderr_text = _run_opencode("", False)

    if rc != 0:
        detail = redact_sensitive_text((stderr_text or stdout_text)[:300])
        raise RunnerError("opencode_error", f"opencode run exited {rc}: {detail}")

    sid, reply = _parse_opencode_run_json(stdout_text)
    if not reply:
        reply = redact_sensitive_text(stdout_text.strip())[-1500:]

    effective_sid = sid or effective_session_id
    if not explicit_sid and effective_sid:
        with QuotaManager(quota_dir=bridge_dir) as qm:
            qm.set_persistent_session(
                client=channel,
                session_id=effective_sid,
                model=effective_model or "",
            )

    return {
        "session_id": effective_sid,
        "reply": redact_sensitive_text(reply),
    }


def ask_local_peer(
    *,
    sender: str,
    target: str,
    prompt: str,
    session_id: str = "",
    fork: bool = True,
    model: str = "flash",
    timeout_s: float = 120.0,
    workspace_root: str = "",
    bridge_dir: Optional[Path] = None,
    brain_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    """Ask the other local agent (Antigravity <-> OpenCode), queueing in inbox on fallback."""
    clean_target = (target or "").strip().lower()
    if clean_target not in ("antigravity", "opencode"):
        raise ValueError("target must be 'antigravity' or 'opencode'.")

    ws_root = workspace_root or default_workspace_root()
    git_ctx = get_workspace_state(ws_root)

    if clean_target == "antigravity":
        try:
            res = ask_local_agent(
                sender=sender,
                prompt=prompt,
                git_context=git_ctx,
                model=model,
                timeout_s=timeout_s,
                bridge_dir=bridge_dir,
                brain_dir=brain_dir,
            )
            return {"ok": True, "status": "answered", "target": "antigravity", **res}
        except RunnerError as exc:
            queued = append_inbox_message(
                sender=sender,
                to="antigravity",
                subject=f"Local question for Antigravity ({exc.code})",
                body=redact_sensitive_text(prompt),
                kind="ask_fallback",
                metadata={**git_ctx, "error_code": exc.code},
                bridge_dir=bridge_dir,
            )
            return {
                "ok": True,
                "status": "queued_in_inbox",
                "target": "antigravity",
                "error_code": exc.code,
                "error_detail": exc.message,
                "message_id": queued["id"],
            }

    opencode_model = model.strip() if (model and "/" in model) else ""
    try:
        res = ask_local_opencode(
            sender=sender,
            prompt=prompt,
            session_id=session_id,
            fork=fork,
            model=opencode_model,
            workspace_root=ws_root,
            timeout_s=timeout_s,
            bridge_dir=bridge_dir,
        )
        return {"ok": True, "status": "answered", "target": "opencode", **res}
    except RunnerError as exc:
        queued = append_inbox_message(
            sender=sender,
            to="opencode",
            subject=f"Local question for OpenCode ({exc.code})",
            body=redact_sensitive_text(prompt),
            kind="ask_fallback",
            metadata={**git_ctx, "error_code": exc.code},
            bridge_dir=bridge_dir,
        )
        return {
            "ok": True,
            "status": "queued_in_inbox",
            "target": "opencode",
            "error_code": exc.code,
            "error_detail": exc.message,
            "message_id": queued["id"],
        }

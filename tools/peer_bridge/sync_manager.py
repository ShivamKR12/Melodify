"""Automatic peer change-detection and cross-PC sync reminder manager."""

from __future__ import annotations

import hashlib
import json
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from tools.peer_bridge.antigravity_runner import _run_short_cmd, get_workspace_state
from tools.peer_bridge.config import (
    BridgeConfig,
    append_inbox_message,
    atomic_write_json,
    load_config,
    peer_sync_state_path,
    read_inbox,
)
from tools.peer_bridge.peer_client import PeerClient
from tools.peer_bridge.security import redact_sensitive_text

_SYNC_LOCK = threading.Lock()
_RELAY_TTL_S = 24 * 3600
_RELAY_MAX_ITEMS = 100


def sync_state_path(bridge_dir: Optional[Path] = None) -> Path:
    return peer_sync_state_path(bridge_dir)


def relay_outbox_path(bridge_dir: Optional[Path] = None) -> Path:
    return sync_state_path(bridge_dir).with_name("relay_outbox.json")


def _load_relay_outbox(bridge_dir: Optional[Path] = None) -> List[Dict[str, Any]]:
    path = relay_outbox_path(bridge_dir)
    if not path.exists():
        return []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(raw, list):
            now = time.time()
            return [item for item in raw if isinstance(item, dict) and now - float(item.get("timestamp") or 0) <= _RELAY_TTL_S]
    except (OSError, json.JSONDecodeError):
        pass
    return []


def enqueue_relay_message(
    *,
    target: str,
    sender: str,
    kind: str,
    subject: str,
    body: str,
    metadata: Optional[Dict[str, Any]] = None,
    bridge_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    """Queue an outbound note/reminder for a temporarily unreachable peer to pull later."""
    clean_target = (target or "*").strip().lower()
    clean_subject = redact_sensitive_text(subject).strip()[:160]
    clean_body = redact_sensitive_text(body).strip()[:4000]
    entry = {
        "id": hashlib.sha256(f"{clean_target}:{clean_subject}:{time.time()}".encode("utf-8")).hexdigest()[:12],
        "timestamp": time.time(),
        "target": clean_target,
        "sender": sender,
        "kind": kind or "note",
        "subject": clean_subject,
        "body": clean_body,
        "metadata": metadata or {},
    }
    with _SYNC_LOCK:
        items = _load_relay_outbox(bridge_dir)
        # Deduplicate identical queued target+subject messages so 45s polls stay bounded.
        items = [
            it
            for it in items
            if not (str(it.get("target") or "").lower() == clean_target and str(it.get("subject") or "") == clean_subject)
        ]
        items.append(entry)
        atomic_write_json(relay_outbox_path(bridge_dir), items[-_RELAY_MAX_ITEMS:])
    return entry


def pop_relay_messages(
    consumer: str,
    *,
    aliases: Optional[List[str]] = None,
    bridge_dir: Optional[Path] = None,
) -> List[Dict[str, Any]]:
    """Pop queued relay messages addressed to `consumer` (or its node/alias segments)."""
    generic = {"pc", "lan", "home", "work", "dev", "node", "local", "offline"}
    tokens: set[str] = {"*", "all"}
    for raw in [consumer, *(aliases or [])]:
        val = (raw or "").strip().lower()
        if not val:
            continue
        tokens.add(val)
        for part in val.replace("_", "-").split("-"):
            if part and part not in generic:
                tokens.add(part)

    with _SYNC_LOCK:
        items = _load_relay_outbox(bridge_dir)
        matched: List[Dict[str, Any]] = []
        remaining: List[Dict[str, Any]] = []
        for it in items:
            tgt = str(it.get("target") or "").strip().lower()
            tgt_parts = {p for p in tgt.replace("_", "-").split("-") if p and p not in generic}
            if tgt in tokens or bool(tgt_parts & tokens):
                matched.append(it)
            else:
                remaining.append(it)
        if matched:
            atomic_write_json(relay_outbox_path(bridge_dir), remaining)
        return matched


def load_sync_state(bridge_dir: Optional[Path] = None) -> Dict[str, Any]:
    path = sync_state_path(bridge_dir)
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def save_sync_state(state: Dict[str, Any], bridge_dir: Optional[Path] = None) -> None:
    with _SYNC_LOCK:
        atomic_write_json(sync_state_path(bridge_dir), state)


def build_local_sync_snapshot(workspace_root: str) -> Dict[str, Any]:
    """Collect current branch, HEAD commit + subject, dirty signature, and upstream counts."""
    ws = get_workspace_state(workspace_root)
    head_subject = ""
    behind = 0
    ahead = 0
    if workspace_root and Path(workspace_root).exists():
        rc, subj = _run_short_cmd(["git", "log", "-1", "--pretty=%s"], workspace_root)
        if rc == 0:
            head_subject = subj[:120]
        rc_lr, counts = _run_short_cmd(
            ["git", "rev-list", "--left-right", "--count", "HEAD...@{u}"],
            workspace_root,
        )
        if rc_lr == 0 and counts:
            parts = counts.split()
            if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
                ahead = int(parts[0])
                behind = int(parts[1])

    dirty_joined = "\n".join(ws.get("dirty_files") or [])
    dirty_sig = hashlib.sha1(dirty_joined.encode("utf-8")).hexdigest()[:12] if dirty_joined else ""
    return {
        **ws,
        "head_subject": head_subject,
        "dirty_sig": dirty_sig,
        "ahead_upstream": ahead,
        "behind_upstream": behind,
    }


def _send_note_to_peers(
    cfg: BridgeConfig,
    *,
    subject: str,
    body: str,
    snapshot: Dict[str, Any],
    target_peer: str = "",
    timeout_s: float = 2.0,
    bridge_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    """Send a sync reminder note to configured peers (deduplicated by remote node name)."""
    if not cfg.peers:
        return {}
    if target_peer:
        pname, entry = cfg.resolve_peer(target_peer)
        items = [(pname, entry)]
    else:
        items = list(cfg.peers.items())

    results: Dict[str, Any] = {}
    notified_nodes: set[str] = set()
    for pname, entry in items:
        try:
            client = PeerClient(entry.url, entry.token)
            status = client.request_json("GET", "/v1/status", timeout_s=timeout_s)
            remote_node = str(status.get("node") or pname)
            if remote_node in notified_nodes and not target_peer:
                results[pname] = {"ok": True, "skipped": f"already notified {remote_node}"}
                continue
            res = client.request_json(
                "POST",
                "/v1/message",
                payload={
                    "from": f"{cfg.node_name}:sync-watch",
                    "kind": "sync_reminder",
                    "subject": subject[:160],
                    "body": body,
                    "git_context": snapshot,
                },
                timeout_s=timeout_s,
            )
            notified_nodes.add(remote_node)
            results[pname] = {"ok": bool(res.get("ok")), "node": remote_node}
        except Exception as exc:
            enqueue_relay_message(
                target=pname,
                sender=f"{cfg.node_name}:sync-watch",
                kind="sync_reminder",
                subject=subject[:160],
                body=body,
                metadata=snapshot,
                bridge_dir=bridge_dir,
            )
            results[pname] = {"ok": False, "queued_for_relay": True, "error": str(exc)}
    return results


def announce_changes_if_needed(
    cfg: BridgeConfig,
    bridge_dir: Optional[Path] = None,
    *,
    force: bool = False,
    custom_note: str = "",
    target_peer: str = "",
) -> Dict[str, Any]:
    """Broadcast a reminder to reachable peers when local commits, branch, or edits change."""
    snapshot = build_local_sync_snapshot(cfg.workspace_root)
    if not force and not bool(getattr(cfg, "auto_sync_reminders", False)):
        return {"announced": False, "reason": "auto_sync_reminders_disabled", "snapshot": snapshot}
    state = load_sync_state(bridge_dir)
    now = time.time()

    prev_head = str(state.get("last_announced_head") or "")
    prev_branch = str(state.get("last_announced_branch") or "")
    prev_dirty = str(state.get("last_announced_dirty_sig") or "")
    prev_dirty_ts = float(state.get("last_announced_dirty_ts") or 0.0)

    cur_head = str(snapshot.get("head_sha") or "")
    cur_branch = str(snapshot.get("branch") or "")
    cur_dirty = str(snapshot.get("dirty_sig") or "")

    # First baseline observation: record state silently unless forced.
    if not prev_head and not force:
        state["last_announced_head"] = cur_head
        state["last_announced_branch"] = cur_branch
        state["last_announced_dirty_sig"] = cur_dirty
        state["last_announced_dirty_ts"] = now
        save_sync_state(state, bridge_dir)
        return {"announced": False, "reason": "baseline_recorded", "snapshot": snapshot}

    reasons: List[str] = []
    if force:
        reasons.append("manual_sync")
    if cur_head and cur_head != prev_head:
        reasons.append("new_commit")
    if cur_branch and cur_branch != prev_branch:
        reasons.append("branch_changed")
    if cur_dirty and cur_dirty != prev_dirty and (now - prev_dirty_ts >= max(30, cfg.sync_dirty_cooldown_s)):
        reasons.append("working_tree_edits")

    if not reasons:
        return {"announced": False, "reason": "no_changes", "snapshot": snapshot}

    short_sha = cur_head[:8] or "unknown"
    dirty_count = int(snapshot.get("dirty_count") or 0)
    subject = f"Sync update from {cfg.node_name}: {cur_branch}@{short_sha}"
    lines = [
        f"{cfg.node_name} updated on branch `{cur_branch}` at commit `{short_sha}`"
        + (f" ({snapshot.get('head_subject')})" if snapshot.get("head_subject") else "")
        + ".",
    ]
    if dirty_count:
        sample = ", ".join((snapshot.get("dirty_files") or [])[:6])
        lines.append(f"Uncommitted edits ({dirty_count} file(s)): {sample}")
    if custom_note.strip():
        lines.append(f"Note: {custom_note.strip()}")
    lines.append(
        "Please fetch/pull or run `peer_status` / `git_exec` so both PCs stay aligned."
    )

    delivery = _send_note_to_peers(
        cfg,
        subject=subject,
        body="\n".join(lines),
        snapshot=snapshot,
        target_peer=target_peer,
        bridge_dir=bridge_dir,
    )

    any_delivered = any(bool(v.get("ok")) and not v.get("skipped") for v in delivery.values())
    if any_delivered or not cfg.peers:
        state["last_announced_head"] = cur_head
        state["last_announced_branch"] = cur_branch
        if "working_tree_edits" in reasons or force:
            state["last_announced_dirty_sig"] = cur_dirty
            state["last_announced_dirty_ts"] = now
        save_sync_state(state, bridge_dir)

    return {
        "announced": any_delivered,
        "reasons": reasons,
        "delivery": delivery,
        "snapshot": snapshot,
    }


def poll_peers_for_changes(
    cfg: BridgeConfig,
    bridge_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    """Poll reachable peers' `/v1/status` and record local inbox reminders on new commits."""
    if not cfg.peers:
        return {}

    state = load_sync_state(bridge_dir)
    peer_states = state.get("last_peer_states")
    if not isinstance(peer_states, dict):
        peer_states = {}

    local_snap = build_local_sync_snapshot(cfg.workspace_root)
    local_head = str(local_snap.get("head_sha") or "")
    checked_nodes: set[str] = set()
    updates: Dict[str, Any] = {}

    for pname, entry in cfg.peers.items():
        try:
            res = PeerClient(entry.url, entry.token).request_json("GET", "/v1/status", timeout_s=2.0)
        except Exception as exc:
            updates[pname] = {"ok": False, "error": str(exc)}
            continue

        node = str(res.get("node") or pname)
        if node in checked_nodes:
            continue
        checked_nodes.add(node)

        ws = res.get("workspace") if isinstance(res.get("workspace"), dict) else {}
        remote_head = str(ws.get("head_sha") or "")
        remote_branch = str(ws.get("branch") or "")
        remote_dirty = int(ws.get("dirty_count") or 0)

        prev = peer_states.get(node) if isinstance(peer_states.get(node), dict) else {}
        prev_head = str(prev.get("head_sha") or "")
        prev_branch = str(prev.get("branch") or "")

        changed = bool(prev) and (
            (remote_head and remote_head != prev_head)
            or (remote_branch and remote_branch != prev_branch)
        )
        # Also remind on first discovery if remote is on a different commit than us.
        first_mismatch = (not prev) and bool(remote_head and local_head and remote_head != local_head)

        if changed or first_mismatch:
            append_inbox_message(
                sender=f"{node}:sync-watch",
                subject=f"Peer {node} is at {remote_branch}@{remote_head[:8]}",
                body=(
                    f"{node} is on branch `{remote_branch}` ({remote_head[:8]}, "
                    f"{remote_dirty} dirty file(s)) while your PC is at `{local_snap.get('branch')}` "
                    f"({local_head[:8]}). Pull/fetch or call `peer_status` to keep up!"
                ),
                kind="sync_reminder",
                metadata={"branch": remote_branch, "head_sha": remote_head, "dirty_count": remote_dirty},
                bridge_dir=bridge_dir,
            )

        peer_states[node] = {
            "head_sha": remote_head,
            "branch": remote_branch,
            "dirty_count": remote_dirty,
            "updated_at": time.time(),
        }
        pulled_count = 0
        try:
            relay_res = PeerClient(entry.url, entry.token).request_json(
                "POST",
                "/v1/relay/pull",
                payload={"consumer": cfg.node_name, "aliases": [cfg.node_name]},
                timeout_s=2.0,
            )
            for item in relay_res.get("messages") or []:
                if not isinstance(item, dict):
                    continue
                append_inbox_message(
                    sender=str(item.get("sender") or f"{node}:relay"),
                    kind=str(item.get("kind") or "note"),
                    subject=str(item.get("subject") or "Relayed peer message"),
                    body=str(item.get("body") or ""),
                    metadata=item.get("metadata") if isinstance(item.get("metadata"), dict) else {},
                    bridge_dir=bridge_dir,
                )
                pulled_count += 1
        except Exception:
            pass
        updates[node] = {
            "ok": True,
            "branch": remote_branch,
            "head_sha": remote_head,
            "changed": changed,
            "relayed_pulled": pulled_count,
        }

    state["last_peer_states"] = peer_states
    save_sync_state(state, bridge_dir)
    return updates


def build_hook_reminder_text(
    cfg: BridgeConfig,
    bridge_dir: Optional[Path] = None,
    *,
    recipient: str = "antigravity",
    only_new_for_pre_invocation: bool = False,
) -> str:
    """Return a concise reminder string if unread peer messages/sync alerts exist."""
    unread = read_inbox(unread_only=True, limit=15, recipient=recipient, bridge_dir=bridge_dir)
    if not unread:
        return ""

    state = load_sync_state(bridge_dir)
    already_prompted = set(str(x) for x in (state.get("prompted_inbox_ids") or []))

    if only_new_for_pre_invocation:
        pending = [m for m in unread if str(m.get("id") or "") not in already_prompted]
    else:
        pending = unread

    if not pending:
        return ""

    for m in pending:
        mid = str(m.get("id") or "")
        if mid:
            already_prompted.add(mid)
    # Keep bounded history of prompted IDs.
    state["prompted_inbox_ids"] = sorted(already_prompted)[-100:]
    save_sync_state(state, bridge_dir)

    latest = pending[-1]
    senders = sorted({str(m.get("sender") or "peer") for m in pending})
    return (
        f"Melodify Peer Sync Reminder ({cfg.node_name}): {len(pending)} new unread message(s) "
        f"from {', '.join(senders)} (latest: \"{latest.get('subject', '')}\"). "
        f"Call `read_local_inbox(mark_read=True)` to review and stay in sync."
    )


def sync_with_peers(
    cfg: BridgeConfig,
    *,
    message: str = "",
    peer: str = "",
    announce: Optional[bool] = None,
    bridge_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    """Compare local/peer git state and read inbox; outbound peer notes require an explicit message or opt-in."""
    should_announce = bool(message.strip()) if announce is None else bool(announce)
    if should_announce:
        announced = announce_changes_if_needed(
            cfg,
            bridge_dir=bridge_dir,
            force=True,
            custom_note=message,
            target_peer=peer,
        )
    else:
        announced = {
            "announced": False,
            "reason": "read_only_sync",
            "delivery": {},
            "snapshot": build_local_sync_snapshot(cfg.workspace_root),
        }
    polled = poll_peers_for_changes(cfg, bridge_dir=bridge_dir)

    remote_contexts: Dict[str, Any] = {}
    items = (
        [cfg.resolve_peer(peer)]
        if peer
        else list(cfg.peers.items())
    )
    seen_nodes: set[str] = set()
    for pname, entry in items:
        try:
            res = PeerClient(entry.url, entry.token).request_json("GET", "/v1/sync/status", timeout_s=3.0)
            rnode = str(res.get("node") or pname)
            if rnode in seen_nodes and not peer:
                continue
            seen_nodes.add(rnode)
            remote_contexts[rnode] = {
                "active_claims": res.get("active_claims") or [],
                "latest_handoff": res.get("latest_handoff"),
                "antigravity_ready": bool((res.get("antigravity") or {}).get("backend_ready")),
                "opencode_available": bool((res.get("opencode") or {}).get("available")),
                "opencode_sessions": len((res.get("opencode") or {}).get("sessions") or []),
            }
        except Exception:
            continue

    unread = read_inbox(unread_only=True, limit=25, bridge_dir=bridge_dir)
    return {
        "ok": True,
        "node": cfg.node_name,
        "local": announced.get("snapshot"),
        "announced": announced.get("delivery"),
        "peer_poll": polled,
        "remote_contexts": remote_contexts,
        "unread_inbox_count": len(unread),
        "unread_messages": unread,
    }


def start_sync_watcher(
    cfg_loader=load_config,
    bridge_dir: Optional[Path] = None,
    stop_event: Optional[threading.Event] = None,
) -> tuple[threading.Thread, threading.Event]:
    """Run a background daemon loop that watches local & peer git changes and sends reminders."""
    ev = stop_event or threading.Event()

    def _loop() -> None:
        # Wait briefly on startup so daemon socket binds first.
        if ev.wait(2.0):
            return
        while not ev.is_set():
            interval = 45
            try:
                cfg = cfg_loader(bridge_dir)
                interval = max(10, int(cfg.sync_poll_interval_s or 45))
                if cfg.auto_sync_reminders and cfg.peers:
                    announce_changes_if_needed(cfg, bridge_dir=bridge_dir)
                    poll_peers_for_changes(cfg, bridge_dir=bridge_dir)
            except Exception:
                pass
            if ev.wait(float(interval)):
                break

    thread = threading.Thread(target=_loop, name="peer-sync-watcher", daemon=True)
    thread.start()
    return thread, ev

"""Ultra-lean MCP server for Melodify Peer Bridge (Antigravity <-> OpenCode)."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Annotated, Literal

_REPO_ROOT = str(Path(__file__).resolve().parents[2])
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from tools.peer_bridge import __version__  # noqa: E402
from tools.peer_bridge.antigravity_runner import get_workspace_state, is_runtime_ready  # noqa: E402
from tools.peer_bridge.config import (  # noqa: E402
    ack_inbox,
    append_inbox_message,
    load_config,
    read_inbox,
    save_runtime_from_env,
)
from tools.peer_bridge.local_sync import (  # noqa: E402
    ask_local_peer,
    claim_workspace,
    get_sync_status,
    publish_handoff,
    release_workspace,
)
from tools.peer_bridge.peer_daemon import PeerClient, is_local_daemon_running  # noqa: E402
from tools.peer_bridge.security import redact_sensitive_text  # noqa: E402


# ──────────────────────────────────────────────────────────────────
# 5 OUTCOME-LEVEL TOOLS (replaces 12 granular tools)
# ──────────────────────────────────────────────────────────────────

TOOLS = [
    {
        "name": "get_status",
        "description": "Unified status: local node/daemon/runtime, git, claims, handoff, inbox, and optional remote peer health.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "peer": {"type": "string", "description": "Remote peer name (omit for local-only)."},
                "fields": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Columns to return: node,client,daemon,runtime,git,claims,handoff,inbox,peers,peer_health. Default: all.",
                },
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "coordinate_local",
        "description": "Local Antigravity<->OpenCode coordination: read inbox, send note, or ask peer agent.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["read", "send", "ask"], "description": "Operation."},
                "subject": {"type": "string", "description": "Subject (required for send)."},
                "body": {"type": "string", "description": "Body (required for send; optional fallback for ask)."},
                "prompt": {"type": "string", "description": "Question/prompt for peer agent (ask action)."},
                "target": {"type": "string", "enum": ["opencode", "antigravity", "all"], "description": "Target agent (default: opposite)."},
                "unread_only": {"type": "boolean", "description": "Filter unread only (read action). Default: true."},
                "mark_read": {"type": "boolean", "description": "Mark messages read (read action). Default: false."},
                "include_all": {"type": "boolean", "description": "Include messages for all recipients (read action). Default: false."},
                "session_id": {"type": "string", "description": "Explicit OpenCode session ID (ask action)."},
                "fork": {"type": "boolean", "description": "Fork explicit session_id before ask (default: true when session_id set, false for dedicated bridge session)."},
                "model": {"type": "string", "description": "Model alias for Antigravity (default: flash)."},
                "timeout_s": {"type": "integer", "description": "Timeout seconds (default: 120)."},
            },
            "required": ["action"],
            "additionalProperties": False,
        },
    },
    {
        "name": "coordinate_remote",
        "description": "Remote peer coordination: send note, ask agent, or read file on peer PC.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["send", "ask", "read_file"], "description": "Operation."},
                "peer": {"type": "string", "description": "Peer name (optional if only one)."},
                "subject": {"type": "string", "description": "Subject (send action)."},
                "body": {"type": "string", "description": "Body (send/ask actions)."},
                "prompt": {"type": "string", "description": "Question for peer agent (ask action)."},
                "path": {"type": "string", "description": "Workspace-relative path on peer (read_file action)."},
                "start_line": {"type": "integer", "description": "Start line 1-based (default: 1)."},
                "end_line": {"type": "integer", "description": "End line 1-based (default: start+149, max 300)."},
                "model": {"type": "string", "description": "Model alias (default: flash)."},
                "timeout_s": {"type": "integer", "description": "Timeout seconds (default: 120)."},
                "include_git": {"type": "boolean", "description": "Attach local git context (ask action). Default: true."},
            },
            "required": ["action"],
            "additionalProperties": False,
        },
    },
    {
        "name": "manage_workspace",
        "description": "Workspace claims and handoffs: claim, release, or publish handoff checkpoint.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["claim", "release", "handoff"], "description": "Operation."},
                "task": {"type": "string", "description": "Task description (claim/handoff)."},
                "files": {"type": "array", "items": {"type": "string"}, "description": "Files/globs to claim/release (omit for all)."},
                "branch": {"type": "string", "description": "Git branch (claim)."},
                "worktree": {"type": "string", "description": "Worktree path (claim)."},
                "session_id": {"type": "string", "description": "Session ID (claim/handoff)."},
                "mode": {"type": "string", "enum": ["exclusive", "shared"], "description": "Lock mode (claim). Default: exclusive."},
                "ttl_minutes": {"type": "integer", "description": "Lease minutes (claim). Default: 90."},
                "force": {"type": "boolean", "description": "Force takeover (claim)."},
                "in_progress": {"type": "string", "description": "Unfinished work/blocker (handoff)."},
                "next_steps": {"type": "array", "items": {"type": "string"}, "description": "Ordered next actions (handoff)."},
                "owned_files": {"type": "array", "items": {"type": "string"}, "description": "Files touched this task (handoff)."},
                "verification": {"type": "object", "description": "Verification tiers status (handoff)."},
                "notes": {"type": "string", "description": "Warnings/constraints for next agent (handoff)."},
                "to_client": {"type": "string", "enum": ["opencode", "antigravity", "any"], "description": "Receiving agent (handoff). Default: any."},
                "lock_action": {"type": "string", "enum": ["release", "keep", "transfer"], "description": "Lock disposition (handoff). Default: release."},
                "notify_inbox": {"type": "boolean", "description": "Send inbox notification (handoff). Default: true."},
                "clear_all": {"type": "boolean", "description": "Release all claims (release). Default: true if files omitted."},
            },
            "required": ["action"],
            "additionalProperties": False,
        },
    },
    {
        "name": "run_script",
        "description": "Execute a Python snippet in the Melodify repo context (access to all internal modules). Returns stdout/stderr.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "code": {"type": "string", "description": "Python code to execute. Has `cfg`, `workspace_root`, and all peer_bridge imports available."},
                "timeout_s": {"type": "integer", "description": "Max execution seconds (default: 30)."},
            },
            "required": ["code"],
            "additionalProperties": False,
        },
    },
]


# ──────────────────────────────────────────────────────────────────
# Helpers
# ──────────────────────────────────────────────────────────────────

def _client_id() -> str:
    explicit = os.environ.get("MELODIFY_PEER_BRIDGE_CLIENT", "").strip()
    if explicit:
        return explicit.lower()
    if os.environ.get("ANTIGRAVITY_LS_ADDRESS", "").strip():
        return "antigravity"
    return "opencode"


def _origin(node_name: str) -> str:
    return f"{node_name}:{_client_id()}"


def _fmt_tsv(rows: list[dict], fields: list[str], total: int) -> str:
    """Compact TSV output with header + count line."""
    if not rows:
        return f"Count: 0/{total}"
    header = "\t".join(fields)
    body = "\n".join("\t".join(str(r.get(f, "-")) for f in fields) for r in rows)
    return f"Count: {len(rows)}/{total}\n{header}\n{body}"


def _fmt_kv(d: dict, fields: list[str] | None = None) -> str:
    """Compact key: value lines, skip empty/null."""
    if fields is None:
        fields = list(d.keys())
    lines = []
    for k in fields:
        v = d.get(k)
        if v not in (None, "", [], {}):
            lines.append(f"{k}: {v}")
    return "\n".join(lines) or "(empty)"


# ──────────────────────────────────────────────────────────────────
# Tool Implementations
# ──────────────────────────────────────────────────────────────────

def _tool_get_status(args: dict) -> str:
    cfg = load_config()
    peer = args.get("peer", "").strip()
    fields = args.get("fields") or [
        "node", "client", "daemon", "runtime", "git", "claims", "handoff", "inbox", "peers", "peer_health"
    ]

    # Local status
    caller = _client_id()
    unread = read_inbox(unread_only=True, limit=0, recipient=caller)
    sync = get_sync_status(client_id=caller, workspace_root=cfg.workspace_root)

    sections = {}

    if "node" in fields:
        sections["node"] = cfg.node_name
    if "client" in fields:
        sections["client"] = caller
    if "daemon" in fields:
        sections["daemon"] = "running" if is_local_daemon_running(cfg.listen_port) else "stopped"
    if "runtime" in fields:
        sections["runtime"] = "ready" if is_runtime_ready() else "not_ready"
    if "git" in fields:
        ws = sync.get("workspace", {})
        branch = ws.get("branch") or "?"
        head = (ws.get("head_sha") or "?")[:8]
        dirty_cnt = ws.get("dirty_count", 0)
        sections["git"] = f"branch={branch} head={head} dirty={dirty_cnt}"
    if "claims" in fields:
        claims = sync.get("active_claims", [])
        if claims:
            summary = ", ".join(f"{c.get('client')}:{c.get('id')}" for c in claims[:3])
            sections["claims"] = f"{len(claims)} active ({summary})"
        else:
            sections["claims"] = "0 active"
    if "handoff" in fields:
        handoff = sync.get("latest_handoff")
        sections["handoff"] = handoff.get("summary", "none")[:80] if handoff else "none"
    if "inbox" in fields:
        sections["inbox"] = f"{len(unread)} unread"
    if "peers" in fields:
        peer_names = list(cfg.peers.keys())
        sections["peers"] = ", ".join(peer_names) if peer_names else "none"

    # Remote peer health (optional)
    if peer and "peer_health" in fields:
        try:
            peer_name, peer_cfg = cfg.resolve_peer(peer)
            client = PeerClient(peer_cfg.url, peer_cfg.token)
            res = client.request_json("GET", "/v1/status", timeout_s=8.0)
            sections["peer_health"] = f"{peer_name}: reachable, ag_ready={res.get('antigravity_ready')}, adb={len(res.get('adb_devices',[]))} devices"
        except Exception as e:
            sections["peer_health"] = f"{peer}: ERROR {e}"

    # Output as compact KV lines
    return _fmt_kv(sections, fields)


def _tool_coordinate_local(args: dict) -> str:
    cfg = load_config()
    action = args["action"]
    caller = _client_id()

    if action == "read":
        unread_only = bool(args.get("unread_only", True))
        mark_read = bool(args.get("mark_read", False))
        include_all = bool(args.get("include_all", False))
        recipient = "" if include_all else caller
        msgs = read_inbox(unread_only=unread_only, limit=50, recipient=recipient)
        acked = 0
        if mark_read and msgs:
            acked = ack_inbox([str(m.get("id")) for m in msgs if m.get("id")], recipient=recipient)
        rows = [
            {
                "id": m.get("id"),
                "from": m.get("sender"),
                "kind": m.get("kind"),
                "subject": " ".join(str(m.get("subject", "")).split())[:80],
                "body": " ".join(str(m.get("body", "")).split())[:400],
                "read": True if mark_read else m.get("read", False),
            }
            for m in msgs
        ]
        out = _fmt_tsv(rows, ["id", "from", "kind", "subject", "body", "read"], len(rows))
        if mark_read:
            out += f"\nAcked: {acked}"
        return out

    if action == "send":
        subject = redact_sensitive_text(str(args.get("subject") or "").strip())[:160]
        body = redact_sensitive_text(str(args.get("body") or "").strip())
        if not subject or not body:
            return "Error: subject and body required."
        target = str(args.get("target") or args.get("to") or ("opencode" if caller == "antigravity" else "antigravity")).strip().lower()
        entry = append_inbox_message(
            sender=f"local:{caller}",
            to=target,
            kind="local_note",
            subject=subject,
            body=body,
            metadata=get_workspace_state(cfg.workspace_root),
        )
        return f"Sent to {target}: {entry.get('id')}"

    if action == "ask":
        prompt = str(args.get("prompt") or args.get("body") or "").strip()
        if not prompt:
            return "Error: prompt or body required."
        target = str(args.get("target") or ("opencode" if caller == "antigravity" else "antigravity")).strip().lower()
        session_id = str(args.get("session_id") or "").strip()
        fork = bool(args["fork"]) if "fork" in args else bool(session_id)
        res = ask_local_peer(
            sender=f"local:{caller}",
            target=target,
            prompt=prompt,
            session_id=session_id,
            fork=fork,
            model=str(args.get("model") or cfg.default_model or "flash"),
            timeout_s=float(args.get("timeout_s") or 120.0),
            workspace_root=cfg.workspace_root,
        )
        if res.get("status") == "queued_in_inbox":
            return f"Queued in {target} inbox ({res.get('message_id')}): {res.get('error_code')} - {res.get('error_detail')}"
        return str(res.get("reply") or res.get("answer") or json.dumps(res))

    return f"Error: unknown local action '{action}'"


def _tool_coordinate_remote(args: dict) -> str:
    cfg = load_config()
    action = args["action"]
    peer_name, peer_cfg = cfg.resolve_peer(str(args.get("peer") or ""))
    client = PeerClient(peer_cfg.url, peer_cfg.token)

    if action == "send":
        subject = str(args.get("subject") or "").strip()
        body = str(args.get("body") or "").strip()
        if not subject or not body:
            return "Error: subject and body required."
        payload = {
            "from": _origin(cfg.node_name),
            "subject": subject,
            "body": body,
            "git_context": get_workspace_state(cfg.workspace_root),
        }
        res = client.request_json("POST", "/v1/message", payload=payload, timeout_s=10.0)
        return f"Delivered to {peer_name}: {res.get('ok', 'unknown')}"

    if action == "ask":
        prompt = str(args.get("prompt") or "").strip()
        if not prompt:
            return "Error: prompt required."
        model = str(args.get("model") or cfg.default_model or "flash")
        timeout_s = float(args.get("timeout_s") or 120.0)
        include_git = bool(args.get("include_git", True))
        git_ctx = get_workspace_state(cfg.workspace_root) if include_git else {}
        payload = {
            "from": _origin(cfg.node_name),
            "prompt": prompt,
            "model": model,
            "timeout_s": timeout_s,
            "git_context": git_ctx,
        }
        res = client.request_json("POST", "/v1/ask", payload=payload, timeout_s=max(15.0, timeout_s + 15.0))
        return str(res.get("reply") or res.get("answer") or json.dumps(res))

    if action == "read_file":
        path = str(args.get("path") or "").strip()
        if not path:
            return "Error: path required."
        start = int(args.get("start_line") or 1)
        end = int(args.get("end_line") or (start + 149))
        res = client.request_json(
            "POST",
            "/v1/read_file",
            payload={"path": path, "start_line": start, "end_line": end},
            timeout_s=10.0,
        )
        content = res.get("content", "")
        lines = content.splitlines()
        return f"Lines {start}-{min(end, start+len(lines)-1)} from {peer_name}:{path}\n" + "\n".join(lines[:300])

    return f"Error: unknown remote action '{action}'"


def _tool_manage_workspace(args: dict) -> str:
    cfg = load_config()
    action = args["action"]
    caller = _client_id()

    if action == "claim":
        task = str(args.get("task") or "").strip()
        if not task:
            return "Error: task required."
        files = args.get("files") if isinstance(args.get("files"), list) else None
        res = claim_workspace(
            client=caller,
            task=task,
            files=files,
            branch=str(args.get("branch") or ""),
            worktree=str(args.get("worktree") or ""),
            session_id=str(args.get("session_id") or os.environ.get("ANTIGRAVITY_CONVERSATION_ID") or ""),
            mode=str(args.get("mode") or "exclusive"),
            ttl_minutes=float(args.get("ttl_minutes") or 90.0),
            force=bool(args.get("force", False)),
            workspace_root=cfg.workspace_root,
        )
        if not res.get("ok"):
            return f"Conflict: {res.get('message') or res}"
        claim = res.get("claim") or {}
        return f"Claimed: {claim.get('id')} ({claim.get('mode')}) on {','.join(claim.get('files') or ['*'])}"

    if action == "release":
        files = args.get("files") if isinstance(args.get("files"), list) else None
        clear_all = bool(args.get("clear_all", files is None))
        res = release_workspace(client=caller, files=files, clear_all=clear_all)
        return f"Released: {res.get('released', 0)} claims"

    if action == "handoff":
        summary = str(args.get("summary") or "").strip()
        if not summary:
            return "Error: summary required."
        res = publish_handoff(
            from_client=caller,
            to_client=str(args.get("to_client") or "any"),
            summary=summary,
            in_progress=str(args.get("in_progress") or ""),
            next_steps=args.get("next_steps") if isinstance(args.get("next_steps"), list) else None,
            owned_files=args.get("owned_files") if isinstance(args.get("owned_files"), list) else None,
            verification=args.get("verification") if isinstance(args.get("verification"), dict) else None,
            notes=str(args.get("notes") or ""),
            session_id=str(args.get("session_id") or os.environ.get("ANTIGRAVITY_CONVERSATION_ID") or ""),
            lock_action=str(args.get("lock_action") or "release"),
            notify_inbox=bool(args.get("notify_inbox", True)),
            workspace_root=cfg.workspace_root,
        )
        ho = res.get("handoff") or {}
        released = (res.get("lock_result") or {}).get("released", 0)
        return f"Handoff saved: {ho.get('id')} (released={released})"

    return f"Error: unknown workspace action '{action}'"


def _tool_run_script(args: dict) -> str:
    """Sandboxed code execution - the ultimate token saver for complex queries."""
    code = str(args["code"])
    timeout_s = int(args.get("timeout_s") or 30)
    cfg = load_config()
    workspace_root = cfg.workspace_root
    client_id = _client_id()

    import subprocess
    import tempfile

    prelude = (
        "import json, os, sys\n"
        "from pathlib import Path\n"
        f"sys.path.insert(0, { _REPO_ROOT!r })\n"
        "from tools.peer_bridge.antigravity_runner import get_workspace_state, is_runtime_ready\n"
        "from tools.peer_bridge.config import ack_inbox, append_inbox_message, load_config, read_inbox\n"
        "from tools.peer_bridge.local_sync import ask_local_peer, claim_workspace, get_sync_status, publish_handoff, release_workspace\n"
        "from tools.peer_bridge.peer_daemon import PeerClient, is_local_daemon_running\n"
        "from tools.peer_bridge.security import redact_sensitive_text\n"
        "cfg = load_config()\n"
        "workspace_root = cfg.workspace_root\n"
        f"client_id = { client_id!r }\n"
    )

    with tempfile.NamedTemporaryFile(mode="w", suffix=".py", encoding="utf-8", delete=False) as f:
        f.write(prelude + "\n" + code + "\n")
        script_path = f.name

    try:
        result = subprocess.run(
            [sys.executable, script_path],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_s,
            cwd=workspace_root or _REPO_ROOT,
            env={**os.environ, "PYTHONPATH": workspace_root or _REPO_ROOT},
        )
        output = result.stdout.strip()
        if result.stderr:
            output += f"\n[stderr] {result.stderr.strip()}"
        if result.returncode != 0:
            output += f"\n[exit code {result.returncode}]"
        return output[:10000]
    except subprocess.TimeoutExpired:
        return f"Error: timeout after {timeout_s}s"
    except Exception as e:
        return f"Error: {e}"
    finally:
        try:
            os.unlink(script_path)
        except Exception:
            pass


# ──────────────────────────────────────────────────────────────────
# Dispatch
# ──────────────────────────────────────────────────────────────────

def handle_tool_call(name: str, args: dict) -> dict:
    """Dispatch and return result dict (MCP expects this shape)."""
    try:
        if name == "get_status":
            data = _tool_get_status(args)
        elif name == "coordinate_local":
            data = _tool_coordinate_local(args)
        elif name == "coordinate_remote":
            data = _tool_coordinate_remote(args)
        elif name == "manage_workspace":
            data = _tool_manage_workspace(args)
        elif name == "run_script":
            data = _tool_run_script(args)
        else:
            raise KeyError(f"Unknown tool: {name}")

        return {"content": [{"type": "text", "text": data}], "isError": False}

    except Exception as exc:
        return {"content": [{"type": "text", "text": f"Error: {exc}"}], "isError": True}


# ──────────────────────────────────────────────────────────────────
# JSON-RPC Loop
# ──────────────────────────────────────────────────────────────────

def process_rpc_message(msg: dict) -> dict | None:
    method = msg.get("method")
    msg_id = msg.get("id")
    params = msg.get("params") if isinstance(msg.get("params"), dict) else {}

    if method and method.startswith("notifications/"):
        return None
    if msg_id is None:
        return None

    if method == "initialize":
        proto = str(params.get("protocolVersion") or "2024-11-05")
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {
                "protocolVersion": proto,
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "melodify-peer-bridge", "version": __version__},
            },
        }

    if method == "ping":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {}}

    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {"tools": TOOLS}}

    if method == "tools/call":
        tool_name = str(params.get("name") or "")
        arguments = params.get("arguments") if isinstance(params.get("arguments"), dict) else {}
        result = handle_tool_call(tool_name, arguments)
        return {"jsonrpc": "2.0", "id": msg_id, "result": result}

    return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": -32601, "message": f"Method not found: {method}"}}


def main() -> int:
    if hasattr(sys.stdin, "reconfigure"):
        sys.stdin.reconfigure(encoding="utf-8")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)

    try:
        save_runtime_from_env()
    except Exception as exc:
        print(f"[mcp_stdio] runtime env sync warning: {exc}", file=sys.stderr, flush=True)

    if os.environ.get("MELODIFY_PEER_BRIDGE_NO_DAEMON", "") != "1":
        try:
            from tools.peer_bridge.session_hook import _ensure_daemon_running
            cfg = load_config()
            _ensure_daemon_running(cfg.listen_port, cfg.workspace_root)
        except Exception as exc:
            print(f"[mcp_stdio] daemon autostart warning: {exc}", file=sys.stderr, flush=True)

    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError as exc:
            err = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": f"Parse error: {exc}"}}
            sys.stdout.write(json.dumps(err) + "\n")
            sys.stdout.flush()
            continue
        if not isinstance(msg, dict):
            continue
        response = process_rpc_message(msg)
        if response is not None:
            sys.stdout.write(json.dumps(response, ensure_ascii=False) + "\n")
            sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
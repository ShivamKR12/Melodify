"""Stdio MCP server exposing bidirectional Peer Bridge tools to Antigravity."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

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

TOOLS: List[Dict[str, Any]] = [
    {
        "name": "list_peers",
        "description": (
            "List this PC's peer bridge identity, local daemon status, unread inbox count, "
            "and all configured remote peers."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        },
    },
    {
        "name": "peer_status",
        "description": (
            "Check a remote peer PC's bridge reachability, Antigravity backend readiness, "
            "git branch/commit/dirty files, unread inbox count, and attached adb devices."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "peer": {
                    "type": "string",
                    "description": "Peer name (optional when only one peer is configured).",
                }
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "ask_peer_agent",
        "description": (
            "Ask a remote collaborator's Antigravity agent a read-only question on their PC "
            "(for example about their uncommitted edits, local history, D:\\SimpMusic, or adb device state). "
            "Falls back to queueing in their inbox if their live Antigravity runtime is offline."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "prompt": {
                    "type": "string",
                    "description": "Clear question or read-only inspection request for the peer agent.",
                },
                "peer": {
                    "type": "string",
                    "description": "Peer name (optional when only one peer is configured).",
                },
                "model": {
                    "type": "string",
                    "description": "Model alias for the peer conversation (default: 'flash').",
                },
                "timeout_s": {
                    "type": "number",
                    "description": "Max seconds to wait for the peer agent reply (default: 120).",
                },
                "include_local_git": {
                    "type": "boolean",
                    "description": "Attach this PC's current git branch and commit SHA (default: true).",
                },
            },
            "required": ["prompt"],
            "additionalProperties": False,
        },
    },
    {
        "name": "send_peer_note",
        "description": (
            "Send an async handoff note to a remote peer's inbox without triggering an LLM turn."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "subject": {
                    "type": "string",
                    "description": "Short subject line for the handoff note.",
                },
                "body": {
                    "type": "string",
                    "description": "Note body (branch info, test status, next steps, etc.).",
                },
                "peer": {
                    "type": "string",
                    "description": "Peer name (optional when only one peer is configured).",
                },
            },
            "required": ["subject", "body"],
            "additionalProperties": False,
        },
    },
    {
        "name": "read_local_inbox",
        "description": (
            "Read notes or queued questions addressed to this agent (or 'all') in the local inbox."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "unread_only": {
                    "type": "boolean",
                    "description": "Only return unread messages (default: true).",
                },
                "mark_read": {
                    "type": "boolean",
                    "description": "Mark returned messages as read (default: false).",
                },
                "include_all": {
                    "type": "boolean",
                    "description": "If true, show messages addressed to any local client instead of filtering for this client (default: false).",
                },
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "sync_status",
        "description": (
            "Inspect unified same-PC coordination state between Antigravity and OpenCode: "
            "git branch/HEAD/dirty files, active file/workspace claims, latest handoff checkpoint, "
            "unread messages for this client, and live session context from both Antigravity and OpenCode."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        },
    },
    {
        "name": "claim_workspace",
        "description": (
            "Claim ownership of files or directories in the workspace before editing so Antigravity "
            "and OpenCode do not collide. Returns conflict details if the other agent holds an overlapping lock."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "task": {
                    "type": "string",
                    "description": "Short description of what you are changing.",
                },
                "files": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Workspace-relative files or globs to claim (omit or pass ['*'] for whole workspace).",
                },
                "branch": {
                    "type": "string",
                    "description": "Git branch you are working on (defaults to current branch).",
                },
                "worktree": {
                    "type": "string",
                    "description": "Optional worktree path if working in a sibling worktree.",
                },
                "session_id": {
                    "type": "string",
                    "description": "Optional current Antigravity conversationId or OpenCode session ID.",
                },
                "mode": {
                    "type": "string",
                    "enum": ["exclusive", "shared"],
                    "description": "Lock mode (default: 'exclusive').",
                },
                "ttl_minutes": {
                    "type": "number",
                    "description": "Lease duration in minutes before auto-expiry (default: 90).",
                },
                "force": {
                    "type": "boolean",
                    "description": "Take over an overlapping claim (use only when recovering from quota/abandoned turn).",
                },
            },
            "required": ["task"],
            "additionalProperties": False,
        },
    },
    {
        "name": "release_workspace",
        "description": (
            "Release active file/workspace claims held by this agent when finished or switching tools."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "files": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Specific files/globs to release (omit or pass clear_all=true to release all).",
                },
                "clear_all": {
                    "type": "boolean",
                    "description": "Release all claims held by this agent (default: true if files omitted).",
                },
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "publish_handoff",
        "description": (
            "Save a structured cross-tool handoff checkpoint (git state, summary, in-progress work, next steps, "
            "owned files, verification tiers) so OpenCode or Antigravity can seamlessly continue after quota/switch."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "summary": {
                    "type": "string",
                    "description": "Concise summary of what is done and current state.",
                },
                "to_client": {
                    "type": "string",
                    "enum": ["opencode", "antigravity", "any"],
                    "description": "Intended receiving tool (default: 'any').",
                },
                "in_progress": {
                    "type": "string",
                    "description": "Unfinished work, active blocker, or why stopping.",
                },
                "next_steps": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Ordered next actions for the receiving agent.",
                },
                "owned_files": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Files touched or owned by this task (do not revert!).",
                },
                "verification": {
                    "type": "object",
                    "description": "Verification status by tier (unit, headless, ci, device).",
                },
                "notes": {
                    "type": "string",
                    "description": "Important warnings or environment constraints for the next agent.",
                },
                "session_id": {
                    "type": "string",
                    "description": "Originating conversation or session ID.",
                },
                "lock_action": {
                    "type": "string",
                    "enum": ["release", "keep", "transfer"],
                    "description": "What to do with current client's workspace locks (default: 'release').",
                },
                "notify_inbox": {
                    "type": "boolean",
                    "description": "Also send a local inbox notification to the receiving agent (default: true).",
                },
            },
            "required": ["summary"],
            "additionalProperties": False,
        },
    },
    {
        "name": "send_local_note",
        "description": (
            "Send an instant local coordination message between Antigravity and OpenCode on this same PC."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "to": {
                    "type": "string",
                    "enum": ["opencode", "antigravity", "all"],
                    "description": "Target local agent (default: opposite agent if omitted, or specify explicitly).",
                },
                "subject": {
                    "type": "string",
                    "description": "Short subject line.",
                },
                "body": {
                    "type": "string",
                    "description": "Message body.",
                },
            },
            "required": ["subject", "body"],
            "additionalProperties": False,
        },
    },
    {
        "name": "ask_local_peer",
        "description": (
            "Ask the other local agent on this PC (OpenCode <-> Antigravity) a question directly, "
            "falling back to the targeted local inbox if its live runner is unavailable."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "prompt": {
                    "type": "string",
                    "description": "Clear question or read-only inspection request.",
                },
                "target": {
                    "type": "string",
                    "enum": ["opencode", "antigravity"],
                    "description": "Target local agent (defaults to the other agent: Antigravity -> 'opencode', OpenCode -> 'antigravity').",
                },
                "session_id": {
                    "type": "string",
                    "description": "Optional OpenCode session ID to fork/continue from.",
                },
                "fork": {
                    "type": "boolean",
                    "description": "When targeting an OpenCode session_id, fork before querying so active chat isn't mutated (default: true).",
                },
                "model": {
                    "type": "string",
                    "description": "Model alias when targeting Antigravity (default: 'flash').",
                },
                "timeout_s": {
                    "type": "number",
                    "description": "Max seconds to wait for reply (default: 120).",
                },
            },
            "required": ["prompt"],
            "additionalProperties": False,
        },
    },
    {
        "name": "read_peer_file",
        "description": (
            "Read bounded, secret-redacted lines from an allowed file on the remote peer's PC."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "Workspace-relative path (or allowed absolute path on the peer PC).",
                },
                "start_line": {
                    "type": "integer",
                    "description": "1-based start line (default: 1).",
                },
                "end_line": {
                    "type": "integer",
                    "description": "1-based end line (default: start_line + 149, max 300 lines).",
                },
                "peer": {
                    "type": "string",
                    "description": "Peer name (optional when only one peer is configured).",
                },
            },
            "required": ["path"],
            "additionalProperties": False,
        },
    },
]


def _client_id() -> str:
    """Identify which local agent (OpenCode or Antigravity) made the call.

    An explicit env var wins. Otherwise Antigravity's own injected variables
    identify it, and anything else is treated as OpenCode. This tag is sent to
    the peer as part of `from` so calls from the two agents cannot be confused.
    """
    explicit = os.environ.get("MELODIFY_PEER_BRIDGE_CLIENT", "").strip()
    if explicit:
        return explicit.lower()
    if os.environ.get("ANTIGRAVITY_LS_ADDRESS", "").strip():
        return "antigravity"
    return "opencode"


def _origin(node_name: str) -> str:
    return f"{node_name}:{_client_id()}"


def handle_tool_call(name: str, args: Dict[str, Any]) -> Dict[str, Any]:
    """Dispatch an MCP tool call and return a JSON-serializable result dict."""
    cfg = load_config()

    if name == "list_peers":
        unread = read_inbox(unread_only=True, limit=0)
        return {
            "node_name": cfg.node_name,
            "client_id": _client_id(),
            "origin": _origin(cfg.node_name),
            "local_daemon_running": is_local_daemon_running(cfg.listen_port),
            "listen_port": cfg.listen_port,
            "local_runtime_ready": is_runtime_ready(),
            "local_unread_inbox": len(unread),
            "peers": {
                pname: {
                    "url": entry.url,
                    "has_token": bool(entry.token),
                    "description": entry.description,
                }
                for pname, entry in cfg.peers.items()
            },
        }

    if name == "read_local_inbox":
        unread_only = bool(args.get("unread_only", True))
        mark_read = bool(args.get("mark_read", False))
        include_all = bool(args.get("include_all", False))
        recipient = "" if include_all else _client_id()
        messages = read_inbox(unread_only=unread_only, limit=50, recipient=recipient)
        acked = 0
        if mark_read and messages:
            acked = ack_inbox(
                [str(m.get("id")) for m in messages if m.get("id")],
                recipient=recipient,
            )
        return {
            "node_name": cfg.node_name,
            "client_id": _client_id(),
            "count": len(messages),
            "acked": acked,
            "messages": messages,
        }

    if name == "sync_status":
        res = get_sync_status(
            client_id=_client_id(),
            workspace_root=cfg.workspace_root,
        )
        res["node_name"] = cfg.node_name
        res["local_daemon_running"] = is_local_daemon_running(cfg.listen_port)
        return res

    if name == "claim_workspace":
        task = str(args.get("task") or "").strip()
        if not task:
            raise ValueError("task is required.")
        files = args.get("files") if isinstance(args.get("files"), list) else None
        return claim_workspace(
            client=_client_id(),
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

    if name == "release_workspace":
        files = args.get("files") if isinstance(args.get("files"), list) else None
        clear_all = bool(args.get("clear_all", files is None))
        return release_workspace(
            client=_client_id(),
            files=files,
            clear_all=clear_all,
        )

    if name == "publish_handoff":
        summary = str(args.get("summary") or "").strip()
        if not summary:
            raise ValueError("summary is required.")
        return publish_handoff(
            from_client=_client_id(),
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

    if name == "send_local_note":
        subject = redact_sensitive_text(str(args.get("subject") or "").strip())[:160]
        body = redact_sensitive_text(str(args.get("body") or "").strip())
        if not subject or not body:
            raise ValueError("subject and body are required.")
        caller = _client_id()
        default_to = "opencode" if caller == "antigravity" else "antigravity"
        target = str(args.get("to") or default_to).strip().lower()
        entry = append_inbox_message(
            sender=f"local:{caller}",
            to=target,
            kind="local_note",
            subject=subject,
            body=body,
            metadata=get_workspace_state(cfg.workspace_root),
        )
        return {"ok": True, "node_name": cfg.node_name, "message": entry}

    if name == "ask_local_peer":
        prompt = str(args.get("prompt") or "").strip()
        if not prompt:
            raise ValueError("prompt is required.")
        caller = _client_id()
        default_target = "opencode" if caller == "antigravity" else "antigravity"
        target = str(args.get("target") or default_target).strip().lower()
        return ask_local_peer(
            sender=f"local:{caller}",
            target=target,
            prompt=prompt,
            session_id=str(args.get("session_id") or ""),
            fork=bool(args.get("fork", True)),
            model=str(args.get("model") or cfg.default_model or "flash"),
            timeout_s=float(args.get("timeout_s") or 120.0),
            workspace_root=cfg.workspace_root,
        )

    peer_name, peer = cfg.resolve_peer(str(args.get("peer") or ""))
    client = PeerClient(peer.url, peer.token)

    if name == "peer_status":
        res = client.request_json("GET", "/v1/status", timeout_s=8.0)
        res["peer_alias"] = peer_name
        return res

    if name == "ask_peer_agent":
        prompt = str(args.get("prompt") or "").strip()
        if not prompt:
            raise ValueError("prompt is required.")
        model = str(args.get("model") or cfg.default_model or "flash")
        timeout_s = float(args.get("timeout_s") or 120.0)
        include_git = bool(args.get("include_local_git", True))
        git_ctx = get_workspace_state(cfg.workspace_root) if include_git else {}
        payload = {
            "from": _origin(cfg.node_name),
            "prompt": prompt,
            "model": model,
            "timeout_s": timeout_s,
            "git_context": git_ctx,
        }
        res = client.request_json(
            "POST",
            "/v1/ask",
            payload=payload,
            timeout_s=max(15.0, timeout_s + 15.0),
        )
        res["peer_alias"] = peer_name
        return res

    if name == "send_peer_note":
        subject = str(args.get("subject") or "").strip()
        body = str(args.get("body") or "").strip()
        if not subject or not body:
            raise ValueError("subject and body are required.")
        payload = {
            "from": _origin(cfg.node_name),
            "subject": subject,
            "body": body,
            "git_context": get_workspace_state(cfg.workspace_root),
        }
        res = client.request_json("POST", "/v1/message", payload=payload, timeout_s=10.0)
        res["peer_alias"] = peer_name
        return res

    if name == "read_peer_file":
        path = str(args.get("path") or "").strip()
        if not path:
            raise ValueError("path is required.")
        start_line = int(args.get("start_line") or 1)
        end_line = int(args.get("end_line") or (start_line + 149))
        res = client.request_json(
            "POST",
            "/v1/read_file",
            payload={"path": path, "start_line": start_line, "end_line": end_line},
            timeout_s=10.0,
        )
        res["peer_alias"] = peer_name
        return res

    raise KeyError(f"Unknown tool: {name}")


def process_rpc_message(msg: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Process one JSON-RPC 2.0 MCP message and return a response dict (or None)."""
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
                "serverInfo": {
                    "name": "melodify-peer-bridge",
                    "version": __version__,
                },
            },
        }

    if method == "ping":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {}}

    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {"tools": TOOLS}}

    if method == "tools/call":
        tool_name = str(params.get("name") or "")
        arguments = params.get("arguments") if isinstance(params.get("arguments"), dict) else {}
        try:
            data = handle_tool_call(tool_name, arguments)
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {
                    "content": [
                        {"type": "text", "text": json.dumps(data, indent=2, ensure_ascii=False)}
                    ],
                    "isError": False,
                },
            }
        except Exception as exc:
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {
                    "content": [{"type": "text", "text": f"Error: {exc}"}],
                    "isError": True,
                },
            }

    return {
        "jsonrpc": "2.0",
        "id": msg_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }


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
            err_resp = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": f"Parse error: {exc}"},
            }
            sys.stdout.write(json.dumps(err_resp) + "\n")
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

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
    load_config,
    read_inbox,
    save_runtime_from_env,
)
from tools.peer_bridge.peer_daemon import PeerClient, is_local_daemon_running  # noqa: E402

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
            "Read notes or queued questions sent by a remote peer's agent to this PC."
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
            },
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
        messages = read_inbox(unread_only=unread_only, limit=50)
        acked = 0
        if mark_read and messages:
            acked = ack_inbox([str(m.get("id")) for m in messages if m.get("id")])
        return {
            "node_name": cfg.node_name,
            "count": len(messages),
            "acked": acked,
            "messages": messages,
        }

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

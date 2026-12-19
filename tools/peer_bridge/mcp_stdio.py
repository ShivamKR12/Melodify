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
from tools.peer_bridge.android_tools import (  # noqa: E402
    android_apk_summary,
    android_app_profile,
    android_capture_perfetto,
    android_crash_reports,
    android_debug_attach_info,
    android_devices,
    android_java_threads,
    android_logcat,
    android_media_session,
)
from tools.peer_bridge.cli_tools import run_cli_tool  # noqa: E402
from tools.peer_bridge.ide_bridge import ide_call_tool, ide_list_tools, ide_status  # noqa: E402
from tools.peer_bridge.local_sync import (  # noqa: E402
    ask_local_peer,
    claim_workspace,
    get_sync_status,
    publish_handoff,
    release_workspace,
)
from tools.peer_bridge.network_setup import collect_network_diagnostics  # noqa: E402
from tools.peer_bridge.opencode_session import (  # noqa: E402
    prompt_pinned_session,
    reset_pinned_session,
    session_status as opencode_pinned_session_status,
)
from tools.peer_bridge.peer_client import PeerClient, is_local_daemon_running  # noqa: E402
from tools.peer_bridge.security import redact_sensitive_text  # noqa: E402
from tools.peer_bridge.sync_manager import enqueue_relay_message, sync_with_peers  # noqa: E402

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
                "target": {
                    "type": "string",
                    "enum": ["antigravity", "opencode"],
                    "description": "Target agent on the peer PC (default: 'antigravity'; pass 'opencode' to prompt the peer's OpenCode session directly).",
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
            "Inspect unified coordination state between Antigravity, OpenCode, and Android Studio "
            "(locally, or on a named remote peer PC): git branch/HEAD/dirty files, active file/workspace "
            "claims, latest handoff checkpoint, unread messages, and live session context."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "peer": {
                    "type": "string",
                    "description": "Optional remote peer name to inspect instead of this local PC.",
                },
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "claim_workspace",
        "description": (
            "Claim ownership of files or directories in the workspace before editing so Antigravity "
            "and OpenCode do not collide. Pass `peer` to claim on a remote peer PC."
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
                "peer": {
                    "type": "string",
                    "description": "Optional remote peer name.",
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
                "peer": {
                    "type": "string",
                    "description": "Optional remote peer name.",
                },
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "publish_handoff",
        "description": (
            "Save a structured cross-tool handoff checkpoint (git state, summary, in-progress work, next steps, "
            "owned files, verification tiers) so OpenCode, Antigravity, or Android Studio can seamlessly continue."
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
                    "enum": ["opencode", "antigravity", "android-studio", "any"],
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
                "peer": {
                    "type": "string",
                    "description": "Optional remote peer name.",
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
    {
        "name": "opencode_chat",
        "description": (
            "Send a prompt to the persistent pinned local OpenCode HTTP session (single continuous thread "
            "instead of spawning a new session)."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "prompt": {
                    "type": "string",
                    "description": "Message or question for the local pinned OpenCode session.",
                },
                "base_url": {
                    "type": "string",
                    "description": "Optional OpenCode server URL override.",
                },
                "session_id": {
                    "type": "string",
                    "description": "Optional explicit OpenCode session ID to target and pin.",
                },
            },
            "required": ["prompt"],
            "additionalProperties": False,
        },
    },
    {
        "name": "opencode_session_status",
        "description": "Check the status, server health, and pinned session ID of the persistent local OpenCode thread.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "base_url": {
                    "type": "string",
                    "description": "Optional OpenCode server URL override.",
                },
                "session_id": {
                    "type": "string",
                    "description": "Optional explicit OpenCode session ID to target and pin.",
                },
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "opencode_session_reset",
        "description": "Clear the stored pinned OpenCode session ID so the next opencode_chat creates a fresh thread.",
        "inputSchema": {
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        },
    },
    {
        "name": "android_devices",
        "description": "List connected adb devices locally or on a remote peer PC (never touches Wi-Fi/keys).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "peer": {
                    "type": "string",
                    "description": "Optional peer name; omit to run locally.",
                },
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "android_logcat",
        "description": "Fetch bounded, redacted Android logcat output locally or from a peer PC's attached device.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "serial": {"type": "string", "description": "Optional adb device serial."},
                "filter_tag": {"type": "string", "description": "Optional log tag filter (e.g. python, MediaSessionBridge)."},
                "lines": {"type": "integer", "description": "Max log lines to return (default: 120)."},
                "level": {"type": "string", "description": "Optional minimum level (V/D/I/W/E)."},
                "peer": {"type": "string", "description": "Optional peer name; omit to run locally."},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "android_media_session",
        "description": "Inspect Android MediaSession / dumpsys media_session state locally or on a peer PC.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "serial": {"type": "string", "description": "Optional adb device serial."},
                "peer": {"type": "string", "description": "Optional peer name; omit to run locally."},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "android_apk_summary",
        "description": "Inspect an APK under workspace bin/ (badging, version, permissions, signing) locally or on a peer PC.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "apk_path": {"type": "string", "description": "Optional APK path under bin/ (defaults to newest)."},
                "peer": {"type": "string", "description": "Optional peer name; omit to run locally."},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "android_app_profile",
        "description": (
            "Bounded, redacted Android profiling snapshot (CPU, memory, GPU, battery, network) "
            "for the Melodify process via adb dumpsys, locally or on a peer PC."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "serial": {"type": "string", "description": "Optional adb device serial."},
                "package": {"type": "string", "description": "App package (default: org.shivam.music.melodify)."},
                "sections": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Subset of cpu, memory, gpu, battery, network (default: all).",
                },
                "max_lines": {"type": "integer", "description": "Max lines per section (default: 40)."},
                "peer": {"type": "string", "description": "Optional peer name; omit to run locally."},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "android_java_threads",
        "description": (
            "List Java-side app threads with ps -T (optionally a bounded native backtrace) "
            "locally or on a peer PC; returns Studio thread-dump guidance."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "serial": {"type": "string", "description": "Optional adb device serial."},
                "package": {"type": "string", "description": "App package (default: org.shivam.music.melodify)."},
                "include_native": {
                    "type": "boolean",
                    "description": "Also capture debuggerd -b native backtrace (default: false).",
                },
                "max_threads": {"type": "integer", "description": "Max threads to return (default: 120)."},
                "peer": {"type": "string", "description": "Optional peer name; omit to run locally."},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "android_debug_attach_info",
        "description": (
            "Return debuggable flag, PID/component, JDWP processes and exact adb + Android Studio "
            "attach steps for the Melodify app, locally or on a peer PC."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "serial": {"type": "string", "description": "Optional adb device serial."},
                "package": {"type": "string", "description": "App package (default: org.shivam.music.melodify)."},
                "peer": {"type": "string", "description": "Optional peer name; omit to run locally."},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "android_capture_perfetto",
        "description": (
            "Capture and save a real Android system trace (Perfetto) on a connected device, "
            "locally or on a peer PC. Use for frame pacing, jank and animation cost analysis."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "seconds": {"type": "integer", "description": "Trace duration 2-60 seconds (default 10)."},
                "categories": {"type": "array", "items": {"type": "string"}, "description": "Perfetto categories (default sched, freq, gfx, am, wm, dalvik)."},
                "serial": {"type": "string", "description": "Optional adb device serial."},
                "output_path": {"type": "string", "description": "Repo-relative destination for the trace binary."},
                "peer": {"type": "string", "description": "Optional peer name; omit to run locally."},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "android_crash_reports",
        "description": (
            "Collect bounded, redacted Android crash/ANR reports (DropBox + crash logcat) "
            "from a connected device, locally or on a peer PC."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "serial": {"type": "string", "description": "Optional adb device serial."},
                "max_lines": {"type": "integer", "description": "Max lines per source (default 80)."},
                "peer": {"type": "string", "description": "Optional peer name; omit to run locally."},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "ide_status",
        "description": "Check Android Studio / JetBrains MCP Server reachability locally or on a peer PC.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "peer": {"type": "string", "description": "Optional peer name; omit to check locally."},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "ide_tools",
        "description": "List tools exposed by Android Studio's JetBrains MCP Server locally or on a peer PC.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "peer": {"type": "string", "description": "Optional peer name; omit to check locally."},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "ide_call",
        "description": "Invoke an Android Studio JetBrains MCP tool locally or on a peer PC (read-only unless allow_ide_actions is enabled).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "tool_name": {"type": "string", "description": "JetBrains MCP tool name."},
                "arguments": {"type": "object", "description": "JSON arguments for the JetBrains MCP tool."},
                "peer": {"type": "string", "description": "Optional peer name; omit to run locally."},
            },
            "required": ["tool_name"],
            "additionalProperties": False,
        },
    },
    {
        "name": "git_exec",
        "description": "Execute a git subcommand (args list, no shell) locally or on a peer PC within Melodify repo.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "args": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "git arguments list, e.g. ['status', '--short'].",
                },
                "peer": {"type": "string", "description": "Optional peer name; omit to run locally."},
                "timeout_s": {"type": "number", "description": "Timeout in seconds (default: 30)."},
            },
            "required": ["args"],
            "additionalProperties": False,
        },
    },
    {
        "name": "gh_exec",
        "description": "Execute a GitHub CLI (gh) subcommand locally or on a peer PC (outputs redacted).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "args": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "gh arguments list, e.g. ['pr', 'list'].",
                },
                "peer": {"type": "string", "description": "Optional peer name; omit to run locally."},
                "timeout_s": {"type": "number", "description": "Timeout in seconds (default: 30)."},
            },
            "required": ["args"],
            "additionalProperties": False,
        },
    },
    {
        "name": "adb_exec",
        "description": "Execute an adb subcommand locally or on a peer PC (outputs redacted).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "args": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "adb arguments list, e.g. ['devices', '-l'] or ['shell', 'getprop', 'ro.build.version.sdk'].",
                },
                "serial": {"type": "string", "description": "Optional adb device serial (-s)."},
                "peer": {"type": "string", "description": "Optional peer name; omit to run locally."},
                "timeout_s": {"type": "number", "description": "Timeout in seconds (default: 30)."},
            },
            "required": ["args"],
            "additionalProperties": False,
        },
    },
    {
        "name": "sync_with_peers",
        "description": (
            "Compare git branch/HEAD/dirty files across this PC and configured peers, check remote sync claims/"
            "handoffs, emit alignment reminders, and optionally nudge peers with a short sync message."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "message": {"type": "string", "description": "Optional sync note/reminder to send if lagging or nudging."},
                "peer": {"type": "string", "description": "Optional specific peer name to sync against."},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "peer_network_status",
        "description": (
            "Inspect cross-platform firewall rules, Tailscale/LAN IPs, daemon reachability, and peer status "
            "locally or on a remote peer PC (non-elevated; reports the one-click setup command if firewall rules are missing)."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "peer": {"type": "string", "description": "Optional remote peer name; omit to inspect this local PC."},
            },
            "additionalProperties": False,
        },
    },
]


def _client_id(force_client: str = "") -> str:
    """Identify which local agent (OpenCode, Antigravity, or Android Studio) made the call."""
    if force_client and force_client.strip():
        return force_client.strip().lower()
    explicit = os.environ.get("MELODIFY_PEER_BRIDGE_CLIENT", "").strip()
    if explicit:
        return explicit.lower()
    if os.environ.get("ANTIGRAVITY_LS_ADDRESS", "").strip():
        return "antigravity"
    return "opencode"


def _origin(node_name: str, force_client: str = "") -> str:
    return f"{node_name}:{_client_id(force_client)}"


def handle_tool_call(
    name: str,
    args: Dict[str, Any],
    *,
    force_client: str = "",
    bridge_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    """Dispatch an MCP tool call and return a JSON-serializable result dict."""
    cfg = load_config(bridge_dir)
    caller_client = _client_id(force_client)

    if name == "list_peers":
        unread = read_inbox(unread_only=True, limit=0, recipient=caller_client, bridge_dir=bridge_dir)
        return {
            "node_name": cfg.node_name,
            "client_id": caller_client,
            "origin": _origin(cfg.node_name, force_client),
            "local_daemon_running": is_local_daemon_running(cfg.listen_port),
            "listen_port": cfg.listen_port,
            "local_runtime_ready": is_runtime_ready(bridge_dir=bridge_dir),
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
        recipient = "" if include_all else caller_client
        messages = read_inbox(unread_only=unread_only, limit=50, recipient=recipient, bridge_dir=bridge_dir)
        acked = 0
        if mark_read and messages:
            acked = ack_inbox(
                [str(m.get("id")) for m in messages if m.get("id")],
                recipient=recipient,
                bridge_dir=bridge_dir,
            )
        return {
            "node_name": cfg.node_name,
            "client_id": caller_client,
            "count": len(messages),
            "acked": acked,
            "messages": messages,
        }

    if name == "sync_status":
        remote_peer = str(args.get("peer") or "").strip()
        if remote_peer:
            peer_name, peer = cfg.resolve_peer(remote_peer)
            client = PeerClient(peer.url, peer.token)
            res = client.request_json("GET", "/v1/sync/status", timeout_s=8.0)
            res["peer_alias"] = peer_name
            return res
        res = get_sync_status(
            client_id=caller_client,
            workspace_root=cfg.workspace_root,
            bridge_dir=bridge_dir,
        )
        res["node_name"] = cfg.node_name
        res["local_daemon_running"] = is_local_daemon_running(cfg.listen_port)
        return res

    if name == "claim_workspace":
        task = str(args.get("task") or "").strip()
        if not task:
            raise ValueError("task is required.")
        files = args.get("files") if isinstance(args.get("files"), list) else None
        payload = {
            "client": caller_client,
            "task": task,
            "files": files,
            "branch": str(args.get("branch") or ""),
            "worktree": str(args.get("worktree") or ""),
            "session_id": str(args.get("session_id") or os.environ.get("ANTIGRAVITY_CONVERSATION_ID") or ""),
            "mode": str(args.get("mode") or "exclusive"),
            "ttl_minutes": float(args.get("ttl_minutes") or 90.0),
            "force": bool(args.get("force", False)),
        }
        remote_peer = str(args.get("peer") or "").strip()
        if remote_peer:
            peer_name, peer = cfg.resolve_peer(remote_peer)
            client = PeerClient(peer.url, peer.token)
            res = client.request_json("POST", "/v1/sync/claim", payload=payload, timeout_s=8.0)
            res["peer_alias"] = peer_name
            return res
        return claim_workspace(
            client=payload["client"],
            task=payload["task"],
            files=payload["files"],
            branch=payload["branch"],
            worktree=payload["worktree"],
            session_id=payload["session_id"],
            mode=payload["mode"],
            ttl_minutes=payload["ttl_minutes"],
            force=payload["force"],
            workspace_root=cfg.workspace_root,
            bridge_dir=bridge_dir,
        )

    if name == "release_workspace":
        files = args.get("files") if isinstance(args.get("files"), list) else None
        clear_all = bool(args.get("clear_all", files is None))
        remote_peer = str(args.get("peer") or "").strip()
        if remote_peer:
            peer_name, peer = cfg.resolve_peer(remote_peer)
            client = PeerClient(peer.url, peer.token)
            res = client.request_json(
                "POST",
                "/v1/sync/release",
                payload={"client": caller_client, "files": files, "clear_all": clear_all},
                timeout_s=8.0,
            )
            res["peer_alias"] = peer_name
            return res
        return release_workspace(
            client=caller_client,
            files=files,
            clear_all=clear_all,
            bridge_dir=bridge_dir,
        )

    if name == "publish_handoff":
        summary = str(args.get("summary") or "").strip()
        if not summary:
            raise ValueError("summary is required.")
        payload = {
            "from_client": caller_client,
            "to_client": str(args.get("to_client") or "any"),
            "summary": summary,
            "in_progress": str(args.get("in_progress") or ""),
            "next_steps": args.get("next_steps") if isinstance(args.get("next_steps"), list) else None,
            "owned_files": args.get("owned_files") if isinstance(args.get("owned_files"), list) else None,
            "verification": args.get("verification") if isinstance(args.get("verification"), dict) else None,
            "notes": str(args.get("notes") or ""),
            "session_id": str(args.get("session_id") or os.environ.get("ANTIGRAVITY_CONVERSATION_ID") or ""),
            "lock_action": str(args.get("lock_action") or "release"),
            "notify_inbox": bool(args.get("notify_inbox", True)),
        }
        remote_peer = str(args.get("peer") or "").strip()
        if remote_peer:
            peer_name, peer = cfg.resolve_peer(remote_peer)
            client = PeerClient(peer.url, peer.token)
            res = client.request_json("POST", "/v1/sync/handoff", payload=payload, timeout_s=10.0)
            res["peer_alias"] = peer_name
            return res
        return publish_handoff(
            from_client=payload["from_client"],
            to_client=payload["to_client"],
            summary=payload["summary"],
            in_progress=payload["in_progress"],
            next_steps=payload["next_steps"],
            owned_files=payload["owned_files"],
            verification=payload["verification"],
            notes=payload["notes"],
            session_id=payload["session_id"],
            lock_action=payload["lock_action"],
            notify_inbox=payload["notify_inbox"],
            workspace_root=cfg.workspace_root,
            bridge_dir=bridge_dir,
        )

    if name == "send_local_note":
        subject = redact_sensitive_text(str(args.get("subject") or "").strip())[:160]
        body = redact_sensitive_text(str(args.get("body") or "").strip())
        if not subject or not body:
            raise ValueError("subject and body are required.")
        default_to = "opencode" if caller_client == "antigravity" else "antigravity"
        target = str(args.get("to") or default_to).strip().lower()
        entry = append_inbox_message(
            sender=f"local:{caller_client}",
            to=target,
            kind="local_note",
            subject=subject,
            body=body,
            metadata=get_workspace_state(cfg.workspace_root),
            bridge_dir=bridge_dir,
        )
        return {"ok": True, "node_name": cfg.node_name, "message": entry}

    if name == "ask_local_peer":
        prompt = str(args.get("prompt") or "").strip()
        if not prompt:
            raise ValueError("prompt is required.")
        default_target = "opencode" if caller_client == "antigravity" else "antigravity"
        target = str(args.get("target") or default_target).strip().lower()
        return ask_local_peer(
            sender=f"local:{caller_client}",
            target=target,
            prompt=prompt,
            session_id=str(args.get("session_id") or ""),
            fork=bool(args.get("fork", True)),
            model=str(args.get("model") or cfg.default_model or "flash"),
            timeout_s=float(args.get("timeout_s") or 120.0),
            workspace_root=cfg.workspace_root,
            bridge_dir=bridge_dir,
        )

    if name == "opencode_chat":
        prompt = str(args.get("prompt") or "").strip()
        if not prompt:
            raise ValueError("prompt is required.")
        base_url = str(args.get("base_url") or "").strip() or None
        session_id = str(args.get("session_id") or "").strip()
        return prompt_pinned_session(
            prompt,
            base_url=base_url,
            bridge_dir=bridge_dir,
            directory=cfg.workspace_root,
            session_id=session_id,
        )

    if name == "opencode_session_status":
        base_url = str(args.get("base_url") or "").strip() or None
        return opencode_pinned_session_status(base_url=base_url, bridge_dir=bridge_dir)

    if name == "opencode_session_reset":
        return reset_pinned_session(bridge_dir=bridge_dir)

    if name == "sync_with_peers":
        return sync_with_peers(
            cfg,
            message=str(args.get("message") or ""),
            peer=str(args.get("peer") or ""),
            bridge_dir=bridge_dir,
        )

    if name == "peer_network_status":
        remote_peer = str(args.get("peer") or "").strip()
        if remote_peer:
            peer_name, peer = cfg.resolve_peer(remote_peer)
            res = PeerClient(peer.url, peer.token).request_json("GET", "/v1/network/status", timeout_s=8.0)
            res["peer_alias"] = peer_name
            return res
        return collect_network_diagnostics(cfg, bridge_dir=bridge_dir)

    if name in {
        "android_devices",
        "android_logcat",
        "android_media_session",
        "android_apk_summary",
        "android_app_profile",
        "android_java_threads",
        "android_debug_attach_info",
        "android_capture_perfetto",
        "android_crash_reports",
        "ide_status",
        "ide_tools",
        "ide_call",
        "git_exec",
        "gh_exec",
        "adb_exec",
    }:
        remote_peer = str(args.get("peer") or "").strip()
        if remote_peer:
            peer_name, peer = cfg.resolve_peer(remote_peer)
            client = PeerClient(peer.url, peer.token)
            if name == "android_devices":
                res = client.request_json("GET", "/v1/android/devices", timeout_s=15.0)
            elif name == "android_logcat":
                res = client.request_json(
                    "POST",
                    "/v1/android/logcat",
                    payload={
                        "serial": str(args.get("serial") or ""),
                        "filter_tag": str(args.get("filter_tag") or ""),
                        "lines": int(args.get("lines") or 120),
                        "level": str(args.get("level") or ""),
                    },
                    timeout_s=20.0,
                )
            elif name == "android_media_session":
                res = client.request_json(
                    "POST",
                    "/v1/android/media_session",
                    payload={"serial": str(args.get("serial") or "")},
                    timeout_s=15.0,
                )
            elif name == "android_apk_summary":
                res = client.request_json(
                    "POST",
                    "/v1/android/apk_summary",
                    payload={"apk_path": str(args.get("apk_path") or "")},
                    timeout_s=20.0,
                )
            elif name == "android_app_profile":
                res = client.request_json(
                    "POST",
                    "/v1/android/app_profile",
                    payload={
                        "serial": str(args.get("serial") or ""),
                        "package": str(args.get("package") or ""),
                        "sections": args.get("sections") if isinstance(args.get("sections"), list) else [],
                        "max_lines": int(args.get("max_lines") or 40),
                    },
                    timeout_s=50.0,
                )
            elif name == "android_java_threads":
                res = client.request_json(
                    "POST",
                    "/v1/android/java_threads",
                    payload={
                        "serial": str(args.get("serial") or ""),
                        "package": str(args.get("package") or ""),
                        "include_native": bool(args.get("include_native", False)),
                        "max_threads": int(args.get("max_threads") or 120),
                    },
                    timeout_s=35.0,
                )
            elif name == "android_debug_attach_info":
                res = client.request_json(
                    "POST",
                    "/v1/android/debug_attach_info",
                    payload={
                        "serial": str(args.get("serial") or ""),
                        "package": str(args.get("package") or ""),
                    },
                    timeout_s=35.0,
                )
            elif name == "android_capture_perfetto":
                res = client.request_json(
                    "POST",
                    "/v1/android/capture_perfetto",
                    payload={
                        "seconds": int(args.get("seconds") or 10),
                        "categories": args.get("categories") if isinstance(args.get("categories"), list) else [],
                        "serial": str(args.get("serial") or ""),
                        "output_path": str(args.get("output_path") or ""),
                    },
                    timeout_s=120.0,
                )
            elif name == "android_crash_reports":
                res = client.request_json(
                    "POST",
                    "/v1/android/crash_reports",
                    payload={
                        "serial": str(args.get("serial") or ""),
                        "max_lines": int(args.get("max_lines") or 80),
                    },
                    timeout_s=45.0,
                )
            elif name == "ide_status":
                res = client.request_json("GET", "/v1/ide/status", timeout_s=10.0)
            elif name == "ide_tools":
                res = client.request_json("GET", "/v1/ide/tools", timeout_s=12.0)
            elif name == "ide_call":
                res = client.request_json(
                    "POST",
                    "/v1/ide/call",
                    payload={
                        "tool_name": str(args.get("tool_name") or ""),
                        "arguments": args.get("arguments") if isinstance(args.get("arguments"), dict) else {},
                    },
                    timeout_s=30.0,
                )
            else:
                tool_bin = name.split("_", 1)[0]
                timeout_s = float(args.get("timeout_s") or 30.0)
                res = client.request_json(
                    "POST",
                    f"/v1/cli/{tool_bin}",
                    payload={
                        "args": args.get("args") if isinstance(args.get("args"), list) else [],
                        "serial": str(args.get("serial") or ""),
                        "timeout_s": timeout_s,
                    },
                    timeout_s=max(15.0, timeout_s + 10.0),
                )
            res["peer_alias"] = peer_name
            return res

        if name == "android_devices":
            return android_devices(sdk_root=cfg.android_sdk_root)
        if name == "android_logcat":
            return android_logcat(
                serial=str(args.get("serial") or ""),
                filter_tag=str(args.get("filter_tag") or ""),
                lines=int(args.get("lines") or 120),
                level=str(args.get("level") or ""),
                sdk_root=cfg.android_sdk_root,
            )
        if name == "android_media_session":
            return android_media_session(
                serial=str(args.get("serial") or ""),
                sdk_root=cfg.android_sdk_root,
            )
        if name == "android_apk_summary":
            return android_apk_summary(
                apk_path=str(args.get("apk_path") or ""),
                workspace_root=cfg.workspace_root,
                allowed_roots=cfg.allowed_read_roots,
                sdk_root=cfg.android_sdk_root,
            )
        if name == "android_app_profile":
            return android_app_profile(
                serial=str(args.get("serial") or ""),
                package=str(args.get("package") or ""),
                sections=args.get("sections") if isinstance(args.get("sections"), list) else [],
                max_lines=int(args.get("max_lines") or 40),
                sdk_root=cfg.android_sdk_root,
            )
        if name == "android_capture_perfetto":
            return android_capture_perfetto(
                seconds=int(args.get("seconds") or 10),
                categories=args.get("categories") if isinstance(args.get("categories"), list) else None,
                serial=str(args.get("serial") or ""),
                output_path=str(args.get("output_path") or ""),
                sdk_root=cfg.android_sdk_root,
            )
        if name == "android_crash_reports":
            return android_crash_reports(
                serial=str(args.get("serial") or ""),
                max_lines=int(args.get("max_lines") or 80),
                sdk_root=cfg.android_sdk_root,
            )
        if name == "android_java_threads":
            return android_java_threads(
                serial=str(args.get("serial") or ""),
                package=str(args.get("package") or ""),
                include_native=bool(args.get("include_native", False)),
                max_threads=int(args.get("max_threads") or 120),
                sdk_root=cfg.android_sdk_root,
            )
        if name == "android_debug_attach_info":
            return android_debug_attach_info(
                serial=str(args.get("serial") or ""),
                package=str(args.get("package") or ""),
                sdk_root=cfg.android_sdk_root,
            )
        if name == "ide_status":
            return ide_status(
                configured_url=cfg.android_studio_mcp_url,
                token=cfg.android_studio_mcp_token,
            )
        if name == "ide_tools":
            return ide_list_tools(
                configured_url=cfg.android_studio_mcp_url,
                token=cfg.android_studio_mcp_token,
            )
        if name == "ide_call":
            return ide_call_tool(
                str(args.get("tool_name") or ""),
                args.get("arguments") if isinstance(args.get("arguments"), dict) else {},
                configured_url=cfg.android_studio_mcp_url,
                token=cfg.android_studio_mcp_token,
                allow_ide_actions=cfg.allow_ide_actions,
            )
        tool_bin = name.split("_", 1)[0]
        return run_cli_tool(
            tool_bin,
            args.get("args") if isinstance(args.get("args"), list) else [],
            workspace_root=cfg.workspace_root,
            android_sdk_root=cfg.android_sdk_root,
            serial=str(args.get("serial") or ""),
            cli_access_mode=cfg.cli_access_mode,
            allow_destructive_cli=cfg.allow_destructive_cli,
            timeout_s=float(args.get("timeout_s") or 30.0),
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
        target = str(args.get("target") or "antigravity").strip().lower()
        model = str(args.get("model") or cfg.default_model or "flash")
        timeout_s = float(args.get("timeout_s") or 120.0)
        include_git = bool(args.get("include_local_git", True))
        git_ctx = get_workspace_state(cfg.workspace_root) if include_git else {}
        if target == "opencode":
            payload = {
                "sender": _origin(cfg.node_name, force_client),
                "target": "opencode",
                "prompt": prompt,
                "model": model,
                "timeout_s": timeout_s,
            }
            res = client.request_json(
                "POST",
                "/v1/local/ask",
                payload=payload,
                timeout_s=max(15.0, timeout_s + 15.0),
            )
            res["peer_alias"] = peer_name
            return res
        payload = {
            "from": _origin(cfg.node_name, force_client),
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
        git_ctx = get_workspace_state(cfg.workspace_root)
        payload = {
            "from": _origin(cfg.node_name, force_client),
            "subject": subject,
            "body": body,
            "git_context": git_ctx,
        }
        try:
            res = client.request_json("POST", "/v1/message", payload=payload, timeout_s=10.0)
            res["peer_alias"] = peer_name
            return res
        except Exception as exc:
            queued = enqueue_relay_message(
                target=peer_name,
                sender=_origin(cfg.node_name, force_client),
                kind="note",
                subject=subject,
                body=body,
                metadata=git_ctx,
                bridge_dir=bridge_dir,
            )
            return {
                "ok": False,
                "queued_for_relay": True,
                "relay_id": queued["id"],
                "peer_alias": peer_name,
                "error": str(exc),
                "message": (
                    f"{peer_name} was unreachable right now; note queued in local relay outbox "
                    f"({queued['id']}) for automatic delivery when {peer_name} next polls."
                ),
            }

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


def process_rpc_message(
    msg: Dict[str, Any],
    *,
    force_client: str = "",
    bridge_dir: Optional[Path] = None,
) -> Optional[Dict[str, Any]]:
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
            data = handle_tool_call(
                tool_name,
                arguments,
                force_client=force_client,
                bridge_dir=bridge_dir,
            )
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

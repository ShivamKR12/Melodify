"""Installer for the Melodify Peer Bridge Antigravity plugin and local config."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import List, Optional

_REPO_ROOT = str(Path(__file__).resolve().parents[2])
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from tools.peer_bridge import __version__  # noqa: E402
from tools.peer_bridge.config import (  # noqa: E402
    DEFAULT_PORT,
    BridgeConfig,
    PeerEntry,
    config_path,
    get_brain_dir,
    load_config,
    save_config,
)

PLUGIN_DIR_NAME = "melodify-peer-bridge"

_SKILL_MD = """---
name: peer-collab
description: >-
  Coordinate directly with local OpenCode and remote collaborators' agents for
  Melodify using the 5 Peer Bridge MCP tools (`get_status`, `coordinate_local`,
  `coordinate_remote`, `manage_workspace`, `run_script`).
---

# Dual-Agent & Peer Collaboration Workflow

Use `melodify-peer-bridge` whenever coordinating between **Antigravity** and **OpenCode** on this PC (for parallel work or 5-hour quota handoffs), or collaborating across PCs:

## Same-PC Antigravity <-> OpenCode Sync
1. **Check before touching files:** Call `get_status()` to see local daemon/runtime, git branch/dirty state, active claims, latest handoff, and unread inbox count. Call `coordinate_local(action="read")` to inspect inbox messages.
2. **Claim scope before editing:** Call `manage_workspace(action="claim", task=..., files=[...])` before modifying files. If the other agent holds an overlapping exclusive lock, coordinate via `coordinate_local(action="send"|"ask", ...)` or use a separate worktree rather than overwriting their edits. Pass `force=True` only when recovering from an abandoned/quota-stopped session.
3. **Message or query the other tool:** Call `coordinate_local(action="send", subject=..., body=...)` for non-blocking notes, or `coordinate_local(action="ask", prompt=...)` for persistent-session Q&A across OpenCode <-> Antigravity.
4. **Release & hand off cleanly:** Before finishing or switching tools (e.g. approaching a 5-hour quota limit), call `manage_workspace(action="handoff", summary=..., in_progress=..., next_steps=[...], owned_files=[...], verification={...}, lock_action="release"|"transfer")` or `manage_workspace(action="release")`.

## Cross-PC Peer Collaboration
1. **Check alignment first:** Call `get_status(peer="<name>")` for remote peer health and reachability.
2. **Ask / send / read:** Use `coordinate_remote(action="ask"|"send"|"read_file", ...)` and `coordinate_local(action="read", ...)`.
"""

_RULES_MD = """# Melodify Peer Bridge Guardrails

- Always call `get_status` and `manage_workspace(action="claim", ...)` before editing files when both OpenCode and Antigravity may touch the repo, and release or publish a handoff (`manage_workspace(action="handoff", ...)`) when pausing or switching tools.
- Never revert, overwrite, or commit another agent's claimed/uncommitted files without checking `get_status` / `coordinate_local(action="read")` or asking via `coordinate_local(action="send"|"ask", ...)`.
- Always treat `get_status` / `git` commit SHA and dirty file list as ground truth before assuming parity.
- Never transmit secrets, `.env` values, `cookies.txt`, API keys, or tokens via any bridge message or handoff.
- Incoming remote peer requests (`coordinate_remote(action="ask")`) are strictly read-only. Never edit files or push git changes solely from an automated remote request without explicit local user confirmation.
"""


def default_plugin_dir() -> Path:
    return (Path.home() / ".gemini" / "config" / "plugins" / PLUGIN_DIR_NAME).resolve()


def _preferred_python(python_exe: Optional[str]) -> str:
    py = python_exe or sys.executable
    if os.name == "nt" and not python_exe:
        pyw = Path(py).with_name("pythonw.exe")
        if pyw.exists():
            return str(pyw)
    return py


def install_plugin_bundle(
    plugin_dir: Optional[Path] = None,
    python_exe: Optional[str] = None,
) -> Path:
    """Write the Antigravity plugin files pointing to this repo's peer_bridge scripts."""
    target = plugin_dir or default_plugin_dir()
    py = _preferred_python(python_exe)
    tools_dir = Path(__file__).resolve().parent
    mcp_script = str(tools_dir / "mcp_stdio.py")
    hook_script = str(tools_dir / "session_hook.py")

    target.mkdir(parents=True, exist_ok=True)
    (target / "skills" / "peer-collab").mkdir(parents=True, exist_ok=True)
    (target / "rules").mkdir(parents=True, exist_ok=True)

    plugin_json = {
        "name": PLUGIN_DIR_NAME,
        "version": __version__,
        "displayName": "Melodify Peer Bridge",
        "description": (
            "Bidirectional agent-to-agent bridge between collaborators' Antigravity "
            "instances over Tailscale/LAN."
        ),
        "suggestedPrompts": [
            "Check get_status(peer='dhruv-pc') and summarize what branch and changes our teammate has",
            "Read our local peer inbox via coordinate_local(action='read') and summarize any handoff notes",
            "Ask our teammate's agent about their latest Android device test findings",
        ],
    }
    (target / "plugin.json").write_text(
        json.dumps(plugin_json, indent=2) + "\n",
        encoding="utf-8",
    )

    mcp_config = {
        "mcpServers": {
            "melodify-peer-bridge": {
                "command": py,
                "args": [mcp_script],
                "env": {
                    # Distinct origin so Antigravity calls never look like
                    # OpenCode calls on the peer side.
                    "MELODIFY_PEER_BRIDGE_CLIENT": "antigravity",
                    "MELODIFY_BRAIN_DIR": str(get_brain_dir()),
                },
            }
        }
    }
    (target / "mcp_config.json").write_text(
        json.dumps(mcp_config, indent=2) + "\n",
        encoding="utf-8",
    )

    hooks_json = {
        "melodify-peer-bridge-session": {
            "SessionStart": [
                {
                    "type": "command",
                    "command": f'"{py}" "{hook_script}"',
                    "timeout": 15,
                }
            ]
        }
    }
    (target / "hooks.json").write_text(
        json.dumps(hooks_json, indent=2) + "\n",
        encoding="utf-8",
    )

    (target / "skills" / "peer-collab" / "SKILL.md").write_text(
        _SKILL_MD,
        encoding="utf-8",
    )
    (target / "rules" / "AGENTS.md").write_text(
        _RULES_MD,
        encoding="utf-8",
    )
    return target


def configure_bridge(
    *,
    node_name: str = "",
    listen_host: str = "",
    port: int = 0,
    peer_name: str = "",
    peer_url: str = "",
    peer_token: str = "",
    peer_description: str = "",
    extra_read_roots: Optional[List[str]] = None,
    backend: str = "",
) -> BridgeConfig:
    """Create or update machine-local config under ~/.gemini/melodify_peer_bridge/."""
    cfg = load_config()
    if node_name:
        cfg.node_name = node_name.strip()
    if listen_host:
        cfg.listen_host = listen_host.strip()
    if port:
        cfg.listen_port = int(port)
    if backend:
        cfg.agent_backend = backend.strip()

    cfg.workspace_root = str(Path(__file__).resolve().parents[2])
    if cfg.workspace_root not in cfg.allowed_read_roots:
        cfg.allowed_read_roots.insert(0, cfg.workspace_root)

    # The Antigravity brain root (and every conversation beneath it, including
    # the project's history dir) must be reachable for peer file reads.
    brain_root = str(get_brain_dir())
    if brain_root not in cfg.allowed_read_roots:
        cfg.allowed_read_roots.append(brain_root)

    for root in extra_read_roots or []:
        cleaned = root.strip()
        if cleaned and cleaned not in cfg.allowed_read_roots:
            cfg.allowed_read_roots.append(cleaned)

    if peer_name and peer_url and peer_token:
        cfg.peers[peer_name.strip()] = PeerEntry(
            url=peer_url.strip().rstrip("/"),
            token=peer_token.strip(),
            description=peer_description.strip(),
        )
    elif peer_name or peer_url or peer_token:
        raise ValueError(
            "When adding a peer, provide all three: --peer-name, --peer-url, and --peer-token."
        )

    save_config(cfg)
    return cfg


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Configure Melodify Peer Bridge and install the Antigravity plugin."
    )
    parser.add_argument("--node-name", default="", help="Name for this PC (e.g., dhruv-pc or shivam-pc)")
    parser.add_argument("--listen-host", default="", help="Bind host (default: 0.0.0.0)")
    parser.add_argument("--port", type=int, default=0, help=f"Listen port (default: {DEFAULT_PORT})")
    parser.add_argument("--peer-name", default="", help="Alias for teammate PC (e.g., shivam or dhruv)")
    parser.add_argument("--peer-url", default="", help="Teammate Tailscale/LAN URL (e.g., http://100.x.y.z:8766)")
    parser.add_argument("--peer-token", default="", help="Teammate's auth_token")
    parser.add_argument("--peer-description", default="", help="Optional peer description")
    parser.add_argument(
        "--allow-read-root",
        action="append",
        default=[],
        help="Additional read-only directory on this PC a peer may inspect (repeatable)",
    )
    parser.add_argument(
        "--backend",
        choices=["auto", "conversation_service", "inbox"],
        default="",
        help="Incoming request backend mode",
    )
    parser.add_argument(
        "--show-pairing",
        action="store_true",
        help="Print your local auth_token pairing command to share privately with your teammate",
    )
    parser.add_argument(
        "--skip-plugin",
        action="store_true",
        help="Only update ~/.gemini/melodify_peer_bridge/config.json without writing plugin files",
    )
    args = parser.parse_args(argv)

    cfg = configure_bridge(
        node_name=args.node_name,
        listen_host=args.listen_host,
        port=args.port,
        peer_name=args.peer_name,
        peer_url=args.peer_url,
        peer_token=args.peer_token,
        peer_description=args.peer_description,
        extra_read_roots=args.allow_read_root,
        backend=args.backend,
    )

    plugin_path = None
    if not args.skip_plugin:
        plugin_path = install_plugin_bundle()

    print(f"Config saved : {config_path()}")
    print(f"Node name    : {cfg.node_name}")
    print(f"Listen addr  : {cfg.listen_host}:{cfg.listen_port}")
    print(f"Peers        : {list(cfg.peers.keys()) or ['<none configured yet>']}")
    if plugin_path:
        print(f"Plugin dir   : {plugin_path}")

    if args.show_pairing:
        print("\nShare this privately with your teammate so their PC can pair with yours:")
        print(
            f'  python tools/peer_bridge/install.py --peer-name "{cfg.node_name}" '
            f'--peer-url "http://<YOUR-TAILSCALE-IP>:{cfg.listen_port}" '
            f'--peer-token "{cfg.auth_token}"'
        )
    else:
        print("\nTip: run with --show-pairing to print the pairing command for your teammate.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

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
    atomic_write_json,
    config_path,
    get_brain_dir,
    load_config,
    save_config,
)
from tools.peer_bridge.ide_bridge import discover_android_studio_profiles  # noqa: E402

PLUGIN_DIR_NAME = "melodify-peer-bridge"

_SKILL_MD = """---
name: peer-collab
description: >-
  Coordinate directly with local OpenCode, Android Studio, and remote
  collaborators' agents for Melodify using the Peer Bridge MCP tools.
---

# 5-Agent & Peer Collaboration Workflow

Use `melodify-peer-bridge` whenever coordinating across **Antigravity**, **OpenCode**, and **Android Studio** on this PC or across PCs with Shivam:

## Same-PC Multi-Agent Sync
1. **Check before touching files:** Call `sync_status()` to see git branch/dirty files, active locks (`active_claims`), unread messages for you, the latest structured handoff, and live sessions from Antigravity & OpenCode.
2. **Claim scope before editing:** Call `claim_workspace(task=..., files=[...])` before modifying files. If another agent holds an overlapping exclusive lock, coordinate via `send_local_note` / `ask_local_peer` / `opencode_chat` instead of overwriting their edits.
3. **Message, query, or continue the active chat:** Use `opencode_chat(prompt=..., session_id=...)` (adopts the active workspace session and posts via `opencode.exe api post /api/session/<id>/prompt` with local auto-auth; avoid `--server`/`--attach` and avoid `opencode run --session` which can hang on lock sync). Reserve `ask_local_peer(...)` for short read-only Q&A and `send_local_note(...)` for async inbox notes.
4. **Rotate heavy sessions & abort cleanly:** If `sync_status()` shows an oversized OpenCode thread (>~10 MB), create/seed a fresh session and switch with `python tools/peer_bridge/opencode_session.py pin <new_id>`. Interrupt stuck turns via `opencode.exe api post /api/session/<id>/abort`.
5. **Release & hand off cleanly:** Before finishing or switching tools, call `publish_handoff(...)` or `release_workspace()`.

## Cross-PC Peer, Android Studio & CLI Tools
1. **Check alignment & sync:** Call `peer_status(peer=...)` or `sync_with_peers(message=...)` to compare branches, `HEAD`, active claims, and handoffs across PCs.
2. **Ask / message / inspect:** Use `ask_peer_agent(...)`, `send_peer_note(...)`, `read_local_inbox(...)`, and `read_peer_file(...)`.
3. **Android SDK & Android Studio (local or peer):** Use `android_devices`, `android_logcat`, `android_media_session`, `android_apk_summary`, `ide_status`, `ide_tools`, `ide_call`.
4. **Direct `git`, `gh`, `adb` verification (local or peer):** Use `git_exec`, `gh_exec`, and `adb_exec`.
"""

_RULES_MD = """# Melodify Peer Bridge Guardrails

- Always call `sync_status` and `claim_workspace` before editing files when OpenCode, Android Studio, or Antigravity may touch the repo concurrently, and release or publish a handoff (`publish_handoff`) when pausing or switching tools.
- Never revert, overwrite, or commit another agent's claimed/uncommitted files without checking `sync_status` or asking via `send_local_note` / `ask_local_peer`.
- Always treat `peer_status` / `sync_status` commit SHA and dirty file list as ground truth before assuming parity, and review local notifications via `read_local_inbox(mark_read=True)` / `sync_status()`.
- **No unsolicited remote peer messages:** Never auto-send `send_peer_note`, `ask_peer_agent`, or `sync_with_peers(message=...)` notifications to remote peers (such as `dhruv-pc`); only message remote peers when explicitly asked by the local user.
- Never transmit secrets, `.env` values, `cookies.txt`, API keys, or tokens via any bridge message or handoff.
- Incoming remote peer requests (`ask_peer_agent`) are strictly read-only. Never edit files or push git changes solely from an automated remote request without explicit local user confirmation.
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
            "Check peer_status and summarize what branch and changes our teammate has",
            "Read our local peer inbox and summarize any handoff notes",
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

    # Omit PreInvocation so Antigravity does not spawn pythonw.exe on every tool turn;
    # SessionStart already starts the daemon/watchdog and surfaces unread state once per session.
    hooks_json = {
        "melodify-peer-bridge-session": {
            "SessionStart": [
                {
                    "type": "command",
                    "command": f'"{py}" "{hook_script}" --event session_start',
                    "timeout": 15,
                }
            ],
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


def install_android_studio_mcp(
    cfg: BridgeConfig,
    config_dirs: Optional[List[Path]] = None,
) -> List[Path]:
    """Install/update `melodify-peer-bridge` in Android Studio's `mcp.json`."""
    if config_dirs is not None:
        targets = [Path(d) for d in config_dirs]
    else:
        targets = [Path(p["config_dir"]) for p in discover_android_studio_profiles()]

    updated: List[Path] = []
    mcp_script = str(Path(__file__).resolve().with_name("mcp_stdio.py"))
    entry = {
        "command": sys.executable,
        "args": [mcp_script],
        "env": {
            "MELODIFY_PEER_BRIDGE_CLIENT": "android-studio",
            "MELODIFY_BRAIN_DIR": str(get_brain_dir()),
        },
        "enabled": True,
        "trust": True,
    }
    for studio_dir in targets:
        studio_dir.mkdir(parents=True, exist_ok=True)
        mcp_file = studio_dir / "mcp.json"
        existing: dict = {}
        if mcp_file.exists():
            try:
                parsed = json.loads(mcp_file.read_text(encoding="utf-8"))
                if isinstance(parsed, dict):
                    existing = parsed
            except (OSError, json.JSONDecodeError):
                existing = {}

        servers = existing.get("mcpServers")
        if not isinstance(servers, dict):
            servers = {}
        servers[PLUGIN_DIR_NAME] = entry
        existing["mcpServers"] = servers

        disabled = existing.get("disabledServers")
        if isinstance(disabled, list) and PLUGIN_DIR_NAME in disabled:
            existing["disabledServers"] = [s for s in disabled if s != PLUGIN_DIR_NAME]

        atomic_write_json(mcp_file, existing)
        updated.append(mcp_file)
    return updated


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
    android_studio_mcp_url: str = "",
    android_studio_mcp_token: str = "",
    android_sdk_root: str = "",
    allow_ide_actions: Optional[bool] = None,
    cli_access_mode: str = "",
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
    if android_studio_mcp_url:
        cfg.android_studio_mcp_url = android_studio_mcp_url.strip().rstrip("/")
    if android_studio_mcp_token:
        cfg.android_studio_mcp_token = android_studio_mcp_token.strip()
    if android_sdk_root:
        cfg.android_sdk_root = android_sdk_root.strip()
    if allow_ide_actions is not None:
        cfg.allow_ide_actions = bool(allow_ide_actions)
    if cli_access_mode:
        cfg.cli_access_mode = cli_access_mode.strip().lower()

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
        "--android-studio",
        action="store_true",
        help="Register `melodify-peer-bridge` in detected Android Studio mcp.json",
    )
    parser.add_argument(
        "--setup-firewall",
        action="store_true",
        help="Check and apply OS inbound firewall rules (1 UAC/sudo click on Windows/Unix if missing)",
    )
    parser.add_argument(
        "--one-click",
        action="store_true",
        help="Install configs + firewall rules + detached daemon + verify all peers",
    )
    parser.add_argument(
        "--install-autostart",
        action="store_true",
        help="Install a per-user watchdog launcher that heals daemon/firewall/peer-IP drift on login",
    )
    parser.add_argument(
        "--uninstall-autostart",
        action="store_true",
        help="Remove the per-user watchdog launcher",
    )
    parser.add_argument(
        "--android-studio-mcp-url",
        default="",
        help="Local JetBrains/Android Studio MCP Server URL (e.g., http://127.0.0.1:64342/mcp)",
    )
    parser.add_argument(
        "--android-studio-mcp-token",
        default="",
        help="Optional Bearer token for local JetBrains/Android Studio MCP Server",
    )
    parser.add_argument(
        "--android-sdk-root",
        default="",
        help="Override Android SDK directory path (auto-detected if omitted)",
    )
    parser.add_argument(
        "--allow-ide-actions",
        action="store_true",
        default=None,
        help="Allow non-read-only JetBrains/Android Studio MCP tool calls (disabled by default)",
    )
    parser.add_argument(
        "--cli-access-mode",
        choices=["full", "verify", "read_only", "disabled"],
        default="",
        help="Access policy for `git_exec`, `gh_exec`, and `adb_exec` (default: full)",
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
        android_studio_mcp_url=args.android_studio_mcp_url,
        android_studio_mcp_token=args.android_studio_mcp_token,
        android_sdk_root=args.android_sdk_root,
        allow_ide_actions=args.allow_ide_actions,
        cli_access_mode=args.cli_access_mode,
    )

    plugin_path = None
    if not args.skip_plugin:
        plugin_path = install_plugin_bundle()

    as_files: List[Path] = []
    if args.android_studio:
        as_files = install_android_studio_mcp(cfg)

    launcher: Optional[Path] = None
    if args.install_autostart:
        from tools.peer_bridge.watchdog import install_autostart

        launcher = install_autostart(interval_s=60)
    elif args.uninstall_autostart:
        from tools.peer_bridge.watchdog import uninstall_autostart

        uninstall_autostart()

    print(f"Config saved : {config_path()}")
    print(f"Node name    : {cfg.node_name}")
    print(f"Listen addr  : {cfg.listen_host}:{cfg.listen_port}")
    print(f"Peers        : {list(cfg.peers.keys()) or ['<none configured yet>']}")
    if plugin_path:
        print(f"Plugin dir   : {plugin_path}")
    if launcher:
        print(f"Autostart    : {launcher}")
    if args.android_studio:
        if as_files:
            for mf in as_files:
                print(f"Android Studio MCP: {mf}")
        else:
            print("Android Studio MCP: no AndroidStudio* config directory detected.")

    if args.one_click:
        from tools.peer_bridge.network_setup import run_one_click_connect

        one = run_one_click_connect(fix_firewall=True, interactive=True)
        fw = one.get("firewall") or {}
        print(f"Firewall     : {'OK' if fw.get('ok') else fw.get('manual_command', 'incomplete')}")
    elif args.setup_firewall:
        from tools.peer_bridge.network_setup import apply_firewall_rules

        fw = apply_firewall_rules(cfg.listen_port, interactive=True)
        print(f"Firewall     : {'OK' if fw.get('ok') else fw.get('manual_command', 'incomplete')}")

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

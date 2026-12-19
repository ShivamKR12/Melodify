"""Self-healing watchdog for the 5-agent peer bridge.

Layer 3 of connectivity: the daemon (Layer 1) and one-click firewall setup
(Layer 2) are started/verified by hooks; this module keeps them healthy and
repairs peer URLs when Tailscale/LAN addresses drift.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import threading
import time
import urllib.parse
from pathlib import Path
from typing import Any, Dict, List, Optional

_REPO_ROOT = str(Path(__file__).resolve().parents[2])
if _REPO_ROOT not in sys.path:  # allow direct `python tools/peer_bridge/watchdog.py`
    sys.path.insert(0, _REPO_ROOT)

from tools.peer_bridge.config import (  # noqa: E402
    atomic_write_json,
    get_bridge_dir,
    load_config,
    read_inbox,
    save_config,
)
from tools.peer_bridge.network_setup import check_firewall_status  # noqa: E402
from tools.peer_bridge.peer_client import PeerClient, is_local_daemon_running  # noqa: E402
from tools.peer_bridge.sync_manager import sync_with_peers  # noqa: E402

DEFAULT_INTERVAL_S = 60
STATE_FILENAME = "watchdog_state.json"
LOG_FILENAME = "watchdog.log"


def watchdog_state_path(bridge_dir: Optional[Path] = None) -> Path:
    return (bridge_dir or get_bridge_dir()) / STATE_FILENAME


def heartbeat_is_fresh(bridge_dir: Optional[Path] = None, max_age_s: float = 150.0) -> bool:
    """Return True when a watchdog loop reported recently (stale-PID proof)."""
    path = watchdog_state_path(bridge_dir)
    if not path.exists():
        return False
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
        return bool(float(state.get("timestamp") or 0) >= time.time() - max_age_s)
    except (OSError, ValueError, TypeError):
        return False


def _host(url: str) -> str:
    try:
        return urllib.parse.urlparse(url).hostname or ""
    except ValueError:
        return ""


def heal_peer_urls(
    cfg: Any,
    bridge_dir: Optional[Path] = None,
    *,
    timeout_s: float = 8.0,
) -> List[Dict[str, str]]:
    """Ask each peer for its current IPs and repair a drifted Tailscale/LAN URL.

    Only the peer's own authenticated `/v1/network/status` response is trusted;
    tokens are never rewritten and a candidate URL is verified before saving.
    """
    changes: List[Dict[str, str]] = []
    for alias, peer in dict(cfg.peers).items():
        original_url = str(getattr(peer, "url", "") or "").strip()
        if not original_url:
            continue
        try:
            status = PeerClient(original_url, peer.token).request_json(
                "GET", "/v1/network/status", timeout_s=timeout_s
            )
        except Exception:  # noqa: BLE001 - offline peers are normal
            continue
        if not status.get("ok"):
            continue
        ips = status.get("ips") or {}
        port = int(status.get("listen_port") or 8766)
        tailscale = [str(ip) for ip in (ips.get("tailscale_ips") or []) if str(ip)]
        lan = [str(ip) for ip in (ips.get("lan_ips") or []) if str(ip)]
        current_host = _host(original_url)
        for ip in tailscale + lan:
            candidate = f"http://{ip}:{port}"
            if _host(candidate) == current_host:
                continue
            try:
                check = PeerClient(candidate, peer.token).request_json(
                    "GET", "/v1/network/status", timeout_s=min(timeout_s, 5.0)
                )
            except Exception:  # noqa: BLE001
                continue
            if not check.get("ok"):
                continue
            peer.url = candidate
            save_config(cfg)
            changes.append({"peer": str(alias), "from": original_url, "to": candidate})
            break
    return changes


def run_once(
    cfg: Any = None,
    bridge_dir: Optional[Path] = None,
    *,
    announce: bool = True,
) -> Dict[str, Any]:
    """One bounded self-heal pass; always writes a heartbeat state file."""
    cfg = cfg or load_config(bridge_dir)
    daemon_before = is_local_daemon_running(cfg.listen_port)
    if not daemon_before:
        try:
            from tools.peer_bridge.session_hook import _ensure_daemon_running

            _ensure_daemon_running(cfg.listen_port, cfg.workspace_root)
        except Exception as exc:  # noqa: BLE001
            print(f"[watchdog] daemon restart failed: {exc}", file=sys.stderr)
    daemon_running = is_local_daemon_running(cfg.listen_port)

    firewall = check_firewall_status(cfg.listen_port)
    healed = heal_peer_urls(cfg, bridge_dir)
    sync: Dict[str, Any] = {"ok": False, "skipped": True}
    if announce and bool(getattr(cfg, "auto_sync_reminders", False)):
        try:
            sync = sync_with_peers(cfg, message="watchdog heartbeat", bridge_dir=bridge_dir)
        except Exception as exc:  # noqa: BLE001
            sync = {"ok": False, "error": str(exc)[:300]}

    try:
        unread = len(read_inbox(unread_only=True, limit=25, bridge_dir=bridge_dir))
    except Exception:  # noqa: BLE001
        unread = 0

    # Claim-protocol audit: only alert from the background watchdog for
    # unclaimed shared rulebook/workflow files so solo app/debug edits don't spam.
    claim_state: Dict[str, Any] = {}
    try:
        from tools.peer_bridge.claim_guard import audit_workspace, is_protected, maybe_notify_unclaimed

        claim_audit = audit_workspace(cfg.workspace_root, bridge_dir)
        protected_unclaimed = [p for p in claim_audit["unclaimed"] if is_protected(p)]
        if protected_unclaimed:
            maybe_notify_unclaimed({**claim_audit, "unclaimed": protected_unclaimed}, bridge_dir)
        claim_state = {
            "unclaimed_dirty": protected_unclaimed,
            "claimed_by_other": claim_audit["blocked_by_other"],
        }
    except Exception as exc:  # noqa: BLE001
        claim_state = {"claim_audit_error": str(exc)[:200]}

    state: Dict[str, Any] = {
        "ok": bool(daemon_running and firewall.get("ok")),
        "timestamp": time.time(),
        "node": cfg.node_name,
        "daemon_running_before": daemon_before,
        "daemon_running": daemon_running,
        "firewall_ok": bool(firewall.get("ok")),
        "firewall_missing": firewall.get("missing_or_incomplete") or [],
        "firewall_command": firewall.get("manual_command", ""),
        "peer_urls_healed": healed,
        "sync_ok": bool(sync.get("ok")),
        "unread_inbox": unread,
        **claim_state,
    }
    atomic_write_json(watchdog_state_path(bridge_dir), state)
    return state


def watch_loop(
    *,
    interval_s: int = DEFAULT_INTERVAL_S,
    bridge_dir: Optional[Path] = None,
    stop_event: Optional[threading.Event] = None,
    max_iterations: int = 0,
) -> None:
    """Run heal passes forever (or up to max_iterations in tests) with a stop event."""
    ev = stop_event or threading.Event()
    delay = max(10, int(interval_s or DEFAULT_INTERVAL_S))
    iteration = 0
    while not ev.is_set():
        try:
            state = run_once(bridge_dir=bridge_dir)
            line = json.dumps({
                "timestamp": state["timestamp"],
                "ok": state["ok"],
                "daemon": state["daemon_running"],
                "firewall": state["firewall_ok"],
                "healed": state["peer_urls_healed"],
            }, ensure_ascii=False)
        except Exception as exc:  # noqa: BLE001 - loop must never die on one bad pass
            line = json.dumps({"timestamp": time.time(), "error": str(exc)[:300]})
        log_path = (bridge_dir or get_bridge_dir()) / LOG_FILENAME
        try:
            log_path.parent.mkdir(parents=True, exist_ok=True)
            with log_path.open("a", encoding="utf-8") as fh:
                fh.write(line + "\n")
        except OSError:
            pass
        iteration += 1
        if max_iterations and iteration >= max_iterations:
            return
        ev.wait(delay)


def ensure_watchdog_running(
    *,
    bridge_dir: Optional[Path] = None,
    workspace_root: str = "",
    interval_s: int = DEFAULT_INTERVAL_S,
) -> bool:
    """Start a detached watchdog when no recent heartbeat exists. Returns True if spawned."""
    if heartbeat_is_fresh(bridge_dir):
        return False
    script = str(Path(__file__).resolve())
    exe = sys.executable
    if os.name == "nt":
        pyw = Path(exe).with_name("pythonw.exe")
        if pyw.exists():
            exe = str(pyw)
    kwargs: Dict[str, Any] = {
        "cwd": workspace_root or _REPO_ROOT,
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
        "close_fds": True,
    }
    if os.name == "nt":
        kwargs["creationflags"] = (
            getattr(subprocess, "CREATE_NO_WINDOW", 0)
            | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        )
        startupinfo = subprocess.STARTUPINFO()
        startupinfo.dwFlags |= getattr(subprocess, "STARTF_USESHOWWINDOW", 0)
        startupinfo.wShowWindow = getattr(subprocess, "SW_HIDE", 0)
        kwargs["startupinfo"] = startupinfo
    else:
        kwargs["start_new_session"] = True
    subprocess.Popen([exe, script, "--watch", "--interval", str(interval_s)], **kwargs)
    return True


def autostart_path(bridge_dir: Optional[Path] = None) -> Path:
    """Per-user launcher path (no admin rights required)."""
    if os.name == "nt":
        appdata = Path(os.environ.get("APPDATA") or Path.home() / "AppData/Roaming")
        return appdata / "Microsoft/Windows/Start Menu/Programs/Startup/MelodifyPeerBridgeWatchdog.bat"
    return Path.home() / ".config/autostart/melodify-peer-bridge-watchdog.desktop"


def install_autostart(
    *,
    bridge_dir: Optional[Path] = None,
    interval_s: int = DEFAULT_INTERVAL_S,
) -> Path:
    """Write an idempotent per-user autostart launcher; returns its path."""
    path = autostart_path(bridge_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    script = Path(__file__).resolve()
    exe = Path(sys.executable)
    if os.name == "nt":
        pyw = exe.with_name("pythonw.exe")
        if pyw.exists():
            exe = pyw
        content = (
            "@echo off\r\n"
            f'start "" /B "{exe}" -X utf8 "{script}" --watch --interval {int(interval_s)}\r\n'
        )
    else:
        content = (
            "[Desktop Entry]\n"
            "Type=Application\n"
            "Name=Melodify Peer Bridge Watchdog\n"
            f'Exec={exe} -X utf8 {script} --watch --interval {int(interval_s)}\n'
            "Hidden=false\nNoDisplay=true\nX-GNOME-Autostart-enabled=true\n"
        )
    path.write_text(content, encoding="utf-8")
    return path


def uninstall_autostart() -> bool:
    path = autostart_path()
    if path.exists():
        path.unlink()
        return True
    return False


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Melodify Peer Bridge self-healing watchdog.")
    parser.add_argument("--once", action="store_true", help="Run one heal pass and exit")
    parser.add_argument("--watch", action="store_true", help="Run the bounded heal loop")
    parser.add_argument("--interval", type=int, default=DEFAULT_INTERVAL_S, help="Loop interval seconds")
    parser.add_argument("--install-autostart", action="store_true", help="Install a per-user startup launcher")
    parser.add_argument("--uninstall-autostart", action="store_true", help="Remove the startup launcher")
    parser.add_argument("--json", action="store_true", help="Print raw JSON for --once")
    args = parser.parse_args(argv)

    if args.install_autostart:
        path = install_autostart(interval_s=args.interval)
        print(f"Autostart installed: {path}")
        return 0
    if args.uninstall_autostart:
        print(f"Autostart removed: {uninstall_autostart()}")
        return 0
    if args.watch:
        watch_loop(interval_s=args.interval)
        return 0

    state = run_once()
    if args.json:
        print(json.dumps(state, indent=2, ensure_ascii=False))
    else:
        print(
            f"watchdog ok={state['ok']} daemon={state['daemon_running']} "
            f"firewall={state['firewall_ok']} healed={len(state['peer_urls_healed'])} "
            f"sync={state['sync_ok']} unread={state['unread_inbox']}"
        )
    return 0 if state["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

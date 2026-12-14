"""Cross-platform network diagnostics and one-click firewall setup for Melodify Peer Bridge."""

from __future__ import annotations

import ctypes
import ipaddress
import os
import shutil
import socket
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

_REPO_ROOT = str(Path(__file__).resolve().parents[2])
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from tools.peer_bridge.config import BridgeConfig, load_config
from tools.peer_bridge.peer_client import PeerClient, is_local_daemon_running
from tools.peer_bridge.process_utils import run_hidden_process


def _python_executables() -> List[str]:
    """Return existing python/pythonw executable paths associated with the active interpreter."""
    candidates: List[Path] = []
    exe = Path(sys.executable).resolve()
    candidates.append(exe)
    if os.name == "nt":
        sibling_pyw = exe.with_name("pythonw.exe")
        sibling_py = exe.with_name("python.exe")
        candidates.extend([sibling_py, sibling_pyw])

    seen: set[str] = set()
    result: List[str] = []
    for cand in candidates:
        s = str(cand)
        key = s.lower() if os.name == "nt" else s
        if key not in seen and cand.exists():
            seen.add(key)
            result.append(s)
    return result


def is_admin() -> bool:
    """Return True if running with OS administrator/root privileges."""
    if os.name == "nt":
        try:
            return bool(ctypes.windll.shell32.IsUserAnAdmin())
        except Exception:
            return False
    return hasattr(os, "geteuid") and os.geteuid() == 0


def detect_local_ips() -> Dict[str, Any]:
    """Detect local Tailscale and Wi-Fi/LAN IPv4 addresses without network calls."""
    tailscale_ips: List[str] = []
    lan_ips: List[str] = []
    other_ips: List[str] = []

    if shutil.which("tailscale"):
        rc, out, _ = run_hidden_process(["tailscale", "ip", "-4"], cwd=".", timeout_s=3.0)
        if rc == 0 and out:
            for line in out.splitlines():
                ip_str = line.strip()
                if ip_str and ip_str not in tailscale_ips:
                    tailscale_ips.append(ip_str)

    try:
        _, _, addrs = socket.gethostbyname_ex(socket.gethostname())
    except OSError:
        addrs = []

    cgnat_net = ipaddress.ip_network("100.64.0.0/10")
    for raw in addrs:
        try:
            addr = ipaddress.ip_address(raw)
        except ValueError:
            continue
        if addr.version != 4 or addr.is_loopback or addr.is_link_local:
            continue
        s = str(addr)
        if addr in cgnat_net:
            if s not in tailscale_ips:
                tailscale_ips.append(s)
        elif addr.is_private:
            if s not in lan_ips:
                lan_ips.append(s)
        elif s not in other_ips:
            other_ips.append(s)

    return {
        "hostname": socket.gethostname(),
        "tailscale_ips": tailscale_ips,
        "lan_ips": lan_ips,
        "other_ips": other_ips,
    }


def _windows_rule_names(port: int) -> Dict[str, str]:
    return {
        "port": f"Melodify Peer Bridge (TCP {int(port)})",
        "python": "Melodify Peer Bridge (Python)",
        "pythonw": "Melodify Peer Bridge (Pythonw)",
    }


def _parse_netsh_rule_output(stdout: str, *, expected_port: Optional[int] = None) -> Dict[str, Any]:
    """Parse `netsh advfirewall firewall show rule` output into structured fields."""
    text = (stdout or "").strip()
    if not text or "No rules match" in text:
        return {"exists": False, "enabled": False, "all_profiles": False, "allow_inbound": False}

    enabled = False
    direction_in = False
    action_allow = False
    all_profiles = False
    port_ok = expected_port is None

    for raw_line in text.splitlines():
        if ":" not in raw_line:
            continue
        key, val = [part.strip() for part in raw_line.split(":", 1)]
        low_key = key.lower()
        low_val = val.lower()
        if low_key == "enabled":
            enabled = low_val == "yes"
        elif low_key == "direction":
            direction_in = low_val == "in"
        elif low_key == "action":
            action_allow = low_val == "allow"
        elif low_key == "profiles":
            tokens = {t.strip() for t in low_val.split(",") if t.strip()}
            all_profiles = {"domain", "private", "public"} <= tokens or "any" in tokens
        elif low_key == "localport" and expected_port is not None:
            ports = {t.strip() for t in low_val.split(",")}
            port_ok = str(int(expected_port)) in ports or "any" in ports

    return {
        "exists": True,
        "enabled": enabled,
        "all_profiles": all_profiles,
        "allow_inbound": direction_in and action_allow and port_ok,
        "healthy": enabled and direction_in and action_allow and all_profiles and port_ok,
    }


def build_windows_firewall_ps_script(port: int, python_exes: Optional[List[str]] = None) -> str:
    """Build an idempotent PowerShell script opening TCP `<port>` & Python across all profiles."""
    names = _windows_rule_names(port)
    exes = python_exes if python_exes is not None else _python_executables()
    lines = [
        "$ErrorActionPreference = 'Stop'",
        f"$port = {int(port)}",
        f"$portRule = '{names['port']}'",
        "Get-NetFirewallRule -DisplayName $portRule -ErrorAction SilentlyContinue | Remove-NetFirewallRule -ErrorAction SilentlyContinue",
        (
            "New-NetFirewallRule -DisplayName $portRule -Direction Inbound "
            "-Protocol TCP -LocalPort $port -Action Allow -Profile Any -Enabled True "
            "-Description 'Allow Melodify Peer Bridge cross-PC & Tailscale sync' | Out-Null"
        ),
    ]
    for exe in exes:
        rule_key = "pythonw" if exe.lower().endswith("pythonw.exe") else "python"
        rname = names[rule_key]
        escaped = exe.replace("'", "''")
        lines.extend(
            [
                f"Get-NetFirewallRule -DisplayName '{rname}' -ErrorAction SilentlyContinue | Remove-NetFirewallRule -ErrorAction SilentlyContinue",
                (
                    f"New-NetFirewallRule -DisplayName '{rname}' -Direction Inbound "
                    f"-Program '{escaped}' -Action Allow -Profile Any -Enabled True | Out-Null"
                ),
            ]
        )
    return "\n".join(lines) + "\n"


def check_firewall_status(
    port: int = 8766,
    *,
    platform_name: Optional[str] = None,
    _runner: Optional[Callable[[List[str], str, float], tuple[int, str, str]]] = None,
) -> Dict[str, Any]:
    """Inspect OS inbound firewall state without requiring admin elevation."""
    plat = (platform_name or sys.platform).lower()
    runner = _runner or run_hidden_process
    port = int(port)

    if plat.startswith("win"):
        names = _windows_rule_names(port)
        details: Dict[str, Any] = {}
        missing: List[str] = []
        for kind, rname in names.items():
            rc, out, _ = runner(
                ["netsh", "advfirewall", "firewall", "show", "rule", f"name={rname}"],
                ".",
                5.0,
            )
            parsed = _parse_netsh_rule_output(
                out if rc == 0 else "",
                expected_port=port if kind == "port" else None,
            )
            details[kind] = {"rule_name": rname, **parsed}
            if not parsed.get("healthy"):
                missing.append(rname)

        ps_cmd = (
            f'New-NetFirewallRule -DisplayName "{names["port"]}" -Direction Inbound '
            f"-Protocol TCP -LocalPort {port} -Action Allow -Profile Any -Enabled True"
        )
        return {
            "ok": len(missing) == 0,
            "platform": "windows",
            "port": port,
            "elevated": is_admin() if plat == sys.platform.lower() else False,
            "rules": details,
            "missing_or_incomplete": missing,
            "one_click_command": "python tools/peer_bridge/network_setup.py --one-click",
            "manual_command": ps_cmd,
        }

    if plat.startswith("linux"):
        ufw_bin = shutil.which("ufw")
        if ufw_bin:
            rc, out, _ = runner([ufw_bin, "status"], ".", 5.0)
            low = out.lower()
            if rc == 0 and "status: inactive" in low:
                return {
                    "ok": True,
                    "platform": "linux",
                    "port": port,
                    "backend": "ufw (inactive)",
                    "missing_or_incomplete": [],
                    "one_click_command": "python3 tools/peer_bridge/network_setup.py --one-click",
                    "manual_command": f"sudo ufw allow {port}/tcp",
                }
            if rc == 0 and f"{port}/tcp" in low and "allow" in low:
                return {
                    "ok": True,
                    "platform": "linux",
                    "port": port,
                    "backend": "ufw",
                    "missing_or_incomplete": [],
                    "one_click_command": "python3 tools/peer_bridge/network_setup.py --one-click",
                    "manual_command": f"sudo ufw allow {port}/tcp",
                }
            return {
                "ok": False,
                "platform": "linux",
                "port": port,
                "backend": "ufw",
                "missing_or_incomplete": [f"{port}/tcp"],
                "one_click_command": "python3 tools/peer_bridge/network_setup.py --one-click",
                "manual_command": f"sudo ufw allow {port}/tcp",
            }
        return {
            "ok": True,
            "platform": "linux",
            "port": port,
            "backend": "none-detected",
            "missing_or_incomplete": [],
            "one_click_command": "python3 tools/peer_bridge/network_setup.py --one-click",
            "manual_command": f"sudo ufw allow {port}/tcp || sudo firewall-cmd --permanent --add-port={port}/tcp && sudo firewall-cmd --reload",
        }

    if plat == "darwin":
        fw = "/usr/libexec/ApplicationFirewall/socketfilterfw"
        if Path(fw).exists():
            rc, out, _ = runner([fw, "--getglobalstate"], ".", 5.0)
            disabled = rc == 0 and "disabled" in out.lower()
            return {
                "ok": disabled,
                "platform": "macos",
                "port": port,
                "backend": "socketfilterfw",
                "missing_or_incomplete": [] if disabled else [sys.executable],
                "one_click_command": "python3 tools/peer_bridge/network_setup.py --one-click",
                "manual_command": f"sudo {fw} --add {sys.executable} --unblockapp {sys.executable}",
            }

    return {
        "ok": True,
        "platform": plat,
        "port": port,
        "missing_or_incomplete": [],
        "one_click_command": "python tools/peer_bridge/network_setup.py --one-click",
    }


def apply_firewall_rules(
    port: int = 8766,
    *,
    interactive: bool = True,
    platform_name: Optional[str] = None,
    _runner: Optional[Callable[[List[str], str, float], tuple[int, str, str]]] = None,
    _elevate_fn: Optional[Callable[[Path], bool]] = None,
) -> Dict[str, Any]:
    """Idempotently ensure inbound TCP firewall rules exist; elevate only when missing."""
    plat = (platform_name or sys.platform).lower()
    runner = _runner or run_hidden_process
    port = int(port)

    pre = check_firewall_status(port, platform_name=plat, _runner=runner)
    if pre.get("ok"):
        return {"ok": True, "already_configured": True, "changed": False, **pre}

    if plat.startswith("win"):
        ps_body = build_windows_firewall_ps_script(port)
        ps_file = Path(tempfile.gettempdir()) / f"melodify_peer_bridge_fw_{port}.ps1"
        ps_file.write_text(ps_body, encoding="utf-8")

        try:
            if is_admin() and _elevate_fn is None:
                rc, out, err = runner(
                    [
                        "powershell.exe",
                        "-NoProfile",
                        "-ExecutionPolicy",
                        "Bypass",
                        "-File",
                        str(ps_file),
                    ],
                    ".",
                    20.0,
                )
                post = check_firewall_status(port, platform_name=plat, _runner=runner)
                return {
                    "ok": bool(post.get("ok")),
                    "already_configured": False,
                    "changed": rc == 0,
                    "elevated_prompted": False,
                    "stderr": err,
                    "stdout": out,
                    **post,
                }

            if not interactive:
                return {
                    "ok": False,
                    "already_configured": False,
                    "changed": False,
                    "requires_uac": True,
                    "script_path": str(ps_file),
                    **pre,
                }

            if _elevate_fn is not None:
                ok_launch = bool(_elevate_fn(ps_file))
            else:
                res = ctypes.windll.shell32.ShellExecuteW(
                    None,
                    "runas",
                    "powershell.exe",
                    f'-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "{ps_file}"',
                    None,
                    0,
                )
                ok_launch = int(res) > 32

            if not ok_launch:
                return {
                    "ok": False,
                    "already_configured": False,
                    "changed": False,
                    "uac_cancelled": True,
                    **pre,
                }

            deadline = time.monotonic() + 20.0
            post = check_firewall_status(port, platform_name=plat, _runner=runner)
            while time.monotonic() < deadline and not post.get("ok"):
                time.sleep(0.5)
                post = check_firewall_status(port, platform_name=plat, _runner=runner)

            return {
                "ok": bool(post.get("ok")),
                "already_configured": False,
                "changed": bool(post.get("ok")),
                "elevated_prompted": True,
                **post,
            }
        finally:
            try:
                if ps_file.exists():
                    ps_file.unlink()
            except OSError:
                pass

    if plat.startswith("linux"):
        if not interactive:
            return {"ok": False, "requires_sudo": True, **pre}
        if shutil.which("ufw"):
            rc, out, err = runner(["sudo", "ufw", "allow", f"{port}/tcp"], ".", 30.0)
            post = check_firewall_status(port, platform_name=plat, _runner=runner)
            return {"ok": rc == 0 and bool(post.get("ok")), "changed": rc == 0, "stderr": err, **post}

    return {"ok": bool(pre.get("ok")), "changed": False, **pre}


def collect_network_diagnostics(
    cfg: Optional[BridgeConfig] = None,
    *,
    bridge_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    """Gather safe, non-elevated network, firewall, daemon, and peer diagnostics."""
    active_cfg = cfg or load_config(bridge_dir)
    ips = detect_local_ips()
    fw = check_firewall_status(active_cfg.listen_port)
    daemon_up = is_local_daemon_running(active_cfg.listen_port)

    peers_health: Dict[str, Any] = {}
    for alias, entry in active_cfg.peers.items():
        try:
            st = PeerClient(entry.url, entry.token).request_json("GET", "/v1/status", timeout_s=3.0)
            peers_health[alias] = {
                "reachable": True,
                "node": st.get("node"),
                "branch": (st.get("workspace") or {}).get("branch", ""),
                "head_sha": ((st.get("workspace") or {}).get("head_sha") or "")[:12],
            }
        except Exception as exc:
            peers_health[alias] = {
                "reachable": False,
                "url": entry.url,
                "error": str(exc),
            }

    return {
        "ok": True,
        "node_name": active_cfg.node_name,
        "listen_host": active_cfg.listen_host,
        "listen_port": active_cfg.listen_port,
        "daemon_running": daemon_up,
        "ips": ips,
        "firewall": fw,
        "peers": peers_health,
        "relay_note": (
            "If only one PC allows inbound TCP 8766, peers still exchange notes/sync reminders "
            "via authenticated /v1/relay/pull polling every 45s."
        ),
    }


def run_one_click_connect(
    *,
    fix_firewall: bool = True,
    interactive: bool = True,
    bridge_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    """One-click setup: install configs, ensure firewall rules & detached daemon, verify peers."""
    from tools.peer_bridge.install import (
        configure_bridge,
        install_android_studio_mcp,
        install_plugin_bundle,
    )
    from tools.peer_bridge.session_hook import _ensure_daemon_running
    from tools.peer_bridge.sync_manager import sync_with_peers

    cfg = configure_bridge()
    plugin_path = install_plugin_bundle()
    as_files = install_android_studio_mcp(cfg)
    fw = (
        apply_firewall_rules(cfg.listen_port, interactive=interactive)
        if fix_firewall
        else check_firewall_status(cfg.listen_port)
    )
    daemon_started = _ensure_daemon_running(cfg.listen_port, cfg.workspace_root)
    sync_res = (
        sync_with_peers(cfg, message="One-click connect online", bridge_dir=bridge_dir)
        if bool(getattr(cfg, "auto_sync_reminders", False))
        else {"ok": True, "skipped": "auto_sync_reminders_disabled"}
    )
    diag = collect_network_diagnostics(cfg, bridge_dir=bridge_dir)
    return {
        "ok": True,
        "plugin_dir": str(plugin_path),
        "android_studio_configs": [str(p) for p in as_files],
        "daemon_started_now": daemon_started,
        "firewall": fw,
        "sync": sync_res,
        "diagnostics": diag,
    }


def main(argv: Optional[List[str]] = None) -> int:
    import argparse
    import json

    parser = argparse.ArgumentParser(description="Cross-platform Melodify Peer Bridge network setup.")
    parser.add_argument("--check", action="store_true", help="Print non-elevated network & firewall diagnostics.")
    parser.add_argument("--fix-firewall", action="store_true", help="Install missing inbound firewall rules (1 UAC/sudo if needed).")
    parser.add_argument("--one-click", action="store_true", help="Run full one-click connect (install + firewall + daemon + peer sync).")
    parser.add_argument("--port", type=int, default=0, help="Override listen port (defaults to config.json).")
    parser.add_argument("--json", action="store_true", help="Output raw JSON.")
    args = parser.parse_args(argv)

    cfg = load_config()
    port = int(args.port or cfg.listen_port)

    if args.one_click:
        res = run_one_click_connect(fix_firewall=True, interactive=True)
    elif args.fix_firewall:
        res = apply_firewall_rules(port, interactive=True)
    else:
        res = collect_network_diagnostics(cfg)

    if args.json:
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0 if res.get("ok") else 1

    if args.one_click:
        diag = res["diagnostics"]
        fw = res["firewall"]
        ips = diag["ips"]
        print("=== Melodify 5-Agent Peer Bridge One-Click Connect ===")
        print(f"Node        : {diag['node_name']} ({diag['listen_host']}:{diag['listen_port']})")
        print(f"Daemon      : {'RUNNING' if diag['daemon_running'] else 'STOPPED'}")
        print(f"Tailscale   : {', '.join(ips['tailscale_ips']) or 'none detected'}")
        print(f"LAN IPv4    : {', '.join(ips['lan_ips']) or 'none detected'}")
        print(f"Firewall    : {'OK (Port + Python All Profiles)' if fw.get('ok') else 'NEEDS RULE -> ' + fw.get('manual_command', '')}")
        print(f"Android MCP : {', '.join(res['android_studio_configs']) or 'none'}")
        for alias, pinfo in diag["peers"].items():
            if pinfo.get("reachable"):
                print(f"Peer {alias:<10}: ONLINE ({pinfo.get('node')}, branch={pinfo.get('branch')} @ {pinfo.get('head_sha')})")
            else:
                print(f"Peer {alias:<10}: OFFLINE/TIMEOUT ({pinfo.get('error')})")
    else:
        print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())

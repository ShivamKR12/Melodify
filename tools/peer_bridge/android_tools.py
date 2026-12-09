"""Android SDK, ADB, Logcat, MediaSession, and APK inspection helpers."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

_REPO_ROOT = str(Path(__file__).resolve().parents[2])
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from tools.peer_bridge.antigravity_runner import _run_short_cmd
from tools.peer_bridge.security import redact_sensitive_text, resolve_safe_read_path

_SAFE_TOKEN_RE = re.compile(r"^[A-Za-z0-9_.:@+-]{1,80}$")
_LOGCAT_LEVELS = {"V", "D", "I", "W", "E", "F", "S"}


def find_android_sdk(configured_root: str = "") -> Optional[Path]:
    """Locate the Android SDK directory on Windows, Linux, or macOS."""
    candidates: List[Path] = []
    for raw in (
        configured_root,
        os.environ.get("ANDROID_SDK_ROOT", ""),
        os.environ.get("ANDROID_HOME", ""),
    ):
        if raw and raw.strip():
            candidates.append(Path(raw.strip()).expanduser())

    local_app_data = os.environ.get("LOCALAPPDATA", "")
    if local_app_data:
        candidates.append(Path(local_app_data) / "Android" / "Sdk")
    candidates.extend(
        [
            Path.home() / "AppData" / "Local" / "Android" / "Sdk",
            Path.home() / "Android" / "Sdk",
            Path.home() / "Library" / "Android" / "sdk",
        ]
    )

    for cand in candidates:
        if cand.exists() and cand.is_dir():
            return cand.resolve()
    return None


def find_adb_executable(configured_root: str = "") -> Optional[str]:
    """Find `adb.exe` / `adb` from Android SDK or PATH."""
    sdk = find_android_sdk(configured_root)
    if sdk is not None:
        for name in ("adb.exe", "adb"):
            candidate = sdk / "platform-tools" / name
            if candidate.exists():
                return str(candidate)
    return shutil.which("adb")


def find_apkanalyzer_executable(configured_root: str = "") -> Optional[str]:
    """Find `apkanalyzer.bat` / `apkanalyzer` under Android SDK cmdline-tools."""
    sdk = find_android_sdk(configured_root)
    if sdk is not None:
        cmdline_root = sdk / "cmdline-tools"
        if cmdline_root.exists():
            for bin_name in ("apkanalyzer.bat", "apkanalyzer"):
                matches = sorted(cmdline_root.glob(f"*/bin/{bin_name}"), reverse=True)
                if matches:
                    return str(matches[0])
    return shutil.which("apkanalyzer")


def _validate_serial(serial: str) -> str:
    cleaned = (serial or "").strip()
    if not cleaned:
        return ""
    if not _SAFE_TOKEN_RE.match(cleaned):
        raise ValueError(f"Invalid device serial: '{serial}'")
    return cleaned


def _adb_base(adb_exe: str, serial: str = "") -> List[str]:
    cmd = [adb_exe]
    clean_serial = _validate_serial(serial)
    if clean_serial:
        cmd.extend(["-s", clean_serial])
    return cmd


def android_devices(sdk_root: str = "") -> Dict[str, Any]:
    """List connected Android physical devices and emulators with model/API metadata."""
    sdk = find_android_sdk(sdk_root)
    adb_exe = find_adb_executable(sdk_root)
    if not adb_exe:
        return {
            "ok": False,
            "error": "adb not found. Install Android SDK Platform-Tools or set android_sdk_root.",
            "sdk_root": str(sdk) if sdk else "",
            "devices": [],
        }

    rc, out = _run_short_cmd([adb_exe, "devices", "-l"], cwd=".", timeout_s=5.0)
    if rc != 0:
        return {
            "ok": False,
            "error": "Failed to query `adb devices -l`.",
            "sdk_root": str(sdk) if sdk else "",
            "adb_path": adb_exe,
            "devices": [],
        }

    devices: List[Dict[str, Any]] = []
    for raw_line in out.splitlines()[1:]:
        line = raw_line.strip()
        if not line:
            continue
        parts = line.split()
        if len(parts) < 2:
            continue
        serial, state = parts[0], parts[1]
        attrs: Dict[str, str] = {}
        for token in parts[2:]:
            if ":" in token:
                k, v = token.split(":", 1)
                attrs[k] = v

        entry: Dict[str, Any] = {
            "serial": serial,
            "state": state,
            "model": attrs.get("model", ""),
            "device": attrs.get("device", ""),
            "product": attrs.get("product", ""),
        }
        if state == "device":
            rc_ver, ver = _run_short_cmd(
                [adb_exe, "-s", serial, "shell", "getprop", "ro.build.version.release"],
                cwd=".",
                timeout_s=3.0,
            )
            rc_sdk, api = _run_short_cmd(
                [adb_exe, "-s", serial, "shell", "getprop", "ro.build.version.sdk"],
                cwd=".",
                timeout_s=3.0,
            )
            if rc_ver == 0 and ver:
                entry["android_version"] = ver
            if rc_sdk == 0 and api:
                entry["api_level"] = api
        devices.append(entry)

    return {
        "ok": True,
        "sdk_root": str(sdk) if sdk else "",
        "adb_path": adb_exe,
        "count": len(devices),
        "devices": devices,
    }


def android_logcat(
    *,
    serial: str = "",
    filter_tag: str = "",
    lines: int = 120,
    level: str = "",
    sdk_root: str = "",
) -> Dict[str, Any]:
    """Read bounded, secret-redacted `adb logcat -d` lines from a connected device."""
    adb_exe = find_adb_executable(sdk_root)
    if not adb_exe:
        return {"ok": False, "error": "adb not found.", "lines": []}

    bounded = max(1, min(int(lines or 120), 300))
    cmd = _adb_base(adb_exe, serial) + ["logcat", "-d", "-v", "time", "-t", str(bounded)]

    clean_tag = (filter_tag or "").strip()
    clean_level = (level or "").strip().upper()
    if clean_level and clean_level not in _LOGCAT_LEVELS:
        raise ValueError(f"Invalid logcat level '{level}'. Use one of V, D, I, W, E, F, S.")
    if clean_tag:
        if not _SAFE_TOKEN_RE.match(clean_tag):
            raise ValueError(f"Invalid logcat filter_tag: '{filter_tag}'")
        spec = f"{clean_tag}:{clean_level or 'V'}"
        cmd.extend(["-s", spec])
    elif clean_level:
        cmd.extend([f"*:{clean_level}"])

    rc, out = _run_short_cmd(cmd, cwd=".", timeout_s=6.0)
    if rc != 0:
        return {
            "ok": False,
            "error": "adb logcat failed (check device connection or serial).",
            "lines": [],
        }

    redacted_lines = [redact_sensitive_text(ln) for ln in out.splitlines()][-bounded:]
    return {
        "ok": True,
        "serial": serial or "<default>",
        "filter_tag": clean_tag,
        "level": clean_level,
        "line_count": len(redacted_lines),
        "content": "\n".join(redacted_lines),
    }


def android_media_session(serial: str = "", sdk_root: str = "") -> Dict[str, Any]:
    """Inspect active Android MediaSession / playback state via `dumpsys media_session`."""
    adb_exe = find_adb_executable(sdk_root)
    if not adb_exe:
        return {"ok": False, "error": "adb not found."}

    cmd = _adb_base(adb_exe, serial) + ["shell", "dumpsys", "media_session"]
    rc, out = _run_short_cmd(cmd, cwd=".", timeout_s=6.0)
    if rc != 0:
        return {"ok": False, "error": "dumpsys media_session failed (check device connection)."}

    lines = [redact_sensitive_text(ln) for ln in out.splitlines()[:160]]
    return {
        "ok": True,
        "serial": serial or "<default>",
        "line_count": len(lines),
        "content": "\n".join(lines),
    }


def android_apk_summary(
    *,
    apk_path: str = "",
    workspace_root: str = "",
    allowed_roots: Iterable[str] = (),
    sdk_root: str = "",
) -> Dict[str, Any]:
    """Summarize an APK inside allowed roots (or newest `bin/*.apk` in workspace)."""
    target_path: Optional[Path] = None
    if (apk_path or "").strip():
        target_path = resolve_safe_read_path(apk_path, workspace_root, allowed_roots)
    elif workspace_root:
        bin_dir = Path(workspace_root) / "bin"
        if bin_dir.exists():
            apks = sorted(bin_dir.glob("*.apk"), key=lambda p: p.stat().st_mtime, reverse=True)
            if apks:
                target_path = apks[0].resolve()

    if target_path is None:
        return {
            "ok": False,
            "error": "No APK path provided and no *.apk found under bin/.",
        }

    stat = target_path.stat()
    result: Dict[str, Any] = {
        "ok": True,
        "apk_path": str(target_path),
        "size_bytes": stat.st_size,
    }

    analyzer = find_apkanalyzer_executable(sdk_root)
    if analyzer:
        rc_sum, sum_out = _run_short_cmd(
            [analyzer, "apk", "summary", str(target_path)],
            cwd=workspace_root or ".",
            timeout_s=10.0,
        )
        if rc_sum == 0 and sum_out:
            result["summary"] = redact_sensitive_text(sum_out)
        rc_man, man_out = _run_short_cmd(
            [analyzer, "manifest", "permissions", str(target_path)],
            cwd=workspace_root or ".",
            timeout_s=10.0,
        )
        if rc_man == 0 and man_out:
            result["permissions"] = [ln.strip() for ln in man_out.splitlines() if ln.strip()]
    return result


_APP_PACKAGE_RE = re.compile(r"^[A-Za-z0-9_.]{1,120}$")
_DEFAULT_PACKAGE = "org.shivam.music.melodify"
_PROFILE_SECTIONS = ("cpu", "memory", "gpu", "battery", "network")


def _validate_package(package: str) -> str:
    """Validate an Android package name before it reaches a shell command."""
    cleaned = (package or "").strip() or _DEFAULT_PACKAGE
    if not _APP_PACKAGE_RE.match(cleaned):
        raise ValueError(f"Invalid Android package name: '{package}'")
    return cleaned


def _bounded_lines(raw: str, limit: int) -> List[str]:
    """Redact and cap command output so a dumpsys blob cannot flood an agent context."""
    capped = max(1, min(int(limit or 40), 200))
    return [redact_sensitive_text(line.strip()) for line in raw.splitlines() if line.strip()][:capped]


def _app_pid(adb_exe: str, serial: str, package: str) -> str:
    """Resolve the app PID with `pidof -s`, falling back to `ps -A` on older devices."""
    base = _adb_base(adb_exe, serial) + ["shell"]
    rc, out = _run_short_cmd(base + ["pidof", "-s", package], cwd=".", timeout_s=4.0)
    pid = out.strip().split()[0] if rc == 0 and out.strip() else ""
    if pid and pid.isdigit():
        return pid
    rc, out = _run_short_cmd(base + ["ps", "-A"], cwd=".", timeout_s=5.0)
    if rc == 0:
        for line in out.splitlines():
            if package in line:
                parts = line.split()
                if len(parts) >= 2 and parts[1].isdigit():
                    return parts[1]
    return ""


def android_app_profile(
    *,
    serial: str = "",
    package: str = "",
    sections: Optional[List[str]] = None,
    max_lines: int = 40,
    sdk_root: str = "",
) -> Dict[str, Any]:
    """Bounded, redacted CPU/memory/GPU/battery/network snapshot for the app process."""
    adb_exe = find_adb_executable(sdk_root)
    if not adb_exe:
        return {"ok": False, "error": "adb not found.", "sections": {}}
    pkg = _validate_package(package)
    requested = [str(s).strip().lower() for s in (sections or []) if str(s).strip()]
    invalid = [s for s in requested if s not in _PROFILE_SECTIONS]
    if invalid:
        raise ValueError(f"Invalid profile sections: {', '.join(invalid)}")
    chosen = requested or list(_PROFILE_SECTIONS)
    pid = _app_pid(adb_exe, serial, pkg)
    base = _adb_base(adb_exe, serial) + ["shell"]
    commands: Dict[str, List[str]] = {
        "cpu": ["dumpsys", "cpuinfo"],
        "memory": ["dumpsys", "meminfo"] + ([pid] if pid else [pkg]),
        "gpu": ["dumpsys", "gfxinfo", pkg],
        "battery": ["dumpsys", "batterystats"],
        "network": ["dumpsys", "netstats"],
    }
    result: Dict[str, Any] = {
        "ok": True,
        "serial": serial or "<default>",
        "package": pkg,
        "pid": pid,
        "sections": {},
        "notes": [],
    }
    for name in chosen:
        rc, out = _run_short_cmd(base + commands[name], cwd=".", timeout_s=8.0)
        result["sections"][name] = {"ok": rc == 0, "lines": _bounded_lines(out, max_lines)}
        if rc != 0:
            result["notes"].append(f"{name}: command unavailable on this device")
    result["notes"].append("For live flame charts/allocations, attach Android Studio Profiler to this PID.")
    return result


def android_capture_perfetto(
    *,
    seconds: int = 10,
    categories: Optional[List[str]] = None,
    serial: str = "",
    output_path: str = "",
    sdk_root: str = "",
) -> Dict[str, Any]:
    """Capture a real Perfetto system trace on-device and pull it into the repo.

    Unlike ``android_app_profile`` (bounded dumpsys snapshot), this produces a
    full trace that can be analysed with trace_processor_shell / ui.perfetto.dev.
    Output is capped and the path must stay inside this repository.
    """
    secs = max(2, min(int(seconds or 10), 60))
    cats = [str(c).strip() for c in (categories or ["sched", "freq", "gfx", "am", "wm", "dalvik"]) if str(c).strip()]
    result: Dict[str, Any] = {
        "ok": False, "serial": serial or "<default>", "categories": cats, "seconds": secs
    }
    bad = [c for c in cats if not _SAFE_TOKEN_RE.match(c)]
    if bad:
        raise ValueError(f"Invalid Perfetto categories: {', '.join(bad)}")
    adb_exe = find_adb_executable(sdk_root)
    if not adb_exe:
        result["error"] = "adb not found."
        return result
    base = _adb_base(adb_exe, serial)
    remote = f"/data/misc/perfetto-traces/melodify_agent_{int(time.time())}.perfetto-trace"
    cmd = base + ["shell", "perfetto", "-o", remote, "-t", f"{secs}s", "-b", "16mb"] + cats
    try:
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        _, err = proc.communicate(timeout=secs + 30)
    except subprocess.TimeoutExpired:
        proc.kill()
        result["error"] = "perfetto timed out on device"
        return result
    if proc.returncode != 0:
        result["error"] = redact_sensitive_text(err.decode("utf-8", "replace")[:400])
        return result
    pulled = subprocess.run(base + ["exec-out", "cat", remote], capture_output=True, timeout=90)
    data = pulled.stdout
    if not data.startswith(b"\nU2N") and not data.startswith(b"\x0aU2N"):
        # Perfetto's protobuf stream starts with a TracePacket field tag; accept
        # any non-empty payload that isn't an adb error string.
        if data.startswith(b"cat:") or not data:
            result["error"] = "trace pull failed or empty"
            result["detail"] = redact_sensitive_text(data[:120].decode("utf-8", "replace"))
            return result
    if len(data) > 64 * 1024 * 1024:
        result["error"] = "trace exceeds 64MB cap"
        return result
    root = Path(_REPO_ROOT).resolve()
    dest = Path(output_path or f"docs/performance/melodify_agent_{int(time.time())}.perfetto-trace").resolve()
    if root not in dest.parents and dest != root:
        raise ValueError("Trace output_path must be inside the repository")
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(data)
    subprocess.run(base + ["shell", "rm", "-f", remote], capture_output=True, timeout=15)
    result.update({"ok": True, "bytes": len(data), "path": str(dest.relative_to(root)).replace(os.sep, "/")})
    return result


def android_crash_reports(
    *,
    serial: str = "",
    max_lines: int = 80,
    sdk_root: str = "",
) -> Dict[str, Any]:
    """Collect bounded, redacted Android crash/ANR reports via DropBox + logcat."""
    adb_exe = find_adb_executable(sdk_root)
    if not adb_exe:
        return {"ok": False, "error": "adb not found.", "sources": {}}
    base = _adb_base(adb_exe, serial) + ["shell"]
    commands = {
        "dropbox": ["dumpsys", "dropbox", "--print", "data_app_crash", "data_app_anr",
                    "system_app_crash", "system_app_anr"],
        "logcat_crash": ["logcat", "-d", "-b", "crash", "-v", "brief"],
    }
    out: Dict[str, Any] = {"ok": True, "serial": serial or "<default>", "sources": {}}
    for name, cmd in commands.items():
        rc, text = _run_short_cmd(base + cmd, cwd=".", timeout_s=12.0)
        lines = [redact_sensitive_text(l) for l in text.splitlines() if l.strip()][: max(1, int(max_lines))]
        out["sources"][name] = {"ok": rc == 0, "lines": lines}
    out["notes"] = [
        "DropBox/logcat entries are bounded and redacted; for full Studio reports attach the IDE profiler."
    ]
    return out


def android_java_threads(
    *,
    serial: str = "",
    package: str = "",
    include_native: bool = False,
    max_threads: int = 120,
    sdk_root: str = "",
) -> Dict[str, Any]:
    """List app threads via `ps -T`; optionally capture a bounded native backtrace."""
    adb_exe = find_adb_executable(sdk_root)
    if not adb_exe:
        return {"ok": False, "error": "adb not found.", "threads": []}
    pkg = _validate_package(package)
    pid = _app_pid(adb_exe, serial, pkg)
    base = _adb_base(adb_exe, serial) + ["shell"]
    if pid:
        rc, out = _run_short_cmd(base + ["ps", "-T", "-p", pid], cwd=".", timeout_s=6.0)
    else:
        rc, out = _run_short_cmd(base + ["ps", "-T", "-A"], cwd=".", timeout_s=6.0)
    cap = max(1, min(int(max_threads or 120), 200))
    threads: List[Dict[str, Any]] = []
    for raw in out.splitlines()[:cap]:
        line = redact_sensitive_text(raw.strip())
        if not line:
            continue
        parts = line.split()
        header = {str(p).upper() for p in parts[:5]}
        if "PID" in header and ("TID" in header or "USER" in header):
            continue
        threads.append({
            "tid": parts[1] if len(parts) > 1 and parts[1].isdigit() else "",
            "name": parts[-1] if parts else "",
            "raw": line,
        })
    result: Dict[str, Any] = {
        "ok": rc == 0,
        "serial": serial or "<default>",
        "package": pkg,
        "pid": pid,
        "count": len(threads),
        "threads": threads,
        "stack_hint": "Java stack frames require Android Studio's debugger/Thread Dump (or an ANR/SIGQUIT trace); ps -T lists threads only.",
    }
    if include_native and pid:
        rc_native, native = _run_short_cmd(base + ["debuggerd", "-b", pid], cwd=".", timeout_s=8.0)
        result["native_backtrace"] = {
            "ok": rc_native == 0,
            "lines": _bounded_lines(native, 80),
        }
    return result


def android_debug_attach_info(
    *,
    serial: str = "",
    package: str = "",
    sdk_root: str = "",
) -> Dict[str, Any]:
    """Return exact adb/JDWP commands and Studio attach steps for the app process."""
    adb_exe = find_adb_executable(sdk_root)
    if not adb_exe:
        return {"ok": False, "error": "adb not found."}
    pkg = _validate_package(package)
    pid = _app_pid(adb_exe, serial, pkg)
    base = _adb_base(adb_exe, serial) + ["shell"]
    rc_pkg, pkg_out = _run_short_cmd(base + ["dumpsys", "package", pkg], cwd=".", timeout_s=8.0)
    package_lines = _bounded_lines(pkg_out, 200)
    flags = next((ln for ln in package_lines if "flags=" in ln), "")
    debuggable = "DEBUGGABLE" in flags.upper()
    component = ""
    rc_act, act_out = _run_short_cmd(
        base + ["cmd", "package", "resolve-activity", "--brief", pkg], cwd=".", timeout_s=6.0
    )
    if rc_act == 0 and act_out.strip():
        candidate = act_out.strip().splitlines()[0].strip()
        if "/" in candidate and "." in candidate and "no activity found" not in candidate.lower():
            component = candidate
    rc_jdwp, jdwp_out = _run_short_cmd(_adb_base(adb_exe, serial) + ["jdwp"], cwd=".", timeout_s=5.0)
    jdwp_pids = [ln.strip() for ln in jdwp_out.splitlines() if ln.strip().isdigit()]
    start_cmd = (
        f"{adb_exe} {'-s ' + serial + ' ' if serial else ''}shell am start -D"
        + (f" -n {component}" if component else f" -a android.intent.action.MAIN -c android.intent.category.LAUNCHER -p {pkg}")
    )
    forward_pid = pid or (jdwp_pids[0] if jdwp_pids else "<pid>")
    return {
        "ok": rc_pkg == 0 or bool(component),
        "serial": serial or "<default>",
        "package": pkg,
        "pid": pid,
        "component": component,
        "debuggable_flag": flags,
        "debuggable": debuggable,
        "jdwp_pids": jdwp_pids[:20],
        "commands": {
            "start_suspended": start_cmd,
            "forward_jdwp": f"{adb_exe} {'-s ' + serial + ' ' if serial else ''}forward tcp:5005 jdwp:{forward_pid}",
            "logcat_tag_dump": f"{adb_exe} {'-s ' + serial + ' ' if serial else ''}logcat -d -t 300 -s dalvikvm:I AndroidRuntime:E",
        },
        "studio_steps": [
            "Run start_suspended, then forward_jdwp on this PC.",
            "Android Studio: Run > Attach Debugger to Android Process (choose the Melodify process).",
            "Set Java breakpoints in android_src/*.java (MediaSessionBridge / service/main.py bridge).",
            "For memory: capture a heap dump from Android Studio Profiler, not from this read-only tool.",
        ],
        "note": (
            "Python-side code runs in the p4a service; Java-side breakpoints only cover android_src Java classes."
            + ("" if debuggable else " App is not marked DEBUGGABLE — install a debug build before attaching Studio.")
        ),
    }


def main(argv: Optional[List[str]] = None) -> int:
    """CLI helper for Android Studio Run Configurations and quick local Android diagnostics."""
    import argparse
    import json

    parser = argparse.ArgumentParser(description="Melodify Android runtime profiling & debug attach helper.")
    parser.add_argument("--package", default=_DEFAULT_PACKAGE, help=f"Android package ID (default: {_DEFAULT_PACKAGE})")
    parser.add_argument("--serial", default="", help="Optional adb device serial")
    parser.add_argument("--profile", action="store_true", help="Print CPU/memory/GPU/battery/network profile")
    parser.add_argument("--threads", action="store_true", help="Print app threads (and native backtrace with --native)")
    parser.add_argument("--native", action="store_true", help="Include debuggerd native backtrace when using --threads")
    parser.add_argument("--debug-attach", action="store_true", help="Print JDWP/am start -D/Studio attach instructions")
    args = parser.parse_args(argv)

    if args.threads:
        res = android_java_threads(serial=args.serial, package=args.package, include_native=args.native)
    elif args.debug_attach:
        res = android_debug_attach_info(serial=args.serial, package=args.package)
    else:
        res = android_app_profile(serial=args.serial, package=args.package)
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())

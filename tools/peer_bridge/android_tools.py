"""Android SDK, ADB, Logcat, MediaSession, and APK inspection helpers."""

from __future__ import annotations

import os
import re
import shutil
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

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

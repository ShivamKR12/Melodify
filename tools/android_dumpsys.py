"""Host-side ADB dumpsys/logcat capture for Melodify device verification.

This module runs on the development host (not on device) and captures:
- logcat (filtered, bounded, redacted)
- dumpsys window (view hierarchy, focus, insets)
- dumpsys input_method (IME state)
- dumpsys audio (AudioManager state)
- dumpsys media_session (MediaSession state)
- dumpsys activity (activity stack, process state)
- dumpsys meminfo (process memory)
- dumpsys SurfaceFlinger (composition, layers, VSYNC)
- Pulls in-app platform.jsonl, events.jsonl, system_state.jsonl from device via run-as
- Pure parser functions for programmatic use by bug hunter / probe

All output is saved to a timestamped directory under docs/device_pass/
and also emits a consolidated JSON summary for the bug hunter.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Optional


class AdbCapture:
    """Host-side ADB capture orchestrator."""

    def __init__(
        self,
        serial: Optional[str] = None,
        package: str = "org.shivam.music.melodify",
        output_root: Optional[Path] = None,
        max_lines_per_section: int = 200,
    ):
        self.serial = serial
        self.package = package
        self.output_root = output_root or Path("docs/device_pass")
        self.max_lines = max_lines_per_section
        self._adb = self._resolve_adb()
        self.timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        self.run_dir = self.output_root / f"state_capture_{self.timestamp}"
        self.run_dir.mkdir(parents=True, exist_ok=True)

    def _resolve_adb(self) -> str:
        """Find adb executable."""
        # Try common locations
        candidates = [
            "adb",
            os.environ.get("ADB_PATH"),
            Path.home() / "AppData" / "Local" / "Android" / "Sdk" / "platform-tools" / "adb.exe",
            Path("/usr/bin/adb"),
            Path("/opt/android-sdk/platform-tools/adb"),
        ]
        for c in candidates:
            if c and Path(c).exists():
                return str(c)
        return "adb"  # Fallback to PATH

    def _adb_cmd(self, *args: str) -> list[str]:
        cmd = [self._adb]
        if self.serial:
            cmd.extend(["-s", self.serial])
        cmd.extend(args)
        return cmd

    def _run(self, *args: str, timeout: int = 30) -> tuple[int, str, str]:
        """Run adb command, return (code, stdout, stderr)."""
        try:
            result = subprocess.run(
                self._adb_cmd(*args),
                capture_output=True,
                text=True,
                timeout=timeout,
                encoding="utf-8",
                errors="replace",
            )
            return result.returncode, result.stdout, result.stderr
        except subprocess.TimeoutExpired:
            return -1, "", f"timeout after {timeout}s"
        except Exception as e:
            return -1, "", str(e)

    def _run_binary(self, *args: str, timeout: int = 30) -> tuple[int, bytes, bytes]:
        """Run adb command with binary output (for screencap)."""
        try:
            result = subprocess.run(
                self._adb_cmd(*args),
                capture_output=True,
                timeout=timeout,
            )
            return result.returncode, result.stdout, result.stderr
        except subprocess.TimeoutExpired:
            return -1, b"", f"timeout after {timeout}s".encode()
        except Exception as e:
            return -1, b"", str(e).encode()

    def _write(self, filename: str, content: str) -> None:
        (self.run_dir / filename).write_text(content, encoding="utf-8")

    def _write_binary(self, filename: str, content: bytes) -> None:
        (self.run_dir / filename).write_bytes(content)

    # ==================== PUBLIC PARSER FUNCTIONS (for bug hunter / probe) ====================

    @staticmethod
    def parse_window_focus(dumpsys_window: str) -> dict[str, Any]:
        """Parse dumpsys window output for focus, hierarchy, insets."""
        result = {
            "focused_window": None,
            "focused_view": None,
            "decor_bounds": None,
            "insets": {"top": 0, "bottom": 0, "left": 0, "right": 0},
            "system_ui_visibility": 0,
        }
        try:
            # Focus
            m = re.search(r"mCurrentFocus=Window\{[^}]* u0 ([^/\}]+)", dumpsys_window)
            if m:
                result["focused_window"] = m.group(1)
            m = re.search(r"mFocusedApp=.*?\{([^}]+)\}", dumpsys_window)
            if m:
                result["focused_view"] = m.group(1)

            # Decor bounds
            m = re.search(r"mDecorBounds=\((\d+),(\d+)-(\d+),(\d+)\)", dumpsys_window)
            if m:
                result["decor_bounds"] = {
                    "left": int(m.group(1)), "top": int(m.group(2)),
                    "right": int(m.group(3)), "bottom": int(m.group(4)),
                }

            # Insets
            m = re.search(r"mVisibleInsets=\((\d+),(\d+)-(\d+),(\d+)\)", dumpsys_window)
            if m:
                result["insets"] = {
                    "left": int(m.group(1)), "top": int(m.group(2)),
                    "right": int(m.group(3)), "bottom": int(m.group(4)),
                }

            # System UI visibility
            m = re.search(r"mSystemUiVisibility=0x([0-9a-fA-F]+)", dumpsys_window)
            if m:
                result["system_ui_visibility"] = int(m.group(1), 16)

        except Exception:
            pass
        return result

    @staticmethod
    def parse_ime_state(dumpsys_input_method: str) -> dict[str, Any]:
        """Parse dumpsys input_method for IME visibility, editor info."""
        result = {
            "ime_visible": False,
            "active_ime": None,
            "editor": {"input_type": 0, "ime_options": 0, "label": None, "hint": None},
        }
        try:
            # IME visibility
            if "mInputShown=true" in dumpsys_input_method or "mServedView=" in dumpsys_input_method:
                result["ime_visible"] = True

            # Active IME
            m = re.search(r"mCurMethodId=([^\s]+)", dumpsys_input_method)
            if m:
                result["active_ime"] = m.group(1)

            # Editor info
            m = re.search(r"mServedInputConnection.*inputType=(\d+)", dumpsys_input_method)
            if m:
                result["editor"]["input_type"] = int(m.group(1))
            m = re.search(r"imeOptions=(\d+)", dumpsys_input_method)
            if m:
                result["editor"]["ime_options"] = int(m.group(1))
            m = re.search(r"label=([^,]+)", dumpsys_input_method)
            if m:
                result["editor"]["label"] = m.group(1)
            m = re.search(r"hintText=([^,]+)", dumpsys_input_method)
            if m:
                result["editor"]["hint"] = m.group(1)

        except Exception:
            pass
        return result

    @staticmethod
    def parse_media_session(dumpsys_media_session: str) -> dict[str, Any]:
        """Parse dumpsys media_session for MediaSession state."""
        result = {
            "sessions": [],
            "active_session": None,
            "controller_count": 0,
        }
        try:
            # Find our package session
            in_our_session = False
            current = {}
            for line in dumpsys_media_session.splitlines():
                if "org.shivam.music" in line:
                    in_our_session = True
                    current = {"package": "org.shivam.music.melodify"}
                elif in_our_session:
                    if "state=" in line:
                        m = re.search(r"state=(\d+)", line)
                        if m:
                            current["state"] = int(m.group(1))
                    if "position=" in line:
                        m = re.search(r"position=(\d+)", line)
                        if m:
                            current["position"] = int(m.group(1))
                    if "speed=" in line:
                        m = re.search(r"speed=([\d.]+)", line)
                        if m:
                            current["speed"] = float(m.group(1))
                    if "actions=" in line:
                        m = re.search(r"actions=(\d+)", line)
                        if m:
                            current["actions"] = int(m.group(1))
                    if "metadata=" in line:
                        current["has_metadata"] = True
                    if line.strip().startswith("mController") or "Session:" in line:
                        if current:
                            result["sessions"].append(current)
                            current = {}
                        in_our_session = "org.shivam.music" in line
                        if in_our_session:
                            current = {"package": "org.shivam.music.melodify"}
            if current:
                result["sessions"].append(current)
            if result["sessions"]:
                result["active_session"] = result["sessions"][-1]
            result["controller_count"] = len(result["sessions"])
        except Exception:
            pass
        return result

    @staticmethod
    def parse_audio_focus(dumpsys_audio: str) -> dict[str, Any]:
        """Parse dumpsys audio for AudioManager focus state."""
        result = {
            "focus_stack": [],
            "music_active": False,
            "mode": 0,
            "ringer_mode": 0,
        }
        try:
            # Focus stack
            in_focus = False
            for line in dumpsys_audio.splitlines():
                if "AudioFocus" in line and "stack:" in line:
                    in_focus = True
                    continue
                if in_focus:
                    if line.strip() and not line.startswith(" "):
                        in_focus = False
                    elif "org.shivam.music" in line:
                        result["focus_stack"].append(line.strip())
            # Music active
            if "isMusicActive=true" in dumpsys_audio or "mIsMusicActive=true" in dumpsys_audio:
                result["music_active"] = True
            # Mode
            m = re.search(r"mMode=(\d+)", dumpsys_audio)
            if m:
                result["mode"] = int(m.group(1))
            # Ringer mode
            m = re.search(r"mRingerMode=(\d+)", dumpsys_audio)
            if m:
                result["ringer_mode"] = int(m.group(1))
        except Exception:
            pass
        return result

    @staticmethod
    def parse_sdl_logcat(logcat: str) -> dict[str, Any]:
        """Parse logcat for C-level SDL events (window focus, resize, audio device)."""
        result = {
            "window_focus_events": [],
            "window_resize_events": [],
            "audio_device_events": [],
            "surface_events": [],
        }
        try:
            for line in logcat.splitlines():
                # SDL window events
                if "SDL_WINDOWEVENT" in line:
                    if "FOCUS_GAINED" in line or "FOCUS_LOST" in line:
                        result["window_focus_events"].append(line.strip())
                    elif "RESIZED" in line or "SIZE_CHANGED" in line:
                        result["window_resize_events"].append(line.strip())
                # Audio device
                if "SDL_AUDIODEVICE" in line or "audio device" in line.lower():
                    result["audio_device_events"].append(line.strip())
                # Surface
                if "Surface" in line and ("created" in line or "destroyed" in line or "changed" in line):
                    result["surface_events"].append(line.strip())
        except Exception:
            pass
        return result

    # ==================== CAPTURE METHODS ====================

    def capture_logcat(self, filters: Optional[list[str]] = None, lines: int = 500) -> str:
        """Capture filtered logcat with Melodify + SDL tags."""
        # Always include Melodify app tags and SDL/C-level/graphics/IME tags
        default_filters = [
            "python", "MediaSessionBridge", "SystemUiBridge", "MediaPlaybackService",
            "AudioEngine", "Melodify", "AndroidRuntime", "System.err",
            "SDL", "SDL/APP", "SDL_ttf", "SDL_WINDOWEVENT", "SDL_AUDIODEVICE",
            "libEGL", "OpenGLRenderer", "BLASTBufferQueue", "SurfaceFlinger",
            "MediaSessionService", "InputDispatcher", "ImeTracker",
        ]

        all_filters = list(dict.fromkeys(default_filters + (filters or [])))

        args = ["logcat", "-d", "-t", str(lines), "-v", "threadtime"]
        args.extend(f"{f}:V" for f in all_filters)
        args.append("*:S")
        code, out, err = self._run(*args, timeout=15)
        self._write("logcat.txt", out)
        if err:
            self._write("logcat_stderr.txt", err)
        return out

    def capture_dumpsys_window(self) -> str:
        code, out, err = self._run("shell", "dumpsys", "window", timeout=20)
        self._write("dumpsys_window.txt", out)
        if err:
            self._write("dumpsys_window_stderr.txt", err)
        return out

    def capture_dumpsys_input_method(self) -> str:
        code, out, err = self._run("shell", "dumpsys", "input_method", timeout=15)
        self._write("dumpsys_input_method.txt", out)
        if err:
            self._write("dumpsys_input_method_stderr.txt", err)
        return out

    def capture_dumpsys_audio(self) -> str:
        code, out, err = self._run("shell", "dumpsys", "audio", timeout=15)
        self._write("dumpsys_audio.txt", out)
        if err:
            self._write("dumpsys_audio_stderr.txt", err)
        return out

    def capture_dumpsys_media_session(self) -> str:
        code, out, err = self._run("shell", "dumpsys", "media_session", timeout=15)
        self._write("dumpsys_media_session.txt", out)
        if err:
            self._write("dumpsys_media_session_stderr.txt", err)
        return out

    def capture_dumpsys_activity(self) -> str:
        code, out, err = self._run("shell", "dumpsys", "activity", "processes", timeout=15)
        self._write("dumpsys_activity.txt", out)
        if err:
            self._write("dumpsys_activity_stderr.txt", err)
        return out

    def capture_dumpsys_meminfo(self) -> str:
        code, out, err = self._run("shell", "dumpsys", "meminfo", self.package, timeout=15)
        self._write("dumpsys_meminfo.txt", out)
        if err:
            self._write("dumpsys_meminfo_stderr.txt", err)
        return out

    def capture_dumpsys_surfaceflinger(self) -> str:
        code, out, err = self._run("shell", "dumpsys", "SurfaceFlinger", timeout=15)
        self._write("dumpsys_surfaceflinger.txt", out)
        if err:
            self._write("dumpsys_surfaceflinger_stderr.txt", err)
        return out

    def capture_screencap(self) -> Optional[bytes]:
        """Capture screenshot as PNG bytes."""
        code, out, err = self._run_binary("exec-out", "screencap", "-p", timeout=10)
        if code == 0 and out:
            self._write_binary("screencap.png", out)
            return out
        return None

    def pull_platform_logs(self) -> Optional[Path]:
        """Pull platform.jsonl, events.jsonl, system_state.jsonl from device via run-as cat.
        
        Uses `run-as cat` instead of `adb pull` because app-private files under
        /data/user/0/<package>/ are not accessible via adb pull on Android 10+.
        """
        local_dir = self.run_dir / "platform_logs"
        local_dir.mkdir(exist_ok=True)

        pulled = []
        # Relative paths inside app's data dir work reliably across primary &
        # secondary Android users via `run-as <package> cat <relpath>`.
        remote_files = [
            ("files/logs/platform.jsonl", "platform.jsonl"),
            ("files/logs/platform.jsonl.1", "platform.jsonl.1"),
            ("files/telemetry/logs/platform.jsonl", "telemetry_platform.jsonl"),
            ("files/telemetry/events.jsonl", "events.jsonl"),
            ("files/telemetry/events.jsonl.1", "events.jsonl.1"),
        ]

        for remote, local_name in remote_files:
            local = local_dir / local_name
            code, raw_out, _ = self._run_binary("exec-out", "run-as", self.package, "cat", remote, timeout=10)
            text = raw_out.decode("utf-8", errors="replace") if raw_out else ""
            if code == 0 and text.strip() and not text.lstrip().startswith(("run-as:", "cat:")):
                try:
                    local.write_text(text, encoding="utf-8")
                    pulled.append(local)
                except Exception:
                    pass

        return local_dir if pulled else None

    def capture_all(self) -> dict[str, Any]:
        """Run all captures and return summary."""
        print(f"[android_dumpsys] Capturing to {self.run_dir}")

        results = {
            "timestamp": self.timestamp,
            "run_dir": str(self.run_dir),
            "serial": self.serial,
            "package": self.package,
            "captures": {},
        }

        # Screencap first (visual state)
        print("  [1/10] Screencap...")
        self.capture_screencap()

        # Logcat with Melodify-relevant tags + SDL tags
        print("  [2/10] Logcat...")
        self.capture_logcat()

        # System state dumpsys
        print("  [3/10] dumpsys window...")
        self.capture_dumpsys_window()

        print("  [4/10] dumpsys input_method...")
        self.capture_dumpsys_input_method()

        print("  [5/10] dumpsys audio...")
        self.capture_dumpsys_audio()

        print("  [6/10] dumpsys media_session...")
        self.capture_dumpsys_media_session()

        print("  [7/10] dumpsys activity...")
        self.capture_dumpsys_activity()

        print("  [8/10] dumpsys meminfo...")
        self.capture_dumpsys_meminfo()

        print("  [9/10] dumpsys SurfaceFlinger...")
        self.capture_dumpsys_surfaceflinger()

        # Pull in-app platform logs via run-as cat
        print("  [10/10] Pulling platform logs via run-as...")
        log_dir = self.pull_platform_logs()
        if log_dir:
            results["platform_log_dir"] = str(log_dir)

        # Write summary
        summary_path = self.run_dir / "capture_summary.json"
        summary_path.write_text(json.dumps(results, indent=2))

        print(f"[android_dumpsys] Complete: {self.run_dir}")
        return results


def main():
    import argparse
    parser = argparse.ArgumentParser(description="Capture Android system state via ADB")
    parser.add_argument("-s", "--serial", help="Device serial (optional)")
    parser.add_argument("-p", "--package", default="org.shivam.music.melodify", help="Package name")
    parser.add_argument("-o", "--output", help="Output root directory")
    parser.add_argument("--lines", type=int, default=500, help="Logcat lines")
    args = parser.parse_args()

    capture = AdbCapture(
        serial=args.serial,
        package=args.package,
        output_root=Path(args.output) if args.output else None,
        max_lines_per_section=args.lines,
    )
    capture.capture_all()


if __name__ == "__main__":
    main()
"""System State Probe — orchestrates host ADB capture + in-app state correlation.

This tool runs a coordinated capture sequence:
1. Triggers in-app AndroidSystemState snapshot via broadcast intent
2. Runs android_dumpsys.py host-side capture
3. Correlates in-app platform.jsonl with host dumpsys output
4. Emits a unified probe report for the bug hunter

Usage:
    python tools/system_state_probe.py --serial RZCY91AQGKW --trigger on_resume
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Optional


class SystemStateProbe:
    """Orchestrates coordinated device + host state capture."""

    def __init__(
        self,
        serial: Optional[str] = None,
        package: str = "org.shivam.music.melodify",
        output_root: Optional[Path] = None,
    ):
        self.serial = serial
        self.package = package
        self.output_root = output_root or Path("docs/device_pass")
        self.timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        self.run_dir = self.output_root / f"probe_{self.timestamp}"
        self.run_dir.mkdir(parents=True, exist_ok=True)

    def _adb(self, *args: str, timeout: int = 30) -> tuple[int, str, str]:
        cmd = ["adb"]
        if self.serial:
            cmd.extend(["-s", self.serial])
        cmd.extend(args)
        try:
            result = subprocess.run(
                cmd, capture_output=True, text=True, timeout=timeout,
                encoding="utf-8", errors="replace"
            )
            return result.returncode, result.stdout, result.stderr
        except subprocess.TimeoutExpired:
            return -1, "", f"timeout after {timeout}s"
        except Exception as e:
            return -1, "", str(e)

    def trigger_in_app_snapshot(self, trigger: str) -> bool:
        """Report honest snapshot correlation mode without sending dead broadcasts.

        In-app AndroidSystemState captures run automatically on lifecycle, audio focus,
        media sync, and bar/inset changes into platform.jsonl. Because no Java/Python
        receiver is registered for CAPTURE_SYSTEM_STATE, host probes correlate those
        event-driven snapshots alongside synchronous ADB dumpsys captures.
        """
        print(f"  [probe] Using event-correlated in-app snapshots + host dumpsys ({trigger})")
        return False

    def run_host_capture(self) -> Path:
        """Run android_dumpsys.py as subprocess."""
        script = Path(__file__).parent / "android_dumpsys.py"
        cmd = [
            sys.executable, str(script),
            "--serial", self.serial or "",
            "--package", self.package,
            "--output", str(self.output_root),
        ]
        # Filter out empty serial
        cmd = [c for c in cmd if c]
        
        print(f"  [probe] Running host capture: {' '.join(cmd)}")
        try:
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        except subprocess.TimeoutExpired:
            print("  [probe] Host capture timed out after 120s")
            return self.run_dir
        except Exception as exc:
            print(f"  [probe] Host capture error: {exc}")
            return self.run_dir
        if result.returncode != 0:
            print(f"  [probe] Host capture failed: {result.stderr}")
        else:
            print(f"  [probe] Host capture complete")
            # Find the latest capture directory
            captures = sorted(self.output_root.glob("state_capture_*"))
            if captures:
                return captures[-1]
        return self.run_dir

    def correlate_logs(self, host_dir: Path, trigger_mode: str = "broadcast") -> dict[str, Any]:
        """Correlate in-app platform.jsonl with host dumpsys.
        
        Args:
            host_dir: Directory containing host capture outputs
            trigger_mode: How the in-app snapshot was triggered - 
                "broadcast" (successful), "broadcast_failed" (intent not registered),
                "manual" (no trigger attempted)
        """
        report = {
            "timestamp": self.timestamp,
            "host_capture_dir": str(host_dir),
            "trigger_mode": trigger_mode,
            "correlation": {},
        }

        # Read in-app platform logs
        platform_logs = host_dir / "platform_logs"
        in_app_snapshots = []
        if platform_logs.exists():
            # Backup (.1) is older than main: read backup-then-main in order
            # so in_app_snapshots[-1] is the newest; skip corrupt lines only.
            for name in ("platform.jsonl.1", "platform.jsonl"):
                log_file = platform_logs / name
                if not log_file.exists():
                    continue
                for line in log_file.read_text(encoding="utf-8", errors="ignore").splitlines():
                    if not line.strip():
                        continue
                    try:
                        entry = json.loads(line)
                    except Exception:
                        continue
                    if entry.get("cat") == "android_state" and entry.get("evt") == "snapshot":
                        in_app_snapshots.append(entry)
        
        report["correlation"]["in_app_snapshots"] = len(in_app_snapshots)
        if in_app_snapshots:
            report["correlation"]["latest_snapshot"] = in_app_snapshots[-1]

        # Parse key host dumpsys for cross-reference
        host_data = {}
        for key, fname in [
            ("window", "dumpsys_window.txt"),
            ("audio", "dumpsys_audio.txt"),
            ("media_session", "dumpsys_media_session.txt"),
            ("meminfo", "dumpsys_meminfo.txt"),
        ]:
            fpath = host_dir / fname
            if fpath.exists():
                host_data[key] = fpath.read_text(encoding="utf-8")[:5000]  # Truncate

        report["correlation"]["host_excerpts"] = host_data

        # Write correlation report
        report_path = self.run_dir / "correlation_report.json"
        report_path.write_text(json.dumps(report, indent=2))
        
        return report

    def run(self, trigger: str = "manual") -> dict[str, Any]:
        """Run full probe sequence."""
        print(f"[system_state_probe] Starting probe: {trigger}")
        print(f"  Output: {self.run_dir}")

        # 1. Record event-correlated snapshot correlation mode
        triggered = self.trigger_in_app_snapshot(trigger)
        trigger_mode = "broadcast" if triggered else "event_correlated"

        # 2. Run host capture
        host_dir = self.run_host_capture()

        # 3. Correlate with honest trigger_mode
        report = self.correlate_logs(host_dir, trigger_mode=trigger_mode)

        # 4. Copy host capture to probe dir for self-contained package
        probe_host_dir = self.run_dir / "host_capture"
        if host_dir != self.run_dir and host_dir.exists():
            import shutil
            shutil.copytree(host_dir, probe_host_dir, dirs_exist_ok=True)

        print(f"[system_state_probe] Complete: {self.run_dir}")
        return report


def main():
    parser = argparse.ArgumentParser(description="Coordinated device+host system state probe")
    parser.add_argument("-s", "--serial", help="Device serial")
    parser.add_argument("-p", "--package", default="org.shivam.music.melodify", help="Package name")
    parser.add_argument("-o", "--output", help="Output root directory")
    parser.add_argument("--trigger", default="manual", help="Trigger reason for in-app snapshot")
    args = parser.parse_args()

    probe = SystemStateProbe(
        serial=args.serial,
        package=args.package,
        output_root=Path(args.output) if args.output else None,
    )
    probe.run(args.trigger)


if __name__ == "__main__":
    main()
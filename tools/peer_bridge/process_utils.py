"""Hidden-console subprocess helpers for Windows and cross-platform CLI execution."""

from __future__ import annotations

import os
import subprocess
from typing import Any, Dict, List


def run_hidden_process(
    args: List[str],
    cwd: str,
    timeout_s: float = 30.0,
    *,
    strip: bool = True,
) -> tuple[int, str, str]:
    """Run a subprocess without flashing a console window on Windows.

    ``strip=False`` preserves leading whitespace, which porcelain/NUL-delimited
    git output needs (`` M AGENTS.md`` starts with a space).
    """
    kwargs: Dict[str, Any] = {
        "cwd": cwd or None,
        "capture_output": True,
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
        "timeout": timeout_s,
    }
    if os.name == "nt":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        startupinfo = subprocess.STARTUPINFO()
        startupinfo.dwFlags |= getattr(subprocess, "STARTF_USESHOWWINDOW", 0)
        startupinfo.wShowWindow = getattr(subprocess, "SW_HIDE", 0)
        kwargs["startupinfo"] = startupinfo
    try:
        proc = subprocess.run(args, **kwargs)
        stdout = proc.stdout or ""
        stderr = proc.stderr or ""
        if strip:
            stdout, stderr = stdout.strip(), stderr.strip()
        return proc.returncode, stdout, stderr
    except subprocess.TimeoutExpired:
        return 124, "", f"Command timed out after {timeout_s:.1f}s"
    except (OSError, subprocess.SubprocessError) as exc:
        return 1, "", str(exc)

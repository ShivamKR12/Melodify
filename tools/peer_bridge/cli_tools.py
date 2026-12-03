"""Structured, secret-redacted `git`, `gh`, and `adb` runners for local and peer testing."""

from __future__ import annotations

import os
import re
import shutil
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from tools.peer_bridge.android_tools import find_adb_executable
from tools.peer_bridge.process_utils import run_hidden_process
from tools.peer_bridge.security import redact_sensitive_text

MAX_CLI_OUTPUT_CHARS = 32 * 1024
_SAFE_SERIAL_RE = re.compile(r"^[A-Za-z0-9_.:@+-]{1,80}$")

_READ_ONLY_SUBCOMMANDS: Dict[str, set[str]] = {
    "git": {
        "status",
        "log",
        "show",
        "diff",
        "branch",
        "tag",
        "rev-parse",
        "ls-files",
        "describe",
        "remote",
        "stash",
    },
    "gh": {"status", "pr", "issue", "run", "workflow", "repo", "release", "api"},
    "adb": {"devices", "version", "get-state", "get-serialno", "logcat", "bugreport", "shell"},
}

_VERIFY_EXTRA_SUBCOMMANDS: Dict[str, set[str]] = {
    "git": {"fetch", "pull", "checkout", "switch", "merge-base"},
    "gh": set(),
    "adb": {"install", "uninstall", "push", "pull", "forward", "reverse", "start-server", "wait-for-device"},
}


def find_git_executable() -> Optional[str]:
    found = shutil.which("git")
    if found:
        return found
    for candidate in (
        Path(r"C:\Program Files\Git\cmd\git.exe"),
        Path(r"C:\Program Files\Git\bin\git.exe"),
    ):
        if candidate.exists():
            return str(candidate)
    return None


def find_gh_executable() -> Optional[str]:
    found = shutil.which("gh")
    if found:
        return found
    local_app = os.environ.get("LOCALAPPDATA", "")
    candidates = [Path(r"C:\Program Files\GitHub CLI\gh.exe")]
    if local_app:
        candidates.append(Path(local_app) / "Programs" / "GitHub CLI" / "gh.exe")
    for candidate in candidates:
        if candidate.exists():
            return str(candidate)
    return None


def _normalize_args(args: Iterable[Any]) -> List[str]:
    cleaned: List[str] = []
    for item in args:
        s = str(item)
        if "\x00" in s:
            raise ValueError("Null bytes are not allowed in CLI arguments.")
        cleaned.append(s)
    if not cleaned:
        raise ValueError("args must be a non-empty list of CLI arguments.")
    return cleaned


def _check_policy(
    tool: str,
    args: List[str],
    *,
    mode: str = "full",
    allow_destructive: bool = False,
) -> None:
    if mode == "disabled":
        raise PermissionError(f"CLI execution is disabled on this host (cli_access_mode='disabled').")

    lower = [a.lower() for a in args]
    sub = lower[0]
    joined = " ".join(lower)

    # Always block secret/credential dumping regardless of mode.
    if tool == "gh" and len(lower) >= 2 and lower[0] == "auth" and lower[1] == "token":
        raise PermissionError("`gh auth token` is blocked to prevent leaking credentials.")
    if tool == "git" and (sub == "credential" or sub.startswith("credential-")):
        raise PermissionError("`git credential` commands are blocked to prevent leaking credentials.")

    if mode == "read_only":
        if sub not in _READ_ONLY_SUBCOMMANDS.get(tool, set()):
            raise PermissionError(f"`{tool} {sub}` is blocked in cli_access_mode='read_only'.")
        if tool == "gh" and len(lower) >= 2 and lower[1] not in {"list", "view", "status", "checks", "diff"}:
            raise PermissionError(f"`gh {' '.join(lower[:2])}` is blocked in cli_access_mode='read_only'.")
        if tool == "git" and sub == "branch" and any(f in lower for f in ("-d", "-D", "-m", "-M")):
            raise PermissionError("Mutating `git branch` flags are blocked in read_only mode.")

    elif mode == "verify":
        allowed = _READ_ONLY_SUBCOMMANDS.get(tool, set()) | _VERIFY_EXTRA_SUBCOMMANDS.get(tool, set())
        if sub not in allowed:
            raise PermissionError(f"`{tool} {sub}` is blocked in cli_access_mode='verify'.")

    if not allow_destructive:
        if tool == "git":
            if sub == "reset" and "--hard" in lower:
                raise PermissionError("`git reset --hard` requires allow_destructive_cli=true.")
            if sub == "clean" and any(f.startswith("-") and "f" in f for f in lower[1:]):
                raise PermissionError("`git clean -f` requires allow_destructive_cli=true.")
            if sub == "push" and any(
                f in ("-f", "--force", "--force-with-lease") or f.startswith("--force=")
                for f in lower[1:]
            ):
                raise PermissionError("Force-pushing requires allow_destructive_cli=true.")
            if sub in {"filter-branch", "filter-repo"}:
                raise PermissionError(f"`git {sub}` requires allow_destructive_cli=true.")
        elif tool == "gh":
            if len(lower) >= 2 and lower[0] == "repo" and lower[1] == "delete":
                raise PermissionError("`gh repo delete` requires allow_destructive_cli=true.")
            if len(lower) >= 2 and lower[0] == "secret" and lower[1] in {"set", "delete"}:
                raise PermissionError("`gh secret` mutations require allow_destructive_cli=true.")
        elif tool == "adb":
            if sub in {"sideload", "root", "remount", "disable-verity"}:
                raise PermissionError(f"`adb {sub}` requires allow_destructive_cli=true.")
            if sub == "reboot" and any(x in joined for x in ("bootloader", "recovery", "fastboot")):
                raise PermissionError("`adb reboot bootloader/recovery` requires allow_destructive_cli=true.")


def _truncate_redacted(text: str) -> tuple[str, bool]:
    redacted = redact_sensitive_text(text)
    if len(redacted) <= MAX_CLI_OUTPUT_CHARS:
        return redacted, False
    return redacted[:MAX_CLI_OUTPUT_CHARS] + "\n...[truncated]", True


def run_cli_tool(
    tool: str,
    args: Iterable[Any],
    *,
    workspace_root: str = "",
    android_sdk_root: str = "",
    serial: str = "",
    cli_access_mode: str = "full",
    allow_destructive_cli: bool = False,
    timeout_s: float = 30.0,
) -> Dict[str, Any]:
    """Run `git`, `gh`, or `adb` safely (`shell=False`, hidden window, redacted output)."""
    if tool not in {"git", "gh", "adb"}:
        raise ValueError(f"Unsupported CLI tool: {tool}")

    clean_args = _normalize_args(args)
    _check_policy(
        tool,
        clean_args,
        mode=(cli_access_mode or "full").strip().lower(),
        allow_destructive=bool(allow_destructive_cli),
    )

    if tool == "git":
        exe = find_git_executable()
    elif tool == "gh":
        exe = find_gh_executable()
    else:
        exe = find_adb_executable(android_sdk_root)

    if not exe:
        return {
            "ok": False,
            "tool": tool,
            "error": f"`{tool}` executable was not found on this machine.",
            "returncode": 127,
            "stdout": "",
            "stderr": "",
        }

    cmd = [exe]
    if tool == "adb" and serial and serial.strip():
        clean_serial = serial.strip()
        if not _SAFE_SERIAL_RE.match(clean_serial):
            raise ValueError(f"Invalid adb device serial: '{serial}'")
        cmd.extend(["-s", clean_serial])
    cmd.extend(clean_args)

    cwd = workspace_root if (workspace_root and Path(workspace_root).exists()) else "."
    bounded_timeout = max(1.0, min(float(timeout_s or 30.0), 120.0))
    rc, stdout, stderr = run_hidden_process(cmd, cwd=cwd, timeout_s=bounded_timeout)

    out_clean, out_trunc = _truncate_redacted(stdout)
    err_clean, err_trunc = _truncate_redacted(stderr)

    return {
        "ok": rc == 0,
        "tool": tool,
        "args": clean_args,
        "returncode": rc,
        "stdout": out_clean,
        "stderr": err_clean,
        "truncated": out_trunc or err_trunc,
    }

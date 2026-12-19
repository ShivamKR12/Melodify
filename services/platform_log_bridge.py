"""Platform Log Bridge — bounded in-app JSONL capture for SDL + Android state.

This module provides a lightweight, bounded append-only JSONL log (platform.jsonl)
that records SDL/Window events, Android lifecycle callbacks, and critical state
transitions. It is intentionally designed to NEVER initialize before app startup
(GEMINI.md §11, OI-014): the bridge is lazily created on first `record()` call
and does zero I/O or thread work at import time.

All entries are primitive JSON types only (str, int, float, bool, null) — no
objects, tuples, or custom types. Sensitive data (URLs, tokens, cookies) is
redacted via the existing `services.logger.redact_sensitive_text` before write.

The log file is rotated at ~500 KiB (configurable) with a single backup file,
ensuring bounded disk usage on device. A background worker thread handles
writes so the UI thread never blocks.

Usage:
    from services.platform_log_bridge import get_platform_log_bridge
    bridge = get_platform_log_bridge()
    bridge.record("sdl_window", "focus_lost", attrs={"has_focus": False})
"""

from __future__ import annotations

import json
import os
import queue
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional


# Configuration constants
_MAX_LOG_SIZE_BYTES = 512 * 1024  # ~500 KiB before rotation
_MAX_BACKUP_FILES = 1  # Keep platform.jsonl.1 as single backup
_WRITE_QUEUE_MAXSIZE = 2000  # Bounded queue to prevent OOM
_WORKER_SHUTDOWN_TIMEOUT = 2.0  # Seconds to wait for worker on stop


_SECRET_KEY_PARTS_BRIDGE = (
    "token", "secret", "password", "cookie", "authorization", "signature",
    "po_token", "sig", "api_key", "apikey", "credential",
)


def _redact_attrs(attrs: dict) -> dict:
    """Redact secret-keyed values; scrub strings. Worker-thread only.

    The lazy youtube_extractor import (heavy: logger JNI/mkdir/write-probe)
    must never run on a caller thread. Non-string values pass through
    (nested snapshot dicts are redacted at capture time).
    """
    safe: dict[str, Any] = {}
    for k, v in attrs.items():
        if any(part in str(k).lower() for part in _SECRET_KEY_PARTS_BRIDGE):
            safe[k] = "<redacted>"
        elif isinstance(v, str):
            try:
                from services.youtube_extractor import redact_sensitive_text as _rs

                safe[k] = _rs(v)
            except Exception:
                safe[k] = "<redaction-failed>"
        else:
            safe[k] = v
    return safe


class _PlatformLogWorker(threading.Thread):
    """Daemon worker thread that drains the write queue to disk."""

    def __init__(self, log_path: Path, backup_path: Path):
        super().__init__(name="melodify-platform-log", daemon=True)
        self._log_path = log_path
        self._backup_path = backup_path
        self._queue: "queue.Queue[Optional[dict]]" = queue.Queue(maxsize=_WRITE_QUEUE_MAXSIZE)
        self._stop_event = threading.Event()
        try:
            self._current_size = log_path.stat().st_size if log_path.exists() else 0
        except Exception:
            self._current_size = 0

    def run(self) -> None:
        while True:
            try:
                entry = self._queue.get(timeout=0.1)
            except queue.Empty:
                if self._stop_event.is_set():
                    break
                continue
            if entry is None:  # Sentinel for shutdown
                break
            try:
                self._write_entry(entry)
            except Exception:
                # Swallow write errors — telemetry must never crash the app
                pass
            finally:
                self._queue.task_done()

    def _write_entry(self, entry: dict) -> None:
        # Redact on this worker thread (never the caller/UI thread): the lazy
        # youtube_extractor import must not run during record().
        if isinstance(entry.get("a"), dict):
            entry = {**entry, "a": _redact_attrs(entry["a"])}
        line = json.dumps(entry, separators=(",", ":"), ensure_ascii=False, default=str) + "\n"
        line_bytes = line.encode("utf-8")

        # Rotate if this write would exceed max size
        if self._current_size + len(line_bytes) > _MAX_LOG_SIZE_BYTES:
            self._rotate()

        # Append to main log
        with open(self._log_path, "ab") as f:
            f.write(line_bytes)
        self._current_size += len(line_bytes)

    def _rotate(self) -> None:
        """Rotate current log to backup, truncate main."""
        try:
            if self._backup_path.exists():
                self._backup_path.unlink()
            if self._log_path.exists():
                self._log_path.rename(self._backup_path)
            self._current_size = 0
        except Exception:
            pass

    def enqueue(self, entry: dict) -> bool:
        """Add entry to queue. Returns False if queue is full (non-blocking)."""
        try:
            self._queue.put_nowait(entry)
            return True
        except queue.Full:
            return False

    def stop(self, timeout: float = _WORKER_SHUTDOWN_TIMEOUT) -> None:
        """Enqueue the drain sentinel first, join, then signal stop."""
        try:
            self._queue.put_nowait(None)
        except queue.Full:
            pass
        self.join(timeout=timeout)
        self._stop_event.set()


class PlatformLogBridge:
    """Bounded in-app platform state log (platform.jsonl)."""

    def __init__(self, log_dir: Optional[Path] = None):
        self._log_dir = log_dir or self._default_log_dir()
        self._log_path = self._log_dir / "platform.jsonl"
        self._backup_path = self._log_dir / "platform.jsonl.1"
        self._worker: Optional[_PlatformLogWorker] = None
        self._lock = threading.Lock()
        self._initialized = False

    @staticmethod
    def _default_log_dir() -> Path:
        """Resolve the platform log directory.
        
        On Android: <user_data_dir>/logs
        On Desktop: ~/.melodify/logs (or MELODIFY_LOG_DIR env var, or cwd/logs)
        """
        try:
            from kivy.utils import platform

            if platform == "android":
                # Never fall through to cwd on Android (unwritable): resolve
                # only app-private locations; init failure retries per record.
                try:
                    from android.storage import app_storage_path

                    return Path(app_storage_path()) / "logs"
                except Exception:
                    pass
                android_private = os.environ.get("ANDROID_PRIVATE")
                if android_private:
                    return Path(android_private) / "logs"
                try:
                    from kivy.app import App

                    app = App.get_running_app()
                    if app is not None and getattr(app, "user_data_dir", None):
                        return Path(app.user_data_dir) / "logs"
                except Exception:
                    pass
                return Path(android_private or ".") / "logs"
        except Exception:
            pass
        # Desktop fallback: ~/.melodify/logs per H3
        env_dir = os.environ.get("MELODIFY_LOG_DIR")
        if env_dir:
            return Path(env_dir)
        return Path.home() / ".melodify" / "logs"

    def _ensure_initialized(self) -> None:
        """Lazily initialize the log directory and worker thread.
        
        This is called on first record() — NEVER at import time.
        """
        with self._lock:
            if self._initialized:
                return
            try:
                self._log_dir.mkdir(parents=True, exist_ok=True)
                self._worker = _PlatformLogWorker(self._log_path, self._backup_path)
                self._worker.start()
                self._initialized = True
            except Exception:
                # Transient failure (e.g. scoped-storage race): leave
                # _initialized False so the next record() retries instead of
                # silently disabling logging for the process lifetime.
                self._worker = None

    def record(
        self,
        category: str,
        event: str,
        *,
        attrs: Optional[dict[str, Any]] = None,
        trace_id: Optional[str] = None,
        origin: Optional[str] = None,
    ) -> bool:
        """Record a platform event to the JSONL log.
        
        Args:
            category: High-level category (e.g., "sdl_window", "android_lifecycle", "audio_focus")
            event: Specific event name (e.g., "focus_gained", "on_pause", "focus_lost")
            attrs: Optional dict of primitive attributes (will be redacted)
            trace_id: Optional correlation ID for tracing related events
            origin: Optional source location (file:function) for debugging
            
        Returns:
            True if enqueued, False if queue full (backpressure)
        """
        self._ensure_initialized()
        if self._worker is None:
            return False

        # Build entry with only primitive JSON types
        entry: dict[str, Any] = {
            "ts": time.time(),
            "ts_iso": datetime.now(timezone.utc).replace(tzinfo=None).isoformat() + "Z",
            "cat": category,
            "evt": event,
        }
        if trace_id:
            entry["tid"] = trace_id
        if origin:
            entry["src"] = origin
        if attrs:
            # Stored raw; redaction happens on the bridge worker thread in
            # _write_entry so callers (incl. the UI thread) never import
            # youtube_extractor or pay redaction cost inline.
            entry["a"] = dict(attrs)

        return self._worker.enqueue(entry)

    def stop(self) -> None:
        """Stop the background worker and flush remaining entries."""
        with self._lock:
            if self._worker:
                self._worker.stop()
                self._worker = None
            self._initialized = False


# Module-level singleton accessor
_bridge_instance: Optional[PlatformLogBridge] = None
_bridge_lock = threading.Lock()


def get_platform_log_bridge(log_dir: Optional[Path] = None) -> PlatformLogBridge:
    """Get the singleton PlatformLogBridge instance.
    
    The bridge is lazily initialized on first call — no I/O at import time.
    """
    global _bridge_instance
    with _bridge_lock:
        if _bridge_instance is None:
            _bridge_instance = PlatformLogBridge(log_dir)
        return _bridge_instance


def shutdown_platform_log_bridge() -> None:
    """Shutdown the platform log bridge (for testing or app stop)."""
    global _bridge_instance
    with _bridge_lock:
        if _bridge_instance:
            _bridge_instance.stop()
            _bridge_instance = None
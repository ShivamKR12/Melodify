"""Debug-gated Perfetto/ATRACE section tracing for Melodify (DEC-026 part 4).

Nothing is emitted unless tracing is explicitly enabled with the
``MELODIFY_PERFETTO=1`` environment variable on Android. Production startup
therefore pays only one boolean check. When enabled, sections are emitted via
``android.os.Trace.beginSection/endSection`` and mirrored into a bounded
in-memory list so a device pass can report timings without a host trace.

Host capture (Android 10+)::

    adb shell perfetto -o /sdcard/melodify.perfetto-trace -t 12s -b 16mb \
        sched freq gfx am wm
    adb pull /sdcard/melodify.perfetto-trace docs/performance/

Open the .perfetto-trace at https://ui.perfetto.dev for frame/slice analysis.
"""
from __future__ import annotations

import os
import threading
import time
from collections import deque
from contextlib import contextmanager
from typing import Any, Deque, Dict, Iterator, Optional


class NullTraceApi:
    """No-op stand-in used off-device and in tests."""

    @staticmethod
    def beginSection(name: str) -> None:  # noqa: N802 - Android API spelling
        return None

    @staticmethod
    def endSection() -> None:  # noqa: N802
        return None


class PerfettoTraceService:
    """Emit Android trace sections only when explicitly enabled."""

    def __init__(self, enabled: Optional[bool] = None, trace_api: Any = None, max_records: int = 256):
        if enabled is None:
            from kivy.utils import platform

            enabled = False
            if os.environ.get("MELODIFY_PERFETTO") == "1" and platform == "android":
                enabled = True
            elif platform == "android":
                # Debug-only on-device toggle: a debug APK is run-as accessible,
                # so `run-as <pkg> touch files/perfetto_enabled` enables tracing
                # without rebuilding or shipping an env var in release builds.
                try:
                    from kivy.app import App

                    app = App.get_running_app()
                    if app is not None and app.user_data_dir:
                        enabled = os.path.exists(
                            os.path.join(app.user_data_dir, "perfetto_enabled")
                        )
                except Exception:
                    pass
        self._enabled = bool(enabled)
        self._trace_api = trace_api
        self._lock = threading.RLock()
        self._active: Optional[str] = None
        self._active_started = 0.0
        self._records: Deque[Dict[str, Any]] = deque(maxlen=max(0, int(max_records)))
        self._first_tap_done = False

    @property
    def enabled(self) -> bool:
        return self._enabled

    def _api(self):
        if self._trace_api is not None:
            return self._trace_api
        try:
            from jnius import autoclass

            self._trace_api = autoclass("android.os.Trace")
        except Exception:
            self._trace_api = NullTraceApi
        return self._trace_api

    def begin(self, name: str) -> None:
        if not self._enabled or not name:
            return
        with self._lock:
            if self._active is not None:
                self.end()
            self._active = str(name)[:120]
            self._active_started = time.perf_counter()
        try:
            self._api().beginSection(self._active)
        except Exception:
            pass

    def end(self) -> None:
        if not self._enabled:
            return
        with self._lock:
            name, started = self._active, self._active_started
            self._active = None
            if name:
                self._records.append({
                    "section": name,
                    "duration_ms": round((time.perf_counter() - started) * 1000.0, 3),
                })
        if name:
            try:
                self._api().endSection()
            except Exception:
                pass

    @contextmanager
    def section(self, name: str) -> Iterator[None]:
        self.begin(name)
        try:
            yield
        finally:
            self.end()

    def trace_first_tap(self) -> bool:
        """Start a one-shot 'first_tap' section; returns True if it began."""
        if not self._enabled or self._first_tap_done:
            return False
        self._first_tap_done = True
        self.begin("first_tap")
        return True

    def records(self) -> list:
        with self._lock:
            return list(self._records)

    def clear(self) -> None:
        with self._lock:
            self._records.clear()
            self._active = None
            self._first_tap_done = False


_SERVICE: Optional[PerfettoTraceService] = None
_SERVICE_LOCK = threading.Lock()


def get_trace_service() -> PerfettoTraceService:
    global _SERVICE
    with _SERVICE_LOCK:
        if _SERVICE is None:
            _SERVICE = PerfettoTraceService()
            try:
                from services.logger import get_logger

                get_logger("Perfetto").info(
                    "trace service initialised: enabled=%s env=%s",
                    _SERVICE.enabled,
                    os.environ.get("MELODIFY_PERFETTO", ""),
                )
            except Exception:
                pass
        return _SERVICE

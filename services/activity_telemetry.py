"""Unified activity, metric and trace telemetry for Melodify.

Three complementary layers feed one append-only store:

* **Activity events** - explicit user actions (button/list/chip taps) and
  implicit app actions (lifecycle, navigation, playback, search, workers).
* **Metrics** - periodic snapshots of the existing ``PerformanceTelemetry``.
* **Traces** - correlation ids linking an action to its async completion and
  to any error that originated from it.

All persistence happens on a daemon worker thread; no widget or Kivy property
is touched from that thread (GEMINI.md section 13). Before anything is written
or served, attributes are passed through the project's existing secret
redaction helper so signed URLs, PO tokens, cookies and credentials never
leave the process.
"""

from __future__ import annotations

import contextlib
import json
import os
import sys
import queue
import re
import threading
import time
import traceback
import uuid
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterator, Optional

from services.telemetry_service import get_telemetry
from services.platform_log_bridge import get_platform_log_bridge

# Optional override for the telemetry base directory (used by tests to redirect
# persistence to a temp dir without constructing a new instance).
_LOG_DIR = None

_SECRET_KEY_PARTS = (
    "token", "secret", "password", "cookie", "authorization", "signature",
    "po_token", "sig", "api_key", "apikey", "credential",
)
_HIGH_VOLUME_EVENTS = ("on_text", "on_touch_move", "on_scroll_move", "on_progress")

# KV handlers of the form ``app.<obj>.<method>()`` call the controller directly
# and bypass ``install_app_action_hook``. They are instrumented at their source
# instead so the event carries domain meaning (playback/favorite) rather than a
# generic tap. ``tests/test_telemetry_coverage.py`` locks this contract.
INSTRUMENTED_CONTROLLER_METHODS = frozenset({
    "player_controller.toggle_play",
    "player_controller.toggle_favorite",
    "player_controller.prev_track",
    "player_controller.next_track",
    "player_controller.toggle_shuffle",
    "player_controller.toggle_repeat",
})


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def _redact(value: Any, depth: int = 0) -> Any:
    """Recursively redact secrets from telemetry attributes."""
    if depth > 6:
        return "<max-depth>"
    if isinstance(value, dict):
        out: Dict[str, Any] = {}
        for key, item in value.items():
            k = str(key)
            if any(part in k.lower() for part in _SECRET_KEY_PARTS):
                out[k] = "<redacted>"
            else:
                out[k] = _redact(item, depth + 1)
        return out
    if isinstance(value, (list, tuple, set)):
        return [_redact(v, depth + 1) for v in list(value)[:50]]
    if isinstance(value, (str, bytes)):
        try:
            from services.youtube_extractor import redact_sensitive_text  # noqa: E402

            return redact_sensitive_text(value)
        except Exception:
            return "<redaction-failed>"
    if isinstance(value, (int, float, bool)) or value is None:
        return value
    return str(type(value).__name__)


def _origin() -> str:
    """Return the first non-telemetry stack frame as ``file:line:function``.

    Uses ``sys._getframe`` rather than ``traceback.extract_stack``: extracting
    a stack resolves source lines through linecache, which costs ~0.5-1 ms per
    event. Because every settings toggle, tap and playback transition emits
    telemetry, that overhead showed up directly on the UI thread (40
    ``set_setting`` calls measured 35 ms in a loaded test). Walking raw frames
    is a few microseconds and never touches disk.
    """
    try:
        frame = sys._getframe(1)
        while frame is not None:
            path = (frame.f_code.co_filename or "").replace("\\", "/")
            if (
                "/activity_telemetry.py" not in path
                and "/telemetry_http.py" not in path
                and "/kivy/_event" not in path
            ):
                return (
                    f"{os.path.basename(path)}:"
                    f"{frame.f_lineno}:{frame.f_code.co_name}"
                )
            frame = frame.f_back
    except Exception:
        pass
    return "unknown:0:unknown"


class ActivityTelemetry:
    """Process-wide structured telemetry collector and exporter."""

    def __init__(self, base_dir: Optional[str] = None, max_events: int = 5000):
        self._lock = threading.RLock()
        self._enabled = True
        self._http_enabled = True
        self._max_events = max(100, int(max_events))
        self._events: deque[Dict[str, Any]] = deque(maxlen=self._max_events)
        self._errors: deque[Dict[str, Any]] = deque(maxlen=500)
        self._metric_snapshots: deque[Dict[str, Any]] = deque(maxlen=500)
        self._seq = 0
        self._session_id = uuid.uuid4().hex[:12]
        self._local = threading.local()
        self._queue: "queue.Queue[Optional[Dict[str, Any]]]" = queue.Queue(maxsize=20000)
        self._writer_thread: Optional[threading.Thread] = None
        self._stop = threading.Event()
        self._base_dir = base_dir or self._default_dir()
        self._started = False
        self._dispatch_hook_installed = False
        # Window-level gesture capture (see _install_touch_hook). Kept explicit
        # so startup telemetry can report whether capture is actually live.
        self._touch_hook_active = False
        self._touch_hook_error = ""
        self._tap_slop_px = None
        # Platform log bridge integration (OI-064)
        self._platform_bridge = None
        # Main-thread (SDLThread) stall watchdog
        self._main_thread_id: Optional[int] = threading.main_thread().ident
        self._heartbeat_mono: float = time.monotonic()
        self._heartbeat_installed: bool = False
        self._app_paused: bool = False
        self._last_stall_dump_mono: float = 0.0

    @staticmethod
    def _default_dir() -> str:
        if _LOG_DIR is not None:
            return str(_LOG_DIR)
        try:
            from kivy.utils import platform

            if platform == "android":
                from kivy.app import App

                app = App.get_running_app()
                if app is not None:
                    return os.path.join(app.user_data_dir, "telemetry")
            from kivy.app import App

            app = App.get_running_app()
            if app is not None:
                return os.path.join(app.user_data_dir, "telemetry")
        except Exception:
            pass
        # Desktop fallback: share user_data_dir/logs with platform_log_bridge (H2)
        try:
            from kivy.app import App
            app = App.get_running_app()
            if app is not None and getattr(app, "user_data_dir", None):
                return os.path.join(app.user_data_dir, "telemetry")
        except Exception:
            pass
        return os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "telemetry")

    # ---------------------------------------------------------------- lifecycle
    def start(self) -> str:
        """Start background persistence and central action capture (idempotent)."""
        with self._lock:
            if self._started:
                return self._session_id
            self._started = True
            self._stop.clear()
        try:
            os.makedirs(self._base_dir, exist_ok=True)
        except Exception:
            pass
        self._writer_thread = threading.Thread(
            target=self._writer_loop, name="telemetry-writer", daemon=True
        )
        self._writer_thread.start()
        self._install_touch_hook()
        self._install_excepthooks()
        # Initialize platform log bridge (OI-064) — share user_data_dir/logs with bootstrap
        # unless tests explicitly override _LOG_DIR to isolate a temp dir.
        try:
            log_dir = (
                Path(self._base_dir) / "logs"
                if _LOG_DIR is not None
                else Path(self._base_dir).parent / "logs"
            )
            self._platform_bridge = get_platform_log_bridge(log_dir)
        except Exception:
            self._platform_bridge = None
        self.record("lifecycle", "telemetry_started", origin=_origin(), attrs={
            "session_id": self._session_id,
            "base_dir": self._base_dir,
            "touch_hook": self._touch_hook_active,
            "touch_hook_error": self._touch_hook_error,
        })
        return self._session_id

    def stop(self) -> None:
        self.record("lifecycle", "telemetry_stopped", origin=_origin())
        self._uninstall_touch_hook()
        # Stop platform log bridge (OI-064)
        if self._platform_bridge:
            try:
                self._platform_bridge.stop()
            except Exception:
                pass
        self._stop.set()
        try:
            self._queue.put_nowait(None)
        except queue.Full:
            pass
        if self._writer_thread is not None:
            self._writer_thread.join(timeout=2.0)
        with self._lock:
            self._started = False

    def set_enabled(self, enabled: bool) -> None:
        with self._lock:
            self._enabled = bool(enabled)
        if enabled and not self._started:
            self.start()

    def set_http_enabled(self, enabled: bool) -> None:
        with self._lock:
            self._http_enabled = bool(enabled)

    @property
    def enabled(self) -> bool:
        return self._enabled

    @property
    def touch_hook_active(self) -> bool:
        """True when the Window gesture hook is installed and capturing."""
        return self._touch_hook_active

    @property
    def touch_hook_error(self) -> str:
        return self._touch_hook_error

    @property
    def http_enabled(self) -> bool:
        return self._http_enabled

    @property
    def base_dir(self) -> str:
        return self._base_dir

    # ---------------------------------------------------------------- tracing
    def trace_id(self) -> Optional[str]:
        return getattr(self._local, "trace_id", None)

    def start_trace(self, name: str, parent_id: Optional[str] = None) -> str:
        tid = uuid.uuid4().hex[:12]
        self._local.trace_id = tid
        self.record("trace", "trace_started", origin=_origin(), trace_id=tid,
                    parent_id=parent_id, attrs={"name": str(name)})
        return tid

    def end_trace(self, trace_id: Optional[str] = None, name: str = "") -> None:
        tid = trace_id or self.trace_id()
        self.record("trace", "trace_finished", origin=_origin(), trace_id=tid,
                    attrs={"name": str(name)})
        self._local.trace_id = None

    @contextlib.contextmanager
    def traced(self, name: str, parent_id: Optional[str] = None) -> Iterator[str]:
        tid = self.start_trace(name, parent_id=parent_id)
        try:
            yield tid
        except Exception as exc:
            self.record_error(exc, trace_id=tid, attrs={"trace_name": name})
            raise
        finally:
            self.end_trace(tid, name)

    def bind_trace(self, trace_id: Optional[str]) -> None:
        """Bind a captured trace id inside a worker thread (explicit propagation)."""
        self._local.trace_id = trace_id

    def child_event(self, category: str, name: str, parent_id: Optional[str], **kwargs):
        return self.record(category, name, parent_id=parent_id, **kwargs)

    # ---------------------------------------------------------------- recording
    def record(
        self,
        category: str,
        name: str,
        *,
        origin: Optional[str] = None,
        trace_id: Optional[str] = None,
        parent_id: Optional[str] = None,
        duration_ms: Optional[float] = None,
        attrs: Optional[Dict[str, Any]] = None,
        level: str = "info",
    ) -> Optional[Dict[str, Any]]:
        if not self._enabled or str(name).rsplit(".", 1)[-1] in _HIGH_VOLUME_EVENTS:
            return None
        with self._lock:
            self._seq += 1
            event = {
                "seq": self._seq,
                "id": uuid.uuid4().hex[:12],
                "session_id": self._session_id,
                "ts_utc": _utc_now(),
                "t_monotonic_ms": round(time.perf_counter() * 1000.0, 3),
                "category": str(category),
                "name": str(name),
                "level": str(level),
                "origin": origin or _origin(),
                "thread": threading.current_thread().name,
                "trace_id": trace_id or self.trace_id(),
                "parent_id": parent_id,
                "duration_ms": round(float(duration_ms), 3) if duration_ms is not None else None,
                "attrs": _redact(attrs or {}),
            }
            self._events.append(event)
        try:
            self._queue.put_nowait({"kind": "event", "payload": event})
        except queue.Full:
            pass
        # Forward lifecycle/error events to platform bridge (OI-064)
        if self._platform_bridge and category in ("lifecycle", "error"):
            try:
                self._platform_bridge.record(category, name, attrs=attrs, trace_id=trace_id, origin=origin)
            except Exception:
                pass
        return event

    def record_error(
        self,
        exc: BaseException,
        *,
        trace_id: Optional[str] = None,
        attrs: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        entry = {
            "ts_utc": _utc_now(),
            "exception": type(exc).__name__,
            "message": _redact(str(exc)),
            "traceback": _redact(traceback.format_exc(limit=12)),
            "trace_id": trace_id or self.trace_id(),
            "origin": _origin(),
            "attrs": _redact(attrs or {}),
        }
        with self._lock:
            self._errors.append(entry)
        self.record("error", type(exc).__name__, level="error", trace_id=entry["trace_id"],
                    attrs={"message": entry["message"], "origin": entry["origin"]})
        try:
            self._queue.put_nowait({"kind": "error", "payload": entry})
        except queue.Full:
            pass
        # No direct bridge forward here: record("error", ...) above already
        # forwards (gated on _enabled), so errors are never double-written
        # or captured while telemetry is disabled.
        return entry

    def record_metric_snapshot(self) -> Dict[str, Any]:
        """Capture the current PerformanceTelemetry snapshot into the time series."""
        snap: Dict[str, Any] = {}
        try:
            snap = get_telemetry().snapshot(sample_rss_now=False)
        except Exception as exc:
            snap = {"error": type(exc).__name__}
        entry = {"ts_utc": _utc_now(), "session_id": self._session_id, "metrics": _redact(snap)}
        with self._lock:
            self._metric_snapshots.append(entry)
        try:
            self._queue.put_nowait({"kind": "metric", "payload": entry})
        except queue.Full:
            pass
        return entry

    # ---------------------------------------------------------------- hook setup
    def _install_touch_hook(self) -> None:
        """Record every completed tap / swipe / long-press gesture.

        Why the Window and not ``EventDispatcher.dispatch``? ``EventDispatcher``
        is a Cython extension type: assigning to ``EventDispatcher.dispatch``
        raises, and the previous implementation swallowed that exception, so the
        hook reported success while capturing nothing (the 2026-12-02 device
        log had **zero** ``user_action`` rows). ``Window`` is a plain Python
        class and fires ``on_touch_down/move/up`` for every pointer event,
        which makes it the reliable, widget-class-agnostic capture point.
        """
        if self._touch_hook_active:
            return
        try:
            from kivy.core.window import Window

            Window.bind(
                on_touch_down=self._on_window_touch_down,
                on_touch_move=self._on_window_touch_move,
                on_touch_up=self._on_window_touch_up,
            )
            self._touch_hook_active = True
            self._touch_hook_error = ""
        except Exception as exc:
            # Never silent again: surface the failure in ``touch_hook_error``
            # and persist it as an event so the device log cannot lie.
            self._touch_hook_active = False
            self._touch_hook_error = f"{type(exc).__name__}: {exc}"
            self.record(
                "error", "touch_hook_install_failed", level="warning",
                attrs={"error": self._touch_hook_error},
            )

    def _uninstall_touch_hook(self) -> None:
        if not self._touch_hook_active:
            return
        try:
            from kivy.core.window import Window

            Window.unbind(
                on_touch_down=self._on_window_touch_down,
                on_touch_move=self._on_window_touch_move,
                on_touch_up=self._on_window_touch_up,
            )
        except Exception:
            pass
        self._touch_hook_active = False

    def _install_dispatch_hook(self) -> None:
        """Deprecated alias retained for callers written before the Window hook."""
        self._install_touch_hook()

    def _tap_slop(self) -> float:
        if self._tap_slop_px is None:
            try:
                from kivy.metrics import dp

                self._tap_slop_px = float(dp(12))
            except Exception:
                self._tap_slop_px = 12.0
        return self._tap_slop_px

    def _ud_keys(self) -> tuple[str, str, str]:
        p = f"_tel_{id(self)}"
        return f"{p}_pos", f"{p}_t", f"{p}_moved"

    def _on_window_touch_down(self, _window, touch) -> None:
        try:
            if not self._enabled or not getattr(touch, "is_touch", True):
                return
            k_pos, k_t, k_moved = self._ud_keys()
            ud = touch.ud
            if k_t in ud:
                return  # duplicate down for the same gesture
            ud[k_pos] = (float(touch.x), float(touch.y))
            ud[k_t] = time.perf_counter()
            ud[k_moved] = 0.0
        except Exception:
            pass

    def _on_window_touch_move(self, _window, touch) -> None:
        try:
            if not self._enabled:
                return
            k_pos, _k_t, k_moved = self._ud_keys()
            start = touch.ud.get(k_pos)
            if start is None:
                return
            dist = ((touch.x - start[0]) ** 2 + (touch.y - start[1]) ** 2) ** 0.5
            touch.ud[k_moved] = max(float(touch.ud.get(k_moved, 0.0)), dist)
        except Exception:
            pass

    def _on_window_touch_up(self, _window, touch) -> None:
        try:
            if not self._enabled:
                return
            ud = getattr(touch, "ud", None)
            if not ud:
                return
            k_pos, k_t, k_moved = self._ud_keys()
            t0 = ud.pop(k_t, None)
            if t0 is None:
                return
            start = ud.pop(k_pos, (touch.x, touch.y))
            moved = float(ud.pop(k_moved, 0.0))
            duration_ms = (time.perf_counter() - t0) * 1000.0
            dx = float(touch.x) - start[0]
            dy = float(touch.y) - start[1]

            attrs = self._describe_widget(self._pick_touch_target(touch.x, touch.y))
            attrs.update({
                "dx": round(dx, 1),
                "dy": round(dy, 1),
                "duration_ms": round(duration_ms, 1),
            })

            if moved <= self._tap_slop():
                name = "long_press" if duration_ms >= 600.0 else "tap"
            else:
                name = "swipe"
                if abs(dx) >= abs(dy):
                    attrs["direction"] = "right" if dx > 0 else "left"
                else:
                    attrs["direction"] = "up" if dy > 0 else "down"
            self.record("user_action", name, attrs=attrs)
        except Exception:
            pass

    @staticmethod
    def _deepest_widget(widget, x, y):
        """Return the topmost widget containing ``(x, y)`` in parent coordinates.

        Mirrors ``Widget.on_touch_down`` exactly: collide in parent space, then
        transform into local space before descending into children.
        """
        try:
            if not widget.collide_point(x, y):
                return None
            lx, ly = widget.to_local(x, y)
            for child in widget.children:
                hit = ActivityTelemetry._deepest_widget(child, lx, ly)
                if hit is not None:
                    return hit
            return widget
        except Exception:
            return None

    def _pick_touch_target(self, x, y):
        try:
            from kivy.core.window import Window

            for root in Window.children:
                hit = self._deepest_widget(root, x, y)
                if hit is not None:
                    return hit
        except Exception:
            pass
        return None

    @staticmethod
    def _describe_widget(widget) -> Dict[str, Any]:
        """Describe the tappable ancestor so events are readable in the log."""
        if widget is None:
            return {}
        node = widget
        # WindowBase.parent returns itself, so bound the walk explicitly.
        for _ in range(32):
            if node is None or hasattr(node, "on_release") or hasattr(node, "on_press"):
                break
            parent = getattr(node, "parent", None)
            node = None if parent is node else parent
        if node is None:
            node = widget
        screen = ""
        probe = widget
        for _ in range(32):
            if probe is None:
                break
            manager = getattr(probe, "manager", None)
            if manager is not None:
                screen = getattr(manager, "current", "") or ""
                break
            parent = getattr(probe, "parent", None)
            probe = None if parent is probe else parent
        text = getattr(node, "text", "") or getattr(node, "title", "")
        icon = getattr(node, "icon", "")
        return {
            "widget": type(node).__name__,
            "id": str(getattr(node, "id", "") or ""),
            "text": str(text)[:60],
            "icon": str(icon)[:40],
            "screen": str(screen),
            "disabled": bool(getattr(node, "disabled", False)),
        }

    def _install_excepthooks(self) -> None:
        original = getattr(sys, "excepthook", None)

        def hook(exc_type, exc, tb):
            try:
                self.record_error(exc, attrs={"exc_type": str(exc_type)})
            except Exception:
                pass
            if original is not None:
                original(exc_type, exc, tb)

        try:
            sys.excepthook = hook
        except Exception:
            pass
        try:
            original_thread_hook = threading.excepthook
        except Exception:
            original_thread_hook = None

        def thread_hook(args):
            try:
                self.record_error(args.exc_value, attrs={
                    "thread": getattr(args.thread, "name", ""),
                    "exc_type": str(args.exc_type),
                })
            except Exception:
                pass
            if original_thread_hook is not None:
                original_thread_hook(args)

        threading.excepthook = thread_hook

    # ---------------------------------------------------------------- persistence
    def _paths(self) -> Dict[str, str]:
        return {
            "events": os.path.join(self._base_dir, "events.jsonl"),
            "metrics": os.path.join(self._base_dir, "metrics.jsonl"),
            "errors": os.path.join(self._base_dir, "errors.jsonl"),
        }

    def _rotate_if_needed(self, path: str) -> None:
        try:
            if os.path.exists(path) and os.path.getsize(path) > 5 * 1024 * 1024:
                for idx in (2, 1):
                    src = f"{path}.{idx}"
                    dst = f"{path}.{idx + 1}"
                    if os.path.exists(src):
                        if os.path.exists(dst):
                            os.remove(dst)
                        os.rename(src, dst)
                os.rename(path, f"{path}.1")
        except Exception:
            pass

    def heartbeat(self, _dt=None) -> None:
        """Record a main-thread (SDLThread) Clock heartbeat for freeze detection."""
        self._heartbeat_mono = time.monotonic()
        self._heartbeat_installed = True

    def set_app_paused(self, paused: bool) -> None:
        """Suppress stall dumps while Android legitimately pauses the activity."""
        self._app_paused = bool(paused)
        if not paused:
            self._heartbeat_mono = time.monotonic()

    def _check_main_thread_stall(self, paths: Dict[str, str]) -> None:
        """Emit a main-thread Python stack snapshot if Clock stalls >= 2.5s while foregrounded."""
        if not self._heartbeat_installed or self._app_paused or self._main_thread_id is None:
            return
        now = time.monotonic()
        stalled_s = now - self._heartbeat_mono
        if stalled_s < 2.5 or (now - self._last_stall_dump_mono) < 10.0:
            return
        self._last_stall_dump_mono = now
        try:
            frame = sys._current_frames().get(self._main_thread_id)
            stack_lines = traceback.format_stack(frame)[-20:] if frame is not None else []
        except Exception:
            stack_lines = []
        stack_text = "".join(stack_lines)[-3500:]
        attrs = {
            "stalled_seconds": round(stalled_s, 2),
            "thread_id": self._main_thread_id,
            "stack": stack_text,
        }
        try:
            if self._platform_bridge is not None:
                self._platform_bridge.record(
                    "sdl_watchdog",
                    "main_thread_stall",
                    attrs=attrs,
                    origin="services/activity_telemetry.py:_check_main_thread_stall",
                )
        except Exception:
            pass
        try:
            with self._lock:
                self._seq += 1
                seq_val = self._seq
            payload = {
                "seq": seq_val,
                "id": uuid.uuid4().hex[:12],
                "session_id": self._session_id,
                "ts_utc": _utc_now(),
                "t_monotonic_ms": round(time.perf_counter() * 1000.0, 3),
                "category": "error",
                "name": "main_thread_stall",
                "level": "error",
                "origin": "services/activity_telemetry.py:_check_main_thread_stall",
                "thread": "telemetry-writer",
                "attrs": attrs,
            }
            os.makedirs(os.path.dirname(paths["errors"]), exist_ok=True)
            with open(paths["errors"], "a", encoding="utf-8") as fh:
                fh.write(json.dumps(payload, ensure_ascii=False, default=str) + "\n")
                fh.flush()
        except Exception:
            pass
        try:
            from services.logger import app_logger

            app_logger.error(f"[SDLThread Watchdog] Main thread stalled {stalled_s:.2f}s:\n{stack_text}")
        except Exception:
            pass

    def _writer_loop(self) -> None:
        paths = self._paths()
        batch: list[Dict[str, Any]] = []
        last_flush = time.monotonic()
        while not self._stop.is_set() or not self._queue.empty():
            self._check_main_thread_stall(paths)
            try:
                item = self._queue.get(timeout=0.25)
            except queue.Empty:
                item = None
            if item is None:
                if batch and (time.monotonic() - last_flush) >= 0.25:
                    self._flush_batch(paths, batch)
                    batch = []
                    last_flush = time.monotonic()
                if self._stop.is_set():
                    break
                continue
            batch.append(item)
            if len(batch) >= 100 or (time.monotonic() - last_flush) >= 0.25:
                self._flush_batch(paths, batch)
                batch = []
                last_flush = time.monotonic()
        if batch:
            self._flush_batch(paths, batch)

    def _flush_batch(self, paths: Dict[str, str], batch: list[Dict[str, Any]]) -> None:
        grouped: Dict[str, list[str]] = {"event": [], "metric": [], "error": []}
        for item in batch:
            kind = item.get("kind")
            if kind in grouped:
                grouped[kind].append(json.dumps(item.get("payload", {}), ensure_ascii=False, default=str))
        for kind, name_key in (("event", "events"), ("metric", "metrics"), ("error", "errors")):
            lines = grouped[kind]
            if not lines:
                continue
            path = paths[name_key]
            try:
                os.makedirs(os.path.dirname(path), exist_ok=True)
                self._rotate_if_needed(path)
                with open(path, "a", encoding="utf-8") as fh:
                    fh.write("\n".join(lines) + "\n")
            except Exception:
                pass

    # ---------------------------------------------------------------- export/query
    def snapshot(self, limit: int = 200) -> Dict[str, Any]:
        with self._lock:
            return {
                "session_id": self._session_id,
                "enabled": self._enabled,
                "http_enabled": self._http_enabled,
                "base_dir": self._base_dir,
                "events": list(self._events)[-max(1, int(limit)):],
                "errors": list(self._errors)[-100:],
                "metrics": get_telemetry().snapshot(sample_rss_now=False),
                "metric_history": list(self._metric_snapshots)[-100:],
                "counts": {
                    "events": len(self._events),
                    "errors": len(self._errors),
                    "metric_snapshots": len(self._metric_snapshots),
                },
            }

    def events_since(self, seq: int = 0, limit: int = 1000) -> list[Dict[str, Any]]:
        with self._lock:
            return [e for e in self._events if e["seq"] > seq][-max(1, int(limit)):]

    def export_zip(self) -> Optional[str]:
        """Create a shareable ZIP of events, metrics, errors and environment."""
        import zipfile

        os.makedirs(self._base_dir, exist_ok=True)
        out = os.path.join(self._base_dir, f"telemetry_export_{self._session_id}.zip")
        try:
            with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
                zf.writestr("snapshot.json", json.dumps(self.snapshot(limit=5000), ensure_ascii=False, indent=2, default=str))
                for name in ("events.jsonl", "metrics.jsonl", "errors.jsonl"):
                    path = os.path.join(self._base_dir, name)
                    if os.path.exists(path):
                        zf.write(path, name)
            return out
        except Exception:
            return None


_GLOBAL: Optional[ActivityTelemetry] = None
_GLOBAL_LOCK = threading.Lock()


def install_app_action_hook(app: Any, kv_dir: Optional[str] = None) -> int:
    """Wrap every ``app.<method>()`` KV binding to capture explicit actions.

    Parsing the .kv files avoids wrapping hundreds of unrelated internal
    methods. High-frequency text/scroll callbacks are skipped deliberately.
    """
    import functools

    if kv_dir is None:
        kv_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "views")
    names: set[str] = set()
    try:
        for root, _dirs, files in os.walk(kv_dir):
            for filename in files:
                if not filename.endswith(".kv"):
                    continue
                with open(os.path.join(root, filename), "r", encoding="utf-8", errors="replace") as fh:
                    text = fh.read()
                names.update(re.findall(r"\bapp\.([A-Za-z_]\w*)\s*\(", text))
    except Exception:
        return 0

    wrapped = 0
    telemetry = get_activity_telemetry()
    skip_fragments = ("on_text", "on_scroll", "on_touch", "_sample", "_update")
    for name in sorted(names):
        if any(frag in name for frag in skip_fragments):
            continue
        original = getattr(app, name, None)
        if not callable(original) or getattr(original, "_telemetry_wrapped", False):
            continue

        @functools.wraps(original)
        def wrapper(*args, _name=name, _original=original, **kwargs):
            telemetry.record(
                "app_action", f"app.{_name}", origin=f"kv:{_name}",
                attrs={"method": _name, "args": [str(a)[:80] for a in args[:3]]},
            )
            return _original(*args, **kwargs)

        wrapper._telemetry_wrapped = True
        try:
            setattr(app, name, wrapper)
            wrapped += 1
        except Exception:
            pass
    return wrapped


def get_activity_telemetry() -> ActivityTelemetry:
    global _GLOBAL
    with _GLOBAL_LOCK:
        if _GLOBAL is None:
            _GLOBAL = ActivityTelemetry()
        return _GLOBAL


def log_event(category: str, event: str, **attrs: Any) -> None:
    """Fire-and-forget structured event for implicit app activity.

    Safe to call from any thread (including DB workers, extractor threads and
    audio callbacks): the record path only appends to an in-memory deque and a
    bounded queue, and never raises. Callers should not need a try/except.

    The second parameter is named ``event`` (not ``name``) so callers may pass
    ``name=...`` as a free-form attribute, e.g. a playlist name.
    """
    try:
        get_activity_telemetry().record(category, event, attrs=attrs or None)
    except Exception:
        pass


def shutdown_activity_telemetry() -> None:
    """Stop and clear the global activity telemetry instance."""
    global _GLOBAL
    with _GLOBAL_LOCK:
        instance = _GLOBAL
        _GLOBAL = None
    if instance is not None:
        try:
            instance.stop()
        except Exception:
            pass

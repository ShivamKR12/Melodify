"""Android System State Capture — bounded, event-triggered snapshots.

This module captures structured Android system state snapshots on demand and
periodically, triggered by lifecycle events. It uses only primitive JSON types,
redacts sensitive data, and runs on a bounded background worker to avoid UI
thread stalls (GEMINI.md §13).

CRITICAL: All JNI/UI View calls MUST happen on the main/UI thread.
The worker thread only processes snapshot requests and writes to platform log.
Actual state capture is done via callbacks scheduled on the UI thread.

Captured state categories:
- window/focus: View hierarchy, focus owner, decor visibility (UI thread)
- bar_policy: status/nav bar colors, icon polarity, inset sizes (UI thread)
- ime: input method visibility, editor info, IME insets (UI thread)
- audio: AudioManager stream volumes, modes, devices, focus (system service, thread-safe)
- media_session: MediaSession state, metadata, playback state (UI thread or cached)
- lifecycle/memory: process state, memory info, component callbacks (system service, thread-safe)

All snapshots are written to the platform log bridge (platform.jsonl) with
category "android_state" and event "snapshot".
"""

from __future__ import annotations

import json
import os
import threading
import time
from collections import deque
from datetime import datetime, timezone
from typing import Any, Callable, Optional

from services.platform_log_bridge import get_platform_log_bridge


# Configuration
_SNAPSHOT_QUEUE_MAXSIZE = 500
_WORKER_POLL_INTERVAL = 0.05  # 50ms
_MIN_PERIODIC_INTERVAL_MS = 30000  # 30s for periodic background checks (memory, audio, process)
_UI_THREAD_TIMEOUT_MS = 500  # Max wait for UI thread callback

_ACTIVE_RUNNABLES_LOCK = threading.Lock()
_ACTIVE_RUNNABLES: set = set()
_RUNNABLE_CLS = None


def _make_ui_runnable(callback: Callable):
    """Wrap a Python callable in a pyjnius ``java/lang/Runnable`` cleanly."""
    global _RUNNABLE_CLS
    if _RUNNABLE_CLS is None:
        from jnius import PythonJavaClass, java_method

        class _UiRunnable(PythonJavaClass):
            __javainterfaces__ = ["java/lang/Runnable"]
            __javacontext__ = "app"

            def __init__(self, fn: Callable):
                super().__init__()
                self._fn = fn

            @java_method("()V")
            def run(self):
                try:
                    self._fn()
                finally:
                    with _ACTIVE_RUNNABLES_LOCK:
                        _ACTIVE_RUNNABLES.discard(self)

        _RUNNABLE_CLS = _UiRunnable

    runnable = _RUNNABLE_CLS(callback)
    with _ACTIVE_RUNNABLES_LOCK:
        _ACTIVE_RUNNABLES.add(runnable)
    return runnable


def _java_simple_name(obj: Any) -> str:
    """Get simple class name from a JNI object without using getSimpleName().

    OI-064: Some Android API levels / pyjnius builds lack getSimpleName().
    Use getName().rsplit('.', 1)[-1] as a robust fallback.
    """
    try:
        cls = obj.getClass()
        name = cls.getName()
        return name.rsplit(".", 1)[-1] if "." in name else name
    except Exception:
        return "Unknown"


class _AndroidStateWorker(threading.Thread):
    """Daemon worker that drains snapshot requests and writes via platform log bridge.

    This worker runs on a background thread and NEVER makes JNI/UI calls directly.
    It accepts snapshot requests that include either:
    - Pre-captured state dict (from UI thread callbacks)
    - A trigger string, which schedules a UI-thread capture via the app's Clock
    """

    def __init__(self, ui_scheduler: Callable[[Callable], None]):
        super().__init__(name="melodify-android-state", daemon=True)
        self._queue: "deque[dict]" = deque(maxlen=_SNAPSHOT_QUEUE_MAXSIZE)
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._last_periodic = 0.0
        self._bridge = get_platform_log_bridge()
        self._ui_scheduler = ui_scheduler
        self._pending_ui_capture: Optional[threading.Event] = None
        self._pending_ui_result: Optional[dict] = None

    def run(self) -> None:
        # Best-effort JVM attach for this daemon thread (thread-safe system
        # services are called from here). No-op on desktop/headless; device
        # verification still required (OI-064, H6).
        try:
            import jnius

            _attach = getattr(jnius, "attach_thread_to_vm", None)
            if _attach is not None:
                _attach()
        except Exception:
            pass
        while not self._stop_event.is_set():
            snapshot_request = None
            with self._lock:
                if self._queue:
                    snapshot_request = self._queue.popleft()

                # Check for periodic snapshot (non-UI system services only)
                now = time.time() * 1000
                if now - self._last_periodic >= _MIN_PERIODIC_INTERVAL_MS:
                    self._last_periodic = now
                    if not snapshot_request:
                        snapshot_request = {"_periodic": True, "_ui_capture": False}

            if snapshot_request:
                try:
                    self._process_request(snapshot_request)
                except Exception:
                    pass  # Never crash the app
            else:
                time.sleep(_WORKER_POLL_INTERVAL)

    def _process_request(self, request: dict) -> None:
        """Process a snapshot request. May schedule UI-thread capture if needed."""
        trigger = request.get("trigger", "manual")
        is_periodic = request.get("_periodic", False)
        needs_ui_capture = request.get("_ui_capture", not is_periodic)

        # Base snapshot with thread-safe data
        snapshot = {
            "ts": time.time(),
            "ts_iso": datetime.now(timezone.utc).replace(tzinfo=None).isoformat() + "Z",
            "trigger": "periodic" if is_periodic else trigger,
        }

        # Always capture thread-safe system services (audio, memory, process)
        snapshot["audio"] = self._capture_audio_threadsafe()
        snapshot["lifecycle_memory"] = self._capture_lifecycle_memory_threadsafe()

        if needs_ui_capture:
            # Schedule UI-thread capture for window/focus, bar_policy, ime, media_session
            ui_captured = self._schedule_ui_capture()
            if ui_captured:
                snapshot.update(ui_captured)
            else:
                snapshot["ui_capture"] = "timeout_or_unavailable"
        else:
            # Periodic: only thread-safe data
            snapshot["window_focus"] = {"skipped": "periodic_no_ui"}
            snapshot["bar_policy"] = {"skipped": "periodic_no_ui"}
            snapshot["ime"] = {"skipped": "periodic_no_ui"}
            snapshot["media_session"] = {"skipped": "periodic_no_ui"}

        # Write via platform log bridge
        self._bridge.record(
            "android_state",
            "snapshot",
            attrs=snapshot,
            origin="services/android_system_state.py:_AndroidStateWorker",
        )

    def _schedule_ui_capture(self) -> Optional[dict]:
        """Schedule capture on UI thread and wait for result (with timeout)."""
        result_event = threading.Event()
        result_container: dict = {}

        cancelled = {"v": False}

        def ui_capture():
            if cancelled["v"]:
                # Timed out already; skip the stale JNI capture entirely.
                result_event.set()
                return
            try:
                result_container["data"] = self._capture_ui_thread_state()
            except Exception as e:
                result_container["error"] = str(e)
            finally:
                result_event.set()

        try:
            self._ui_scheduler(ui_capture)
        except Exception:
            return None

        # Wait for UI thread to complete
        completed = result_event.wait(timeout=_UI_THREAD_TIMEOUT_MS / 1000.0)
        if not completed:
            cancelled["v"] = True
        if completed:
            if "data" in result_container:
                return result_container["data"]
            elif "error" in result_container:
                return {"error": result_container["error"]}
        return None

    def _capture_ui_thread_state(self) -> dict:
        """Capture state that requires UI thread (JNI/View calls).
        MUST be called from UI thread only.
        """
        try:
            from jnius import autoclass
            PythonActivity = autoclass("org.kivy.android.PythonActivity")
            activity = PythonActivity.mActivity
            if activity is None:
                return {"error": "no_activity"}

            window = activity.getWindow()
            decor = window.getDecorView()

            # Window/focus
            focus = decor.findFocus()
            focus_info = {}
            if focus:
                focus_info = {
                    "class": _java_simple_name(focus),
                    "id": self._safe_id(focus.getId()),
                    "has_focus": True,
                }

            attrs = window.getAttributes()
            window_focus = {
                "decor_visibility": decor.getVisibility(),
                "decor_width": decor.getWidth(),
                "decor_height": decor.getHeight(),
                "focus": focus_info,
                "window_flags": int(attrs.flags),
                "soft_input_mode": int(attrs.softInputMode),
            }

            # Bar policy
            insets = {"top": 0, "bottom": 0}
            try:
                SystemUiBridge = autoclass("org.shivam.music.SystemUiBridge")
                values = SystemUiBridge.getSystemBarInsetsPx(activity)
                insets = {"top": int(values[0]), "bottom": int(values[1])}
            except Exception:
                pass

            status_color = window.getStatusBarColor()
            nav_color = window.getNavigationBarColor()

            # OI-064: Use getSystemBarsAppearance() on API 30+ instead of deprecated
            # decor.getSystemUiVisibility(). The Samsung IME resets the appearance
            # on API 30+, so we need the modern API to read the correct icon polarity.
            light_status = False
            light_nav = False
            system_ui_vis = decor.getSystemUiVisibility()
            try:
                Build_VERSION = autoclass("android.os.Build$VERSION")
                sdk_int = int(Build_VERSION.SDK_INT)
                if sdk_int >= 30:
                    WindowInsetsController = autoclass("android.view.WindowInsetsController")
                    controller = window.getInsetsController()
                    if controller is not None:
                        appearance = controller.getSystemBarsAppearance()
                        light_status = bool(appearance & WindowInsetsController.APPEARANCE_LIGHT_STATUS_BARS)
                        light_nav = bool(appearance & WindowInsetsController.APPEARANCE_LIGHT_NAVIGATION_BARS)
                    else:
                        # Fallback to legacy
                        light_status = bool(system_ui_vis & 0x00002000)
                        light_nav = bool(system_ui_vis & 0x00000010)
                else:
                    light_status = bool(system_ui_vis & 0x00002000)
                    light_nav = bool(system_ui_vis & 0x00000010)
            except Exception:
                # Fallback to legacy on any error
                light_status = bool(system_ui_vis & 0x00002000)
                light_nav = bool(system_ui_vis & 0x00000010)

            bar_policy = {
                "insets_px": insets,
                "status_bar_color": self._argb_to_hex(status_color),
                "nav_bar_color": self._argb_to_hex(nav_color),
                "light_status_icons": light_status,
                "light_nav_icons": light_nav,
                "system_ui_visibility": int(system_ui_vis),
            }

            # IME
            imm = activity.getSystemService("input_method")
            ime = {}
            if imm:
                is_active = imm.isActive()
                editor_info = {}
                try:
                    current_editor = imm.getCurrentEditorInfo()
                    if current_editor:
                        from services.youtube_extractor import redact_sensitive_text

                        editor_info = {
                            "input_type": int(current_editor.inputType),
                            "ime_options": int(current_editor.imeOptions),
                            "label": redact_sensitive_text(str(current_editor.label)) if current_editor.label else None,
                            "hint_text": redact_sensitive_text(str(current_editor.hintText)) if current_editor.hintText else None,
                        }
                except Exception:
                    pass
                ime = {
                    "is_active": is_active,
                    "editor": editor_info,
                }
            else:
                ime = {"error": "no_imm"}

            # Media session
            media_session = {}
            try:
                MediaSessionBridge = autoclass("org.shivam.music.MediaSessionBridge")
                state = MediaSessionBridge.getCurrentPlaybackState()
                if state:
                    media_session = {
                        "state": int(state.getState()),
                        "position": state.getPosition(),
                        "speed": state.getPlaybackSpeed(),
                        "actions": int(state.getActions()),
                    }
            except Exception:
                media_session = {"available": False}

            return {
                "window_focus": window_focus,
                "bar_policy": bar_policy,
                "ime": ime,
                "media_session": media_session,
            }

        except Exception as e:
            return {"error": str(e)}

    def _capture_audio_threadsafe(self) -> dict:
        """Capture AudioManager state - thread-safe system service."""
        try:
            from jnius import autoclass
            PythonActivity = autoclass("org.kivy.android.PythonActivity")
            activity = PythonActivity.mActivity
            if activity is None:
                return {"error": "no_activity"}

            AudioManager = autoclass("android.media.AudioManager")
            am = activity.getSystemService("audio")
            if am is None:
                return {"error": "no_audio_manager"}

            streams = {
                "music": 3, "ring": 2, "alarm": 4, "notification": 5,
                "system": 7, "voice_call": 0, "dtmf": 8, "accessibility": 10,
            }
            volumes = {}
            for name, stream in streams.items():
                try:
                    volumes[name] = {
                        "current": am.getStreamVolume(stream),
                        "max": am.getStreamMaxVolume(stream),
                    }
                except Exception:
                    pass

            return {
                "volumes": volumes,
                "mode": int(am.getMode()),
                "ringer_mode": int(am.getRingerMode()),
                "is_music_active": am.isMusicActive(),
                "is_speakerphone_on": am.isSpeakerphoneOn(),
                "bluetooth_sco_on": am.isBluetoothScoOn(),
            }
        except Exception as e:
            return {"error": str(e)}

    def _capture_lifecycle_memory_threadsafe(self) -> dict:
        """Capture process lifecycle and memory info - thread-safe system services."""
        try:
            from jnius import autoclass
            PythonActivity = autoclass("org.kivy.android.PythonActivity")
            activity = PythonActivity.mActivity
            if activity is None:
                return {"error": "no_activity"}

            activity_class = _java_simple_name(activity)

            ActivityManager = autoclass("android.app.ActivityManager")
            am = activity.getSystemService("activity")
            mem_info = {}
            if am:
                try:
                    MemoryInfo = autoclass("android.app.ActivityManager$MemoryInfo")
                    mi = MemoryInfo()
                    am.getMemoryInfo(mi)
                    mem_info = {
                        "avail_mem_kb": mi.availMem // 1024,
                        "total_mem_kb": mi.totalMem // 1024,
                        "low_memory": bool(mi.lowMemory),
                        "threshold_kb": mi.threshold // 1024,
                    }
                except Exception:
                    pass

            Process = autoclass("android.os.Process")
            return {
                "activity_class": activity_class,
                "pid": Process.myPid(),
                "uid": Process.myUid(),
                "memory": mem_info,
            }
        except Exception as e:
            return {"error": str(e)}

    def _safe_id(self, view_id: int) -> Optional[str]:
        if view_id <= 0:
            return None
        try:
            from jnius import autoclass
            PythonActivity = autoclass("org.kivy.android.PythonActivity")
            activity = PythonActivity.mActivity
            return activity.getResources().getResourceEntryName(view_id)
        except Exception:
            return f"id/0x{view_id:08x}"

    def _argb_to_hex(self, argb: int) -> str:
        return f"#{(argb & 0xFFFFFFFF):08X}"

    def enqueue(self, trigger: str = "manual", ui_capture: bool = True) -> bool:
        """Request a snapshot. Returns False if queue full."""
        with self._lock:
            if len(self._queue) >= _SNAPSHOT_QUEUE_MAXSIZE:
                return False
            self._queue.append({
                "trigger": trigger,
                "ts": time.time(),
                "_ui_capture": ui_capture,
            })
            return True

    def stop(self) -> None:
        self._stop_event.set()
        self.join(timeout=2.0)


class AndroidSystemState:
    """Facade for capturing Android system state snapshots."""

    def __init__(self, ui_scheduler: Optional[Callable[[Callable], None]] = None):
        self._worker: Optional[_AndroidStateWorker] = None
        self._lock = threading.Lock()
        self._initialized = False
        self._ui_scheduler = ui_scheduler or self._default_ui_scheduler

    @staticmethod
    def _default_ui_scheduler(callback: Callable) -> None:
        """Default scheduler using Kivy Clock (works on main thread)."""
        try:
            from kivy.clock import Clock
            Clock.schedule_once(lambda dt: callback(), 0)
        except Exception:
            # If no Kivy/Clock available, run synchronously (for testing)
            callback()

    @staticmethod
    def _android_ui_scheduler(callback: Callable) -> None:
        """Android UI thread scheduler using ``activity.runOnUiThread(Runnable)``.

        CRITICAL: All JNI/UI View calls MUST happen on the Android UI thread.
        Kivy's Clock runs on SDLThread (and stops ticking during onPause), so
        calling Android Window/Decor/Insets APIs via ``java.lang.Runnable`` on
        the Android Looper UI thread keeps UI captures alive (OI-069).
        """
        runnable = None
        try:
            from jnius import autoclass
            PythonActivity = autoclass("org.kivy.android.PythonActivity")
            activity = PythonActivity.mActivity
            if activity is not None:
                runnable = _make_ui_runnable(callback)
                activity.runOnUiThread(runnable)
                return
        except Exception:
            if runnable is not None:
                with _ACTIVE_RUNNABLES_LOCK:
                    _ACTIVE_RUNNABLES.discard(runnable)
        # Fallback: run synchronously if no activity available
        callback()

    def _ensure_started(self) -> None:
        with self._lock:
            if not self._initialized:
                self._worker = _AndroidStateWorker(self._ui_scheduler)
                self._worker.start()
                self._initialized = True

    def capture(self, trigger: str = "manual", ui_capture: bool = True) -> bool:
        """Request an immediate state snapshot.

        Args:
            trigger: Reason for capture (e.g., "on_resume", "on_pause", "bar_change", "focus_change")
            ui_capture: Whether to include UI-thread state (window/focus, bars, IME, media)
                       Set False for periodic background checks.

        Returns:
            True if enqueued, False if backpressure
        """
        self._ensure_started()
        if self._worker:
            return self._worker.enqueue(trigger, ui_capture)
        return False

    def capture_on_lifecycle(self, event: str) -> None:
        """Convenience: capture on standard lifecycle events."""
        self.capture(f"lifecycle_{event}", ui_capture=True)

    def capture_periodic(self) -> None:
        """Capture periodic background state (no UI thread)."""
        self.capture("periodic", ui_capture=False)

    def stop(self) -> None:
        with self._lock:
            worker = self._worker
            self._worker = None
            self._initialized = False
        if worker is not None:
            worker.stop()


# Module-level singleton
_state_instance: Optional[AndroidSystemState] = None
_state_lock = threading.Lock()


def get_android_system_state(ui_scheduler: Optional[Callable[[Callable], None]] = None) -> AndroidSystemState:
    """Get the singleton AndroidSystemState instance (lazy init).
    
    On desktop/headless, returns a no-op instance unless MELODIFY_FORCE_ANDROID_STATE=1
    is set, preventing JNI crashes in non-Android environments.
    """
    global _state_instance
    with _state_lock:
        if _state_instance is None:
            # Desktop guard: only initialize on Android or when explicitly forced
            force_android = os.environ.get("MELODIFY_FORCE_ANDROID_STATE", "0") == "1"
            try:
                from kivy.utils import platform
                is_android = platform == "android"
            except Exception:
                is_android = False
            
            if is_android or force_android:
                # OI-069: Use Android UI thread scheduler for UI captures on Android.
                # Kivy's Clock runs on the Kivy main thread, which is NOT the Android UI thread.
                # View/JNI calls (window, decor, insets, IME) MUST run on Android UI thread.
                if is_android and ui_scheduler is None:
                    ui_scheduler = AndroidSystemState._android_ui_scheduler
                _state_instance = AndroidSystemState(ui_scheduler)
            else:
                # Return a no-op instance that safely does nothing
                _state_instance = _NoOpAndroidSystemState()
        return _state_instance


class _NoOpAndroidSystemState:
    """No-op implementation for desktop/headless environments."""
    
    def capture(self, trigger: str = "manual", ui_capture: bool = True) -> bool:
        return False
    
    def capture_on_lifecycle(self, event: str) -> None:
        pass
    
    def capture_periodic(self) -> None:
        pass
    
    def stop(self) -> None:
        pass


def shutdown_android_system_state() -> None:
    """Shutdown the Android system state capture."""
    global _state_instance
    with _state_lock:
        if _state_instance:
            _state_instance.stop()
            _state_instance = None
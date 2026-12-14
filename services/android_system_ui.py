"""Edge-to-edge system status/navigation bars for the Android activity.

Kivy (SDL2) draws an opaque window between the Android status bar and the
navigation bar, so the bars used to show the platform colour instead of the
app surface. :class:`SystemUiBridge` makes them transparent and reports the
inset sizes; this module applies that bridge and forwards the insets to the
Kivy root layout so no control is ever hidden under a bar.

Everything here is a no-op on desktop and degrades to the old behaviour when
the Java bridge is missing (e.g. an APK built before the bridge existed).
"""

from __future__ import annotations

import threading

from kivy.clock import Clock
from kivy.utils import platform

from services.logger import app_logger


_INSET_RETRY_DELAYS = (0.15, 0.5, 1.2)


def _argb(color) -> int:
    """Convert a Kivy rgba sequence (0..1) into an Android 0xAARRGGBB int."""
    try:
        r, g, b = (float(color[0]), float(color[1]), float(color[2]))
        a = float(color[3]) if len(color) > 3 else 1.0
    except Exception:
        return 0xFF121212
    def _byte(v: float) -> int:
        return int(max(0.0, min(1.0, v)) * 255.0 + 0.5)
    val = (_byte(a) << 24) | (_byte(r) << 16) | (_byte(g) << 8) | _byte(b)
    # Pyjnius requires signed 32-bit Java jint (-2^31 .. 2^31 - 1).
    return val - 0x100000000 if val >= 0x80000000 else val


class AndroidSystemUi:
    """Applies transparent system bars and exposes their insets to Kivy."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._bridge = None
        self._bridge_loaded = False
        self._last_key = None
        self._insets = (0, 0)
        self._inset_events: list = []

    # ------------------------------------------------------------------ setup
    def _load_bridge(self):
        if self._bridge_loaded:
            return self._bridge
        self._bridge_loaded = True
        if platform != "android":
            return None
        try:
            from jnius import autoclass

            self._bridge = autoclass("org.shivam.music.SystemUiBridge")
            app_logger.info("SystemUiBridge loaded")
        except Exception as exc:
            # Old APK or build without android_src additions: keep opaque bars.
            app_logger.warning("SystemUiBridge unavailable: %s", exc)
            self._bridge = None
        return self._bridge

    @staticmethod
    def _activity():
        try:
            from jnius import autoclass

            PythonActivity = autoclass("org.kivy.android.PythonActivity")
            return PythonActivity.mActivity
        except Exception:
            return None

    # ------------------------------------------------------------------ apply
    def apply(self, background_color=None, light_icons: bool = False,
              force: bool = False) -> bool:
        """Make the bars transparent and tint the area behind them."""
        if platform != "android":
            return False
        bridge = self._load_bridge()
        if bridge is None:
            return False
        activity = self._activity()
        if activity is None:
            return False
        bg = background_color if background_color is not None else (0.07, 0.07, 0.09, 1.0)
        argb = _argb(bg)
        key = (argb, bool(light_icons))
        with self._lock:
            if key == self._last_key and not force:
                return True
            self._last_key = key
        try:
            bridge.applyEdgeToEdge(activity, argb, bool(light_icons))
            app_logger.info("System bars: transparent (light_icons=%s)", bool(light_icons))
            return True
        except Exception as exc:
            app_logger.warning("System bars apply failed: %s", exc)
            with self._lock:
                self._last_key = None
            return False

    def read_insets(self) -> tuple[int, int]:
        """Return (top, bottom) system bar insets in physical pixels."""
        bridge = self._load_bridge()
        if bridge is None:
            return (0, 0)
        activity = self._activity()
        if activity is None:
            return self._insets
        try:
            values = bridge.getSystemBarInsetsPx(activity)
            top, bottom = int(values[0]), int(values[1])
            # Android's navigation_bar_height fallback is the height of the
            # portrait bar. A 3-button nav bar reports ~48dp; clamp to a sane
            # range so a stale resource never adds a huge blank strip.
            if bottom > 200:
                bottom = 0
            self._insets = (max(0, top), max(0, bottom))
        except Exception as exc:
            app_logger.debug("System bar insets read failed: %s", exc)
        return self._insets

    def refresh(self, app, force: bool = False) -> None:
        """Apply the bars from the app's current theme and publish insets."""
        if platform != "android" or app is None:
            return
        try:
            theme_cls = app.theme_cls
            bg = getattr(theme_cls, "backgroundColor", (0.07, 0.07, 0.09, 1.0))
            light = str(getattr(theme_cls, "theme_style", "Dark")).lower() == "light"
            self.apply(bg, light_icons=light, force=force)
        except Exception as exc:
            app_logger.debug(f"system bar refresh: {exc}")
        self._schedule_insets(app)

    def _schedule_insets(self, app) -> None:
        for event in list(self._inset_events):
            try:
                event.cancel()
            except Exception:
                pass
        self._inset_events = []

        def _publish(_dt=None):
            top, bottom = self.read_insets()
            try:
                if getattr(app, "system_bar_top_px", 0) != top:
                    app.system_bar_top_px = top
                if getattr(app, "system_bar_bottom_px", 0) != bottom:
                    app.system_bar_bottom_px = bottom
            except Exception as exc:
                app_logger.debug(f"system bar inset publish: {exc}")

        # The first traversal may not have dispatched root insets yet; a couple
        # of retries converge without a per-frame poll.
        for delay in _INSET_RETRY_DELAYS:
            self._inset_events.append(Clock.schedule_once(_publish, delay))


_service = None
_service_lock = threading.Lock()


def get_android_system_ui() -> AndroidSystemUi:
    global _service
    if _service is None:
        with _service_lock:
            if _service is None:
                _service = AndroidSystemUi()
    return _service


def refresh_system_bars(app, force: bool = False) -> None:
    """Convenience entry point used by the theme pipeline."""
    try:
        get_android_system_ui().refresh(app, force=force)
    except Exception as exc:
        app_logger.debug(f"refresh_system_bars: {exc}")

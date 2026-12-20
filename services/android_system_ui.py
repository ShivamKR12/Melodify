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
from services.android_system_state import get_android_system_state

def _logger():
    """Return the app logger only if logging is already initialised.

    `services.logger` does JNI lookups, `os.makedirs` and a write probe at
    import time. `app_core/early_startup.py` imports this module before the Kivy
    window exists precisely to touch as little as possible, so never *trigger*
    that import here: diagnostics emitted before the boot log exists are dropped
    (OI-059).
    """
    import sys

    module = sys.modules.get("services.logger")
    return getattr(module, "app_logger", None) if module is not None else None


def _debug(message: str, *args) -> None:
    try:
        logger = _logger()
        if logger is not None:
            logger.debug(message, *args)
    except Exception:
        pass


def _info(message: str, *args) -> None:
    try:
        logger = _logger()
        if logger is not None:
            logger.info(message, *args)
    except Exception:
        pass


def _warning(message: str, *args) -> None:
    try:
        logger = _logger()
        if logger is not None:
            logger.warning(message, *args)
    except Exception:
        pass


_INSET_RETRY_DELAYS = (0.15, 0.5, 1.2)

# --- Live edge-to-edge bar policy (DEC-052 / OI-056) ---------------------
# The status bar follows the *rendered* root backdrop (app.root.md_bg_color),
# which turns dark on Player/Lyrics while tab screens stay on the theme
# background. Icon polarity is derived from those same colors, so dark
# backdrops get light icons (OI-056). Theme/palette are the fallback before
# the KV tree exists. Insets are pushed by the Java
# OnApplyWindowInsetsListener and marshalled via Clock.schedule_once().


def _max_nav_inset() -> int:
    """Upper bound for a plausible navigation-bar inset, in physical pixels."""
    try:
        from kivy.metrics import Metrics

        return max(240, int(Metrics.height * 0.25))
    except Exception:
        return 320


def _current_screen_name(app) -> str:
    """Best-effort current screen name without assuming the KV tree exists."""
    try:
        root = getattr(app, "root", None)
        ids = getattr(root, "ids", None)
        if ids is not None and "screen_manager" in ids:
            return str(ids["screen_manager"].current or "")
    except Exception:
        pass
    return ""


def _rendered_backdrop(app):
    """Return the root's rendered ``md_bg_color`` (the real top edge token).

    ``views/main.kv`` paints the root dark for Player/Lyrics and with the
    theme background elsewhere, so this is the color actually visible behind
    the transparent status bar. Returns None before the KV tree is built.
    """
    try:
        root = getattr(app, "root", None)
        color = getattr(root, "md_bg_color", None)
        if color is None:
            return None
        rgba = tuple(float(channel) for channel in color[:4])
        return rgba if len(rgba) == 4 else None
    except Exception:
        return None


def _luminance(color) -> float:
    """Rec.709 luma in sRGB space; enough to decide icon polarity."""
    try:
        r, g, b = (float(color[0]), float(color[1]), float(color[2]))
    except Exception:
        return 1.0
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _theme_policy_source(app):
    """Return a duck-typed ``theme_cls`` for the DEC-052 palette contract.

    ``app.theme_cls`` wins (MusicApp, early-startup ``_ThemeHint``); the live
    palette is the fallback when no app/theme is wired yet (headless).
    """
    theme_cls = getattr(app, "theme_cls", None) if app is not None else None
    if theme_cls is not None:
        return theme_cls
    from types import SimpleNamespace

    from utils.theme_utils import get_active_palette

    palette = get_active_palette() or {}
    if palette:
        return SimpleNamespace(
            theme_style=palette.get("theme_style", "Light"),
            backgroundColor=palette.get("backgroundColor", (0.98, 0.98, 0.98, 1.0)),
            surfaceContainerColor=palette.get(
                "surfaceContainerColor", (0.95, 0.95, 0.95, 1.0)
            ),
        )
    return None


def resolve_screen_bars(app, screen_name: str | None = None):
    """Return ``(status_rgba, nav_rgba, light_status, light_nav)`` for a screen.

    The status bar follows the rendered top edge (the root backdrop, which
    turns dark on Player/Lyrics); the navigation bar follows the bottom nav
    surface. Each bar's icon polarity is derived from its own background
    (OI-061/DEC-052/OI-056): dark Player/Lyrics gets white icons while the
    tab screens keep dark icons.
    """
    if screen_name is None:
        screen_name = _current_screen_name(app)
    screen_name = str(screen_name or "")

    theme_cls = _theme_policy_source(app)
    rendered = _rendered_backdrop(app)
    if rendered is not None:
        # OI-056: this is the pixel color actually behind the status bar.
        status_rgba = rendered
        nav_rgba = tuple(
            getattr(theme_cls, "surfaceContainerColor", status_rgba)
        ) if theme_cls is not None else status_rgba
    elif theme_cls is not None:
        # Before the KV tree is built (cold start / headless) use the theme.
        status_rgba = tuple(
            getattr(theme_cls, "backgroundColor", (0.98, 0.98, 0.98, 1.0))
        )
        nav_rgba = tuple(
            getattr(theme_cls, "surfaceContainerColor", status_rgba)
        )
    else:
        from utils.theme_utils import get_active_palette

        palette = get_active_palette() or {}
        # Palette may be None until Bootstrap/theme setup completes (headless too).
        # Never crash on a missing palette: fall back to dark theme-safe defaults.
        is_palette_light = palette.get("theme_style", "Light") == "Light"
        status_rgba = palette.get("status_bar_color", palette.get("backgroundColor"))
        nav_rgba = palette.get("nav_bar_color", palette.get("surfaceContainerColor"))
        if status_rgba is None:
            status_rgba = (0.07, 0.07, 0.09, 1.0) if not is_palette_light else (0.98, 0.98, 0.98, 1.0)
        if nav_rgba is None:
            nav_rgba = (0.11, 0.11, 0.13, 1.0) if not is_palette_light else (0.94, 0.94, 0.96, 1.0)

    # Icon polarity: a light background needs dark icons (light_icons=True in
    # the Java bridge), and vice versa. Derive both from the actual colors so
    # a dark screen in a light theme is handled correctly.
    is_light = _luminance(status_rgba) >= 0.5
    light_nav = _luminance(nav_rgba) >= 0.5
    return (status_rgba, nav_rgba, is_light, light_nav)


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
        # Tri-state: None = not probed yet, True/False = split bridge present.
        self._split_supported: bool | None = None
        self._refresh_token = 0
        # Android system state capture (OI-064)
        self._android_system_state = None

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
            _info("SystemUiBridge loaded")
        except Exception as exc:
            # Old APK or build without android_src additions: keep opaque bars.
            _warning("SystemUiBridge unavailable: %s", exc)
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
    def apply(self, status_color=None, nav_color=None,
              light_status: bool | None = None, light_nav: bool | None = None,
              force: bool = False, light_icons: bool | None = None) -> bool:
        """Tint the status bar and the navigation bar independently.

        Each bar gets its own colour and its own icon polarity (OI-061). The
        Java bridge's split entry point is used when the installed APK has it;
        older APKs fall back to the original single-colour call so a
        Python-only rollback stays safe. ``light_icons`` is the pre-OI-061
        single-polarity argument and still works (both bars).
        """
        if light_icons is not None:
            if light_status is None:
                light_status = light_icons
            if light_nav is None:
                light_nav = light_icons
        if platform != "android":
            return False
        bridge = self._load_bridge()
        if bridge is None:
            return False
        activity = self._activity()
        if activity is None:
            return False
        status_bg = status_color if status_color is not None else (0.07, 0.07, 0.09, 1.0)
        nav_bg = nav_color if nav_color is not None else status_bg
        status_argb = _argb(status_bg)
        nav_argb = _argb(nav_bg)
        light_status = bool(light_status) if light_status is not None else bool(light_nav)
        light_nav = bool(light_nav) if light_nav is not None else light_status
        key = (status_argb, nav_argb, light_status, light_nav)
        with self._lock:
            if key == self._last_key and not force:
                return True
            self._last_key = key
        # Initialize Android system state capture (OI-064)
        if self._android_system_state is None:
            try:
                self._android_system_state = get_android_system_state()
            except Exception:
                self._android_system_state = None
        try:
            if self._split_supported is None:
                try:
                    bridge.applyEdgeToEdgeSplit(activity, status_argb, nav_argb,
                                                light_status, light_nav)
                    self._split_supported = True
                except Exception as exc:
                    self._split_supported = False
                    _info("System bars: split bridge unavailable (%s)", exc)
            elif self._split_supported:
                bridge.applyEdgeToEdgeSplit(activity, status_argb, nav_argb,
                                            light_status, light_nav)
            if not self._split_supported:
                # Old APK: one colour + one polarity for both bars. The status
                # bar colour wins because the top inset is always visible.
                bridge.applyEdgeToEdge(activity, status_argb, light_status)
            _info(
                "System bars: status=%s nav=%s light=%s/%s",
                hex(status_argb & 0xFFFFFF), hex(nav_argb & 0xFFFFFF),
                light_status, light_nav,
            )
            # Capture Android system state on bar policy change (OI-064)
            if self._android_system_state:
                try:
                    self._android_system_state.capture("bar_policy_change", ui_capture=True)
                except Exception:
                    pass
            return True
        except Exception as exc:
            _warning("System bars apply failed: %s", exc)
            with self._lock:
                self._last_key = None
            return False

    def read_insets(self) -> tuple[int, int, int, int, int]:
        """Return (top, bottom, left, right, ime) insets in physical pixels."""
        bridge = self._load_bridge()
        if bridge is None:
            return (0, 0, 0, 0, 0)
        activity = self._activity()
        if activity is None:
            return self._insets
        try:
            # getSystemBarInsetsPx returns [top, bottom, left, right, ime] (DEC-052)
            values = bridge.getSystemBarInsetsPx(activity)
            top = int(values[0])
            bottom = int(values[1])
            left = int(values[2]) if len(values) > 2 else 0
            right = int(values[3]) if len(values) > 3 else 0
            ime = int(values[4]) if len(values) > 4 else 0

            # Android's navigation_bar_height fallback is the height of the
            # portrait bar. A 3-button nav bar reports ~48dp; clamp to a
            # quarter of the display so a stale resource never adds a huge
            # blank strip, while still accepting tall/landscape bars.
            if bottom > _max_nav_inset():
                bottom = 0
            new_insets = (max(0, top), max(0, bottom), max(0, left), max(0, right), max(0, ime))
            if self._android_system_state is None:
                try:
                    self._android_system_state = get_android_system_state()
                except Exception:
                    self._android_system_state = None
            if new_insets != self._insets:
                self._insets = new_insets
                # Capture Android system state on inset change (OI-064)
                if self._android_system_state:
                    try:
                        self._android_system_state.capture("inset_change", ui_capture=True)
                    except Exception:
                        pass
        except Exception as exc:
            _debug("System bar insets read failed: %s", exc)
        return self._insets

    def reapply_last_policy(self) -> bool:
        """Re-apply the cached bar policy on the Java side (OI-064).

        Useful when the IME opens and Samsung One UI resets the appearance.
        """
        if platform != "android":
            return False
        bridge = self._load_bridge()
        if bridge is None:
            return False
        activity = self._activity()
        if activity is None:
            return False
        try:
            bridge.reapplyLastPolicy(activity)
            return True
        except Exception as exc:
            _debug(f"reapply_last_policy failed: {exc}")
            return False

    def _apply_policy(self, app, screen_name: str | None = None,
                        force: bool = False) -> None:
        try:
            status_bg, nav_bg, light_status, light_nav = resolve_screen_bars(app, screen_name)
            self.apply(status_bg, nav_bg, light_status=light_status,
                       light_nav=light_nav, force=force)
        except Exception as exc:
            _debug(f"system bar refresh: {exc}")

    def refresh(self, app, force: bool = False, screen_name: str | None = None) -> None:
        """Apply the bars for the current screen and publish insets."""
        if platform != "android" or app is None:
            return
        self._apply_policy(app, screen_name, force=force)
        # The root backdrop is bound in KV to screen_manager.current; on a
        # screen switch that binding can lag this synchronous pass by a
        # frame, leaving stale polarity on Player/Lyrics (OI-056). Re-resolve
        # once on the next frame; apply() dedupes unchanged keys, and the
        # token coalesces rapid successive refreshes (theme + navigation).
        self._refresh_token += 1
        token = self._refresh_token

        def _again(_dt=None):
            if token == self._refresh_token:
                self._apply_policy(app, screen_name)

        try:
            Clock.schedule_once(_again, 0)
        except Exception:
            pass
        self._schedule_insets(app)

    def _schedule_insets(self, app) -> None:
        for event in list(self._inset_events):
            try:
                event.cancel()
            except Exception:
                pass
        self._inset_events = []

        def _publish(_dt=None):
            top, bottom, left, right, ime = self.read_insets()
            try:
                if getattr(app, "system_bar_top_px", 0) != top:
                    app.system_bar_top_px = top
                if getattr(app, "system_bar_bottom_px", 0) != bottom:
                    app.system_bar_bottom_px = bottom
                if getattr(app, "system_bar_left_px", 0) != left:
                    app.system_bar_left_px = left
                if getattr(app, "system_bar_right_px", 0) != right:
                    app.system_bar_right_px = right
                if getattr(app, "system_bar_ime_px", 0) != ime:
                    app.system_bar_ime_px = ime
            except Exception as exc:
                _debug(f"system bar inset publish: {exc}")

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


def refresh_system_bars(app, force: bool = False, screen_name: str | None = None) -> None:
    """Convenience entry point used by the theme pipeline and navigation."""
    try:
        get_android_system_ui().refresh(app, force=force, screen_name=screen_name)
    except Exception as exc:
        _debug(f"refresh_system_bars: {exc}")

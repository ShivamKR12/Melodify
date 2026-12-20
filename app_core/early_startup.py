"""Pre-Kivy startup work that must happen before the first frame (OI-059).

Android removes the presplash as soon as the activity reports itself active,
which is *before* Kivy has drawn a first frame. Anything deferred to `build()`
- theme resolution, `applyEdgeToEdge`, the first KV parse - therefore shows up
as a blank/black window: the captured cold start had the presplash gone at
38.3 s and the first valid frame only at 44.6 s
(`docs/device_pass/20261215_7a91360_media_eq/logcat.txt`).

Two of those seconds came from our own edge-to-edge call, which first ran from
`build_root()` at 40.97 s: it resized SDL's SurfaceView from 1080x2104 to
1080x2340, so BLAST rejected Kivy's first full frame
(`rejecting buffer ... buffer{size=1080x2104}`, logcat L3725).

This module runs the cheapest possible subset from `main.py`, at import time,
using only `sqlite3` (0.5 s busy timeout) and the JNI bridge - no KivyMD, no
`models.database` (it constructs the DB worker), no `app_core.bootstrap`:

* read the persisted `theme_style` so the window background matches the theme
  instead of flashing the platform default, and
* paint the decor background + enable edge-to-edge so SDL creates its surface
  at the final size from the very beginning.
"""

from __future__ import annotations

import os

# NOTE: `services.logger` is imported lazily. It creates the rotating log file
# (a `makedirs` on app storage) at import time, and this module is imported
# before anything else in `main.py` - the whole point is to do almost nothing
# before the decor background is painted.
_logger = None


def _log(level: str, message: str) -> None:
    """Log only if `services.logger` is already initialised.

    Importing `services.logger` resolves the public log directory (JNI +
    `makedirs` + a write probe) at import time. This module runs before the
    window exists, so it must never *trigger* that import; messages emitted
    before logging is up are dropped and the later boot log covers the rest.
    """
    global _logger
    try:
        if _logger is None:
            import sys

            module = sys.modules.get("services.logger")
            if module is None:
                return
            _logger = module.app_logger
        getattr(_logger, level)(message)
    except Exception:
        pass

# Mirrors utils.theme_utils.apply_simpmusic_theme()'s neutral surfaces so the
# decor background matches the first Kivy frame for either theme style.
_LIGHT_BG = (0.98, 0.98, 0.98, 1.0)      # #FAFAFA
_LIGHT_SURFACE = (0.95, 0.95, 0.95, 1.0)  # #F1F1F1
_DARK_BG = (0.05, 0.05, 0.06, 1.0)       # #0D0D10
_DARK_SURFACE = (0.11, 0.11, 0.13, 1.0)  # #1C1C21


def fast_db_path() -> str:
    """Resolve the app database path without importing `models.database`.

    Mirrors `models.database.get_db_path()`: env override, then Android's
    private files dir (Kivy's `user_data_dir` is exactly `getFilesDir()`), then
    the repo root for desktop runs.
    """
    env_path = os.environ.get("MELODIFY_DB_PATH", "").strip()
    if env_path:
        return os.path.abspath(env_path)
    private = os.environ.get("ANDROID_PRIVATE", "").strip()
    if private:
        return os.path.join(private, "music_app.db")
    try:
        from jnius import autoclass, cast

        activity = autoclass("org.kivy.android.PythonActivity").mActivity
        context = cast("android.content.Context", activity)
        files_dir = cast("java.io.File", context.getFilesDir())
        return os.path.join(files_dir.getAbsolutePath(), "music_app.db")
    except Exception:
        pass
    return os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "music_app.db"
    )


def read_persisted_theme(default: str = "Light") -> str:
    """Return the saved ``theme_style`` ("Light"/"Dark") using a fast read.

    Deliberately avoids the settings cache, the DB worker and every Kivy
    import: this runs before Kivy's app object exists.
    """
    path = fast_db_path()
    if not path or not os.path.isfile(path):
        return default
    conn = None
    try:
        import sqlite3

        conn = sqlite3.connect(path, timeout=0.5)
        row = conn.execute(
            "SELECT value FROM settings WHERE key = 'theme_style'"
        ).fetchone()
        if row and str(row[0]).strip().lower() in ("light", "dark"):
            return "Dark" if str(row[0]).strip().lower() == "dark" else "Light"
    except Exception as exc:
        _log("debug", f"early theme read skipped: {exc}")
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass
    return default


class _ThemeHint:
    """Minimal duck-typed stand-in for `app.theme_cls` during startup."""

    def __init__(self, theme_style: str) -> None:
        self.theme_style = "Dark" if str(theme_style).lower() == "dark" else "Light"
        light = self.theme_style == "Light"
        self.backgroundColor = _LIGHT_BG if light else _DARK_BG
        self.surfaceContainerColor = _LIGHT_SURFACE if light else _DARK_SURFACE

    @property
    def theme_cls(self):
        """`resolve_screen_bars()` expects an app; this hint *is* the theme.

        Without this, `resolve_screen_bars()` saw `theme_cls=None` and fell back
        to Light, so a persisted Dark theme got the light Home bar at cold start.
        """
        return self


def apply_startup_system_bars() -> bool:
    """Paint the Android window background before Kivy draws anything.

    Returns True when the bridge applied the bars. Every failure path is
    silent: an APK built before the split bridge (or a desktop run) keeps the
    old behaviour and the later theme pipeline re-applies it anyway.
    """
    try:
        from kivy.utils import platform
    except Exception:
        return False
    if platform != "android":
        return False
    try:
        from services.android_system_ui import get_android_system_ui, resolve_screen_bars

        style = read_persisted_theme()
        status, nav, light_status, light_nav = resolve_screen_bars(_ThemeHint(style), "home")
        applied = get_android_system_ui().apply(
            status, nav, light_status=light_status, light_nav=light_nav, force=True
        )
        _log("info", f"early system bars applied={applied} theme={style}")
        return bool(applied)
    except Exception as exc:
        _log("debug", f"early system bars skipped: {exc}")
        return False


def startup_clearcolor() -> list:
    """Window.clearcolor matching the persisted theme (avoids a black frame)."""
    return list(_LIGHT_BG if read_persisted_theme() == "Light" else _DARK_BG)


def apply_startup_clearcolor() -> bool:
    """Set `Window.clearcolor` from the persisted theme right after the window exists.

    Kivy is created before `build()` runs, so any frame rendered between window
    creation and `Bootstrap.build_root()` would use the default black
    clearcolor. Keeping it themed removes those black frames entirely.
    """
    try:
        from kivy.utils import platform
    except Exception:
        return False
    if platform != "android":
        return False
    try:
        from kivy.core.window import Window

        Window.clearcolor = startup_clearcolor()
        return True
    except Exception as exc:
        _log("debug", f"early clearcolor skipped: {exc}")
        return False

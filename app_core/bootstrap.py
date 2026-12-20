"""Application Bootstrap Coordinator (Fonts, Textures, Build, Warmup & Prewarming)."""

from __future__ import annotations

import os
import threading
import time
from functools import lru_cache
from typing import Any

from kivy.clock import Clock
from kivy.core.text import DEFAULT_FONT, LabelBase
from kivy.core.window import Window
from kivy.lang import Builder
from kivy.logger import Logger as kivy_logger
from kivy.metrics import dp
from kivy.utils import platform

from app_core.service_container import resolve_symbol
from app_core.state import SEARCH_PLACEHOLDERS
from services.activity_telemetry import get_activity_telemetry
from services.android_system_state import get_android_system_state
from services.logger import app_logger
from services.perfetto_trace import get_trace_service
from services.platform_log_bridge import get_platform_log_bridge
from services.telemetry_service import get_telemetry
from utils import media_utils
from utils.script_text import BASE_SCRIPTS, script_profile
from utils.theme_utils import apply_simpmusic_theme, get_active_palette, update_theme_from_image


_REGISTERED_SCRIPT_FONTS: dict[str, str] = {}

# Extra font filenames discovered by scanning the platform font directory.
# Cached so a missing script costs one directory listing, not one per label.
_SYSTEM_FONT_FILES: list[str] = []

_SCRIPT_FONT_KEYWORDS = {
    "gurmukhi": ("gurmukhi", "punjabi"),
    "bengali": ("bengali",),
    "gujarati": ("gujarati",),
    "tamil": ("tamil",),
    "telugu": ("telugu",),
    "kannada": ("kannada",),
    "malayalam": ("malayalam",),
    "thai": ("thai",),
    "hebrew": ("hebrew",),
    "arabic": ("arabic", "naskh"),
    "cjk": ("cjk", "hans", "hant", "sc-", "jp-", "kr-", "chinese", "japanese", "korean", "yahei", "simsun", "malgun", "msgothic", "meiryo", "yugoth"),
    "hangul": ("hangul", "korean", "malgun"),
}


def _scan_system_fonts(search_dirs: tuple[str, ...]) -> None:
    """Cache the platform font filenames once so script discovery stays cheap."""
    if _SYSTEM_FONT_FILES:
        return
    found: list[str] = []
    for directory in search_dirs:
        try:
            if not directory or not os.path.isdir(directory):
                continue
            for name in os.listdir(directory):
                lower = name.lower()
                if lower.endswith((".ttf", ".otf", ".ttc")):
                    found.append(os.path.join(directory, name))
        except Exception:
            continue
    _SYSTEM_FONT_FILES.extend(found)


def _discovered_font_for_script(script: str) -> str | None:
    """Return the first system font whose filename advertises ``script``."""
    keywords = _SCRIPT_FONT_KEYWORDS.get(script, ())
    if not keywords:
        return None
    for path in _SYSTEM_FONT_FILES:
        name = os.path.basename(path).lower()
        if any(keyword in name for keyword in keywords):
            return path
    return None


def _register_script_fallback_fonts(windir: str = "") -> None:
    """Register script-specific system/bundled fonts so titles never render tofu.

    Candidate lists cover Android (Noto per-script + CJK collections), Windows
    (Nirmala UI, Microsoft YaHei, Malgun Gothic, Yu Gothic, Segoe UI) and Linux
    (Noto CJK). When a known filename is missing we scan the platform font
    directory for a face whose name advertises the script, so OEM skins that
    rename Samsung/Noto variants still get a usable alias.
    """
    fonts_dir = os.path.join(windir, "Fonts") if windir else ""
    search_dirs = tuple(
        d for d in (fonts_dir, "/system/fonts", "/usr/share/fonts", "/usr/share/fonts/truetype", "/usr/share/fonts/opentype") if d
    )
    _scan_system_fonts(search_dirs)
    candidates = {
        "gurmukhi": [
            "/system/fonts/NotoSansGurmukhi-VF.ttf",
            "/system/fonts/NotoSansGurmukhi-Regular.ttf",
            "/system/fonts/NotoSansGurmukhiUI-Regular.ttf",
            os.path.join(fonts_dir, "Nirmala.ttf") if fonts_dir else "",
        ],
        "bengali": [
            "/system/fonts/NotoSansBengali-VF.ttf",
            "/system/fonts/NotoSansBengali-Regular.ttf",
            os.path.join(fonts_dir, "Nirmala.ttf") if fonts_dir else "",
        ],
        "gujarati": [
            "/system/fonts/NotoSansGujarati-VF.ttf",
            "/system/fonts/NotoSansGujarati-Regular.ttf",
            os.path.join(fonts_dir, "Nirmala.ttf") if fonts_dir else "",
        ],
        "tamil": [
            "/system/fonts/NotoSansTamil-VF.ttf",
            "/system/fonts/NotoSansTamil-Regular.ttf",
            os.path.join(fonts_dir, "Nirmala.ttf") if fonts_dir else "",
        ],
        "telugu": [
            "/system/fonts/NotoSansTelugu-VF.ttf",
            "/system/fonts/NotoSansTelugu-Regular.ttf",
            os.path.join(fonts_dir, "Nirmala.ttf") if fonts_dir else "",
        ],
        "kannada": [
            "/system/fonts/NotoSansKannada-VF.ttf",
            "/system/fonts/NotoSansKannada-Regular.ttf",
            os.path.join(fonts_dir, "Nirmala.ttf") if fonts_dir else "",
        ],
        "malayalam": [
            "/system/fonts/NotoSansMalayalam-VF.ttf",
            "/system/fonts/NotoSansMalayalam-Regular.ttf",
            os.path.join(fonts_dir, "Nirmala.ttf") if fonts_dir else "",
        ],
        "thai": [
            "/system/fonts/NotoSansThai-VF.ttf",
            "/system/fonts/NotoSansThai-Regular.ttf",
            os.path.join(fonts_dir, "Leelawadee UI.ttf") if fonts_dir else "",
        ],
        "hebrew": [
            "/system/fonts/NotoSansHebrew-VF.ttf",
            "/system/fonts/NotoSansHebrew-Regular.ttf",
            os.path.join(fonts_dir, "david.ttf") if fonts_dir else "",
        ],
        "arabic": [
            "/system/fonts/NotoNaskhArabic-Regular.ttf",
            "/system/fonts/NotoSansArabic-VF.ttf",
            "/system/fonts/NotoSansArabic-Regular.ttf",
            os.path.join(fonts_dir, "segoeui.ttf") if fonts_dir else "",
            os.path.join(fonts_dir, "arial.ttf") if fonts_dir else "",
        ],
        "cjk": [
            "/system/fonts/NotoSansCJK-Regular.ttc",
            "/system/fonts/NotoSerifCJK-Regular.ttc",
            "/system/fonts/NotoSansHans-Regular.otf",
            "/system/fonts/NotoSansSC-Regular.otf",
            "/system/fonts/NotoSansTC-Regular.otf",
            "/system/fonts/NotoSansJP-Regular.otf",
            "/system/fonts/NotoSansKR-Regular.otf",
            "/system/fonts/DroidSansFallback.ttf",
            "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
            os.path.join(fonts_dir, "msyh.ttc") if fonts_dir else "",
            os.path.join(fonts_dir, "simsun.ttc") if fonts_dir else "",
            os.path.join(fonts_dir, "malgun.ttf") if fonts_dir else "",
            os.path.join(fonts_dir, "msgothic.ttc") if fonts_dir else "",
            os.path.join(fonts_dir, "YuGothM.ttc") if fonts_dir else "",
        ],
        "hangul": [
            "/system/fonts/NotoSansKR-Regular.otf",
            "/system/fonts/NotoSansCJK-Regular.ttc",
            os.path.join(fonts_dir, "malgun.ttf") if fonts_dir else "",
        ],
    }
    for script, paths in candidates.items():
        alias = f"AppScript_{script}"
        resolved = None
        for fp in paths:
            if fp and os.path.exists(fp):
                resolved = fp
                break
        if not resolved:
            resolved = _discovered_font_for_script(script)
        if not resolved:
            kivy_logger.debug("Font: no system face found for script %s", script)
            continue
        try:
            LabelBase.register(alias, fn_regular=resolved)
            _REGISTERED_SCRIPT_FONTS[script] = alias
            kivy_logger.debug("Font: script %s -> %s (%s)", script, alias, resolved)
        except Exception as exc:
            kivy_logger.debug("Font: script fallback %s (%s) skipped: %s", script, resolved, exc)
    kivy_logger.info(
        "Font: registered script fallbacks: %s",
        sorted(_REGISTERED_SCRIPT_FONTS.keys()) or "none",
    )


def resolve_script_font(script: str) -> str | None:
    """Return the registered font alias for a script, or None."""
    return _REGISTERED_SCRIPT_FONTS.get(script)


@lru_cache(maxsize=1024)
def _resolve_font_for_text_cached(text: str, default_unicode_font: str) -> str:
    profile = script_profile(text)
    if not profile:
        return default_unicode_font
    for script in BASE_SCRIPTS:
        profile.pop(script, None)
    if not profile:
        return default_unicode_font
    for script in sorted(profile, key=lambda key: profile[key], reverse=True):
        alias = _REGISTERED_SCRIPT_FONTS.get(script)
        if alias:
            return alias
    return default_unicode_font


def resolve_font_for_text(text: str, default_unicode_font: str = "AppUnicodeFont") -> str:
    """Return the script font that covers the dominant non-Latin script in ``text``.

    Cached because KV bindings call this on every text update (row recycling,
    marquee ticks, search keystrokes). Pure-Latin and Devanagari text resolves to
    ``default_unicode_font`` (bundled Latin + Devanagari face).
    """
    if not text or not _REGISTERED_SCRIPT_FONTS:
        return default_unicode_font
    return _resolve_font_for_text_cached(str(text), default_unicode_font)


def resolve_and_register_system_fonts():
    """
    Resolves and registers cross-platform Unicode fonts supporting Latin, Devanagari (Hindi),
    Gurmukhi (Punjabi), CJK, Cyrillic, and extended symbols across all target platforms.

    Resolution priority:
    1. Bundled application fonts: fonts/*.ttf inside app folder (packaged in APK via buildozer.spec)
    2. Android system fonts: /system/fonts/ (Roboto-Regular, NotoSans-Regular, NotoSansDevanagari-VF, etc.)
    3. Windows system fonts: C:\\Windows\\Fonts\\ (segoeui.ttf, arial.ttf, Nirmala.ttf)
    4. Linux system fonts: /usr/share/fonts/
    """
    app_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    default_candidates = [
        os.path.join(app_dir, "fonts", "Roboto-Regular.ttf"),
        os.path.join(app_dir, "fonts", "NotoSans-Regular.ttf"),
    ]
    unicode_candidates = [
        # Bundled OFL font covers BOTH Latin and Devanagari, so lyrics and
        # song titles can render mixed languages without tofu on any platform.
        os.path.join(app_dir, "fonts", "NotoSansDevanagari.ttf"),
        os.path.join(app_dir, "fonts", "NotoSans-Regular.ttf"),
        os.path.join(app_dir, "fonts", "Roboto-Regular.ttf"),
    ]

    if platform == "android":
        default_candidates = [
            "/system/fonts/Roboto-Regular.ttf",
            "/system/fonts/NotoSans-Regular.ttf",
            "/system/fonts/DroidSans.ttf",
            "/system/fonts/RobotoFlex-Regular.ttf",
            "/system/fonts/RobotoStatic-Regular.ttf",
        ] + default_candidates
        unicode_candidates = unicode_candidates + [
            "/system/fonts/NotoSansDevanagari-VF.ttf",
            "/system/fonts/NotoSansDevanagari-Regular.ttf",
            "/system/fonts/NotoSansGurmukhi-VF.ttf",
            "/system/fonts/NotoSansGurmukhi-Regular.ttf",
            "/system/fonts/DroidSansFallback.ttf",
            "/system/fonts/Roboto-Regular.ttf",
        ]
    elif platform == "win":
        windir = os.environ.get("WINDIR", "C:\\Windows")
        fonts_dir = os.path.join(windir, "Fonts")
        default_candidates.extend([
            os.path.join(fonts_dir, "segoeui.ttf"),
            os.path.join(fonts_dir, "arial.ttf"),
            os.path.join(fonts_dir, "calibri.ttf"),
        ])
        unicode_candidates.extend([
            os.path.join(fonts_dir, "segoeui.ttf"),
            os.path.join(fonts_dir, "Nirmala.ttf"),
            os.path.join(fonts_dir, "arialuni.ttf"),
            os.path.join(fonts_dir, "arial.ttf"),
        ])
    elif platform == "linux":
        default_candidates.extend([
            "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/truetype/freefont/FreeSans.ttf",
        ])
        unicode_candidates.extend([
            "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        ])
    elif platform == "macosx":
        default_candidates.extend([
            "/System/Library/Fonts/SFNS.ttf",
            "/System/Library/Fonts/Helvetica.ttc",
        ])
        unicode_candidates.extend([
            "/Library/Fonts/Arial Unicode.ttf",
            "/System/Library/Fonts/SFNS.ttf",
        ])

    resolved_default = None
    for fp in default_candidates:
        if fp and os.path.exists(fp):
            resolved_default = fp
            break

    resolved_unicode = None
    for fp in unicode_candidates:
        if fp and os.path.exists(fp):
            resolved_unicode = fp
            break

    if not resolved_unicode and resolved_default:
        resolved_unicode = resolved_default

    if resolved_default:
        try:
            LabelBase.register(DEFAULT_FONT, fn_regular=resolved_default)
            LabelBase.register("Roboto", fn_regular=resolved_default)
        except Exception as e:
            kivy_logger.warning("Font: Registration error for default font: %s", e)

    if resolved_unicode:
        try:
            LabelBase.register("AppUnicodeFont", fn_regular=resolved_unicode)
        except Exception as e:
            kivy_logger.warning("Font: Registration error for unicode font: %s", e)

    _register_script_fallback_fonts(os.environ.get("WINDIR", ""))

    # Keep Roboto as the global KivyMD font (icons/nav render reliably), and
    # expose AppUnicodeFont for mixed-script content (lyrics, song titles).
    # The bundled Noto font is verified to contain both Latin and Devanagari.
    return resolved_default or resolved_unicode, "AppUnicodeFont"


class AppBootstrap:
    """Coordinates theme styling, gradient textures, KV tree load, and cooperative startup warmup."""

    def __init__(self, app: Any):
        self.app = app
        self._search_ph_index = -1

    def _load_baked_texture(self, filename: str):
        path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", filename)
        if not os.path.isfile(path):
            return None
        try:
            from kivy.core.image import Image as CoreImage

            tex = CoreImage(path).texture
            tex.min_filter = "linear"
            tex.mag_filter = "linear"
            return tex
        except Exception:
            return None

    def refresh_home_header_texture(self, *args) -> None:
        """Load pre-baked Home header gradient texture when using default Indigo, else build dynamically."""
        app = self.app
        try:
            if getattr(app.theme_cls, "primary_palette", "Indigo") == "Indigo":
                baked_name = "home_header_dark.png" if app.theme_cls.theme_style == "Dark" else "home_header_light.png"
                baked = self._load_baked_texture(baked_name)
                if baked is not None:
                    app.home_header_texture = baked
                    return

            from kivy.graphics.texture import Texture

            primary = list(app.theme_cls.primaryColor)
            bottom = list(app.theme_cls.backgroundColor)
            if app.theme_cls.theme_style == "Dark":
                top = [c * 0.3 for c in primary[:3]]
            else:
                top = [c * 0.15 + 0.85 for c in primary[:3]]
            steps = 192
            buf = bytearray()
            for i in range(steps - 1, -1, -1):
                t = i / (steps - 1)
                buf += bytes((
                    int(255 * max(0.0, min(1.0, top[0] + (bottom[0] - top[0]) * t))),
                    int(255 * max(0.0, min(1.0, top[1] + (bottom[1] - top[1]) * t))),
                    int(255 * max(0.0, min(1.0, top[2] + (bottom[2] - top[2]) * t))),
                    255,
                ))
            tex = Texture.create(size=(1, steps), colorfmt="rgba")
            tex.blit_buffer(bytes(buf), colorfmt="rgba", bufferfmt="ubyte")
            tex.min_filter = "linear"
            tex.mag_filter = "linear"
            app.home_header_texture = tex
        except Exception as e:
            app_logger.debug(f"home header gradient error: {e}")

    def refresh_player_background_texture(self, *args) -> None:
        """Load pre-baked Now Playing gradient on default palette, else compute from artwork colors."""
        app = self.app
        try:
            palette = get_active_palette()
            if not (palette and getattr(app, "extract_artwork_colors", True)):
                baked = self._load_baked_texture("player_bg_default.png")
                if baked is not None:
                    app.player_background_texture = baked
                    return

            from kivy.graphics.texture import Texture
            if palette and getattr(app, "extract_artwork_colors", True):
                # Use the dominant (average) artwork color, not a vibrant swatch,
                # so the Now Playing background stays a clean vertical gradient
                # from the artwork's average color to dark gray instead of a
                # muddy yellow/green/pink mixture.
                if "dominant" in palette and palette["dominant"]:
                    top = list(palette["dominant"])
                elif "dark_primary" in palette and palette["dark_primary"]:
                    top = list(palette["dark_primary"])
                else:
                    top = [0.18, 0.20, 0.35]
            else:
                top = [0.16, 0.18, 0.32]

            lum = 0.299 * top[0] + 0.587 * top[1] + 0.114 * top[2]
            if lum > 0.65:
                top = [c * 0.65 for c in top]
            elif lum < 0.12:
                top = [min(1.0, c * 1.6 + 0.12) for c in top]

            bottom = [0.0706, 0.0706, 0.0706]
            steps = 256
            buf = bytearray()
            for i in range(steps):
                v = i / (steps - 1)
                if v <= 0.38:
                    r, g, b = bottom
                else:
                    t = (v - 0.38) / 0.62
                    smooth_t = t * t * (3.0 - 2.0 * t)
                    r = bottom[0] + (top[0] - bottom[0]) * smooth_t
                    g = bottom[1] + (top[1] - bottom[1]) * smooth_t
                    b = bottom[2] + (top[2] - bottom[2]) * smooth_t
                buf += bytes((
                    int(255 * max(0.0, min(1.0, r))),
                    int(255 * max(0.0, min(1.0, g))),
                    int(255 * max(0.0, min(1.0, b))),
                    255,
                ))

            tex = Texture.create(size=(1, steps), colorfmt="rgba")
            tex.blit_buffer(bytes(buf), colorfmt="rgba", bufferfmt="ubyte")
            tex.min_filter = "linear"
            tex.mag_filter = "linear"
            app.player_background_texture = tex
        except Exception as e:
            app_logger.debug(f"player background gradient error: {e}")

    def build_root(self):
        """Apply persisted Material 3 palette, font styles, and load the root KV tree."""
        app = self.app
        from models.database import get_setting

        saved_theme = get_setting("theme_style", "Light")
        app.theme_cls.theme_style = saved_theme
        app.theme_cls.primary_palette = "Indigo"
        apply_simpmusic_theme(app)
        self.refresh_home_header_texture()
        self.refresh_player_background_texture()
        try:
            art_fallback = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "album_art.png")
            if os.path.isfile(art_fallback):
                from kivy.loader import Loader
                from kivy.core.image import Image as CoreImage

                Loader.loading_image = CoreImage(art_fallback)
        except Exception:
            pass

        # NOTE: Do NOT override font_styles with AppUnicodeFont here.
        # NotoSansDevanagari-VF.ttf lacks Latin glyphs and causes all English
        # text to render as tofu squares on Samsung devices. KivyMD's default
        # "Roboto" font (which we register to /system/fonts/Roboto-Regular.ttf)
        # correctly renders all Latin/Cyrillic text. Hindi/Devanagari text will
        # fall back gracefully once a bundled NotoSans font is added.

        # Preload only KivyMD components directly referenced in main.kv / home.kv before Builder.load_file
        from kivymd.uix.button import MDButton, MDButtonText  # noqa: F401
        from kivymd.uix.label import MDLabel  # noqa: F401
        from kivymd.uix.navigationbar import (  # noqa: F401
            MDNavigationBar,
            MDNavigationItem,
            MDNavigationItemIcon,
            MDNavigationItemLabel,
        )
        from kivymd.uix.scrollview import MDScrollView  # noqa: F401
        import views.components  # noqa: F401
        import views.screens  # noqa: F401

        # Match the Kivy window background to the app theme so the pre-build
        # frame never reads as a second, separate loading screen.
        try:
            Window.clearcolor = list(app.theme_cls.backgroundColor)
            Window.softinput_mode = "below_target"
        except Exception:
            pass

        root = Builder.load_file(os.path.join("views", "main.kv"))
        Window.bind(on_keyboard=app.on_keyboard)
        Window.bind(on_request_close=app.on_request_close)
        get_telemetry().record_startup_stage("build_done")
        return root

    def on_start(self) -> None:
        """Start telemetry observers (non-headless) and cooperative splash warmup pipeline."""
        app = self.app
        get_telemetry().record_startup_stage("on_start")
        from services.activity_telemetry import get_activity_telemetry, install_app_action_hook
        from services.telemetry_http import TelemetryHTTPServer

        telemetry = get_activity_telemetry()
        telemetry.set_enabled(bool(getattr(app, "telemetry_enabled", True)))
        telemetry.set_http_enabled(bool(getattr(app, "telemetry_http_enabled", False)))
        telemetry.start()
        app._activity_telemetry = telemetry
        app._telemetry_metric_event = Clock.schedule_interval(
            lambda dt: telemetry.record_metric_snapshot(), 5.0
        )
        if os.environ.get("KIVY_HEADLESS") != "1":
            telemetry.heartbeat()
            app._telemetry_heartbeat_event = Clock.schedule_interval(telemetry.heartbeat, 0.25)
        if telemetry.http_enabled and os.environ.get("KIVY_HEADLESS") != "1":
            app._telemetry_http = TelemetryHTTPServer(
                telemetry,
                host=str(getattr(app, "telemetry_host", "127.0.0.1") or "127.0.0.1"),
                port=int(getattr(app, "telemetry_port", 8765) or 8765),
            )
            app._telemetry_http.start()
        app._telemetry_wrapped_actions = install_app_action_hook(app)
        telemetry.record("lifecycle", "app_on_start", origin="app_core/bootstrap.py:on_start",
                         attrs={
                             "wrapped_kv_actions": app._telemetry_wrapped_actions,
                             "touch_hook": telemetry.touch_hook_active,
                             "touch_hook_error": telemetry.touch_hook_error,
                         })
        
        # Initialize platform log bridge (OI-064) - lazy init on first record() call
        try:
            get_platform_log_bridge()
        except Exception:
            pass
        
        # Initialize Android system state capture (OI-064)
        if platform == "android":
            try:
                android_state = get_android_system_state()
                android_state.capture_on_lifecycle("app_start")
            except Exception:
                pass
        
        get_telemetry().sample_memory(min_interval_seconds=0.0)
        if os.environ.get("KIVY_HEADLESS") != "1" or os.environ.get("KYM_FORCE_TELEMETRY") == "1":
            # OI-059/OI-063: Replace 60FPS spin (schedule_interval with 0) with
            # on-demand frame hook via Window.on_flip measuring real inter-frame dt
            # when frames render instead of keeping Clock spinning when idle.
            import time as _time
            from kivy.core.window import Window

            _last_flip = [_time.monotonic()]

            def _on_flip_sample(*_args):
                now = _time.monotonic()
                dt = max(0.0, min(now - _last_flip[0], 0.5))
                _last_flip[0] = now
                app._telemetry_sample_frame(dt)

            app._telemetry_frame_hook = _on_flip_sample
            Window.bind(on_flip=app._telemetry_frame_hook)
            Clock.schedule_interval(app._telemetry_sample_memory, 2.0)
        if os.environ.get("KIVY_HEADLESS") != "1":
            if platform in ("win", "macosx", "linux"):
                Window.size = (360, 640)
            elif platform == "android":
                # Transparent status/nav bars + root inset padding (OI-056).
                from services.android_system_ui import refresh_system_bars

                Clock.schedule_once(lambda dt: refresh_system_bars(app, force=True), 0.05)
        Clock.schedule_once(lambda dt: app.start_warmup_pipeline(), 0.02)

    def start_warmup_pipeline(self) -> None:
        """Unified single-stage startup pipeline directly into Home without a double splash screen."""
        app = self.app
        if not hasattr(app, "root") or not app.root or not hasattr(app.root, "ids") or "screen_manager" not in app.root.ids:
            Clock.schedule_once(lambda dt: app.start_warmup_pipeline(), 0.05)
            return
        sm = app.root.ids.screen_manager
        from kivy.uix.screenmanager import NoTransition

        if sm.current != "home":
            prev_trans = sm.transition
            sm.transition = NoTransition()
            sm.current = "home"
            sm.transition = prev_trans

        if os.environ.get("KIVY_HEADLESS") == "1":
            app.home_loading = True
            app._home_db_ready = True
            app._home_visible = True
            app._stage_1_populate_home(0)
            app.load_search_history_from_db()
            app._stage_3_apply_initial_theme(0)
            app._stage_4_background_tasks(0)
            app.home_loading = False
            app._splash_completed = True
            app.splash_completed = True
            app.sync_nav_bar("home")
            get_telemetry().mark_cold_startup_complete()
            Clock.schedule_once(lambda dt: app.playback_ui.prewarm_queue_sheet(), 0)
            # Build player, search, and library in immediate headless idle callbacks so
            # cold-start excludes them while subsequent tab/player taps stay <25 ms.
            Clock.schedule_once(
                lambda dt: self.deferred_screen_prewarm(sm, names=["library", "search", "player"], interval=0.0), 0
            )
            # OI-068: Only start idle prewarming when MELODIFY_EAGER_PREWARM=1 is set.
            # This avoids eager screen instantiation (and its startup memory/GL bloat)
            # during normal cold starts. Benchmark runs can opt-in with the env var.
            if os.environ.get("MELODIFY_EAGER_PREWARM") == "1":
                Clock.schedule_once(self.start_idle_prewarming, 0.1)
            return

        # Unified interactive startup (Desktop & Android):
        # 1) Restore persisted home_ui_snapshot immediately when present (stale-while-revalidate),
        #    or hold the unified Home shimmer until the off-thread DB snapshot finishes.
        # 2) Silently refresh live DB shelves in the background afterward.
        app._home_visible = True
        app._home_db_ready = False
        app._splash_completed = False
        app.splash_completed = False

        snapshot_applied = False
        try:
            snapshot_applied = bool(app.catalog.restore_home_ui_snapshot())
        except Exception:
            snapshot_applied = False

        # Keep the matched Home skeleton active across frame 0 while RecycleView
        # and ScrollView complete their first layout pass so cards never stack at (0,0).
        app.home_loading = True
        if snapshot_applied:
            app._splash_completed = True
            app.splash_completed = True
            app.sync_nav_bar("home")
            get_activity_telemetry().record(
                "lifecycle", "splash_ready",
                attrs={"snapshot_applied": True},
                origin="app_core/bootstrap.py:start_warmup_pipeline",
            )
            get_telemetry().record_startup_stage("splash_ready")
            get_telemetry().mark_cold_startup_complete()
            Clock.schedule_once(lambda _dt: self._reveal_snapshot_home(), 0)

        Clock.schedule_once(lambda dt: app.load_search_history_from_db(), 0.02)
        app._stage_3_apply_initial_theme(0)
        Clock.schedule_interval(self.cycle_search_placeholder, 3.0)

        def _home_ready():
            app._home_db_ready = True
            if app.home_loading:
                Clock.schedule_once(lambda _dt: self._finish_home_loading(), 0)
            else:
                Clock.schedule_once(
                    lambda _dt: self._trace_home_first_frame(), 0.05
                )

        app.catalog.prefetch_home_db_async(_home_ready)
        if snapshot_applied:
            Clock.schedule_once(app._stage_4_background_tasks, 0.25)
            Clock.schedule_once(lambda dt: app.refresh_cache_size(), 0.35)
            Clock.schedule_once(
                lambda dt: self.deferred_screen_prewarm(sm, names=["library", "search", "player"], interval=0.14), 0.12
            )

    def _reveal_snapshot_home(self) -> None:
        """Commit first-frame Home layout before dropping the skeleton overlay."""
        app = self.app
        try:
            if hasattr(app, "catalog") and hasattr(app.catalog, "force_home_layout"):
                app.catalog.force_home_layout()
        finally:
            app.home_loading = False
            app.sync_nav_bar("home")

    def _trace_home_first_frame(self) -> None:
        """Populate Home inside a trace section (DEC-026 part 4).

        The interactive device path never calls stage_1_populate_home, so this
        helper is the real first-frame hook on Android/desktop.
        """
        with get_trace_service().section("home_first_frame"):
            self.app.populate_home_screen_data()

    def _finish_home_loading(self, dt=None) -> None:
        """Clear the Home shimmer once Home is visible AND its DB snapshot is ready."""
        app = self.app
        if not getattr(app, "_home_visible", False) or not getattr(app, "_home_db_ready", False):
            return
        if not app.home_loading:
            return
        sm = app.root.ids.screen_manager
        try:
            self._trace_home_first_frame()
            if hasattr(app, "catalog") and hasattr(app.catalog, "force_home_layout"):
                app.catalog.force_home_layout()
        finally:
            app.home_loading = False
            app._splash_completed = True
            app.splash_completed = True
        app.sync_nav_bar("home")
        get_activity_telemetry().record(
            "lifecycle", "splash_ready",
            attrs={},
            origin="app_core/bootstrap.py:_finish_home_loading",
        )
        get_telemetry().record_startup_stage("splash_ready")
        get_telemetry().mark_cold_startup_complete()
        Clock.schedule_once(app._stage_4_background_tasks, 0.25)
        Clock.schedule_once(lambda dt: app.refresh_cache_size(), 0.3)
        Clock.schedule_once(lambda dt: app.playback_ui.prewarm_queue_sheet(), 0.1)
        Clock.schedule_once(
            lambda dt: self.deferred_screen_prewarm(sm, names=["library", "search", "player", "lyrics"], interval=0.14), 0.10
        )
        # OI-068: Only start idle prewarming when MELODIFY_EAGER_PREWARM=1 is set.
        # This avoids eager screen instantiation (and its startup memory/GL bloat)
        # during normal cold starts. Benchmark runs can opt-in with the env var.
        if os.environ.get("MELODIFY_EAGER_PREWARM") == "1":
            Clock.schedule_once(self.start_idle_prewarming, 0.25)

    def deferred_screen_prewarm(self, sm, names=None, index: int = 0, interval: float = 0.25) -> None:
        """Instantiates only high-frequency screens during idle gaps after startup."""
        if names is None:
            names = ["library", "search", "player"]
        if index >= len(names):
            try:
                if hasattr(self.app, "playback_ui") and self.app.playback_ui:
                    self.app.playback_ui.prewarm_queue_sheet()
            except Exception as e:
                app_logger.debug(f"Queue sheet prewarm: {e}")
            return
        if getattr(self.app, "transition_in_progress", False):
            # Never build widgets while a screen transition is animating
            # (DEC-031 step 2). Retry shortly instead of stalling the tap.
            Clock.schedule_once(
                lambda dt: self.deferred_screen_prewarm(sm, names, index, interval=max(interval, 0.1)), 0.2
            )
            return
        name = names[index]
        try:
            if not sm.has_screen(name):
                sm.get_screen(name)
            # OI-059: library *data* is refreshed by stage 2 and by
            # NavigationCoordinator._prepare_screen() when the tab is opened.
            # Refreshing it inside this prewarm chain blocked the main thread
            # for the first seconds after Home appeared.
        except Exception as e:
            app_logger.debug(f"Deferred screen warmup {name}: {e}")
        Clock.schedule_once(
            lambda dt: self.deferred_screen_prewarm(sm, names, index + 1, interval=interval), interval
        )

    def stage_1_populate_home(self, dt=None) -> None:
        with get_trace_service().section("home_first_frame"):
            self.app.populate_home_screen_data()

    def stage_2_populate_library_and_history(self, dt=None) -> None:
        self.app.load_search_history_from_db()
        self.app.refresh_library_data()
        # OI-059/OI-063: cycle_search_placeholder is scheduled in start_warmup_pipeline;
        # do NOT schedule again here to avoid duplicate 3s timers.

    def cycle_search_placeholder(self, *args) -> None:
        app = self.app
        try:
            if hasattr(app, "root") and app.root and "screen_manager" in app.root.ids:
                if app.root.ids.screen_manager.current != "search":
                    return
            self._search_ph_index = (self._search_ph_index + 1) % len(SEARCH_PLACEHOLDERS)
            app.search_placeholder = SEARCH_PLACEHOLDERS[self._search_ph_index]
        except Exception:
            pass

    def start_idle_prewarming(self, dt=None) -> None:
        self._prewarm_queue = [
            "player", "settings", "playlist", "album", "artist", "equalizer",
            "notifications", "recently_played", "analytics", "listen_together",
            "podcasts", "browse", "mood", "auth", "favorites", "wrapped",
        ]
        Clock.schedule_once(self.prewarm_next_screen, 0.1)

    def prewarm_next_screen(self, dt=None) -> None:
        app = self.app
        if not getattr(self, "_prewarm_queue", None):
            return
        if hasattr(app, "root") and app.root and hasattr(app.root, "ids") and "screen_manager" in app.root.ids:
            if getattr(app, "transition_in_progress", False):
                # A tap is in flight: yield the main thread and retry, instead of
                # building a screen underneath the transition (OI-059).
                Clock.schedule_once(self.prewarm_next_screen, 0.25)
                return
            sm = app.root.ids.screen_manager
            next_name = self._prewarm_queue.pop(0)
            if not sm.has_screen(next_name):
                try:
                    sm.get_screen(next_name)
                except Exception as e:
                    app_logger.debug(f"Pre-warm skipped for '{next_name}': {e}")
            if self._prewarm_queue:
                Clock.schedule_once(self.prewarm_next_screen, 0.12)

    def stage_3_apply_initial_theme(self, dt=None) -> None:
        app = self.app
        updater = resolve_symbol("update_theme_from_image", update_theme_from_image)
        if (
            app.extract_artwork_colors
            and app.player_controller.active_track
            and getattr(app.player_controller.active_track, "album_art", None)
        ):
            updater(app.player_controller.active_track.album_art)
        else:
            apply_simpmusic_theme(app)
        app.update_player_animated_bg()

    def stage_4_background_tasks(self, dt=None) -> None:
        app = self.app
        if os.environ.get("KIVY_HEADLESS") == "1":
            return
        ensure_dl = resolve_symbol("ensure_artworks_downloaded", media_utils.ensure_artworks_downloaded)
        ensure_dl(app.playlist_model.tracks, on_track_updated=app.on_artwork_downloaded)

        def _bg_scan():
            time.sleep(0.5)
            app.scan_and_load_offline_songs(auto_play=False, show_screen=False)

        threading.Thread(target=_bg_scan, daemon=True).start()

        if len(app.playlist_model.tracks) < 15:
            def _bg_trending():
                time.sleep(1.0)
                app._fetch_trending_tracks()

            threading.Thread(target=_bg_trending, daemon=True).start()

        def _bg_cache_limit():
            time.sleep(3.0)
            enforce = resolve_symbol("enforce_max_cache_size", media_utils.enforce_max_cache_size)
            enforce(max_size_mb=5000)

        threading.Thread(target=_bg_cache_limit, daemon=True).start()

        def _bg_podcasts_warmup():
            time.sleep(2.0)
            Clock.schedule_once(lambda _dt: app.load_podcasts_data(), 0)

        threading.Thread(target=_bg_podcasts_warmup, daemon=True).start()

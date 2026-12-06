"""Navigation Coordinator (ScreenManager stack, transitions, hardware back & nav bar)."""

from __future__ import annotations

import os
import time
from typing import Any

from kivy.clock import Clock

from services.activity_telemetry import get_activity_telemetry
from services.logger import app_logger
from services.perfetto_trace import get_trace_service
from utils.interaction_state import clear_press_feedback


class NavigationCoordinator:
    """Manages screen switching, history back-stack, transitions, overlays dismissal, and bottom nav."""

    def __init__(self, app: Any):
        self.app = app

    def switch_screen(self, screen_name: str) -> None:
        """Navigate to screen, lazy-instantiating on demand, and push to navigation stack."""
        app = self.app
        if hasattr(app, "root") and app.root and hasattr(app.root, "ids") and "screen_manager" in app.root.ids:
            sm = app.root.ids.screen_manager
            t_nav0 = time.perf_counter()
            was_built = sm.has_screen(screen_name)
            if not was_built:
                try:
                    with get_trace_service().section(f"screen_build:{screen_name}"):
                        sm.get_screen(screen_name)
                except Exception as e:
                    app_logger.error(f"Failed to instantiate screen '{screen_name}': {e}")
                    return
            if sm.has_screen(screen_name) and sm.current != screen_name:
                old_screen = sm.current
                nav_trace_id = get_activity_telemetry().start_trace(f"nav:{old_screen}->{screen_name}")
                get_activity_telemetry().record(
                    "app_action", "screen_navigate", trace_id=nav_trace_id,
                    attrs={"from": old_screen, "to": screen_name},
                    origin="app_core/navigation_coordinator.py:switch_screen",
                )
                # Never let a pressed/rippling control survive the transition.
                clear_press_feedback(sm.get_screen(old_screen))
                if old_screen == "search":
                    app.search_history_visible = False
                    try:
                        s_scr = sm.get_screen("search")
                        if "search_input" in s_scr.ids and s_scr.ids.search_input.focus:
                            s_scr.ids.search_input.focus = False
                    except Exception:
                        pass
                app.screen_history.append(old_screen)
                if os.environ.get("KIVY_HEADLESS") == "1" or sm.width == 0 or sm.height == 0:
                    from kivy.uix.screenmanager import NoTransition

                    prev_trans = sm.transition
                    sm.transition = NoTransition()
                    sm.current = screen_name
                    sm.transition = prev_trans
                else:
                    from kivy.uix.screenmanager import FadeTransition, SlideTransition

                    tab_indices = {"home": 0, "search": 1, "library": 2, "browse": 3}
                    if old_screen in tab_indices and screen_name in tab_indices:
                        # Bottom-nav tabs crossfade (150-200 ms); horizontal slides are
                        # reserved for drill-down navigation and read as "back/forward".
                        if not isinstance(sm.transition, FadeTransition):
                            sm.transition = FadeTransition(duration=0.18)
                    else:
                        if not isinstance(sm.transition, SlideTransition):
                            sm.transition = SlideTransition(duration=0.18)
                        if screen_name in ("player", "lyrics"):
                            sm.transition.direction = "up"
                        elif old_screen in ("player", "lyrics"):
                            sm.transition.direction = "down"
                        else:
                            sm.transition.direction = "left"

                    sm.current = screen_name
                app.sync_nav_bar(screen_name)
                if screen_name == "player":
                    # Carousel construction is heavy on first visit; keep the tap
                    # path optimistic and build it on the next frame.
                    Clock.schedule_once(lambda dt: app.ensure_player_carousel(), 0)
                elif screen_name == "lyrics":
                    app.populate_fullscreen_lyrics(force=True)
                elif screen_name == "recently_played":
                    app.load_recently_played_data()
                elif screen_name == "analytics":
                    app.load_analytics_data()
                elif screen_name == "podcasts":
                    app.load_podcasts_data()
                elif screen_name == "library":
                    app.refresh_library_data()
                elif screen_name == "settings":
                    app.refresh_cache_size()
                nav_ms = round((time.perf_counter() - t_nav0) * 1000.0, 2)
                get_activity_telemetry().child_event(
                    "app_action",
                    "screen_switch_complete",
                    parent_id=nav_trace_id,
                    duration_ms=nav_ms,
                    origin="app_core/navigation_coordinator.py:switch_screen",
                    attrs={"from": old_screen, "to": screen_name, "cold_build": not was_built},
                )

    @staticmethod
    def _sheet_is_open(sheet) -> bool:
        """KivyMD sheets expose both `state` and a richer `status`.

        Handling every open/animating status fixes Back not dismissing a sheet
        when `state` has not yet caught up with `status` (or vice versa).
        """
        if sheet is None:
            return False
        if getattr(sheet, "state", None) == "open":
            return True
        return getattr(sheet, "status", None) in (
            "opening_with_swipe", "opening_with_animation", "opened"
        )

    def _close_open_overlays(self) -> bool:
        app = self.app
        for attr in ("lyrics_sheet", "queue_sheet", "bottom_sheet"):
            clear_press_feedback(getattr(app, attr, None))
        # Also reset the page beneath the overlay so returning to it never
        # shows the tap that opened the menu as a stuck highlight.
        if hasattr(app, "root") and app.root and hasattr(app.root, "ids") and "screen_manager" in app.root.ids:
            sm = app.root.ids.screen_manager
            if sm.current and sm.has_screen(sm.current):
                clear_press_feedback(sm.get_screen(sm.current))
        if self._sheet_is_open(getattr(app, "lyrics_sheet", None)):
            if hasattr(app, "_lyrics_event") and app._lyrics_event:
                app._lyrics_event.cancel()
                app._lyrics_event = None
            if hasattr(app, "_lyrics_scroll_anim") and app._lyrics_scroll_anim:
                try:
                    app._lyrics_scroll_anim.stop(app._lyrics_scroll_view)
                except Exception:
                    pass
                app._lyrics_scroll_anim = None
            app.lyrics_sheet.set_state("close")
            return True
        if self._sheet_is_open(getattr(app, "queue_sheet", None)):
            app.queue_sheet.set_state("close")
            return True
        if self._sheet_is_open(getattr(app, "bottom_sheet", None)):
            app.bottom_sheet.set_state("close")
            return True
        for attr in ("dialog", "quality_dialog", "cache_dialog", "autoeq_dialog", "auth_dialog", "playlist_dialog", "search_filter_dialog"):
            dlg = getattr(app, attr, None)
            if dlg and getattr(dlg, "_is_open", False):
                dlg.dismiss()
                return True
        return False

    def go_back(self, target=None) -> None:
        """Unified back action for UI back buttons and Android hardware back key."""
        app = self.app
        if self._close_open_overlays():
            return
        if hasattr(app, "root") and app.root and hasattr(app.root, "ids") and "screen_manager" in app.root.ids:
            sm = app.root.ids.screen_manager
            old_screen = sm.current
            clear_press_feedback(sm.get_screen(old_screen))
            dest = target
            if not dest:
                if app.screen_history:
                    dest = app.screen_history.pop()
                    while dest == "splash" and app.screen_history:
                        dest = app.screen_history.pop()
                    if dest == "splash":
                        dest = "home"
                else:
                    dest = "home"
            if os.environ.get("KIVY_HEADLESS") == "1" or sm.width == 0 or sm.height == 0:
                from kivy.uix.screenmanager import NoTransition

                prev_trans = sm.transition
                sm.transition = NoTransition()
                sm.current = dest
                sm.transition = prev_trans
            else:
                from kivy.uix.screenmanager import SlideTransition

                if not isinstance(sm.transition, SlideTransition):
                    sm.transition = SlideTransition(duration=0.18)
                sm.transition.direction = "down" if old_screen in ("player", "lyrics") else "right"
                sm.current = dest
            app.sync_nav_bar(dest)

    def on_keyboard(self, window, key, scancode=None, codepoint=None, modifier=None, *args, **kwargs) -> bool:
        """Handle hardware keys, including Android back button (Key 27 / Escape)."""
        app = self.app
        if key == 27:
            if hasattr(app, "root") and app.root and hasattr(app.root, "ids") and "screen_manager" in app.root.ids:
                sm = app.root.ids.screen_manager
                has_overlay = (
                    self._sheet_is_open(getattr(app, "lyrics_sheet", None))
                    or self._sheet_is_open(getattr(app, "queue_sheet", None))
                    or self._sheet_is_open(getattr(app, "bottom_sheet", None))
                    or any(
                        getattr(getattr(app, attr, None), "_is_open", False)
                        for attr in ("dialog", "quality_dialog", "cache_dialog", "autoeq_dialog", "auth_dialog", "playlist_dialog", "search_filter_dialog")
                    )
                )
                if has_overlay or sm.current != "home":
                    app.go_back()
                    return True
            return False
        return False

    def on_switch_tabs(self, bar, item, item_icon: str, item_text: str) -> None:
        """Handle tab transitions from the Material 3 Navigation Bar."""
        mapping = {"Home": "home", "Search": "search", "Library": "library"}
        icon_mapping = {"home": "home", "magnify": "search", "music-box-multiple": "library"}
        target = mapping.get(item_text) or icon_mapping.get(item_icon) or item_text.lower()
        app = self.app
        if hasattr(app, "root") and app.root and hasattr(app.root, "ids") and "screen_manager" in app.root.ids:
            app.switch_screen(target)

    def sync_nav_bar(self, screen_name: str) -> None:
        """Keep the MDNavigationBar active indicator in sync with the ScreenManager."""
        app = self.app
        app.active_tab_name = screen_name
        mapping = {"home": "Home", "search": "Search", "library": "Library"}
        icon_mapping = {"home": "home", "search": "magnify", "library": "music-box-multiple"}
        target_text = mapping.get(screen_name, screen_name.capitalize())
        target_icon = icon_mapping.get(screen_name, "")
        if hasattr(app, "root") and app.root and hasattr(app.root, "ids") and "bottom_nav" in app.root.ids:
            nav = app.root.ids.bottom_nav
            for item in nav.children:
                if (hasattr(item, "text") and item.text == target_text) or (hasattr(item, "icon") and item.icon == target_icon):
                    nav.set_active_item(item)
                    return

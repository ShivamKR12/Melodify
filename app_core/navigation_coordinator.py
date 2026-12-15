"""Navigation Coordinator (ScreenManager stack, transitions, hardware back & nav bar)."""

from __future__ import annotations

import os
import time
from typing import Any

from kivy.animation import Animation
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
            t_build0 = time.perf_counter()
            if not was_built:
                try:
                    with get_trace_service().section(f"screen_build:{screen_name}"):
                        sm.get_screen(screen_name)
                except Exception as e:
                    app_logger.error(f"Failed to instantiate screen '{screen_name}': {e}")
                    return
            build_ms = round((time.perf_counter() - t_build0) * 1000.0, 2)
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
                t_trans0 = time.perf_counter()
                headless = os.environ.get("KIVY_HEADLESS") == "1" or sm.width == 0 or sm.height == 0
                if not headless:
                    # Pause expensive effects for the whole transition window so
                    # they cannot add janky frames (DEC-031 step 5 hook).
                    app.transition_in_progress = True
                    Clock.schedule_once(lambda dt: setattr(app, "transition_in_progress", False), 0.2)
                if headless:
                    from kivy.uix.screenmanager import NoTransition

                    prev_trans = sm.transition
                    sm.transition = NoTransition()
                    with get_trace_service().section(f"transition:{old_screen}->{screen_name}"):
                        sm.current = screen_name
                    sm.transition = prev_trans
                else:
                    # DEC-031 step 3: FadeTransition/SlideTransition render TWO full
                    # widget trees for 180 ms. Use an instant screen swap plus a
                    # lightweight single-tree opacity pulse guaranteed to settle at 1.0.
                    from kivy.uix.screenmanager import NoTransition

                    if getattr(sm.transition, "is_active", False):
                        try:
                            sm.transition.stop()
                        except Exception:
                            pass
                    if not isinstance(sm.transition, NoTransition):
                        sm.transition = NoTransition()
                    with get_trace_service().section(f"transition:{old_screen}->{screen_name}"):
                        sm.current = screen_name
                    for child in list(getattr(sm, "children", [])):
                        if child is not sm.current_screen:
                            try:
                                sm.real_remove_widget(child)
                            except Exception:
                                pass
                    Animation.stop_all(sm, "opacity")
                    sm.opacity = 0.88
                    Animation(opacity=1.0, duration=0.06, t="out_quad").start(sm)
                    Clock.schedule_once(lambda dt: setattr(sm, "opacity", 1.0), 0.14)
                transition_ms = round((time.perf_counter() - t_trans0) * 1000.0, 2)
                app.sync_nav_bar(screen_name)
                prepare_ms = None
                if headless:
                    t_prep0 = time.perf_counter()
                    with get_trace_service().section(f"screen_prepare:{screen_name}"):
                        self._prepare_screen(screen_name)
                    prepare_ms = round((time.perf_counter() - t_prep0) * 1000.0, 2)
                else:
                    # DEC-031 step 2: never build widgets/query DB while the
                    # ScreenManager transition is animating.
                    Clock.schedule_once(
                        lambda dt: self._prepare_after_transition(screen_name), 0.2
                    )
                nav_ms = round((time.perf_counter() - t_nav0) * 1000.0, 2)
                get_activity_telemetry().child_event(
                    "app_action",
                    "screen_switch_complete",
                    parent_id=nav_trace_id,
                    duration_ms=nav_ms,
                    origin="app_core/navigation_coordinator.py:switch_screen",
                    attrs={
                        "from": old_screen, "to": screen_name, "cold_build": not was_built,
                        "build_ms": build_ms, "transition_ms": transition_ms,
                        "prepare_ms": prepare_ms,
                    },
                )

    def _prewarm_lyrics(self) -> None:
        """Build/cache the full-screen lyrics widgets off the transition path."""
        app = self.app
        try:
            sm = app.root.ids.screen_manager
            if not sm.has_screen("lyrics"):
                sm.get_screen("lyrics")
            if hasattr(app, "populate_fullscreen_lyrics"):
                app.populate_fullscreen_lyrics(force=False)
        except Exception as exc:
            app_logger.debug(f"Lyrics prewarm skipped: {exc}")

    def _prepare_after_transition(self, screen_name: str) -> None:
        """Run deferred per-screen work with its own trace section."""
        with get_trace_service().section(f"screen_prepare:{screen_name}"):
            self._prepare_screen(screen_name)

    def _prepare_screen(self, screen_name: str) -> None:
        """Per-screen work after navigation (deferred off the transition on device)."""
        app = self.app
        if screen_name == "player":
            # Carousel construction is heavy on first visit; keep the tap
            # path optimistic and build it on the next frame.
            Clock.schedule_once(lambda dt: app.ensure_player_carousel(), 0)
            if os.environ.get("KIVY_HEADLESS") != "1":
                # DEC-031 step 4: this runs at +0.2 s (off the transition), so
                # build the lyrics widgets here rather than nesting another
                # delayed callback that can be skipped under load.
                t_prewarm = time.perf_counter()
                self._prewarm_lyrics()
                get_activity_telemetry().record(
                    "app_action", "lyrics_prewarm",
                    attrs={
                        "duration_ms": round((time.perf_counter() - t_prewarm) * 1000.0, 2),
                        "built": app.root.ids.screen_manager.has_screen("lyrics"),
                    },
                    origin="app_core/navigation_coordinator.py:_prepare_screen",
                )
        elif screen_name == "lyrics":
            app.populate_fullscreen_lyrics(force=False)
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
                # Same single-tree strategy as switch_screen (DEC-031 step 3).
                from kivy.uix.screenmanager import NoTransition

                if getattr(sm.transition, "is_active", False):
                    try:
                        sm.transition.stop()
                    except Exception:
                        pass
                if not isinstance(sm.transition, NoTransition):
                    sm.transition = NoTransition()
                with get_trace_service().section(f"transition:{old_screen}->{dest}"):
                    sm.current = dest
                for child in list(getattr(sm, "children", [])):
                    if child is not sm.current_screen:
                        try:
                            sm.real_remove_widget(child)
                        except Exception:
                            pass
                Animation.stop_all(sm, "opacity")
                sm.opacity = 0.88
                Animation(opacity=1.0, duration=0.06, t="out_quad").start(sm)
                Clock.schedule_once(lambda dt: setattr(sm, "opacity", 1.0), 0.14)
                app.transition_in_progress = True
                Clock.schedule_once(lambda dt: setattr(app, "transition_in_progress", False), 0.2)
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

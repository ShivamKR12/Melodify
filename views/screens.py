import time

from kivymd.uix.screen import MDScreen
from kivymd.app import MDApp
from kivy.metrics import dp
from kivy.properties import StringProperty, NumericProperty, BooleanProperty
from kivy.clock import Clock

from services.perfetto_trace import get_trace_service


def _hidden_in_tree(view, root):
    """True when `view` (or any ancestor up to `root`) is collapsed/disabled.

    Hidden library views keep their `height: 0` / `opacity: 0` / `disabled: True`
    bindings on the *container*, but their recycled child rows still report a
    real size and position. `Widget.on_touch_down` only checks the widget's own
    `disabled` flag, so those invisible rows used to win the screen fallback
    and play a track instead of opening a library sub-screen (2026-12-04).

    The parent walk must be cycle-safe: Kivy's `Window.parent` points at itself
    (`WindowSDL.parent is WindowSDL`), so a view whose chain does not pass
    through `root` (e.g. a widget attached directly to Window) would otherwise
    spin forever in `_hidden_in_tree` and freeze the SDLThread on tap.
    """
    node = view
    seen = set()
    while node is not None and node is not root:
        if (
            getattr(node, "disabled", False)
            or getattr(node, "opacity", 1) <= 0
            or node.width <= 0
            or node.height <= 0
        ):
            return True
        parent = getattr(node, "parent", None)
        if parent is node or id(node) in seen:
            return False
        seen.add(id(node))
        node = parent
    return False


def dispatch_recycled_row_tap(screen, touch, start):
    """Screen-level tap fallback for rows inside nested ScrollViews.

    The parent ScrollView can consume a tap before a `RecycleView` row receives
    its own `on_touch_up`, leaving `ButtonBehavior.on_release` undispatched.
    Only fires if the row did not already handle the release.

    `start` is captured in screen-local coordinates, but `collide_point()`
    expects coordinates in the candidate's *parent* local space. Testing the
    raw screen point against deeply nested widgets is a coordinate-space
    mismatch (AGENTS.md gotcha #3): a tap on a Library card could match an
    unrelated row deeper in the tree and play a track. Transform the point to
    window space first, then into each candidate's parent space.

    Note: this used to take a `recycle_view_ids` argument that limited the scan
    to specific RecycleViews. `694b91f` replaced that with `screen.walk()` and
    left the parameter dead; the caller was never updated, which raised
    `TypeError` inside ScreenManager's touch dispatch and killed the process on
    every tap (device-verified 2026-12-02). Keep the signature in sync with the
    call site and covered by `tests/test_screen_touch_fallback.py`.
    """
    if start is None:
        return False
    if abs(touch.x - start[0]) > dp(10) or abs(touch.y - start[1]) > dp(10):
        return False
    win_x, win_y = screen.to_window(*start)
    # Materialise the walk: dispatching `on_release` can add/remove widgets
    # (sheet close -> remove_widget), which mutates the tree mid-iteration.
    # `restrict=True` is required: Kivy's default walk(restrict=False) also
    # ascends into ScreenManager/root siblings (e.g. Window-attached overlays).
    # Those candidates are outside this screen subtree and walking their
    # parents hits Window.parent is Window -> infinite freeze on touch-up.
    try:
        candidates = list(screen.walk(restrict=True))
    except Exception:
        return False
    for view in candidates:
        if not hasattr(view, "on_release") or getattr(view, "disabled", False):
            continue
        if _hidden_in_tree(view, screen):
            continue
        parent = getattr(view, "parent", None)
        if parent is None:
            continue
        try:
            local_x, local_y = parent.to_widget(win_x, win_y)
            if not view.collide_point(local_x, local_y):
                continue
        except Exception:
            continue
        if getattr(view, "_last_release_time", 0.0) >= touch.time_start:
            return False  # normal on_release already fired; avoid duplicate
        # This fallback only runs for a tap (<= 10 dp travel), but the row may
        # never have received on_touch_down, so point `last_touch` at the
        # current gesture before the drag guard in its on_release handler.
        try:
            view.last_touch = touch
        except Exception:
            pass
        try:
            view.dispatch("on_release")
        except Exception as exc:
            # An exception here propagates into ScreenManager's touch dispatch
            # and kills every following gesture (see the TypeError above).
            try:
                from services.logger import app_logger

                app_logger.error(f"row tap dispatch failed for {type(view).__name__}: {exc}")
            except Exception:
                pass
            return False
        return True
    return False


class SplashScreen(MDScreen):
    pass

class HomeScreen(MDScreen):
    pass

class SearchScreen(MDScreen):
    pass

class LibraryScreen(MDScreen):
    pass

class SettingsScreen(MDScreen):
    pass

class PlayerScreen(MDScreen):
    is_description_expanded = BooleanProperty(False)

    def toggle_description(self):
        self.is_description_expanded = not self.is_description_expanded
        try:
            from services.activity_telemetry import log_event

            log_event("user_action", "track_description_toggled",
                      expanded=bool(self.is_description_expanded))
        except Exception:
            pass

    def on_enter(self, *args):
        super().on_enter(*args)
        if "player_animated_bg" in self.ids:
            self.ids.player_animated_bg.start_animation()
        app = MDApp.get_running_app()
        if app and hasattr(app, "populate_inline_lyrics"):
            app.populate_inline_lyrics()

    def on_leave(self, *args):
        super().on_leave(*args)
        if "player_animated_bg" in self.ids:
            self.ids.player_animated_bg.stop_animation()


class LyricsScreen(MDScreen):
    has_synced_lyrics = BooleanProperty(False)
    show_offset_controls = BooleanProperty(False)
    lyrics_loading = BooleanProperty(False)

    def toggle_offset_controls(self):
        self.show_offset_controls = not self.show_offset_controls
        try:
            from services.activity_telemetry import log_event

            log_event("user_action", "lyrics_offset_controls_toggled",
                      visible=bool(self.show_offset_controls))
        except Exception:
            pass

    def on_enter(self, *args):
        super().on_enter(*args)
        if "lyrics_animated_bg" in self.ids:
            self.ids.lyrics_animated_bg.start_animation()
        app = MDApp.get_running_app()
        if app:
            if hasattr(app, "update_player_animated_bg"):
                app.update_player_animated_bg()
            if hasattr(app, "populate_fullscreen_lyrics"):
                app.populate_fullscreen_lyrics()

    def on_leave(self, *args):
        super().on_leave(*args)
        self.show_offset_controls = False
        if "lyrics_animated_bg" in self.ids:
            self.ids.lyrics_animated_bg.stop_animation()
        app = MDApp.get_running_app()
        if app and hasattr(app, "lyrics_coord") and app.lyrics_coord:
            app.lyrics_coord._cleanup_sheet_timers()

class AnalyticsScreen(MDScreen):
    total_tracks_text = StringProperty("0 Tracks")
    total_artists_text = StringProperty("0 Artists")
    total_playtime_text = StringProperty("0h 0m")
    most_played_text = StringProperty("None")

    bar_mon_h = NumericProperty(0.2)
    bar_tue_h = NumericProperty(0.2)
    bar_wed_h = NumericProperty(0.2)
    bar_thu_h = NumericProperty(0.2)
    bar_fri_h = NumericProperty(0.2)
    bar_sat_h = NumericProperty(0.2)
    bar_sun_h = NumericProperty(0.2)

    segment_1_name = StringProperty("Top Artist 1")
    segment_1_pct = StringProperty("40%")
    segment_1_end = NumericProperty(144)

    segment_2_name = StringProperty("Top Artist 2")
    segment_2_pct = StringProperty("35%")
    segment_2_end = NumericProperty(270)

    segment_3_name = StringProperty("Top Artist 3")
    segment_3_pct = StringProperty("25%")
    segment_3_end = NumericProperty(360)

    # Data loading is handled by MusicApp.switch_screen(); a former on_enter
    # duplicate ran 6 SQL queries a second time on every visit.

class NotificationScreen(MDScreen):
    pass

NotificationsScreen = NotificationScreen
    
class RecentlyPlayedScreen(MDScreen):
    # Data loading is handled by MusicApp.switch_screen() (see note above).
    pass

class WrappedScreen(MDScreen):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.carousel_event = None

    def on_enter(self, *args):
        # Reset carousel to first slide
        self.ids.wrapped_carousel.index = 0
        # Start auto-advance every 3 seconds
        self.carousel_event = Clock.schedule_interval(self.advance_slide, 3)

    def on_leave(self, *args):
        # Stop auto-advance
        if self.carousel_event:
            self.carousel_event.cancel()
            self.carousel_event = None

    def advance_slide(self, dt):
        carousel = self.ids.wrapped_carousel
        # Advance slide using native Carousel load_next
        max_slides = 3 # Hardcoding to 3 since we have exactly 3 slides
        if carousel.index < max_slides - 1:
            carousel.load_next()
        else:
            # End of wrapped, return to library
            from kivymd.app import MDApp
            app = MDApp.get_running_app()
            if app:
                app.go_back()
            elif self.manager:
                self.manager.current = "library"

class AlbumScreen(MDScreen): pass
class ArtistScreen(MDScreen): pass
class PlaylistScreen(MDScreen): pass
class BrowseScreen(MDScreen): pass
class PodcastsScreen(MDScreen): pass
class MoodScreen(MDScreen): pass
class EqualizerScreen(MDScreen): pass
class ListenTogetherScreen(MDScreen): pass
class AuthScreen(MDScreen): pass
class FavoritesScreen(MDScreen): pass


def _screen_touch_down(self, touch):
    if self.collide_point(*touch.pos):
        self._row_tap_start = (touch.x, touch.y)
        get_trace_service().trace_first_tap()
    return MDScreen.on_touch_down(self, touch)


def _screen_touch_up(self, touch):
    start = getattr(self, "_row_tap_start", None)
    self._row_tap_start = None
    result = MDScreen.on_touch_up(self, touch)
    if dispatch_recycled_row_tap(self, touch, start):
        get_trace_service().end()
        return True
    get_trace_service().end()
    return result


for _tap_screen in (
    LibraryScreen, SearchScreen, PlaylistScreen, FavoritesScreen,
    RecentlyPlayedScreen, AlbumScreen, ArtistScreen, BrowseScreen,
    PodcastsScreen, MoodScreen, HomeScreen,
):
    _tap_screen.on_touch_down = _screen_touch_down
    _tap_screen.on_touch_up = _screen_touch_up
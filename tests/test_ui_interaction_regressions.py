"""Regression tests for UI interaction fixes (stale ripple, FAB, search, filters, lyrics).

Standalone headless suite; no audio playback. Run with:
    python tests/test_ui_interaction_regressions.py
"""
import os
import sys

os.environ["KIVY_HEADLESS"] = "1"
os.environ["KIVY_NO_ARGS"] = "1"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

from kivy.clock import Clock
from kivy.input.motionevent import MotionEvent
from kivymd.app import MDApp
from main import MusicApp
from services.lyrics_service import clean_song_title
from utils.content_filters import (
    filter_tracks,
    is_ai_generated,
    is_compilation,
    is_non_music_video,
)
from utils.interaction_state import clear_press_feedback, reset_transient_feedback


def check(name, fn):
    fn()
    print(f"  [PASS] {name}")


def test_content_filters():
    tutorial = {"title": "How to make AI videos for free", "artist": "Channel", "media_type": "song"}
    ai_song = {"title": "My AI Song", "artist": "Suno User", "media_type": "song"}
    normal = {"title": "Fairytale", "artist": "Alexander Rybak", "media_type": "song"}
    assert is_non_music_video(tutorial)
    assert is_ai_generated(ai_song)
    assert not is_non_music_video(normal) and not is_ai_generated(normal)
    assert [t["title"] for t in filter_tracks([tutorial, ai_song, normal])] == ["Fairytale"]
    # AI toggle re-enables AI songs; tutorials stay filtered regardless.
    assert [t["title"] for t in filter_tracks([tutorial, ai_song, normal], include_ai=True)] == [
        "My AI Song", "Fairytale"
    ]
    # Hour-long jukeboxes are not songs and never appear among regular tracks.
    mix = {
        "title": "Best of Arijit Singh - Full Album | 3+ Hours Non-Stop",
        "artist": "Zee Music", "duration": 13314, "media_type": "song",
    }
    assert is_compilation(mix)
    assert mix not in filter_tracks([mix, normal])
    podcast = {"title": "Episode 1", "artist": "Podcast", "duration": 7200, "media_type": "podcast"}
    assert not is_compilation(podcast)


def test_lyrics_title_cleaning():
    title = "Maati - MC Square (8D Audio) | Use Headphones | Darken Nights"
    assert clean_song_title(title) == "Maati"


def test_bundled_unicode_font():
    import os
    from kivy.clock import Clock
    from kivymd.uix.label import MDLabel
    from views.components import TrackListItem

    font = os.path.join(ROOT, "fonts", "NotoSansDevanagari.ttf")
    assert os.path.exists(font) and os.path.getsize(font) > 100_000
    app = MDApp.get_running_app()
    assert app.resolved_unicode_font_name == "AppUnicodeFont"

    # Verify KivyMD 2.0 theme_font_name="Custom" prevents font_style="Title"
    # from resetting font_name back to Roboto (which turned Hindi lyrics into tofu).
    lbl = MDLabel(
        text="केसरिया तेरा इश्क़ है पिया",
        font_style="Title",
        role="medium",
        theme_font_name="Custom",
        font_name=app.resolved_unicode_font_name,
    )
    row = TrackListItem(title="केसरिया", artist="अरिजीत सिंह")
    Clock.tick()
    assert lbl.font_name == "AppUnicodeFont", f"MDLabel reset font_name to {lbl.font_name!r}"
    from kivymd.uix.list import MDListItemHeadlineText, MDListItemSupportingText

    md_texts = [
        w for w in row.walk()
        if isinstance(w, (MDListItemHeadlineText, MDListItemSupportingText))
    ]
    assert len(md_texts) == 2 and all(w.font_name == "AppUnicodeFont" for w in md_texts), [
        (type(w).__name__, w.font_name) for w in md_texts
    ]


def test_precise_scroll_effect():
    from views.components import PreciseScrollEffect

    effect = PreciseScrollEffect()
    effect.velocity = 1000.0
    effect.update_velocity(0.05)
    assert effect.velocity == 0
    assert effect.friction == 1.0


def test_search_provider_and_badges():
    """OI-020/DEC-025: source choice moved from KV chips to the Filter dialog."""
    kv = open(os.path.join(ROOT, "views", "screens", "search.kv"),
              encoding="utf-8").read()
    assert "chip_src_spotify" not in kv
    assert "search_provider_box" not in kv  # frozen FBO chips removed
    assert "id: search_filter_btn" in kv
    assert "app.show_search_filter_dialog()" in kv
    assert "on_focus: app.on_search_focus_change(self.focus)" in kv
    assert "app.search_history_visible" in kv
    assert "id: history_header_box\n                                size_hint_y: None" in kv
    src = open(os.path.join(ROOT, "app_core", "search_coordinator.py"),
               encoding="utf-8").read()
    assert "320kbps HD" not in src
    assert 'badge_str = f"JioSaavn •' in src
    assert "def show_search_filter_dialog" in src
    assert '("jiosaavn", "JioSaavn"' in src
    po_src = open(os.path.join(ROOT, "app_core", "playlist_options_coordinator.py"),
                  encoding="utf-8").read()
    assert "Import from Spotify" in po_src


def test_lyrics_tracker_honors_timing_offset():
    src = open(os.path.join(ROOT, "app_core", "lyrics_coordinator.py"),
               encoding="utf-8").read()
    assert "+ getattr(app, \"lyrics_timing_offset\", 0.0))" in src


def test_clear_press_feedback():
    from kivymd.uix.button import MDIconButton
    from kivymd.uix.list import MDListItem

    app = MDApp.get_running_app()
    assert app is not None
    btn = MDIconButton(icon="play")
    btn.state = "down"
    btn._doing_ripple = True
    clear_press_feedback(btn)
    assert btn.state == "normal"
    assert not btn._doing_ripple
    assert btn._ripple_rad == 0

    btn._state = 0.12
    btn.state_layer_color = [1, 0, 0, 0.12]
    reset_transient_feedback(btn)
    assert btn._state == 0.0
    assert btn.state_layer_color[3] == 0.0

    assert getattr(MDIconButton, "always_release", False) is True
    assert getattr(MDListItem, "always_release", False) is True


def test_search_debounce():
    app = MDApp.get_running_app()
    coord = app.search_coord
    coord.on_search_text_change("a")
    assert coord._suggest_event is not None
    coord._suggest_event.cancel()
    coord._suggest_event = None


def test_fab_consumes_touch():
    from views.components import TouchBlockingFabButton

    app = MDApp.get_running_app()
    fab = TouchBlockingFabButton(icon="folder-music")
    fab.size = (56, 56)
    fab.pos = (100, 100)

    class Touch(MotionEvent):
        def __init__(self, x, y):
            super().__init__("mouse", {}, x, y)
            self.px = self.py = self.sx = self.sy = self.ox = self.oy = x
            self.x, self.y = x, y

            self.button = "left"

    t = Touch(128, 128)
    assert fab.on_touch_down(t) is True


def test_sheet_back_dismissal_states():
    from app_core.navigation_coordinator import NavigationCoordinator

    is_open = NavigationCoordinator._sheet_is_open
    assert is_open(None) is False
    assert is_open(type("S", (), {"state": "open", "status": "opened"})()) is True
    assert is_open(type("S", (), {"state": "close", "status": "opened"})()) is True
    assert is_open(type("S", (), {"state": "close", "status": "opening_with_animation"})()) is True
    assert is_open(type("S", (), {"state": "close", "status": "closed"})()) is False
    print("[PASS] Back dismisses sheets for all open/animating KivyMD states")


def main():
    app = MusicApp()
    app.player_controller.audio_engine.muted = True
    app.player_controller.audio_engine.volume = 0.0
    app.root = app.build()
    app.on_start()
    for _ in range(8):
        Clock.tick()
    try:
        print("\n=== UI INTERACTION REGRESSION TESTS ===")
        check("AI/tutorial/compilation content filters", test_content_filters)
        check("lyrics title cleaning for real library titles", test_lyrics_title_cleaning)
        check("bundled Latin+Devanagari font", test_bundled_unicode_font)
        check("precise (no-inertia) scroll effect", test_precise_scroll_effect)
        check("search provider chips and source badges", test_search_provider_and_badges)
        check("fullscreen lyrics timing offset", test_lyrics_tracker_honors_timing_offset)
        check("stale ripple/press state reset", test_clear_press_feedback)
        check("search suggestions debounced", test_search_debounce)
        check("library FAB consumes its own touch", test_fab_consumes_touch)
        check("sheet Back dismissal state coverage", test_sheet_back_dismissal_states)
        print("ALL UI INTERACTION REGRESSION TESTS PASSED")
    finally:
        app.stop()


if __name__ == "__main__":
    main()

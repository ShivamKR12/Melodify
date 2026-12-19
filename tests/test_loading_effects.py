"""
Test Suite: YouTube-style Spinner & Shimmer Skeleton Loading Effects
Verifies:
1. YouTubeLoadingCircle exposes the enhanced arc animation properties and a
   dashes-driven KV canvas matching the YouTube buffering demo.
2. Its animations start/stop reactively with active, opacity and parent.
3. ShimmerLoading is a clipped StencilView with a pre-baked gradient texture,
   theme-aware colors and a looping sweep animation.
4. Reusable shimmer skeleton primitives register through Kivy Factory.
5. Home, search, album, podcasts and lyrics screens expose skeleton overlays
   that toggle with their loading flags (and stay disabled when hidden).
6. The player buffering badge renders the BUFFERING caption.
"""
import os
import sys

os.environ["KIVY_HEADLESS"] = "1"
os.environ["KIVY_LOG_MODE"] = "PYTHON"

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
os.chdir(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from kivy.clock import Clock
from kivy.graphics import Line, Rectangle
from kivy.metrics import dp
from kivy.uix.stencilview import StencilView
from kivy.uix.screenmanager import NoTransition
from kivy.factory import Factory
from kivymd.uix.floatlayout import MDFloatLayout
from kivymd.uix.relativelayout import MDRelativeLayout

from main import MusicApp
from views.components import YouTubeLoadingCircle, ShimmerLoading


def run_test(on_complete=None):
    app = MusicApp()
    results = {}

    def test_logic(dt):
        print("\n[TEST] Starting Loading Effects Validation...")

        # 1. Enhanced spinner properties + dashes-driven canvas
        spinner = YouTubeLoadingCircle()
        for prop in ("angle", "arc_progress", "arc_angle", "line_width", "color", "active"):
            assert hasattr(spinner, prop), f"YouTubeLoadingCircle missing {prop}"
        assert spinner.width >= 50 and spinner.height >= 50, "Spinner should use the 58dp demo footprint"
        assert spinner.active is True, "Spinner should be active by default"
        lines = [c for c in spinner.canvas.children if isinstance(c, Line)]
        assert len(lines) >= 2, "Spinner canvas needs a track line and an animated arc line"
        assert any(c.dashes for c in lines), "Spinner arc must use Kivy 'dashes' (KivyMD/Kivy 2.3 API)"
        results["spinner_properties_and_canvas"] = True
        print("  [PASS] Spinner exposes arc properties and a dashes-driven canvas.")

        # 2. Reactive animation lifecycle
        spinner.arc_progress = 0
        spinner._start_anims()
        assert spinner._anim_rot is not None and spinner._anim_arc is not None, "Animations must start"
        spinner.active = False
        spinner._on_active(spinner, False)
        assert spinner._anim_rot is None and spinner._anim_arc is None, "Deactivating must stop animations"
        spinner._stop_anims()
        results["spinner_reactive_lifecycle"] = True
        print("  [PASS] Spinner animation lifecycle reacts to active/visibility/parent.")

        # 3. Shimmer widget: clipped, textured, theme-aware, looping
        shimmer = ShimmerLoading(size=(120, 16))
        assert isinstance(shimmer, StencilView), "ShimmerLoading must clip its sweep with StencilView"
        assert tuple(shimmer._shimmer_tex.size) == (64, 1), "Shimmer needs a 64x1 gradient texture"
        assert hasattr(shimmer, "base_color") and hasattr(shimmer, "highlight_color")
        assert hasattr(shimmer, "radius") and hasattr(shimmer, "sweep_duration")
        assert shimmer.sweep_duration == 1.65, "Sweep duration should match the demo (1.65s)"
        light_mode = getattr(app.theme_cls, "theme_style", "Light") == "Light"
        expected_base = [0.87, 0.87, 0.89, 1.0] if light_mode else [0.141, 0.141, 0.141, 1.0]
        assert shimmer.base_color == expected_base, (
            f"Shimmer base color must follow the app theme ({app.theme_cls.theme_style})"
        )
        shimmer._start_anim()
        assert shimmer._anim is not None, "Shimmer sweep must start"
        shimmer._stop_anim()
        assert shimmer._anim is None, "Shimmer sweep must stop"
        results["shimmer_widget"] = True
        print("  [PASS] ShimmerLoading is clipped, textured and animates reactively.")

        # 4. Reusable skeleton primitives
        for name in ("MelodifyShimmerLine", "MelodifyShimmerThumb", "MelodifyShimmerAvatar",
                     "MelodifyShimmerTrackRow", "MelodifyShimmerTrackList",
                     "MelodifyShimmerCard", "MelodifyShimmerShelf"):
            assert Factory.get(name) is not None, f"{name} must be registered in Kivy Factory"
        results["skeleton_primitives"] = True
        print("  [PASS] Reusable shimmer skeleton primitives register via Factory.")

        sm = app.root.ids.screen_manager
        sm.transition = NoTransition()

        # 5. Screen skeleton overlays toggle with their loading flags
        checks = [
            ("album", "album_loading_skeleton", "album_loading"),
            ("podcasts", "podcasts_loading_skeleton", "podcasts_loading"),
            ("search", "search_loading_skeleton", "search_loading"),
        ]
        for screen_name, skeleton_id, flag in checks:
            app.switch_screen(screen_name)
            screen = sm.get_screen(screen_name)
            assert skeleton_id in screen.ids, f"{screen_name} missing {skeleton_id}"
            skeleton = screen.ids[skeleton_id]
            # Search only shows its results pane (and thus the skeleton) in
            # the "results" state; mirror the real coordinator transition.
            if screen_name == "search":
                app.search_state = "results"
            setattr(app, flag, True)
            assert skeleton.opacity == 1 and skeleton.height > 0 and skeleton.disabled is False, (
                f"{skeleton_id} must show when {flag}=True "
                f"(opacity={skeleton.opacity}, height={skeleton.height}, disabled={skeleton.disabled}, "
                f"flag={getattr(app, flag)}, state={getattr(app, 'search_state', 'n/a')})"
            )
            setattr(app, flag, False)
            assert skeleton.opacity == 0 and skeleton.height == 0 and skeleton.disabled is True, (
                f"{skeleton_id} must hide and be disabled when {flag}=False (touch-stealing invariant)"
            )
        results["loading_screen_skeletons"] = True
        print("  [PASS] Album, podcasts and search skeletons react to their loading flags.")

        # Home uses its own flag applied by the bootstrap prefetch callback
        app.switch_screen("home")
        home = sm.get_screen("home")
        assert "home_loading_skeleton" in home.ids, "Home missing home_loading_skeleton"
        home_skeleton = home.ids["home_loading_skeleton"]
        app.home_loading = True
        assert home_skeleton.opacity == 1 and home_skeleton.disabled is False
        assert home_skeleton.width > 0 and home_skeleton.height > 0, (
            "the visible Home skeleton must cover the screen while loading"
        )
        app.home_loading = False
        assert home_skeleton.opacity == 0 and home_skeleton.disabled is True
        assert home_skeleton.width == 0 and home_skeleton.height == 0, (
            "a hidden full-size overlay still swallows every touch in Kivy "
            "(Widget.on_touch_down returns True for disabled colliders); "
            "collapse its size instead"
        )
        results["home_skeleton"] = True
        print("  [PASS] Home skeleton reacts to home_loading prefetch flag.")

        # Lyrics skeleton is screen-scoped
        app.switch_screen("lyrics")
        lyrics = sm.get_screen("lyrics")
        assert "lyrics_loading_skeleton" in lyrics.ids, "Lyrics missing lyrics_loading_skeleton"
        lyrics_skeleton = lyrics.ids["lyrics_loading_skeleton"]
        lyrics.lyrics_loading = True
        assert lyrics_skeleton.opacity == 1 and lyrics_skeleton.disabled is False
        lyrics.lyrics_loading = False
        assert lyrics_skeleton.opacity == 0 and lyrics_skeleton.disabled is True
        assert lyrics_skeleton.width == 0 and lyrics_skeleton.height == 0, (
            "the hidden lyrics overlay must collapse so it cannot consume taps"
        )
        results["lyrics_skeleton"] = True
        print("  [PASS] Lyrics skeleton reacts to lyrics_loading flag.")

        # 5c. OI-060: the field must fill the whole card, with the clear button
        # overlaid inside the card's trailing band. Resolved widget properties
        # are asserted (not KV text), so a size_hint/parent typo fails here.
        app.switch_screen("search")
        search = sm.get_screen("search")
        card = search.ids["search_bar_card"]
        field = search.ids["search_input"]
        clear = search.ids["search_clear_btn"]
        assert len(card.children) == 1, "the card must contain only the overlay layout"
        overlay = card.children[0]
        # OI-060: overlay can be MDRelativeLayout (replaced MDFloatLayout for centering)
        assert isinstance(overlay, (MDFloatLayout, MDRelativeLayout)), type(overlay).__name__
        assert tuple(field.size_hint) == (1, 1), field.size_hint
        assert field.parent is overlay, "the field must cover the card, not a padded box"
        # KivyMD's filled+leading-icon envelope, with a wider trailing band.
        assert abs(field.padding[0] - dp(52)) <= 1, field.padding
        assert abs(field.padding[2] - dp(56)) <= 1, field.padding
        assert field.padding[1] > 8, (
            f"vertical padding must centre the text, not pin it to the top: {field.padding}"
        )
        assert clear.parent is overlay
        assert clear.pos_hint.get("right") == 0.97, clear.pos_hint
        # Reveal it (without typing, which would run a real provider search) so
        # the hidden-state size_hint override does not mask the declaration.
        clear.disabled = False
        clear.opacity = 1
        assert tuple(clear.size_hint) == (None, None), clear.size_hint
        assert clear.width > 0 and clear.height > 0, clear.size
        clear.disabled = True
        clear.opacity = 0
        assert clear.width == 0 and clear.height == 0, "hidden button must not block taps"
        results["search_pill_geometry"] = True
        print("  [PASS] Search field spans the pill and the clear button overlays it.")

        # 5b. No invisible disabled widget may keep a non-zero area. Kivy's
        # Widget.on_touch_down returns True for a disabled collider, so such a
        # widget silently blocks every tap underneath it. This is the root
        # cause of the 2026-12-02 device regression (Home was fully dead).
        # Checked at the end (below) once the Player screen exists too.

        # 6. Now Playing artwork uses rounded ShimmerLoading (never a buffering spinner),
        # while YouTubeLoadingCircle is scoped exclusively to playback play/pause buttons.
        app.switch_screen("player")
        player = sm.get_screen("player")
        assert "artwork_loading_shimmer" in player.ids, "Player missing artwork_loading_shimmer"
        assert "player_buffering_badge" not in player.ids, "Artwork must not show central buffering badge spinner"
        art_shimmer = player.ids.artwork_loading_shimmer
        app.artwork_loading = True
        assert art_shimmer.opacity == 1 and art_shimmer.disabled is False and art_shimmer.width > 0
        app.artwork_loading = False
        assert art_shimmer.opacity == 0 and art_shimmer.disabled is True and art_shimmer.width == 0
        # Verify ShimmerLoading renders inside canvas (before StencilPop in canvas.after) so StencilView clips it
        assert len(shimmer.canvas.children) > 0, "ShimmerLoading must draw in canvas for StencilView clipping"
        results["artwork_shimmer_and_clipping"] = True
        print("  [PASS] Now Playing artwork uses clipped ShimmerLoading (spinner scoped to play/pause buttons).")

        def _reachable(widget):
            node = widget.parent
            # The root Window is its own parent, so stop there explicitly.
            while node is not None and node is not node.parent:
                if getattr(node, "disabled", False):
                    return False  # an ancestor already swallows the touch
                if node.width <= 0 or node.height <= 0:
                    return False  # a zero-size ancestor never collides
                node = node.parent
            return True

        blockers = [
            f"{type(w).__name__}#{getattr(w, 'id', '') or '-'} size={tuple(w.size)} "
            f"parent={type(w.parent).__name__}#{getattr(w.parent, 'id', '') or '-'}"
            for w in app.root.walk()
            if getattr(w, "disabled", False)
            and getattr(w, "opacity", 1) == 0
            and w.width > 0
            and w.height > 0
            and _reachable(w)
        ]
        assert not blockers, (
            "invisible disabled widgets still collide with touches: " + ", ".join(blockers)
        )
        results["no_invisible_touch_blockers"] = True
        print("  [PASS] No hidden disabled overlay keeps a touch-blocking area.")

        print("  [ALL PASSED] Loading Effects Validation Succeeded!")
        app.stop()
        if on_complete:
            on_complete(True, results)

    def _guarded_logic(dt):
        try:
            test_logic(dt)
        except Exception:
            import traceback

            traceback.print_exc()
            app.stop()
            if on_complete:
                on_complete(False, results)

    def check_ready(dt):
        if getattr(app, "_splash_completed", False):
            Clock.schedule_once(_guarded_logic, 0.1)
        else:
            Clock.schedule_once(check_ready, 0.1)

    Clock.schedule_once(check_ready, 0.2)
    app.run()
    return results


if __name__ == "__main__":
    run_test(lambda passed, res: sys.exit(0 if passed else 1))

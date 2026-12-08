import os
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

os.environ.setdefault("KIVY_HEADLESS", "1")
os.environ.setdefault("NO_PROXY", "127.0.0.1,localhost")

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)


class TestOI022Regressions(unittest.TestCase):
    def test_01_extract_artist_from_info_variants(self):
        from utils.media_utils import extract_artist_from_info, parse_complete_media_metadata

        # 1. Topic suffix stripped cleanly
        assert extract_artist_from_info({"uploader": "Arijit Singh - Topic"}) == "Arijit Singh"
        # 2. Structured list of artist dicts (flat/YT Music format)
        assert (
            extract_artist_from_info(
                {"artist": "Unknown Artist", "artists": [{"name": "Pritam"}, {"name": "Arijit Singh"}]}
            )
            == "Pritam, Arijit Singh"
        )
        # 3. Unknown placeholders skipped for channel fallback
        meta = parse_complete_media_metadata(
            {
                "id": "BddP6PYo2gs",
                "title": "Kesariya",
                "artist": "Unknown Artist",
                "channel": "Sony Music India",
                "duration": 173,
            }
        )
        assert meta["artist"] == "Sony Music India", f"Got {meta}"
        # 4. Uploader handle fallback (non-UC channel id)
        assert extract_artist_from_info({"uploader_id": "@TSeries"}) == "TSeries"

    def test_02_player_controller_enriches_unknown_artist(self):
        from controllers.player_controller import PlayerController
        from models.track_model import TrackModel

        pc = PlayerController()
        trk = TrackModel(video_id="BddP6PYo2gs", title="Kesariya", artist="Unknown Artist", duration=180)
        pc.active_track = trk
        pc.duration = 180.0

        with patch("models.database.add_track") as mock_add:
            pc._on_audio_metadata_loaded(
                {"id": "BddP6PYo2gs", "title": "Kesariya", "artist": "Sony Music India", "duration": 173}
            )
        assert trk.artist == "Sony Music India"
        assert float(trk.duration) == 173.0
        # Give daemon thread a tiny moment to flush mock_add if scheduled
        import time
        time.sleep(0.05)
        assert mock_add.called

        # Existing known artist must not be downgraded to Unknown Artist
        pc._on_audio_metadata_loaded({"id": "BddP6PYo2gs", "artist": "Unknown Artist"})
        assert trk.artist == "Sony Music India"

    def test_03_lyrics_instrumental_detection_and_preparation(self):
        from services.lyrics_service import (
            is_instrumental_lyric_line,
            parse_lrc,
            prepare_synced_lyric_rows,
        )

        assert is_instrumental_lyric_line("") is True
        assert is_instrumental_lyric_line("♪") is True
        assert is_instrumental_lyric_line("♫ ♪") is True
        assert is_instrumental_lyric_line("[Instrumental]") is True
        assert is_instrumental_lyric_line("...") is True
        assert is_instrumental_lyric_line("Mujhko itna bataye koi") is False

        lrc = (
            "[00:05.00] ♪\n"
            "[00:15.00] First line\n"
            "[00:35.00] After long instrumental break\n"
            "[00:45.00] [Instrumental]\n"
        )
        parsed = parse_lrc(lrc)
        prepared = prepare_synced_lyric_rows(parsed, interlude_gap_sec=16.0)
        # First row is music-note break, gap >= 16s inserts an interlude marker, last row is music-note
        inst_rows = [r for r in prepared if r[2] is True]
        assert len(inst_rows) == 3, f"Expected 3 instrumental rows, got {prepared}"
        assert prepared[2][0] == 21.0 and prepared[2][2] is True

    def test_04_lyrics_duration_scoring_and_stale_cache_bypass(self):
        from services.lyrics_service import fetch_lyrics_sync, save_cached_lyrics

        with tempfile.TemporaryDirectory() as tmpdir:
            # Save stale 4:28 (268s) cached LRC for a 2:53 (173s) video
            long_lrc = "[00:15.00] Line 1\n[04:28.00] Outro line beyond video duration\n"
            save_cached_lyrics("vid_short", "Line 1\nOutro", long_lrc, tmpdir)

            short_lrc = "[00:14.00] Official short edit\n[02:49.00] Short ending\n"
            lrclib_payload = [
                {
                    "trackName": "Kesariya",
                    "artistName": "Pritam",
                    "duration": 268,
                    "syncedLyrics": long_lrc,
                    "plainLyrics": "Wrong edit",
                },
                {
                    "trackName": "Kesariya",
                    "artistName": "Pritam",
                    "duration": 173,
                    "syncedLyrics": short_lrc,
                    "plainLyrics": "Right edit",
                },
            ]

            with patch("services.lyrics_service._http_get_json", return_value=lrclib_payload):
                res = fetch_lyrics_sync(
                    "Kesariya",
                    "Pritam",
                    video_id="vid_short",
                    cache_dir=tmpdir,
                    duration=173.0,
                )
            assert "Official short edit" in res.synced, f"Picked wrong duration candidate: {res.synced}"

    def test_05_non_pcm_audio_engine_syncs_large_forward_and_backward_drift(self):
        from services.audio_engine import AudioEngine

        engine = AudioEngine()
        fake_player = MagicMock()
        fake_player.length = 173.0
        fake_player.state = "play"
        engine.player = fake_player
        engine._using_pcm_pipeline = False
        engine.paused = False
        engine.duration = 173.0
        engine.last_tick = 1000.0
        engine.elapsed = 12.0

        # Simulate native Android MediaPlayer jumping +22s ahead (beyond old < 2.0s lock-out)
        fake_player.get_pos.return_value = 34.5
        with patch("services.audio_engine.time.time", return_value=1000.03):
            engine._update(0.03)
        assert abs(engine.elapsed - 34.5) < 0.05, f"Failed >2s catch-up: elapsed={engine.elapsed}"

        # Simulate seek/stall back -8s: elapsed must also pull back down cleanly
        fake_player.get_pos.return_value = 26.0
        with patch("services.audio_engine.time.time", return_value=1000.06):
            engine._update(0.03)
        assert abs(engine.elapsed - 26.0) < 0.05, f"Failed backward sync: elapsed={engine.elapsed}"

        # Transient 0.0 reset must not wipe elapsed
        fake_player.get_pos.return_value = 0.0
        with patch("services.audio_engine.time.time", return_value=1000.09):
            engine._update(0.03)
        assert engine.elapsed >= 26.0

    def test_06_multi_script_fonts_lyrics_icons_and_home_silhouette(self):
        from kivy.clock import Clock
        from kivymd.uix.label import MDIcon, MDLabel
        from app_core.bootstrap import _REGISTERED_SCRIPT_FONTS, resolve_font_for_text
        from main import MusicApp
        from views.components import QuickPicksItem

        # Mixed Hindi + English must retain AppUnicodeFont (bundled NotoSansDevanagari covers both)
        assert resolve_font_for_text("Guzarish (गुज़ारिश)", "AppUnicodeFont") == "AppUnicodeFont"
        if "gurmukhi" in _REGISTERED_SCRIPT_FONTS:
            assert resolve_font_for_text("ਸਤਿ ਸ੍ਰੀ ਅਕਾਲ", "AppUnicodeFont") == _REGISTERED_SCRIPT_FONTS["gurmukhi"]

        app = MusicApp()
        root = app.build()
        app.root = root
        Clock.tick()

        # Verify font_for_text & QuickPicksItem Custom font theme
        assert app.font_for_text("Guzarish (गुज़ारिश)") == app.resolved_unicode_font_name
        qpi = QuickPicksItem(title="Guzarish (गुज़ारिश)", artist="Javed Ali")
        labels = [w for w in qpi.walk() if isinstance(w, MDLabel)]
        assert labels and all(getattr(lbl, "theme_font_name", "") == "Custom" for lbl in labels), (
            f"QuickPicksItem missing Custom font theme: {[getattr(l, 'theme_font_name', None) for l in labels]}"
        )

        # Verify Home silhouette skeleton anchors at (0,0) with 4-row quick picks grid and collapses cleanly
        sm = root.ids["screen_manager"]
        home = sm.get_screen("home")
        skel = home.ids["home_loading_skeleton"]
        assert skel.pos_hint == {"x": 0, "y": 0}, f"Bad pos_hint: {skel.pos_hint}"
        quick_rows = [w for w in skel.walk() if w.__class__.__name__ == "MelodifyShimmerQuickRow"]
        assert len(quick_rows) == 4, f"Expected 4 QuickPicks skeleton rows, got {len(quick_rows)}"
        app.bootstrap._reveal_snapshot_home()
        assert app.home_loading is False
        assert tuple(skel.size) == (0, 0) and skel.disabled is True

        # Verify LyricsCoordinator renders MDIcon(music-note) for instrumental breaks and styles active transitions
        from models.track_model import TrackModel
        trk = TrackModel(
            video_id="BddP6PYo2gs",
            title="Kesariya",
            artist="Pritam",
            duration=173,
            synced_lyrics="[00:02.00] ♪\n[00:10.00] Mujhko itna bataye koi\n[00:30.00] Kaise tujhse dil na lagaye koi\n",
        )
        app.player_controller.active_track = trk
        app.switch_screen("lyrics")
        app.populate_fullscreen_lyrics(force=True)
        icons = [w for (_, _, w) in app._lyric_line_widgets if isinstance(w, MDIcon) and w.icon == "music-note"]
        assert len(icons) == 2, f"Expected 2 music-note icons (explicit + interlude), got {len(icons)}"
        # Ensure styling active/inactive does not error on either MDIcon or MDLabel
        for _, row_box, row_w in app._lyric_line_widgets:
            app.lyrics_coord._style_lyric_widget(row_box, row_w, active=True, inline=False)
            app.lyrics_coord._style_lyric_widget(row_box, row_w, active=False, inline=False)


        # Verify TrackListItem keeps text_container cleanly right of leading_container (no avatar/text overlap)
        from kivy.metrics import dp
        from views.components import TrackListItem
        tli = TrackListItem(title="Kesariya", artist="Sony Music India • 02:53", source_icon="youtube")
        tli.size = (dp(360), dp(72))
        tli.do_layout()
        tli._sync_containers()
        Clock.tick()
        lc = tli.ids.get("leading_container")
        tb = tli.ids.get("text_container")
        if lc is not None and tb is not None:
            assert tb.x >= lc.right - 1, f"TrackListItem overlap: text_box.x={tb.x} < leading.right={lc.right}"


if __name__ == "__main__":
    unittest.main()

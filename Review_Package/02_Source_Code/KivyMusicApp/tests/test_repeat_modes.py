"""Regression tests for Repeat Off / All / One queue and track-end transitions (OI-023)."""
import os
import sys
import unittest

os.environ["KIVY_HEADLESS"] = "1"
os.environ["KIVY_NO_ARGS"] = "1"
os.environ["KIVY_LOG_MODE"] = "PYTHON"

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from controllers.player_controller import PlayerController
from models.track_model import PlaylistModel, TrackModel


def _make_tracks(count=3):
    return [
        TrackModel(
            video_id=f"rep_{i}",
            title=f"Track {chr(65 + i)}",
            artist="Artist",
            url="",
            duration=120 + i * 10,
            local_path="",
        )
        for i in range(count)
    ]


class RepeatModeTests(unittest.TestCase):
    def setUp(self):
        self._controllers = []

    def tearDown(self):
        for ctrl in self._controllers:
            try:
                ctrl.audio_engine.cleanup_player(cancel_workers=True)
                ctrl.stop()
            except Exception:
                pass

    def _controller_with(self, mode: str, count: int = 3, start_idx: int = 0):
        tracks = _make_tracks(count)
        ctrl = PlayerController(playlist_model=PlaylistModel())
        self._controllers.append(ctrl)
        ctrl.audio_engine.resolve_and_play_track = lambda meta: True
        ctrl.media_lifecycle.request_audio_focus = lambda: True
        ctrl.set_custom_queue(tracks, start_track=tracks[start_idx])
        while ctrl.repeat_mode != mode:
            ctrl.cycle_repeat_mode()
        play_calls = []
        ctrl.audio_engine.resolve_and_play_track = lambda meta: (play_calls.append(meta.get("video_id") or meta.get("id")), True)[1]
        return ctrl, tracks, play_calls

    def test_repeat_off_stops_at_queue_end(self):
        ctrl, tracks, play_calls = self._controller_with("off", count=2, start_idx=1)
        self.assertIsNone(ctrl.get_next_track())
        ctrl.is_playing = True
        ctrl._on_audio_track_end()
        self.assertFalse(ctrl.is_playing)
        self.assertEqual(ctrl.active_track.video_id, tracks[1].video_id)
        self.assertEqual(play_calls, [])

    def test_repeat_all_advances_before_wrapping(self):
        ctrl, tracks, play_calls = self._controller_with("all", count=3, start_idx=0)
        ctrl.is_playing = True
        ctrl._on_audio_track_end()
        self.assertEqual(ctrl.active_track.video_id, tracks[1].video_id)
        ctrl._on_audio_track_end()
        self.assertEqual(ctrl.active_track.video_id, tracks[2].video_id)

    def test_repeat_all_wraps_to_first_track_at_queue_end(self):
        ctrl, tracks, play_calls = self._controller_with("all", count=2, start_idx=1)
        nxt = ctrl.get_next_track()
        self.assertIsNotNone(nxt)
        self.assertEqual(nxt.video_id, tracks[0].video_id)
        ctrl.is_playing = True
        ctrl._on_audio_track_end()
        self.assertEqual(ctrl.active_track.video_id, tracks[0].video_id)

    def test_repeat_one_replays_current_track_on_natural_end(self):
        ctrl, tracks, play_calls = self._controller_with("one", count=2, start_idx=1)
        ctrl.is_playing = True
        ctrl.active_track.current_time = 95.0
        ctrl._on_audio_track_end()
        self.assertEqual(ctrl.active_track.video_id, tracks[1].video_id)
        self.assertEqual(ctrl.active_track.current_time, 0)
        self.assertTrue(ctrl.is_playing)
        self.assertEqual(play_calls, [tracks[1].video_id])

    def test_manual_next_during_repeat_one_advances(self):
        ctrl, tracks, _ = self._controller_with("one", count=3, start_idx=0)
        ctrl.next_track()
        self.assertEqual(ctrl.active_track.video_id, tracks[1].video_id)


if __name__ == "__main__":
    unittest.main(verbosity=2)

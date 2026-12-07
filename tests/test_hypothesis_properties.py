"""Real Hypothesis property-based fuzzing & stateful queue invariant tests (OI-024)."""
import math
import os
import sys
import unicodedata
import unittest

os.environ["KIVY_HEADLESS"] = "1"
os.environ["KIVY_NO_ARGS"] = "1"
os.environ["KIVY_LOG_MODE"] = "PYTHON"

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from hypothesis import HealthCheck, given, settings, strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, rule

from controllers.player_controller import PlayerController, format_duration
from models.db_worker import sanitize_text
from models.track_model import PlaylistModel, TrackModel
from services.recommendation_scoring import (
    compute_engagement_quality,
    compute_recent_recall,
    compute_recency_novelty,
    compute_skip_penalty,
    compute_trending_velocity,
)
from utils.content_filters import MAX_SONG_SECONDS, filter_tracks, is_compilation
from utils.text_normalization import normalize_text, titles_match

_INDIC_TEXT = st.text(
    alphabet=(
        "abcxyzABCXYZ0123456789 _-()[]"
        "कखगघचछजझतथदधनपफबभमयरलवशषसह\u093e\u093f\u0940\u0941\u0942\u0947\u0948\u094b\u094c\u094d\u0902"
        "ਅਆਇਈਉਊਕਖਗਘ\u0a3e\u0a3f\u0a40\u0a47\u0a4d"
        "\x00\x07\u266b\U0001f3b5\ufe0f"
    ),
    min_size=0,
    max_size=64,
)

_COMMON_SETTINGS = dict(
    max_examples=60,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.differing_executors],
)


class HypothesisPropertyTests(unittest.TestCase):
    @settings(**_COMMON_SETTINGS)
    @given(raw=st.text(min_size=0, max_size=80) | _INDIC_TEXT)
    def test_sanitize_text_idempotent_and_safe(self, raw: str):
        cleaned = sanitize_text(raw)
        self.assertIsInstance(cleaned, str)
        self.assertGreaterEqual(len(cleaned), 1)
        for ch in cleaned:
            code = ord(ch)
            self.assertGreaterEqual(code, 0x20)
            self.assertLess(code, 0x1F000)
            self.assertFalse(0xFE00 <= code <= 0xFE0F)
        self.assertEqual(sanitize_text(cleaned), cleaned)

    @settings(**_COMMON_SETTINGS)
    @given(a=st.text(max_size=40) | _INDIC_TEXT, b=st.text(max_size=40) | _INDIC_TEXT)
    def test_unicode_normalization_idempotent_and_no_empty_false_positives(self, a: str, b: str):
        na = normalize_text(a)
        self.assertEqual(normalize_text(na), na)
        if not na or not normalize_text(b):
            self.assertFalse(titles_match(a, b))
        else:
            self.assertTrue(titles_match(a, a))
            if unicodedata.normalize("NFKC", a).casefold() == unicodedata.normalize("NFKC", b).casefold():
                self.assertEqual(na, normalize_text(b))

    @settings(**_COMMON_SETTINGS)
    @given(
        duration=st.integers(min_value=-100, max_value=7200),
        is_podcast=st.booleans(),
        include_ai=st.booleans(),
        is_ai_title=st.booleans(),
    )
    def test_content_filter_duration_and_exemption_properties(
        self, duration: int, is_podcast: bool, include_ai: bool, is_ai_title: bool
    ):
        title = "Suno AI Song" if is_ai_title else "Clean Melodic Track"
        trk = {
            "title": title,
            "artist": "Test Artist",
            "duration": duration,
            "media_type": "podcast" if is_podcast else "song",
        }
        kept = filter_tracks([trk], include_ai=include_ai)
        if not is_podcast and duration > MAX_SONG_SECONDS:
            self.assertTrue(is_compilation(trk))
            self.assertEqual(kept, [])
        elif is_ai_title and not include_ai:
            self.assertEqual(kept, [])
        else:
            self.assertEqual(len(kept), 1)

    @settings(**_COMMON_SETTINGS)
    @given(
        dt=st.floats(min_value=0.0, max_value=1e7, allow_nan=False, allow_infinity=False),
        plays=st.integers(min_value=0, max_value=10000),
        skips_low=st.integers(min_value=0, max_value=50),
        skip_delta=st.integers(min_value=0, max_value=50),
        listen=st.floats(min_value=0.0, max_value=600.0, allow_nan=False, allow_infinity=False),
        dur=st.floats(min_value=1.0, max_value=600.0, allow_nan=False, allow_infinity=False),
    )
    def test_recommendation_scoring_bounds_and_monotonicity(
        self, dt: float, plays: int, skips_low: int, skip_delta: int, listen: float, dur: float
    ):
        novelty = compute_recency_novelty(dt)
        recall = compute_recent_recall(dt)
        self.assertTrue(0.0 <= novelty <= 1.0 and math.isfinite(novelty))
        self.assertTrue(0.0 <= recall <= 1.0 and math.isfinite(recall))

        skips_high = skips_low + skip_delta
        pen_low = compute_skip_penalty(play_count=plays, skip_count=skips_low)
        pen_high = compute_skip_penalty(play_count=plays, skip_count=skips_high)
        self.assertTrue(0.0 <= pen_low <= pen_high <= 1.0)

        q = compute_engagement_quality(
            play_count=plays,
            skip_count=skips_low,
            total_listen_seconds=listen,
            duration_seconds=dur,
        )
        self.assertTrue(0.0 <= q <= 1.0 and math.isfinite(q))
        vel = compute_trending_velocity([(1000.0, 100.0), (1000.0 + dt, 150.0)])
        if dt < 60.0:
            self.assertEqual(vel, 0.0)
        self.assertTrue(vel >= 0.0 and math.isfinite(vel))

    @settings(**_COMMON_SETTINGS)
    @given(sec=st.floats(min_value=-1000.0, max_value=35999.0, allow_nan=False, allow_infinity=False))
    def test_format_duration_non_negative_mm_ss(self, sec: float):
        text = format_duration(sec)
        self.assertIn(":", text)
        mm, ss = text.split(":")
        self.assertTrue(mm.isdigit() and ss.isdigit())
        self.assertLess(int(ss), 60)
        if sec <= 0:
            self.assertEqual(text, "00:00")


class RepeatQueueStateMachine(RuleBasedStateMachine):
    """Stateful model-based verification of PlayerController queue + repeat modes."""

    def __init__(self):
        super().__init__()
        self.tracks = [
            TrackModel(video_id=f"sm_{i}", title=f"Track {i}", artist="Artist", url="", duration=120 + i)
            for i in range(4)
        ]
        self.ctrl = PlayerController(playlist_model=PlaylistModel())
        self.ctrl.audio_engine.resolve_and_play_track = lambda meta: True
        self.ctrl.media_lifecycle.request_audio_focus = lambda: True
        self.ctrl.set_custom_queue(self.tracks, start_track=self.tracks[0])
        self.ctrl.is_playing = True
        self.model_idx = 0
        self.model_mode = "off"
        self.model_playing = True

    @rule()
    def cycle_repeat(self):
        self.ctrl.cycle_repeat_mode()
        modes = ["off", "all", "one"]
        self.model_mode = modes[(modes.index(self.model_mode) + 1) % 3]

    @rule()
    def natural_track_end(self):
        self.ctrl._on_audio_track_end()
        if self.model_mode == "one":
            # Replays current track
            self.model_playing = True
        elif self.model_idx + 1 < len(self.tracks):
            self.model_idx += 1
        elif self.model_mode == "all":
            self.model_idx = 0
        else:
            self.model_playing = False

    @rule()
    def manual_next(self):
        self.ctrl.next_track()
        if self.model_idx + 1 < len(self.tracks):
            self.model_idx += 1
        elif self.model_mode == "all":
            self.model_idx = 0
        else:
            self.model_playing = False

    @invariant()
    def controller_matches_oracle_model(self):
        assert self.ctrl.repeat_mode == self.model_mode, f"{self.ctrl.repeat_mode} != {self.model_mode}"
        assert self.ctrl.queue_index == self.model_idx, f"{self.ctrl.queue_index} != {self.model_idx}"
        assert self.ctrl.active_track.video_id == self.tracks[self.model_idx].video_id
        assert bool(self.ctrl.is_playing) == self.model_playing


RepeatQueueStateMachine.TestCase.settings = settings(
    max_examples=25,
    stateful_step_count=15,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.differing_executors],
)
TestStatefulRepeatQueue = RepeatQueueStateMachine.TestCase


if __name__ == "__main__":
    unittest.main(verbosity=2)

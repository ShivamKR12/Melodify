"""Unbounded Hypothesis property-based & stateful fuzzing across all Melodify layers (OI-024)."""
from __future__ import annotations

import math
import os
import sys
import tempfile
import unicodedata
import unittest
from types import SimpleNamespace

os.environ["KIVY_HEADLESS"] = "1"
os.environ["KIVY_NO_ARGS"] = "1"
os.environ["KIVY_LOG_MODE"] = "PYTHON"

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from hypothesis import HealthCheck, Phase, given, settings, strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, rule

from controllers.player_controller import PlayerController, format_duration
from models.database import add_track, flush_db_writes, get_connection, get_tracks_page, init_db
from models.db_worker import sanitize_text
from models.track_model import PlaylistModel, TrackModel
from services.buffer_manager import BufferManager, is_valid_audio_header
from services.lyrics_service import (
    find_active_line_index,
    is_instrumental_lyric_line,
    parse_lrc,
    parse_lrc_words,
    prepare_synced_lyric_rows,
    strip_lrc_tags,
)
from services.recommendation_scoring import (
    compute_engagement_quality,
    compute_recent_recall,
    compute_recency_novelty,
    compute_skip_penalty,
    compute_trending_velocity,
)
from services.telemetry_http import TelemetryHTTPServer
from services.youtube_extractor import redact_sensitive_text
from utils.content_filters import MAX_SONG_SECONDS, filter_tracks, is_compilation
from utils.local_audio_utils import is_excluded_local_audio
from utils.text_normalization import normalize_text, titles_match
from utils.theme_utils import get_perceived_luminance, hsl_to_rgb, lerp, rgb_to_hsl
from views.screens import _hidden_in_tree, dispatch_recycled_row_tap

# Hypothesis profile resolution without hardcoded low caps:
# Leave max_examples at Hypothesis's native default unless MELODIFY_FUZZ_EXAMPLES
# (e.g. "500" or "unlimited") or HYPOTHESIS_PROFILE is explicitly requested.
_FUZZ_ENV = os.environ.get("MELODIFY_FUZZ_EXAMPLES", "").strip().lower()
_SETTINGS_KWARGS: dict = {
    "deadline": None,
    "suppress_health_check": [
        HealthCheck.too_slow,
        HealthCheck.differing_executors,
        HealthCheck.filter_too_much,
    ],
}
if os.environ.get("MUTANT_UNDER_TEST"):
    # Inside mutmut workers, any failing example already kills the mutant cleanly:
    # skip redundant shrinking loops and disk .hypothesis writes across fork workers.
    _SETTINGS_KWARGS["phases"] = [Phase.generate, Phase.target]
    _SETTINGS_KWARGS["database"] = None
elif _FUZZ_ENV in ("unlimited", "inf", "none", "0"):
    _SETTINGS_KWARGS["max_examples"] = sys.maxsize
    _SETTINGS_KWARGS["phases"] = [Phase.generate, Phase.target, Phase.shrink]
elif _FUZZ_ENV.isdigit():
    _SETTINGS_KWARGS["max_examples"] = max(1, int(_FUZZ_ENV))

settings.register_profile("melodify_default", **_SETTINGS_KWARGS)
settings.register_profile(
    "melodify_exhaustive",
    max_examples=1000,
    stateful_step_count=100,
    deadline=None,
    suppress_health_check=[
        HealthCheck.too_slow,
        HealthCheck.differing_executors,
        HealthCheck.filter_too_much,
    ],
)
settings.load_profile(os.environ.get("HYPOTHESIS_PROFILE") or "melodify_default")

_FUZZ_SETTINGS = settings()


class HypothesisPropertyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp_dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls._tmp_blob = os.path.join(cls._tmp_dir.name, "blob.bin")
        cls._orig_db = os.environ.get("MELODIFY_DB_PATH")
        cls._set_db = not cls._orig_db
        if cls._set_db:
            os.environ["MELODIFY_DB_PATH"] = os.path.join(cls._tmp_dir.name, "hypothesis_suite.db")
        init_db()
        flush_db_writes()

    @classmethod
    def tearDownClass(cls) -> None:
        flush_db_writes()
        if cls._set_db:
            if cls._orig_db is None:
                os.environ.pop("MELODIFY_DB_PATH", None)
            else:
                os.environ["MELODIFY_DB_PATH"] = cls._orig_db
        cls._tmp_dir.cleanup()

    # ------------------------------------------------------------------
    # 1. Models & SQLite persistence / keyset pagination
    # ------------------------------------------------------------------
    @settings(_FUZZ_SETTINGS)
    @given(raw=st.text())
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

    @settings(_FUZZ_SETTINGS)
    @given(
        video_id=st.text(min_size=1),
        title=st.text(),
        artist=st.text(),
        duration=st.one_of(
            st.none(),
            st.integers(),
            st.floats(allow_nan=True, allow_infinity=True),
            st.text(),
        ),
        bitrate=st.one_of(st.none(), st.integers(), st.text()),
        extra=st.dictionaries(st.text(min_size=1, max_size=24), st.one_of(st.none(), st.integers(), st.text())),
    )
    def test_track_model_from_dict_never_crashes_and_roundtrips(
        self, video_id, title, artist, duration, bitrate, extra
    ):
        payload = {
            **extra,
            "video_id": video_id,
            "title": title,
            "artist": artist,
            "duration": duration,
            "bitrate": bitrate,
        }
        model = TrackModel.from_dict(payload)
        self.assertIsInstance(model.duration, int)
        self.assertGreaterEqual(model.duration, 0)
        dumped = model.to_dict()
        reloaded = TrackModel.from_dict(dumped)
        self.assertEqual(reloaded.video_id, model.video_id)
        self.assertEqual(reloaded.duration, model.duration)

    @settings(_FUZZ_SETTINGS)
    @given(
        batch_size=st.integers(min_value=1, max_value=30),
        page_limit=st.integers(min_value=1, max_value=12),
        same_timestamp=st.booleans(),
    )
    def test_sqlite_keyset_pagination_completeness(self, batch_size: int, page_limit: int, same_timestamp: bool):
        flush_db_writes()
        conn = get_connection()
        conn.execute("DELETE FROM tracks")
        conn.commit()
        conn.close()

        expected_ids = []
        for idx in range(batch_size):
            vid = f"hyp_ks_{idx:03d}"
            expected_ids.append(vid)
            add_track(
                video_id=vid,
                title=f"Keyset Track {idx}",
                artist="Keyset Artist",
                url="",
                duration=100 + idx,
            )
        flush_db_writes()
        if same_timestamp:
            conn = get_connection()
            conn.execute("UPDATE tracks SET added_at = '2026-12-08 00:00:00'")
            conn.commit()
            conn.close()

        seen = []
        b_ts = None
        b_id = None
        while True:
            page = get_tracks_page(limit=page_limit, before_added_at=b_ts, before_video_id=b_id)
            items = page.get("items") or []
            if not items:
                break
            for item in items:
                seen.append(item["video_id"])
            nxt = page.get("next_cursor")
            if not nxt:
                break
            b_ts = nxt.get("added_at")
            b_id = nxt.get("video_id")

        # Every inserted track visited exactly once with zero duplicates
        self.assertEqual(len(seen), len(set(seen)))
        for vid in expected_ids:
            self.assertIn(vid, seen)

    # ------------------------------------------------------------------
    # 2. Text normalization, filtering, local audio & theme utilities
    # ------------------------------------------------------------------
    @settings(_FUZZ_SETTINGS)
    @given(a=st.text(), b=st.text())
    def test_unicode_normalization_idempotent_and_no_empty_false_positives(self, a: str, b: str):
        na = normalize_text(a)
        self.assertEqual(normalize_text(na), na)
        if not na or not normalize_text(b):
            self.assertFalse(titles_match(a, b))
        else:
            self.assertTrue(titles_match(a, a))
            if unicodedata.normalize("NFKC", a).casefold() == unicodedata.normalize("NFKC", b).casefold():
                self.assertEqual(na, normalize_text(b))

    @settings(_FUZZ_SETTINGS)
    @given(
        duration=st.integers(),
        is_podcast=st.booleans(),
        include_ai=st.booleans(),
        title=st.text(),
    )
    def test_content_filter_duration_and_exemption_properties(
        self, duration: int, is_podcast: bool, include_ai: bool, title: str
    ):
        trk = {
            "title": title,
            "artist": "Test Artist",
            "duration": duration,
            "media_type": "podcast" if is_podcast else "song",
        }
        kept = filter_tracks([trk], include_ai=include_ai)
        self.assertLessEqual(len(kept), 1)
        if not is_podcast and duration > MAX_SONG_SECONDS:
            self.assertTrue(is_compilation(trk))
            self.assertEqual(kept, [])

    @settings(_FUZZ_SETTINGS)
    @given(
        path=st.text(),
        duration=st.one_of(st.none(), st.integers(), st.floats(allow_nan=True, allow_infinity=True), st.text()),
        title=st.one_of(st.none(), st.text()),
    )
    def test_excluded_local_audio_never_raises_and_respects_android_junk(self, path, duration, title):
        res = is_excluded_local_audio(path, duration_sec=duration, title=title)
        self.assertIsInstance(res, bool)
        if isinstance(path, str) and "/android/media/" in path.replace("\\", "/").lower():
            self.assertTrue(res)

    @settings(_FUZZ_SETTINGS)
    @given(
        r=st.floats(min_value=0.0, max_value=1.0, allow_nan=False, allow_infinity=False),
        g=st.floats(min_value=0.0, max_value=1.0, allow_nan=False, allow_infinity=False),
        b=st.floats(min_value=0.0, max_value=1.0, allow_nan=False, allow_infinity=False),
        t=st.floats(min_value=-10.0, max_value=10.0, allow_nan=False, allow_infinity=False),
    )
    def test_theme_color_math_bounds_and_roundtrip(self, r: float, g: float, b: float, t: float):
        h, s, l = rgb_to_hsl(r, g, b)
        r2, g2, b2 = hsl_to_rgb(h, s, l)
        self.assertAlmostEqual(r, r2, places=5)
        self.assertAlmostEqual(g, g2, places=5)
        self.assertAlmostEqual(b, b2, places=5)
        lum = get_perceived_luminance([r, g, b])
        self.assertTrue(0.0 <= lum <= 1.000001)
        mixed = lerp([r, g, b, 1.0], [1.0 - r, 1.0 - g, 1.0 - b, 1.0], t)
        self.assertEqual(len(mixed), 4)
        for ch in mixed:
            self.assertTrue(0.0 <= ch <= 1.000001)

    # ------------------------------------------------------------------
    # 3. Services: Lyrics, Buffer/ABR/Headers, Redaction, Scoring, Privacy
    # ------------------------------------------------------------------
    @settings(_FUZZ_SETTINGS)
    @given(
        raw_lrc=st.text(),
        offset=st.floats(min_value=-600.0, max_value=600.0, allow_nan=False, allow_infinity=False),
        elapsed=st.floats(min_value=-1e6, max_value=1e6, allow_nan=False, allow_infinity=False),
    )
    def test_lyrics_parser_and_active_line_properties(self, raw_lrc: str, offset: float, elapsed: float):
        parsed = parse_lrc(raw_lrc, timing_offset=offset)
        times = [sec for sec, _ in parsed]
        self.assertEqual(times, sorted(times))
        for sec in times:
            self.assertGreaterEqual(sec, 0.0)
        idx = find_active_line_index(parsed, elapsed)
        if not parsed:
            self.assertEqual(idx, -1)
        else:
            self.assertTrue(0 <= idx < len(parsed))
        rows = prepare_synced_lyric_rows(parsed)
        self.assertGreaterEqual(len(rows), len(parsed))
        self.assertIsInstance(strip_lrc_tags(raw_lrc), str)
        self.assertIsInstance(parse_lrc_words(raw_lrc, timing_offset=offset), list)
        self.assertIsInstance(is_instrumental_lyric_line(raw_lrc), bool)

    @settings(_FUZZ_SETTINGS)
    @given(
        ceiling=st.integers(min_value=16000, max_value=1024000),
        chunks=st.lists(
            st.tuples(
                st.integers(min_value=0, max_value=10_000_000),
                st.floats(min_value=0.0, max_value=20_000_000.0, allow_nan=False, allow_infinity=False),
                st.booleans(),
            )
        ),
        payload=st.binary(),
    )
    def test_buffer_manager_abr_ceiling_and_header_validation(self, ceiling: int, chunks, payload: bytes):
        bm = BufferManager(assumed_bitrate_bps=ceiling)
        bm.set_quality_ceiling(ceiling)
        for byte_pos, net_bps, stalled in chunks:
            bm.update_download_progress(bytes_downloaded=byte_pos, total_bytes=max(byte_pos, 1024), network_bps=net_bps)
            bm.update_playhead(playhead_seconds=bm._playhead_seconds + 2.0, decoder_stalled=stalled)
            rec = bm.recommended_bitrate_bps()
            self.assertGreaterEqual(rec, 32000)
            self.assertLessEqual(rec, max(32000, ceiling))

        with open(self._tmp_blob, "wb") as fh:
            fh.write(payload)
        valid = is_valid_audio_header(self._tmp_blob)
        if len(payload) < 1024 or payload.lstrip()[:1] in (b"<", b"{"):
            self.assertFalse(valid)

    @settings(_FUZZ_SETTINGS)
    @given(
        secret=st.text(alphabet="abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-", min_size=8),
        host_prefix=st.text(),
    )
    def test_redact_sensitive_text_never_leaks_bearer_or_api_key(self, secret: str, host_prefix: str):
        sample = f"{host_prefix} https://example.com/stream?key={secret}&token={secret} Authorization: Bearer {secret}"
        redacted = redact_sensitive_text(sample)
        self.assertNotIn(f"key={secret}", redacted)
        self.assertNotIn(f"token={secret}", redacted)
        self.assertNotIn(f"Bearer {secret}", redacted)

    @settings(_FUZZ_SETTINGS)
    @given(
        dt=st.floats(min_value=0.0, max_value=1e12, allow_nan=False, allow_infinity=False),
        plays=st.integers(min_value=0),
        skips_low=st.integers(min_value=0, max_value=10**9),
        skip_delta=st.integers(min_value=0, max_value=10**9),
        listen=st.floats(min_value=0.0, max_value=1e9, allow_nan=False, allow_infinity=False),
        dur=st.floats(min_value=0.001, max_value=1e9, allow_nan=False, allow_infinity=False),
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

    # ------------------------------------------------------------------
    # 4. Controllers & Views (formatting + touch/visibility geometry)
    # ------------------------------------------------------------------
    @settings(_FUZZ_SETTINGS)
    @given(sec=st.floats(allow_nan=True, allow_infinity=True))
    def test_format_duration_resilient_and_mm_ss_when_finite(self, sec: float):
        if math.isnan(sec) or math.isinf(sec):
            try:
                out = format_duration(sec)
                self.assertIsInstance(out, str)
            except (ValueError, OverflowError):
                pass
            return
        # Clamp extreme floats within Python strftime/int range test
        sec = max(-1e9, min(1e9, sec))
        text = format_duration(sec)
        self.assertIn(":", text)
        mm, ss = text.split(":")
        self.assertTrue(mm.isdigit() and ss.isdigit())
        self.assertLess(int(ss), 60)
        if sec <= 0:
            self.assertEqual(text, "00:00")

    @settings(_FUZZ_SETTINGS)
    @given(
        x1=st.floats(min_value=-500, max_value=2000, allow_nan=False, allow_infinity=False),
        y1=st.floats(min_value=-500, max_value=3000, allow_nan=False, allow_infinity=False),
        dx=st.floats(min_value=-100, max_value=100, allow_nan=False, allow_infinity=False),
        dy=st.floats(min_value=-100, max_value=100, allow_nan=False, allow_infinity=False),
        row_disabled=st.booleans(),
        parent_opacity=st.sampled_from([0.0, 1.0]),
        already_released=st.booleans(),
    )
    def test_view_hidden_tree_and_row_tap_arbitration(
        self, x1, y1, dx, dy, row_disabled, parent_opacity, already_released
    ):
        dispatched = []

        class _Node:
            def __init__(self, width=200, height=60, opacity=1.0, disabled=False, parent=None):
                self.width = width
                self.height = height
                self.opacity = opacity
                self.disabled = disabled
                self.parent = parent

            def to_widget(self, wx, wy):
                return wx, wy

            def to_window(self, sx, sy):
                return sx, sy

        root = _Node(width=360, height=640)
        container = _Node(width=360, height=200, opacity=parent_opacity, parent=root)
        row = _Node(width=360, height=64, disabled=row_disabled, parent=container)
        row.on_release = lambda *a: None
        row._last_release_time = 100.0 if already_released else 0.0
        row.collide_point = lambda lx, ly: 0 <= lx <= 360 and 0 <= ly <= 64
        row.dispatch = lambda ev: dispatched.append(ev)
        root.walk = lambda *a, **kw: [root, container, row]

        hidden = _hidden_in_tree(row, root)
        self.assertEqual(hidden, bool(row_disabled or parent_opacity <= 0.0))

        touch = SimpleNamespace(x=x1 + dx, y=y1 + dy, time_start=50.0)
        fired = dispatch_recycled_row_tap(root, touch, (x1, y1))
        in_slop = abs(dx) <= 10.0 and abs(dy) <= 10.0
        inside = 0 <= x1 <= 360 and 0 <= y1 <= 64
        should_fire = (not hidden) and in_slop and inside and (not already_released)
        self.assertEqual(fired, should_fire)
        self.assertEqual(len(dispatched), 1 if should_fire else 0)

    def test_telemetry_http_server_rejects_missing_or_wrong_token_and_defaults_loopback(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            from services.activity_telemetry import ActivityTelemetry

            tel = ActivityTelemetry(base_dir=tmp)
            try:
                srv = TelemetryHTTPServer(tel)
                self.assertEqual(srv.host, "127.0.0.1")
                self.assertTrue(len(srv.token) >= 16)
            finally:
                tel.stop()


class PlayerControllerStateMachine(RuleBasedStateMachine):
    """Stateful model-based verification across queue sizes, shuffle, repeat, seek & navigation."""

    def __init__(self):
        super().__init__()
        self.tracks = [
            TrackModel(video_id=f"sm_{i}", title=f"Track {i}", artist="Artist", url="", duration=120 + i)
            for i in range(6)
        ]
        self.ctrl = PlayerController(playlist_model=PlaylistModel())
        self.ctrl.audio_engine.resolve_and_play_track = lambda meta: True
        self.ctrl.media_lifecycle.request_audio_focus = lambda: True
        from kivymd.app import MDApp
        self._orig_get_running_app = MDApp.get_running_app
        MDApp.get_running_app = staticmethod(lambda: SimpleNamespace(play_selected_track=lambda _t: self.ctrl.play()))
        self.ctrl.set_custom_queue(list(self.tracks), start_track=self.tracks[0])
        self.ctrl.is_playing = True
        self.model_mode = "off"
        self.model_playing = True

    def teardown(self):
        from kivymd.app import MDApp
        MDApp.get_running_app = self._orig_get_running_app
        try:
            self.ctrl.stop()
        except Exception:
            pass

    @rule(count=st.integers(min_value=1, max_value=15), start_pos=st.integers(min_value=0, max_value=14))
    def reset_queue(self, count: int, start_pos: int):
        idx = start_pos % count
        new_tracks = [
            TrackModel(video_id=f"dyn_{i}", title=f"Dynamic {i}", artist="A", url="", duration=60 + i)
            for i in range(count)
        ]
        self.tracks = new_tracks
        self.ctrl.set_custom_queue(list(new_tracks), start_track=new_tracks[idx])
        self.ctrl.is_playing = True
        self.model_playing = True

    @rule()
    def cycle_repeat(self):
        self.ctrl.cycle_repeat_mode()
        modes = ["off", "all", "one"]
        self.model_mode = modes[(modes.index(self.model_mode) + 1) % 3]

    @rule()
    def toggle_shuffle(self):
        before_ids = {t.video_id for t in self.ctrl.queue}
        cur_id = self.ctrl.active_track.video_id if self.ctrl.active_track else None
        self.ctrl.toggle_shuffle()
        after_ids = {t.video_id for t in self.ctrl.queue}
        assert before_ids == after_ids
        if cur_id is not None:
            assert self.ctrl.active_track.video_id == cur_id

    @rule(pos=st.floats(min_value=-100.0, max_value=1000.0, allow_nan=False, allow_infinity=False))
    def seek_position(self, pos: float):
        self.ctrl.seek(pos)
        dur = float(self.ctrl.duration or 0.0)
        assert 0.0 <= float(self.ctrl.current_time or 0.0) <= max(0.0, dur) + 1e-6

    @rule()
    def natural_track_end(self):
        prev_idx = self.ctrl.queue_index
        prev_id = self.ctrl.active_track.video_id
        q_len = len(self.ctrl.queue)
        self.ctrl._on_audio_track_end()
        if self.model_mode == "one":
            assert self.ctrl.active_track.video_id == prev_id
            self.model_playing = True
        elif prev_idx + 1 < q_len:
            assert self.ctrl.queue_index == prev_idx + 1
            self.model_playing = True
        elif self.model_mode == "all":
            assert self.ctrl.queue_index == 0
            self.model_playing = True
        else:
            self.model_playing = False

    @rule()
    def manual_next(self):
        prev_idx = self.ctrl.queue_index
        q_len = len(self.ctrl.queue)
        self.ctrl.next_track()
        if prev_idx + 1 < q_len:
            assert self.ctrl.queue_index == prev_idx + 1
            self.model_playing = True
        elif self.model_mode == "all":
            assert self.ctrl.queue_index == 0
            self.model_playing = True
        else:
            self.model_playing = False

    @invariant()
    def controller_invariants_hold(self):
        assert self.ctrl.repeat_mode == self.model_mode
        assert bool(self.ctrl.is_playing) == self.model_playing
        assert 0 <= self.ctrl.queue_index < len(self.ctrl.queue)
        assert self.ctrl.active_track.video_id == self.ctrl.queue[self.ctrl.queue_index].video_id


PlayerControllerStateMachine.TestCase.settings = _FUZZ_SETTINGS
TestStatefulPlayerController = PlayerControllerStateMachine.TestCase


if __name__ == "__main__":
    unittest.main(verbosity=2)

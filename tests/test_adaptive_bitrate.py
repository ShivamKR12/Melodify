"""DEC-026 part 1: adaptive bitrate decision + extractor quality ceiling.

Pure unit tests (no app, no network, no Kivy window) for:
- BufferManager EWMA throughput tracking and stall/buffer hysteresis
- hard quality ceiling and one-rung-at-a-time changes
- on_quality_change firing only on an actual change
- validate_and_select_audio_format's max_abr_kbps candidate filter
- quality-constrained stream-cache keys and invalidation
"""
import os
import sys
import unittest

os.environ["KIVY_HEADLESS"] = "1"
os.environ["KIVY_NO_ARGS"] = "1"

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

from services.buffer_manager import BufferManager, BufferState, QUALITY_LADDER_BPS
from services.youtube_extractor import YouTubeExtractor, validate_and_select_audio_format


class TestAdaptiveDecision(unittest.TestCase):
    def _manager(self):
        bm = BufferManager(min_buffer_seconds=3.5, assumed_bitrate_bps=128000)
        bm.reset(duration=120.0, bitrate_bps=128000)
        bm.update_playhead(10.0)  # past the startup window
        return bm

    def test_no_adaptation_during_startup(self):
        bm = BufferManager(min_buffer_seconds=3.5, assumed_bitrate_bps=128000)
        bm.reset(duration=120.0, bitrate_bps=128000)
        bm.update_download_progress(10000, 100000, 120.0, network_bps=20000)
        bm.update_playhead(1.0, decoder_stalled=True)
        bm.update_playhead(1.0, decoder_stalled=True)
        self.assertEqual(bm.recommended_bitrate_bps(), 128000)

    def test_downgrade_after_two_consecutive_stalls(self):
        bm = self._manager()
        bm.update_download_progress(50000, 100000, 120.0, network_bps=48000)
        bm.update_playhead(20.0, decoder_stalled=True)
        self.assertEqual(bm.recommended_bitrate_bps(), 128000)  # one stall: no change
        bm.update_playhead(20.5, decoder_stalled=False)  # recover, then stall again
        bm.update_playhead(21.0, decoder_stalled=True)
        self.assertLess(bm.recommended_bitrate_bps(), 128000)

    def test_downgrade_on_low_buffer_without_stall(self):
        bm = self._manager()
        bm.update_download_progress(10000, 100000, 120.0, network_bps=32000)
        bm.metrics.playable_buffer_seconds = 1.0
        bm.update_playhead(20.0)
        self.assertLess(bm.recommended_bitrate_bps(), 128000)

    def test_upgrade_only_after_stable_period(self):
        bm = self._manager()
        bm.set_quality_ceiling(128000)
        bm.update_download_progress(50000, 100000, 120.0, network_bps=400000)
        bm.metrics.playable_buffer_seconds = 30.0
        bm.update_playhead(20.0)
        self.assertEqual(bm.recommended_bitrate_bps(), 128000)  # already at ceiling
        bm.update_download_progress(60000, 100000, 120.0, network_bps=400000)
        bm.set_quality_ceiling(320000)
        bm.metrics.playable_buffer_seconds = 60.0
        bm._stable_seconds = 25.0
        self.assertGreater(bm.recommended_bitrate_bps(), 128000)

    def test_ceiling_is_hard(self):
        bm = BufferManager(min_buffer_seconds=3.5, assumed_bitrate_bps=64000)
        bm.reset(duration=120.0, bitrate_bps=64000)
        bm.update_playhead(20.0)
        bm.update_download_progress(50000, 100000, 120.0, network_bps=1000000)
        bm._stable_seconds = 100.0
        self.assertLessEqual(bm.recommended_bitrate_bps(), 64000)

    def test_callback_fires_only_on_change(self):
        changes = []
        bm = self._manager()
        bm.on_quality_change = changes.append
        bm.update_download_progress(10000, 100000, 120.0, network_bps=16000)
        bm.update_playhead(20.0, decoder_stalled=True)
        bm.update_playhead(20.5, decoder_stalled=False)
        bm.update_playhead(21.0, decoder_stalled=True)
        self.assertEqual(len(changes), 1)
        bm.update_download_progress(20000, 100000, 120.0, network_bps=16000)
        bm.update_playhead(22.0, decoder_stalled=True)  # already downgraded
        self.assertEqual(len(changes), 1)

    def test_ewma_smooths_network_samples(self):
        bm = self._manager()
        bm.update_download_progress(1000, 100000, 120.0, network_bps=400000)
        first = bm._bw_ewma_bps
        bm.update_download_progress(2000, 100000, 120.0, network_bps=40000)
        self.assertIsNotNone(first)
        self.assertLess(bm._bw_ewma_bps, first)
        self.assertGreater(bm._bw_ewma_bps, 40000)  # EWMA, not raw sample


class TestExtractorQualityCeiling(unittest.TestCase):
    @staticmethod
    def _info(*abrs):
        return {
            "title": "song", "duration": 100, "formats": [
                {
                    "url": f"https://cdn.example/{a}.m4a",
                    "ext": "m4a", "acodec": "mp4a", "vcodec": "none",
                    "protocol": "https", "abr": a,
                }
                for a in abrs
            ],
        }

    def test_ceiling_filters_candidates(self):
        picked = validate_and_select_audio_format(self._info(128, 192, 320), max_abr_kbps=128)
        self.assertEqual(picked["abr"], 128)

    def test_ceiling_falls_back_when_no_candidate_qualifies(self):
        picked = validate_and_select_audio_format(self._info(320), max_abr_kbps=64)
        self.assertEqual(picked["abr"], 320)

    def test_cache_key_separates_quality_tiers(self):
        self.assertEqual(YouTubeExtractor._cache_key("abc"), "abc")
        self.assertEqual(YouTubeExtractor._cache_key("abc", 64), "abc:abrmax64")
        self.assertNotEqual(
            YouTubeExtractor._cache_key("abc"), YouTubeExtractor._cache_key("abc", 64)
        )

    def test_invalidate_clears_all_quality_keys(self):
        ex = YouTubeExtractor()
        ex._stream_cache["abc"] = None
        ex._stream_cache["abc:abrmax64"] = None
        ex.invalidate_cached_stream("abc")
        self.assertEqual(ex._stream_cache, {})


if __name__ == "__main__":
    unittest.main(verbosity=2)

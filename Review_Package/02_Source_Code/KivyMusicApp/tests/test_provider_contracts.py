"""Deterministic offline provider contract tests (zero live network dependency, OI-024)."""
import base64
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

os.environ["KIVY_HEADLESS"] = "1"
os.environ["KIVY_LOG_MODE"] = "PYTHON"
os.environ["KIVY_NO_ARGS"] = "1"

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from models.database import add_track, get_track, init_db
from models.track_model import TrackModel
from services.audio_engine import is_valid_audio_header
from services.jiosaavn_provider import JioSaavnProvider
from services.music_provider_router import MusicProviderRouter
from services.spotify_provider import SpotifyProvider
from services.youtube_provider import YouTubeProvider
from utils.des import ECB, PAD_PKCS5, des


class ProviderContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls._orig_db = os.environ.get("MELODIFY_DB_PATH")
        if not os.environ.get("MELODIFY_DB_PATH"):
            os.environ["MELODIFY_DB_PATH"] = os.path.join(cls._tmp.name, "contracts.db")
        init_db()

    @classmethod
    def tearDownClass(cls):
        if cls._orig_db is None:
            os.environ.pop("MELODIFY_DB_PATH", None)
        else:
            os.environ["MELODIFY_DB_PATH"] = cls._orig_db
        cls._tmp.cleanup()

    def test_jiosaavn_des_url_decryption_320kbps(self):
        cipher = des(b"38346591", ECB, padmode=PAD_PKCS5)
        enc_url = "ID2ieOjCrwfgWvL5sXl4B1ImC5QfbsDyj4ZDyRkajGN2q4KeBCxtREh4spXbqfrBgV8FtvB9QO2H160XU/sCaBw7tS9a8Gtq"
        decrypted = cipher.decrypt(base64.b64decode(enc_url), padmode=PAD_PKCS5).decode("utf-8")
        self.assertTrue(decrypted.startswith("https://aac.saavncdn.com/"))
        self.assertIn("_320.mp4", decrypted.replace("_96.mp4", "_320.mp4"))

    def test_spotify_id_extraction_variants(self):
        sp = SpotifyProvider()
        expected_pl = "37i9dQZF1DXcBWIGoYBM5M"
        expected_tr = "4uLU6hMCjMI75M1A2tKUQC"
        self.assertEqual(
            sp.extract_spotify_id(f"https://open.spotify.com/playlist/{expected_pl}?si=123", expected_type="playlist"),
            expected_pl,
        )
        self.assertEqual(sp.extract_spotify_id(f"spotify:playlist:{expected_pl}", expected_type="playlist"), expected_pl)
        self.assertEqual(
            sp.extract_spotify_id(f"https://open.spotify.com/track/{expected_tr}", expected_type="track"),
            expected_tr,
        )
        self.assertEqual(sp.extract_spotify_id(f"spotify:track:{expected_tr}", expected_type="track"), expected_tr)
        self.assertEqual(sp.extract_spotify_id(expected_tr, expected_type="track"), expected_tr)

    def test_router_jiosaavn_direct_resolution_contract(self):
        router = MusicProviderRouter()
        with patch.object(
            router.jiosaavn,
            "get_track_details",
            return_value={
                "video_id": "js_QcfFd62t",
                "title": "Tu Mil Jaaye",
                "artist": "Arijit Singh",
                "stream_url": "https://aac.saavncdn.com/320/sample.mp4",
                "bitrate": 320,
                "source": "jiosaavn",
            },
        ):
            res = router.resolve_stream(
                {"video_id": "js_QcfFd62t", "source_id": "QcfFd62t", "title": "Tu Mil Jaaye", "source": "jiosaavn"}
            )
        self.assertEqual(res["source"], "jiosaavn")
        self.assertEqual(res["bitrate"], 320)
        self.assertTrue(res["is_direct_http"])
        self.assertTrue(res["url"].startswith("https://aac.saavncdn.com/"))

    def test_router_spotify_matches_jiosaavn_and_falls_back_on_mismatch(self):
        router = MusicProviderRouter()
        with (
            patch.object(
                router.jiosaavn,
                "search",
                return_value=[{"title": "Kesariya", "stream_url": "https://aac.saavncdn.com/320/kesariya.mp4"}],
            ),
            patch.object(router.youtube, "search", return_value=[{"video_id": "BddP6PYo2gs"}]),
        ):
            matched = router.resolve_stream(
                {"video_id": "sp_1", "source": "spotify", "title": "Kesariya", "artist": "Arijit Singh"}
            )
            self.assertEqual(matched["source"], "jiosaavn_matched")
            self.assertEqual(matched["bitrate"], 320)

        with (
            patch.object(
                router.jiosaavn,
                "search",
                return_value=[{"title": "Completely Unrelated", "stream_url": "https://aac.saavncdn.com/320/wrong.mp4"}],
            ),
            patch.object(router.youtube, "search", return_value=[{"video_id": "BddP6PYo2gs"}]),
        ):
            fallback = router.resolve_stream(
                {"video_id": "sp_2", "source": "spotify", "title": "केसरिया", "artist": "अरिजीत सिंह"}
            )
            self.assertEqual(fallback["source"], "youtube_matched")
            self.assertEqual(fallback["matched_video_id"], "BddP6PYo2gs")

    def test_track_model_sqlite_roundtrip_and_audio_header(self):
        add_track(
            video_id="contract_js_1",
            title="Contract Track",
            artist="Contract Artist",
            url="https://example.invalid/stream.mp4",
            duration=215,
            source="jiosaavn",
            source_id="js_12345",
            bitrate=320,
            isrc="IN1234567890",
        )
        fetched = get_track("contract_js_1")
        self.assertIsNotNone(fetched)
        model = TrackModel.from_dict(fetched)
        self.assertEqual(model.source, "jiosaavn")
        self.assertEqual(model.bitrate, 320)
        self.assertEqual(model.isrc, "IN1234567890")
        self.assertEqual(model.to_dict()["source"], "jiosaavn")

        good_mp4 = os.path.join(self._tmp.name, "good.mp4")
        with open(good_mp4, "wb") as fh:
            fh.write(b"\x00\x00\x00\x20ftypisom\x00\x00\x02\x00isomiso2mp41" + b"\x00" * 2048)
        bad_html = os.path.join(self._tmp.name, "bad.mp4")
        with open(bad_html, "wb") as fh:
            fh.write(b"<!DOCTYPE html><html>403</html>" + b" " * 2048)
        self.assertTrue(is_valid_audio_header(good_mp4))
        self.assertFalse(is_valid_audio_header(bad_html))
        self.assertFalse(is_valid_audio_header(os.path.join(self._tmp.name, "missing.mp3")))
        # Ensure providers construct cleanly offline
        self.assertIsNotNone(JioSaavnProvider())
        self.assertIsNotNone(YouTubeProvider())


if __name__ == "__main__":
    unittest.main(verbosity=2)

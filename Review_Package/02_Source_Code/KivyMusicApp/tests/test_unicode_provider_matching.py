"""Regression tests for Unicode-safe multilingual track matching & router normalization (OI-023)."""
import os
import sys
import unittest

os.environ["KIVY_HEADLESS"] = "1"
os.environ["KIVY_NO_ARGS"] = "1"
os.environ["KIVY_LOG_MODE"] = "PYTHON"

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from services.music_provider_router import MusicProviderRouter
from utils.text_normalization import normalize_text, titles_match


class UnicodeProviderMatchingTests(unittest.TestCase):
    def test_empty_and_missing_titles_never_false_positive(self):
        self.assertFalse(titles_match("", "Some Random Song"))
        self.assertFalse(titles_match("केसरिया", ""))
        self.assertFalse(titles_match("   ", "Another Song"))
        self.assertFalse(titles_match(None, "Something"))
        self.assertEqual(normalize_text(None), "")
        self.assertEqual(normalize_text("Ke-sariya 2!"), "kesariya2")

    def test_multilingual_indic_and_cjk_exact_and_distinct_matches(self):
        # Hindi / Devanagari
        self.assertTrue(titles_match("केसरिया", "केसरिया (Brahmastra)"))
        self.assertFalse(titles_match("केसरिया", "तुम ही हो"))
        # Punjabi / Gurmukhi
        self.assertTrue(titles_match("ਬਰਾਊਨ ਰੰਗ", "ਬਰਾਊਨ ਰੰਗ Live"))
        self.assertFalse(titles_match("ਬਰਾਊਨ ਰੰਗ", "ਅੰਗਰੇਜ਼ੀ ਬੀਟ"))
        # Tamil & Telugu
        self.assertTrue(titles_match("கண்ணழகா", "கண்ணழகா Audio"))
        self.assertFalse(titles_match("கண்ணழகா", "முன்பே வா"))
        self.assertTrue(titles_match("సామజవరగమన", "సామజవరగమన"))
        self.assertFalse(titles_match("సామజవరగమన", "బుట్టబొమ్మ"))
        # Combining marks preserved distinctly (must not collapse "कि" to "क")
        self.assertNotEqual(normalize_text("कि"), normalize_text("क"))
        self.assertEqual(normalize_text("कि"), "क\u093f")
        self.assertEqual(normalize_text("गुज़ारिश"), normalize_text("गुज़ा" + "रिश"))

    def test_spotify_router_rejects_mismatched_jiosaavn_hindi_candidate(self):
        router = MusicProviderRouter()

        class _FakeJioSaavn:
            def search(self, query, limit=2):
                return [{"title": "Unrelated English Pop", "stream_url": "https://aac.saavncdn.com/320/wrong.mp4"}]

        class _FakeYouTube:
            def search(self, query, limit=1):
                return [{"video_id": "yt_hindi_1"}]

        orig_jiosaavn = router.jiosaavn
        orig_youtube = router.youtube
        router.jiosaavn = _FakeJioSaavn()
        router.youtube = _FakeYouTube()
        try:
            resolved = router.resolve_stream(
                {"video_id": "sp_hindi_1", "source": "spotify", "title": "केसरिया", "artist": "अरिजीत सिंह"}
            )
            # Must NOT match 'Unrelated English Pop' via empty ASCII normalization; falls back cleanly to YouTube
            self.assertEqual(resolved["source"], "youtube_matched")
        finally:
            router.jiosaavn = orig_jiosaavn
            router.youtube = orig_youtube
        self.assertEqual(resolved["matched_video_id"], "yt_hindi_1")


if __name__ == "__main__":
    unittest.main(verbosity=2)

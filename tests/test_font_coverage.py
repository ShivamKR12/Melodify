"""OI-026: every dynamic (user/library-derived) text widget must use a
script-aware font, otherwise non-Latin titles/artists render as tofu or crash
Kivy's SDL2 text provider on Android. Static English labels and numeric time
strings are intentionally exempt.
"""
import os
import re
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
VIEWS = os.path.join(ROOT, "views")

WIDGET = re.compile(r'^\s*(MDLabel|MDTopAppBarTitle|MDListItemHeadlineText|MDListItemSupportingText|MDButtonText|MDChipText|MarqueeLabel)\s*:')
FONT = re.compile(r'font_name\s*:|theme_font_name\s*:\s*["\']?Custom')
DYNAMIC = re.compile(r'\b(?:app|root|self)(?:\.[A-Za-z_]\w*)+')

# Human-readable content that can carry non-Latin script. Numeric/state
# fields (view counts, EQ bands, offsets, formatted times) are ASCII-safe.
HUMAN_TEXT = re.compile(
    r"(?i)(active_album_(name|artist|info)|active_artist_(name|info)|"
    r"active_playlist_(name|info)|favorites_info|home_greeting|"
    r"listen_together_status|listen_together_members|playlist_model\.tracks|"
    r"active_track\.(title|artist|description)|podcast_featured_(title|desc)|"
    r"total_(tracks|artists|playtime)_text|most_played_text|segment_\d_name|"
    r"\bname\b)"
)


def kv_files():
    for dirpath, dirs, files in os.walk(VIEWS):
        dirs[:] = [d for d in dirs if d != "__pycache__"]
        for fname in sorted(files):
            if fname.endswith(".kv"):
                yield os.path.join(dirpath, fname)


def uncovered_dynamic_widgets():
    gaps = []
    for path in kv_files():
        with open(path, encoding="utf-8", errors="replace") as fh:
            lines = fh.read().splitlines()
        i = 0
        while i < len(lines):
            m = WIDGET.match(lines[i])
            if not m:
                i += 1
                continue
            kind = m.group(1)
            indent = len(lines[i]) - len(lines[i].lstrip())
            body = []
            j = i + 1
            while j < len(lines):
                line = lines[j]
                if not line.strip():
                    j += 1
                    continue
                cur = len(line) - len(line.lstrip())
                if cur <= indent:
                    break
                body.append(line)
                j += 1
            text_expr = " ".join(l.strip() for l in body if l.strip().startswith("text:"))
            risky = bool(DYNAMIC.search(text_expr) and HUMAN_TEXT.search(text_expr))
            # MarqueeLabel applies font_for_text internally on init/text change.
            covered = kind == "MarqueeLabel" or any(FONT.search(l) for l in body)
            if risky and not covered:
                gaps.append(
                    f"{os.path.relpath(path, ROOT)}:{i+1} {kind} text={text_expr[:80]}"
                )
            i = j if j > i + 1 else i + 1
    return gaps


class TestFontCoverage(unittest.TestCase):
    def test_app_exposes_font_for_text(self):
        with open(os.path.join(ROOT, "main.py"), encoding="utf-8") as fh:
            main_src = fh.read()
        self.assertIn("def font_for_text", main_src)
        self.assertIn("resolve_font_for_text", main_src)

    def test_marquee_label_applies_script_font(self):
        with open(os.path.join(ROOT, "views", "components.py"), encoding="utf-8") as fh:
            src = fh.read()
        self.assertIn("font_for_text(self.text)", src)
        self.assertIn('theme_font_name="Custom"', src)

    def test_no_uncovered_dynamic_text_widget(self):
        gaps = uncovered_dynamic_widgets()
        self.assertEqual(gaps, [], "dynamic text widgets missing script-aware font:\n" + "\n".join(gaps))

    def test_script_fallback_registered(self):
        with open(os.path.join(ROOT, "app_core", "bootstrap.py"), encoding="utf-8") as fh:
            src = fh.read()
        self.assertIn("_REGISTERED_SCRIPT_FONTS", src)
        self.assertIn("def resolve_font_for_text", src)


if __name__ == "__main__":
    unittest.main(verbosity=2)

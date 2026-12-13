"""Unicode script detection and mixed-script rich-text helpers.

Kivy's SDL2 text provider has no automatic per-glyph font fallback: a single
``font_name`` is used for the whole label. That made mixed-script strings
(e.g. Punjabi + English) render one half as tofu, and made CJK/Thai/Arabic
names tofu whenever no script font had been registered.

This module centralises:
- the Unicode range table used for script detection,
- cheap per-character classification (no regex, no heavy imports),
- ``build_script_markup()`` which escapes a string and wraps non-base script
  runs in Kivy markup ``[font=Alias]...[/font]`` tags so one label can render
  several scripts with the correct face per run.

It is intentionally dependency-free so it can be imported from headless tests
and from both the font bootstrap and the lyrics service.
"""

from __future__ import annotations

# Ordered longest/most-specific first is not required; ranges do not overlap
# except CJK sub-blocks which share the same alias anyway.
SCRIPT_RANGES = (
    ("devanagari", 0x0900, 0x097F),
    ("bengali", 0x0980, 0x09FF),
    ("gurmukhi", 0x0A00, 0x0A7F),
    ("gujarati", 0x0A80, 0x0AFF),
    ("tamil", 0x0B80, 0x0BFF),
    ("telugu", 0x0C00, 0x0C7F),
    ("kannada", 0x0C80, 0x0CFF),
    ("malayalam", 0x0D00, 0x0D7F),
    ("thai", 0x0E00, 0x0E7F),
    ("hebrew", 0x0590, 0x05FF),
    ("arabic", 0x0600, 0x06FF),
    ("cjk", 0x3040, 0x30FF),   # Hiragana + Katakana
    ("cjk", 0x3400, 0x4DBF),   # CJK Extension A
    ("cjk", 0x4E00, 0x9FFF),   # CJK Unified Ideographs
    ("cjk", 0xF900, 0xFAFF),   # CJK Compatibility Ideographs
    ("hangul", 0xAC00, 0xD7AF),  # Hangul Syllables
)

# Scripts covered by the bundled dual-coverage AppUnicodeFont. Anything else
# has to be wrapped in a per-script font tag for mixed strings to render.
BASE_SCRIPTS = ("latin", "devanagari")

_LATIN_RANGES = (
    (0x0041, 0x005A),
    (0x0061, 0x007A),
    (0x00C0, 0x024F),  # Latin-1 Supplement letters + Latin Extended A/B
    (0x1E00, 0x1EFF),  # Latin Extended Additional
)


def script_of_char(ch: str) -> str | None:
    """Return the script name for a Unicode character, or None for neutral.

    Digits, punctuation, whitespace and symbols are neutral: they need no font
    switching and are available in every script face.
    """
    if not ch:
        return None
    code = ord(ch)
    if code < 0x0041:
        return None
    for lo, hi in _LATIN_RANGES:
        if lo <= code <= hi:
            return "latin"
    for script, lo, hi in SCRIPT_RANGES:
        if lo <= code <= hi:
            return script
    return None


def script_profile(text: str) -> dict[str, int]:
    """Count script-bearing characters per script. Neutral chars are ignored."""
    counts: dict[str, int] = {}
    for ch in str(text or ""):
        script = script_of_char(ch)
        if script is None:
            continue
        counts[script] = counts.get(script, 0) + 1
    return counts


def native_script_profile(text: str) -> dict[str, int]:
    """Script profile without Latin, i.e. only the non-English scripts."""
    return {s: n for s, n in script_profile(text).items() if s != "latin" and n > 0}


def dominant_script(text: str, *, exclude_latin: bool = False) -> str | None:
    """Return the most frequent script in ``text`` (None when there is none)."""
    profile = native_script_profile(text) if exclude_latin else script_profile(text)
    if not profile:
        return None
    return max(profile, key=lambda key: profile[key])


def script_ratio(text: str, script: str) -> float:
    """Fraction of script-bearing characters written in ``script``."""
    profile = script_profile(text)
    total = sum(profile.values())
    if total <= 0:
        return 0.0
    return profile.get(script, 0) / float(total)


def escape_markup(text: str) -> str:
    """Escape text so Kivy's markup parser treats it as literal content."""
    return (
        str(text or "")
        .replace("&", "&amp;")
        .replace("[", "&bl;")
        .replace("]", "&br;")
    )


def _run_kind(ch: str, base_scripts: tuple[str, ...]) -> str | None:
    script = script_of_char(ch)
    if script is None or script in base_scripts:
        return None
    return script


def build_script_markup(
    text: str,
    alias_lookup,
    base_scripts: tuple[str, ...] = BASE_SCRIPTS,
) -> str:
    """Return Kivy markup where non-base script runs use their own font face.

    ``alias_lookup`` is a callable ``(script: str) -> str | None`` returning the
    registered Kivy font alias for that script. When no alias exists the run is
    left unwrapped (the caller's base font is used), which degrades to the old
    single-font behaviour instead of raising.
    """
    text = str(text or "")
    if not text:
        return ""

    chunks: list[list] = []  # [kind_or_None, [chars]]
    kind: str | None = None
    buf: list[str] = []

    def flush() -> None:
        nonlocal kind, buf
        if buf:
            chunks.append([kind, buf])
        kind = None
        buf = []

    for ch in text:
        run_kind = _run_kind(ch, base_scripts)
        if not buf:
            kind = run_kind
            buf.append(ch)
            continue
        # Neutral/base characters continue the current run so spaces and
        # punctuation inside a native-script sentence stay in that face.
        if run_kind is None or run_kind == kind:
            if run_kind is not None:
                kind = run_kind
            buf.append(ch)
            continue
        flush()
        kind = run_kind
        buf.append(ch)
    flush()

    out: list[str] = []
    for run_kind, chars in chunks:
        chunk = escape_markup("".join(chars))
        alias = alias_lookup(run_kind) if run_kind else None
        if alias:
            out.append(f"[font={alias}]{chunk}[/font]")
        else:
            out.append(chunk)
    return "".join(out)

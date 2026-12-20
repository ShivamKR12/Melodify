"""
Seeded Property-Based & Boundary Fuzzing Suite for Melodify Core Subsystems.

Exercises randomized and adversarial inputs across pure logic, parsers, security
redaction, data serialization, recommendation math, buffer state machines, and
recycled-row touch routing to guarantee no crashes or invariant violations.
"""

from __future__ import annotations

import math
import os
import random
import string
import sys
import tempfile
import unicodedata
from types import SimpleNamespace

os.environ.setdefault("KIVY_HEADLESS", "1")
os.environ.setdefault("KIVY_LOG_MODE", "PYTHON")
os.environ.setdefault("KIVY_NO_ARGS", "1")

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from models.database import init_db
from models.db_worker import sanitize_text
from models.track_model import TrackModel
from services.buffer_manager import BufferManager, BufferState, is_valid_audio_header
from services.lyrics_service import parse_lrc, parse_lrc_words, strip_lrc_tags
from services.recommendation_scoring import (
    compute_engagement_quality,
    compute_recent_recall,
    compute_recency_novelty,
    compute_skip_penalty,
    compute_trending_velocity,
)
from services.youtube_extractor import (
    ExtractionErrorCode,
    classify_extraction_error,
    is_stream_url_expired,
    parse_stream_expiry,
    redact_sensitive_text,
)
from utils.content_filters import (
    MAX_SONG_SECONDS,
    filter_tracks,
    is_ai_generated,
    is_compilation,
    is_non_music_video,
)
from views.screens import _hidden_in_tree, dispatch_recycled_row_tap

FUZZ_SEED = 20261204


def _rand_unicode_chunk(rng: random.Random, min_len: int = 0, max_len: int = 48) -> str:
    pools = [
        string.ascii_letters,
        string.digits,
        " \t\n\r",
        "!@#$%^&*()_-+=[];',./?<>",
        "कखगघचछजझटठडढणतथदधनपफबभमयरलवशषसह\u093e\u093f\u0940\u0941\u0942\u0947\u0948\u094b\u094c\u094d\u0902",
        "ਅਆਇਈਉਊਏਐਓਔਕਖਗਘ\u0a3e\u0a3f\u0a40\u0a47\u0a4d",
        "\x00\x01\x07\x1f",
        "\U0001F3B5\U0001F525\uFE0F\u266B",
    ]
    n = rng.randint(min_len, max_len)
    out = []
    for _ in range(n):
        pool = rng.choice(pools)
        out.append(rng.choice(pool))
    return "".join(out)


def fuzz_sanitize_text(rng: random.Random) -> int:
    count = 250
    for _ in range(count):
        raw = _rand_unicode_chunk(rng, 0, 80)
        res = sanitize_text(raw)
        assert isinstance(res, str) and len(res) >= 1, f"Empty sanitize_text on {raw!r}"
        for ch in res:
            code = ord(ch)
            assert code >= 0x20, f"Control char leaked in {res!r}"
            assert code < 0x1F000, f"High-plane emoji leaked in {res!r}"
            assert not (0xFE00 <= code <= 0xFE0F), f"Variation selector leaked in {res!r}"

    # Devanagari matra integrity invariant (combining marks must survive)
    for phrase in ("तुम ही हो", "केसरिया तेरा इश्क़", "मेरे सैयां सुपरस्टार"):
        cleaned = sanitize_text(phrase + " \U0001F525\x00")
        assert unicodedata.normalize("NFC", phrase) == cleaned, (
            f"Indic matras stripped/corrupted: {cleaned!r} != {phrase!r}"
        )
    assert sanitize_text("   \x00\U0001F3B5  ") == "Unknown"
    return count


def fuzz_content_filters(rng: random.Random) -> int:
    count = 200
    bad_durations = [None, "", -100, -1, 0, 120, 899, 900, 901, 3600, 999999, "bad", "420.5"]
    for _ in range(count):
        title = rng.choice([
            "Kesariya", "Suno AI Ballad", "Python Tutorial Step by Step",
            "90s Non-Stop Full Album Jukebox", _rand_unicode_chunk(rng, 1, 30),
        ])
        media_type = rng.choice(["", "song", "music", "podcast", "PODCAST"])
        dur = rng.choice(bad_durations)
        row = {
            "title": title,
            "artist": _rand_unicode_chunk(rng, 0, 20),
            "channel": "",
            "description": "",
            "duration": dur,
            "media_type": media_type,
        }
        ai_flag = is_ai_generated(row)
        non_music = is_non_music_video(row)
        comp = is_compilation(row)
        assert isinstance(ai_flag, bool)
        assert isinstance(non_music, bool)
        assert isinstance(comp, bool)
        if media_type.lower() == "podcast":
            assert not non_music and not comp, "Podcast falsely rejected by song filters"
        elif isinstance(dur, (int, float)) and dur > MAX_SONG_SECONDS:
            assert comp is True, f"Duration {dur} > {MAX_SONG_SECONDS} must flag compilation"

        batch = [dict(row), {"title": "Normal Song", "artist": "Artist", "duration": 210, "media_type": "song"}]
        snap = list(batch)
        filtered = filter_tracks(batch, include_ai=rng.choice([False, True]))
        assert batch == snap, "filter_tracks mutated caller list"
        assert all(
            not (not include and is_ai_generated(t))
            for include in [False]
            for t in filter_tracks(batch, include_ai=False)
        )
        assert any(t["title"] == "Normal Song" for t in filtered)
    return count


def fuzz_recommendation_scoring(rng: random.Random) -> int:
    count = 200
    for _ in range(count):
        dt1 = rng.choice([None, -50.0, 0.0, rng.uniform(0.0, 500000.0)])
        dt2 = (dt1 + rng.uniform(1.0, 100000.0)) if dt1 is not None and dt1 >= 0 else None
        tau = rng.uniform(0.1, 172800.0)
        nov1 = compute_recency_novelty(dt1, tau_seconds=tau)
        rec1 = compute_recent_recall(dt1, tau_seconds=tau)
        assert 0.0 <= nov1 <= 1.0 and math.isfinite(nov1)
        assert 0.0 <= rec1 <= 1.0 and math.isfinite(rec1)
        if dt1 is not None and dt2 is not None:
            nov2 = compute_recency_novelty(dt2, tau_seconds=tau)
            rec2 = compute_recent_recall(dt2, tau_seconds=tau)
            assert nov2 >= nov1 - 1e-12, f"Novelty decreased as dt grew: {nov1} -> {nov2}"
            assert rec2 <= rec1 + 1e-12, f"Recall increased as dt grew: {rec1} -> {rec2}"
        assert compute_recency_novelty(0.0, tau_seconds=tau) == 0.0
        assert compute_recency_novelty(None, tau_seconds=tau) == 1.0

        plays = rng.randint(-5, 200)
        skips = rng.randint(-5, 200)
        dur = rng.uniform(0.0, 600.0)
        listen = rng.uniform(0.0, 10000.0)
        pen = compute_skip_penalty(plays, skips)
        qual = compute_engagement_quality(plays, skips, listen, dur, is_favorite=rng.choice([False, True]))
        assert 0.0 <= pen <= 1.0 and math.isfinite(pen)
        assert 0.0 <= qual <= 1.0 and math.isfinite(qual)

        obs_n = rng.randint(0, 6)
        obs = [(rng.uniform(0.0, 1e6), rng.uniform(-100.0, 1e7)) for _ in range(obs_n)]
        vel = compute_trending_velocity(obs)
        assert 0.0 <= vel <= 1.0 and math.isfinite(vel)
        if obs_n < 2:
            assert vel == 0.0
    return count


def fuzz_lrc_parsers(rng: random.Random) -> int:
    count = 160
    for _ in range(count):
        num_lines = rng.randint(0, 18)
        raw_lines = []
        for _ in range(num_lines):
            prefix = "".join(
                f"[{rng.randint(0, 99):02d}:{rng.randint(0, 59):02d}.{rng.randint(0, 999):03d}]"
                for _ in range(rng.randint(0, 2))
            )
            body = _rand_unicode_chunk(rng, 0, 32).replace("\n", " ").replace("\r", " ")
            if rng.random() < 0.35:
                body = f"<{rng.randint(0, 10):02d}:{rng.randint(0, 59):02d}.25> {body}"
            raw_lines.append(prefix + body)
        lrc_doc = "\n".join(raw_lines)
        offset = rng.uniform(-90.0, 90.0)

        parsed = parse_lrc(lrc_doc, timing_offset=offset)
        words = parse_lrc_words(lrc_doc, timing_offset=offset)
        plain = strip_lrc_tags(lrc_doc)
        assert isinstance(plain, str)
        times = [t for t, _ in parsed]
        assert all(t >= 0.0 and math.isfinite(t) for t in times)
        assert times == sorted(times), "parse_lrc must return non-decreasing timestamps"
        word_times = [item["line_time"] for item in words]
        assert all(t >= 0.0 and math.isfinite(t) for t in word_times)
        assert word_times == sorted(word_times), "parse_lrc_words must sort ascending"
    return count


def fuzz_buffer_manager(rng: random.Random) -> int:
    count = 150
    for _ in range(count):
        bm = BufferManager(
            min_buffer_seconds=rng.uniform(0.5, 8.0),
            assumed_bitrate_bps=rng.choice([0, 32000, 128000, 320000]),
        )
        total = rng.choice([0, 2048, 262144, 5_000_000])
        dur = rng.uniform(0.0, 400.0)
        bm.reset(duration=dur, bitrate_bps=rng.choice([0, 64000, 192000]))
        dl = 0
        for _ in range(rng.randint(1, 8)):
            dl += rng.randint(0, 150000)
            snap = bm.update_download_progress(
                dl, total_bytes=total, duration_hint=dur, network_bps=rng.uniform(0.0, 2_000_000.0)
            )
            assert 0.0 <= snap.download_progress <= 1.0
            assert snap.playable_buffer_seconds >= 0.0
            assert snap.buffer_safety_seconds >= 0.0
            ph = bm.update_playhead(rng.uniform(-5.0, max(1.0, dur + 30.0)), decoder_stalled=rng.choice([False, True]))
            assert ph.buffer_safety_seconds >= 0.0
            assert ph.state != BufferState.COMPLETED

    # Corrupted/short temp files (including short valid-magic headers < 1024 bytes) must fail
    with tempfile.NamedTemporaryFile(delete=False) as tf:
        tf.write(b"INVALID_DATA" * 10)
        bad_path = tf.name
    with tempfile.NamedTemporaryFile(delete=False) as sf:
        sf.write(b"ID3" + b"\x00" * 97)
        short_id3_path = sf.name
    try:
        assert is_valid_audio_header(bad_path) is False
        assert is_valid_audio_header(short_id3_path) is False
        assert is_valid_audio_header("") is False
    finally:
        for p in (bad_path, short_id3_path):
            if os.path.exists(p):
                os.remove(p)

    # Loopback HTTP 403 -> on_refresh_stream URL refresh recovery check
    import http.server
    import socketserver
    import threading

    with tempfile.TemporaryDirectory() as td:
        payload = b"ID3" + b"\x00" * 2048

        class RefreshHandler(http.server.BaseHTTPRequestHandler):
            def log_message(self, fmt, *args):
                pass

            def do_HEAD(self):
                self.send_response(200)
                self.send_header("Content-Length", str(len(payload)))
                self.send_header("Accept-Ranges", "bytes")
                self.end_headers()

            def do_GET(self):
                if "expired" in self.path:
                    self.send_response(403)
                    self.end_headers()
                    return
                self.send_response(200)
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

        os.environ["NO_PROXY"] = "127.0.0.1,localhost"
        with socketserver.TCPServer(("127.0.0.1", 0), RefreshHandler) as srv:
            port = srv.server_address[1]
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            try:
                bm = BufferManager(min_buffer_seconds=1.0)
                out_f = os.path.join(td, "refreshed.mp3")
                refreshed_calls = []

                def _refresh():
                    refreshed_calls.append(1)
                    return f"http://127.0.0.1:{port}/fresh.mp3"

                ok = bm.download_http_stream(
                    stream_url=f"http://127.0.0.1:{port}/expired.mp3",
                    final_path=out_f,
                    cancel_event=threading.Event(),
                    duration_hint=2.0,
                    on_refresh_stream=_refresh,
                )
                assert ok is True and len(refreshed_calls) >= 1 and os.path.exists(out_f)
            finally:
                srv.shutdown()
    return count


def fuzz_track_model_and_extractor(rng: random.Random) -> int:
    count = 150
    for idx in range(count):
        payload = {
            "video_id": _rand_unicode_chunk(rng, 0, 16) or f"vid_{idx}",
            "title": _rand_unicode_chunk(rng, 0, 40),
            "artist": _rand_unicode_chunk(rng, 0, 30),
            "duration": rng.choice([None, -1, 0, 185, "240", "bad"]),
            "source": rng.choice(["youtube", "jiosaavn", "spotify", "local", ""]),
            "media_type": rng.choice(["song", "podcast", ""]),
            "is_favorite": rng.choice([0, 1, False, True, None]),
            "view_count": rng.choice([None, 0, 100000, "invalid"]),
        }
        tm = TrackModel.from_dict(payload)
        roundtrip = tm.to_dict()
        assert isinstance(roundtrip, dict) and "video_id" in roundtrip and "title" in roundtrip

        secret_sig = f"SECRETSIG{idx}_{rng.randint(1000, 9999)}"
        secret_pot = f"SECRETPOT{idx}_{rng.randint(1000, 9999)}"
        past_exp = 1_600_000_000 + rng.randint(0, 100000)
        url = (
            f"https://rr1---sn.googlevideo.com/videoplayback?expire={past_exp}"
            f"&sig={secret_sig}&po_token={secret_pot}"
        )
        red = redact_sensitive_text(f"Download failed for {url} token=MYTOK{idx}")
        assert secret_sig not in red, f"Signature leaked in redacted text: {red}"
        assert secret_pot not in red, f"PO token leaked in redacted text: {red}"
        assert f"MYTOK{idx}" not in red, f"Token leaked in redacted text: {red}"
        assert abs(parse_stream_expiry(url) - float(past_exp)) < 1.0
        assert is_stream_url_expired(url) is True

        code, msg, retryable = classify_extraction_error(_rand_unicode_chunk(rng, 0, 50))
        assert isinstance(code, str) and isinstance(msg, str) and isinstance(retryable, bool)
        assert classify_extraction_error("HTTP Error 403: Forbidden")[0] == ExtractionErrorCode.STREAM_EXPIRED
    return count


def fuzz_recycled_row_tap(rng: random.Random) -> int:
    count = 120
    for _ in range(count):
        dispatched = []

        class FakeRow:
            def __init__(self, x, y, w, h, disabled=False, opacity=1.0, last_rel=0.0):
                self.x, self.y, self.width, self.height = x, y, w, h
                self.disabled = disabled
                self.opacity = opacity
                self._last_release_time = last_rel
                self.parent = None

            def collide_point(self, lx, ly):
                return self.x <= lx <= self.x + self.width and self.y <= ly <= self.y + self.height

            def dispatch(self, evt, out=dispatched):
                out.append((evt, self))

            def on_release(self):
                pass

        class FakeParent:
            def __init__(self, off_x=0.0, off_y=0.0):
                self.parent = None
                self.disabled = False
                self.opacity = 1.0
                self.width = 360.0
                self.height = 640.0
                self.off_x = off_x
                self.off_y = off_y

            def to_widget(self, wx, wy):
                return wx - self.off_x, wy - self.off_y

        class FakeScreen:
            def __init__(self, rows):
                self._rows = rows

            def to_window(self, sx, sy):
                return sx, sy

            def walk(self, *args, **kwargs):
                return self._rows

        p_visible = FakeParent(0.0, 0.0)
        p_hidden = FakeParent(0.0, 0.0)
        p_hidden.height = 0.0
        row_hidden = FakeRow(0, 0, 360, 72, disabled=False, opacity=1.0)
        row_hidden.parent = p_hidden
        row_op0 = FakeRow(0, 0, 360, 72, disabled=False, opacity=0.0)
        row_op0.parent = p_visible
        row_visible = FakeRow(0, 200, 360, 72, disabled=False, opacity=1.0)
        row_visible.parent = p_visible

        screen = FakeScreen([row_hidden, row_op0, row_visible])
        p_hidden.parent = screen
        p_visible.parent = screen

        assert _hidden_in_tree(row_hidden, screen) is True
        assert _hidden_in_tree(row_op0, screen) is True
        assert _hidden_in_tree(row_visible, screen) is False

        tx = rng.uniform(10.0, 350.0)
        ty = rng.uniform(10.0, 630.0)
        touch = SimpleNamespace(x=tx, y=ty, time_start=100.0)
        start = (tx + rng.uniform(-3.0, 3.0), ty + rng.uniform(-3.0, 3.0))
        res = dispatch_recycled_row_tap(screen, touch, start)
        if res:
            assert dispatched and dispatched[-1][1] is row_visible, "Dispatched to hidden/collapsed row!"
        assert dispatch_recycled_row_tap(screen, touch, None) is False
    return count


def main() -> int:
    init_db()
    rng = random.Random(FUZZ_SEED)
    print(f"\n[FUZZ] Running Property-Based Fuzzing Suite (seed={FUZZ_SEED})...")
    totals = {
        "sanitize_text": fuzz_sanitize_text(rng),
        "content_filters": fuzz_content_filters(rng),
        "recommendation_scoring": fuzz_recommendation_scoring(rng),
        "lrc_parsers": fuzz_lrc_parsers(rng),
        "buffer_manager": fuzz_buffer_manager(rng),
        "track_model_extractor": fuzz_track_model_and_extractor(rng),
        "recycled_row_tap": fuzz_recycled_row_tap(rng),
    }
    total_cases = sum(totals.values())
    for k, v in totals.items():
        print(f"  [PASS] {k:<24}: {v} randomized fuzz cases verified")
    print(f"[ALL PASSED] {total_cases} randomized fuzz vectors completed with zero failures.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

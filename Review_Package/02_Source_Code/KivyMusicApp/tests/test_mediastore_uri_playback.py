"""Regression tests for Android MediaStore URI fallback & end-to-end content:// playback (OI-023)."""
import os
import sys
import tempfile
import threading
import time
import unittest

os.environ["KIVY_HEADLESS"] = "1"
os.environ["KIVY_NO_ARGS"] = "1"
os.environ["KIVY_LOG_MODE"] = "PYTHON"

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from kivy.clock import Clock
from services.audio_engine import AudioEngine
from utils.local_audio_utils import (
    query_android_mediastore_audio,
    resolve_android_content_uri_to_file,
)


class _FakeCursor:
    def __init__(self, rows):
        self._rows = rows
        self._idx = -1
        self._cols = ["_id", "title", "artist", "album", "duration", "_data", "mime_type", "is_music"]

    def getColumnIndex(self, name):
        return self._cols.index(name) if name in self._cols else -1

    def moveToNext(self):
        self._idx += 1
        return self._idx < len(self._rows)

    def getString(self, col_idx):
        return self._rows[self._idx][self._cols[col_idx]]

    def getLong(self, col_idx):
        return self._rows[self._idx][self._cols[col_idx]]

    def close(self):
        pass


class _FakeStream:
    def __init__(self, payload: bytes, chunk_size: int = 512):
        self._payload = payload
        self._pos = 0
        self._chunk = chunk_size
        self.closed = False

    def read(self, n):
        if isinstance(n, bytearray):
            if self._pos >= len(self._payload):
                return 0
            end = min(len(self._payload), self._pos + len(n))
            chunk = self._payload[self._pos:end]
            n[:len(chunk)] = chunk
            self._pos = end
            return len(chunk)
        if self._pos >= len(self._payload):
            return b""
        end = min(len(self._payload), self._pos + min(n, self._chunk))
        data = self._payload[self._pos:end]
        self._pos = end
        return data

    def close(self):
        self.closed = True


class _FakeResolver:
    def __init__(self, rows=None, streams=None, mimes=None, errors=None):
        self._rows = rows or []
        self._streams = streams or {}
        self._mimes = mimes or {}
        self._errors = errors or {}

    def query(self, uri, projection, selection, args, order):
        return _FakeCursor(self._rows)

    def getType(self, uri):
        return self._mimes.get(str(uri), "audio/mp4")

    def openInputStream(self, uri):
        key = str(uri)
        if key in self._errors:
            raise self._errors[key]
        if key not in self._streams:
            return None
        return self._streams[key]


class MediaStoreUriPlaybackTests(unittest.TestCase):
    def test_unreachable_data_replaces_path_with_content_uri(self):
        with tempfile.TemporaryDirectory() as tmp:
            existing = os.path.join(tmp, "accessible.mp3")
            valid_mp3 = b"ID3\x03\x00\x00\x00\x00\x00\x00" + b"\x00" * 2048
            with open(existing, "wb") as fh:
                fh.write(valid_mp3)

            resolver = _FakeResolver(
                rows=[
                    {
                        "_id": 101,
                        "title": "Accessible Song",
                        "artist": "Singer A",
                        "album": "Alb",
                        "duration": 180000,
                        "_data": existing,
                        "mime_type": "audio/mpeg",
                        "is_music": 1,
                    },
                    {
                        "_id": 202,
                        "title": "Scoped Song",
                        "artist": "Singer B",
                        "album": "Alb",
                        "duration": 200000,
                        "_data": "/storage/emulated/0/Music/unreadable_missing.mp3",
                        "mime_type": "audio/mp4",
                        "is_music": 1,
                    },
                    {
                        "_id": 303,
                        "title": "Empty Data Song",
                        "artist": "Singer C",
                        "album": "Alb",
                        "duration": 150000,
                        "_data": "",
                        "mime_type": "audio/mp4",
                        "is_music": 1,
                    },
                    {
                        "_id": 404,
                        "title": "Voice Note",
                        "artist": "WA",
                        "album": "",
                        "duration": 45000,
                        "_data": "/storage/emulated/0/WhatsApp/Media/WhatsApp Audio/AUD-2026-WA0001.mp3",
                        "mime_type": "audio/mpeg",
                        "is_music": 1,
                    },
                ]
            )
            items = query_android_mediastore_audio(cache_dir=tmp, resolver=resolver)
            by_title = {it["title"]: it for it in items}
            self.assertNotIn("Voice Note", by_title)
            self.assertEqual(os.path.realpath(by_title["Accessible Song"]["local_path"]), os.path.realpath(existing))
            self.assertEqual(by_title["Scoped Song"]["local_path"], "content://media/external/audio/media/202")
            self.assertEqual(by_title["Empty Data Song"]["local_path"], "content://media/external/audio/media/303")

    def test_content_uri_resolves_to_file_and_handles_revoked_or_deleted(self):
        with tempfile.TemporaryDirectory() as tmp:
            uri_ok = "content://media/external/audio/media/777"
            uri_revoked = "content://media/external/audio/media/888"
            uri_deleted = "content://media/external/audio/media/999"
            payload = b"ID3\x03\x00\x00\x00\x00\x00\x00" + b"\x11" * 3072
            stream = _FakeStream(payload)
            resolver = _FakeResolver(
                streams={uri_ok: stream},
                mimes={uri_ok: "audio/mpeg"},
                errors={uri_revoked: PermissionError("Revoked READ_MEDIA_AUDIO permission")},
            )
            resolved = resolve_android_content_uri_to_file(uri_ok, cache_dir=tmp, resolver=resolver)
            self.assertTrue(stream.closed)
            self.assertTrue(resolved.endswith(".mp3"))
            self.assertEqual(os.path.getsize(resolved), len(payload))

            with self.assertRaises(PermissionError):
                resolve_android_content_uri_to_file(uri_revoked, cache_dir=tmp, resolver=resolver)
            with self.assertRaises(FileNotFoundError):
                resolve_android_content_uri_to_file(uri_deleted, cache_dir=tmp, resolver=resolver)

    def test_audio_engine_plays_content_uri_without_remote_router(self):
        import utils.local_audio_utils as lau

        with tempfile.TemporaryDirectory() as tmp:
            staged = os.path.join(tmp, "staged_track.mp3")
            with open(staged, "wb") as fh:
                fh.write(b"ID3" + b"\x00" * 2048)

            engine = AudioEngine()
            played = []
            done = threading.Event()
            engine._play_file = lambda path, info, is_completed_local=True: (
                played.append((path, info.get("id"), is_completed_local)),
                done.set(),
            )

            orig_resolve = lau.resolve_android_content_uri_to_file
            lau.resolve_android_content_uri_to_file = lambda uri, **kw: staged
            try:
                ok = engine.resolve_and_play_track(
                    {
                        "video_id": "ms_555",
                        "title": "Offline Uri Track",
                        "artist": "Local Artist",
                        "duration": 180,
                        "local_path": "content://media/external/audio/media/555",
                        "source": "local",
                    }
                )
                self.assertTrue(ok)
                t0 = time.monotonic()
                while not done.is_set() and time.monotonic() - t0 < 5.0:
                    Clock.tick()
                    time.sleep(0.02)
                Clock.tick()
                self.assertEqual(len(played), 1)
                self.assertEqual(played[0], (staged, "ms_555", True))
            finally:
                lau.resolve_android_content_uri_to_file = orig_resolve
                engine.cleanup_player(cancel_workers=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)

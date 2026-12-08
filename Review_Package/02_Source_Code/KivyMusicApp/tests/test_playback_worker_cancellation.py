"""Deterministic concurrency tests for playback worker cancellation & generation tokens (OI-023)."""
import os
import sys
import tempfile
import threading
import time
import unittest
import wave

os.environ["KIVY_HEADLESS"] = "1"
os.environ["KIVY_NO_ARGS"] = "1"
os.environ["KIVY_LOG_MODE"] = "PYTHON"

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from kivy.clock import Clock
from controllers.player_controller import PlayerController
from models.track_model import PlaylistModel, TrackModel
from services.audio_engine import AudioEngine
from services.music_provider_router import MusicProviderRouter


def _write_wav(path: str):
    with wave.open(path, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        wf.writeframes(b"\x01\x00" * 4096)


class PlaybackWorkerCancellationTests(unittest.TestCase):
    def test_blocked_remote_worker_cannot_override_subsequent_local_track(self):
        with tempfile.TemporaryDirectory() as tmp:
            local_wav = os.path.join(tmp, "local_track.wav")
            _write_wav(local_wav)

            entered = threading.Event()
            release = threading.Event()

            orig_resolve_stream = MusicProviderRouter.resolve_stream

            def _blocked_resolve_stream(self, track_dict):
                entered.set()
                release.wait(timeout=5.0)
                return {"url": "https://cdn.example.invalid/stale.mp4", "source": "jiosaavn"}

            MusicProviderRouter.resolve_stream = _blocked_resolve_stream
            try:
                engine = AudioEngine()
                played = []
                errors = []
                loading_states = []
                engine._play_file = lambda path, info, is_completed_local=True: played.append((path, info.get("id")))
                engine.on_error = lambda msg: errors.append(msg)
                engine.on_loading = lambda state: loading_states.append(state)

                remote_started = engine.resolve_and_play_track(
                    {
                        "video_id": "remote_slow",
                        "title": "Slow Remote Song",
                        "artist": "Remote Artist",
                        "duration": 200,
                        "source": "youtube",
                    }
                )
                self.assertTrue(remote_started)
                self.assertTrue(entered.wait(timeout=3.0), "Remote worker did not start")

                gen_before_local = engine._request_generation
                local_ok = engine.resolve_and_play_track(
                    {
                        "video_id": "local_fast",
                        "title": "Local Song",
                        "artist": "Offline",
                        "duration": 10,
                        "local_path": local_wav,
                        "source": "local",
                    }
                )
                self.assertTrue(local_ok)
                self.assertGreater(engine._request_generation, gen_before_local)

                # Unblock the stale remote worker and flush Kivy Clock callbacks
                release.set()
                time.sleep(0.25)
                for _ in range(10):
                    Clock.tick()
                    time.sleep(0.01)

                self.assertEqual(played, [(local_wav, "local_fast")])
                self.assertEqual(errors, [])
            finally:
                MusicProviderRouter.resolve_stream = orig_resolve_stream
                engine.cleanup_player(cancel_workers=True)

    def test_player_controller_set_track_cancels_in_flight_workers(self):
        ctrl = PlayerController(playlist_model=PlaylistModel())
        prev_cancel = ctrl.audio_engine.cancel_event
        prev_gen = ctrl.audio_engine._request_generation

        t1 = TrackModel(video_id="v1", title="One", artist="A", url="", duration=100)
        t2 = TrackModel(video_id="v2", title="Two", artist="B", url="", duration=120)
        ctrl.set_track(t1)
        ctrl.set_track(t2)

        self.assertTrue(prev_cancel.is_set())
        self.assertGreater(ctrl.audio_engine._request_generation, prev_gen)

    def test_request_generation_blocks_stale_callbacks_even_with_unset_cancel_event(self):
        engine = AudioEngine()
        try:
            fresh_event = threading.Event()
            with engine.lock:
                engine._request_generation += 1
                old_gen = engine._request_generation
            self.assertTrue(engine._is_request_current(fresh_event, old_gen))

            with engine.lock:
                engine._request_generation += 1
                new_gen = engine._request_generation

            self.assertFalse(
                engine._is_request_current(fresh_event, old_gen),
                "Stale req_gen must be rejected even if cancel_event was not tripped",
            )
            self.assertTrue(engine._is_request_current(fresh_event, new_gen))

            dispatched = []
            engine._schedule_if_current(fresh_event, dispatched.append, "stale", req_gen=old_gen)
            engine._schedule_if_current(fresh_event, dispatched.append, "current", req_gen=new_gen)
            for _ in range(5):
                Clock.tick()
            self.assertEqual(dispatched, ["current"])
        finally:
            engine.cleanup_player(cancel_workers=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)

"""
Spec 002 / OI-035 — Listen Together loopback protocol verification.

Tier 1 (Unit): join/leave message handlers and sync dispatch.
Tier 2 (Loopback integration): two service instances over real localhost TCP —
handshake, shared room code/roster, host -> client playback sync, leave/roster
update, socket/thread cleanup, and bounded failure when the host is unreachable.
Tier 2 (Applier contract): PlaybackUICoordinator applies a sync exactly once for
identical messages via its 1.5 s drift / play-state guards.

Scope note: the service synchronises current track + position + paused state; it
has no queue data model, so "queue sync" here means the current playback payload.
Room-code validation on the wire is not implemented and is recorded in OI-035.
"""

import json
import os
import socket
import sys
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch

os.environ["KIVY_HEADLESS"] = "1"
os.environ["KIVY_LOG_MODE"] = "PYTHON"

APP_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, APP_DIR)
os.chdir(APP_DIR)

from kivy.clock import Clock  # noqa: E402

from app_core.playback_ui_coordinator import PlaybackUICoordinator  # noqa: E402
from services.listen_together_service import ListenTogetherService  # noqa: E402

_SYNC_TRACK = {
    "title": "Kesariya",
    "artist": "Arijit Singh",
    "video_id": "vid-host-1",
    "url": "https://example.invalid/watch?v=vid-host-1",
    "duration": 268,
    "artwork": "https://example.invalid/art.jpg",
}


def _wait_for(predicate, timeout: float = 5.0, interval: float = 0.02) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(interval)
    return bool(predicate())


def _pump_clock_until(predicate, timeout: float = 3.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        Clock.tick()
        if predicate():
            return True
        time.sleep(0.02)
    Clock.tick()
    return bool(predicate())


def _free_tcp_port() -> int:
    probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])
    finally:
        probe.close()


class ListenTogetherLoopbackTests(unittest.TestCase):
    def setUp(self):
        self.host = ListenTogetherService()
        self.client = ListenTogetherService()
        self.host_statuses = []
        self.client_statuses = []
        self.host.on_state_changed = lambda status, code: self.host_statuses.append(status)
        self.client.on_state_changed = lambda status, code: self.client_statuses.append(status)

    def tearDown(self):
        for svc in (self.client, self.host):
            try:
                svc.leave_room()
            except Exception:
                pass
        for thread in (self.client._client_thread, self.host._server_thread):
            if thread is not None and thread.is_alive():
                thread.join(timeout=3.0)
        Clock.tick()

    def _connect(self) -> None:
        room_code = self.host.create_room(user_name="Host")
        self.assertTrue(room_code.startswith("#"), room_code)
        joined = self.client.join_room(
            room_code=room_code,
            host_ip="127.0.0.1",
            port=self.host.port,
            user_name="Listener",
        )
        self.assertTrue(joined, "loopback client failed to join")
        self.assertTrue(
            _wait_for(lambda: any(m.get("id") == self.client.client_id for m in self.host.members)),
            "host roster never included the client",
        )

    def test_loopback_handshake_shares_room_code_and_roster(self):
        self._connect()
        self.assertEqual(self.client.room_code, self.host.room_code)
        self.assertTrue(self.host.is_host)
        self.assertFalse(self.client.is_host)
        self.assertTrue(self.host.is_connected)
        self.assertTrue(self.client.is_connected)

        # The welcome message replaces the client's optimistic roster with the host's.
        self.assertTrue(
            _wait_for(lambda: any(m.get("id") == self.host.client_id for m in self.client.members)),
            "client never received the host roster via welcome",
        )
        _pump_clock_until(lambda: "CONNECTED" in self.client_statuses)
        self.assertIn("HOSTING", self.host_statuses)
        self.assertIn("CONNECTED", self.client_statuses)

    def test_host_broadcast_reaches_the_client(self):
        self._connect()
        received = []
        self.client.on_playback_sync_received = received.append
        self.host.broadcast_playback_sync(_SYNC_TRACK, elapsed=12.5, is_paused=True)

        self.assertTrue(_pump_clock_until(lambda: len(received) >= 1), "client received no sync_state")
        msg = received[0]
        self.assertEqual(msg.get("type"), "sync_state")
        self.assertEqual(msg.get("track", {}).get("video_id"), "vid-host-1")
        self.assertAlmostEqual(float(msg.get("elapsed")), 12.5, places=3)
        self.assertTrue(msg.get("paused"))
        self.assertEqual(msg.get("room_code"), self.host.room_code)

    def test_client_leave_updates_host_roster_and_closes_its_socket(self):
        self._connect()
        self.client.leave_room()

        self.assertTrue(
            _wait_for(lambda: len(self.host.members) == 1),
            f"host roster did not drop the client: {self.host.members}",
        )
        self.assertFalse(self.client.is_connected)
        self.assertEqual(self.client.room_code, "")
        self.assertIsNone(self.client._client_socket)
        self.assertTrue(
            _wait_for(lambda: self.host._connected_clients == []),
            "host kept the disconnected client socket",
        )

    def test_leave_room_closes_sockets_and_stops_workers(self):
        self._connect()
        client_thread = self.client._client_thread
        server_thread = self.host._server_thread

        self.client.leave_room()
        self.host.leave_room()

        self.assertIsNone(self.client._client_socket)
        self.assertIsNone(self.host._server_socket)
        self.assertEqual(self.host._connected_clients, [])
        self.assertEqual(self.host.members, [])

        if client_thread is not None:
            client_thread.join(timeout=3.0)
            self.assertFalse(client_thread.is_alive(), "client worker did not stop")
        if server_thread is not None:
            server_thread.join(timeout=3.0)
            self.assertFalse(server_thread.is_alive(), "server worker did not stop")

    def test_join_unreachable_host_fails_within_timeout(self):
        service = ListenTogetherService()
        toasts = []
        service.on_toast_requested = toasts.append
        port = _free_tcp_port()

        started = time.monotonic()
        joined = service.join_room("#0000", "127.0.0.1", port, user_name="Tester")
        elapsed = time.monotonic() - started

        self.assertFalse(joined)
        self.assertLess(elapsed, 3.5, "connect must be bounded by the 3 s socket timeout")
        self.assertFalse(service.is_connected)
        self.assertEqual(service.room_code, "")
        self.assertIsNone(service._client_socket)
        self.assertTrue(_pump_clock_until(lambda: bool(toasts)))
        self.assertIn("Could not connect", toasts[0])

    def test_join_failure_closes_the_attempted_socket(self):
        class _RefusingSocket:
            def __init__(self):
                self.closed = False

            def settimeout(self, value):
                pass

            def connect(self, address):
                raise ConnectionRefusedError("refused")

            def close(self):
                self.closed = True

        fake = _RefusingSocket()
        service = ListenTogetherService()
        with patch("services.listen_together_service.socket.socket", return_value=fake):
            self.assertFalse(service.join_room("#0000", "127.0.0.1", 1))
        self.assertTrue(fake.closed, "a failed join must close the socket it opened")
        self.assertIsNone(service._client_socket)
        self.assertFalse(service.is_connected)


class ListenTogetherMessageHandlerTests(unittest.TestCase):
    def test_join_handshake_adds_member_and_sends_welcome(self):
        service = ListenTogetherService()
        service.room_code = "#1234"
        service.members = [{"id": service.client_id, "name": "Host", "is_host": True}]
        sent = []

        class _Sock:
            def sendall(self, raw):
                sent.append(raw)

        service._handle_server_message(
            _Sock(), {"type": "join", "client_id": "peer-1", "name": "Ada"}
        )

        self.assertIn("peer-1", [m["id"] for m in service.members])
        self.assertEqual(len(sent), 1)
        welcome = json.loads(sent[0].decode("utf-8").strip())
        self.assertEqual(welcome["type"], "welcome")
        self.assertEqual(welcome["room_code"], "#1234")
        self.assertIn("peer-1", [m["id"] for m in welcome["members"]])

    def test_leave_message_removes_member(self):
        service = ListenTogetherService()
        service.members = [
            {"id": service.client_id, "name": "Host", "is_host": True},
            {"id": "peer-1", "name": "Ada", "is_host": False},
        ]
        service._handle_server_message(object(), {"type": "leave", "client_id": "peer-1"})
        self.assertEqual([m["id"] for m in service.members], [service.client_id])

    def test_sync_message_is_dispatched_on_the_clock(self):
        service = ListenTogetherService()
        received = []
        service.on_playback_sync_received = received.append
        payload = {"type": "sync_state", "track": _SYNC_TRACK, "elapsed": 3.0, "paused": False}

        service._handle_client_message(payload)
        self.assertEqual(received, [])
        self.assertTrue(_pump_clock_until(lambda: bool(received)))
        self.assertEqual(received[0], payload)


class _FakePlayer:
    def __init__(self, video_id: str = "vid-host-1", current_time: float = 10.0, playing: bool = True):
        self.active_track = SimpleNamespace(video_id=video_id, current_time=current_time)
        self.is_playing = playing
        self.seeks = []
        self.toggles = 0

    def seek(self, position):
        self.seeks.append(float(position))
        self.active_track.current_time = float(position)

    def toggle_play(self):
        self.toggles += 1
        self.is_playing = not self.is_playing


class _FakeApp:
    def __init__(self, player: _FakePlayer, playable=None):
        self.listen_together_service = SimpleNamespace(is_connected=True, is_host=False)
        self.player_controller = player
        self.playlist_model = SimpleNamespace(get_track_by_video_id=lambda vid: playable)
        self.played = []

    def play_selected_track(self, track):
        self.played.append(track)


class ListenTogetherApplierTests(unittest.TestCase):
    def setUp(self):
        self.player = _FakePlayer()
        self.coordinator = PlaybackUICoordinator(_FakeApp(self.player))

    def _sync(self, video_id="vid-host-1", elapsed=10.0, paused=False):
        return {
            "type": "sync_state",
            "track": {"video_id": video_id, "title": "Track"},
            "elapsed": elapsed,
            "paused": paused,
        }

    def test_duplicate_sync_inside_drift_threshold_is_a_noop(self):
        self.coordinator.on_listen_together_playback_sync(self._sync(elapsed=10.4))
        self.coordinator.on_listen_together_playback_sync(self._sync(elapsed=10.4))
        self.assertEqual(self.player.seeks, [])
        self.assertEqual(self.player.toggles, 0)

    def test_drift_seeks_once_even_if_the_sync_is_repeated(self):
        self.coordinator.on_listen_together_playback_sync(self._sync(elapsed=14.0))
        self.coordinator.on_listen_together_playback_sync(self._sync(elapsed=14.0))
        self.assertEqual(self.player.seeks, [14.0])

    def test_pause_toggle_is_applied_once(self):
        self.coordinator.on_listen_together_playback_sync(self._sync(elapsed=10.2, paused=True))
        self.coordinator.on_listen_together_playback_sync(self._sync(elapsed=10.2, paused=True))
        self.assertEqual(self.player.toggles, 1)
        self.assertFalse(self.player.is_playing)

    def test_different_track_switches_and_schedules_the_seek(self):
        playable = SimpleNamespace(video_id="vid-peer-2", title="Other")
        player = _FakePlayer(video_id="vid-host-1", current_time=10.0)
        app = _FakeApp(player, playable=playable)
        coordinator = PlaybackUICoordinator(app)

        coordinator.on_listen_together_playback_sync(self._sync(video_id="vid-peer-2", elapsed=5.0))
        self.assertEqual(app.played, [playable])
        self.assertEqual(player.seeks, [])

        time.sleep(0.35)
        Clock.tick()
        self.assertEqual(player.seeks, [5.0])


if __name__ == "__main__":
    unittest.main(verbosity=2)

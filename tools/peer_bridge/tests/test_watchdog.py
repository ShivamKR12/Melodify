"""Headless unit tests for the self-healing peer bridge watchdog."""

from __future__ import annotations

import json
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

_REPO_ROOT = Path(__file__).resolve().parents[3]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from tools.peer_bridge import watchdog  # noqa: E402
from tools.peer_bridge.config import BridgeConfig, PeerEntry  # noqa: E402


class WatchdogTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.bridge_dir = Path(self._tmp.name)
        self.cfg = BridgeConfig(node_name="dhruv-pc")
        self.cfg.peers["dhruv"] = PeerEntry(url="http://100.104.82.80:8766", token="tok")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_heartbeat_freshness(self) -> None:
        self.assertFalse(watchdog.heartbeat_is_fresh(self.bridge_dir))
        path = watchdog.watchdog_state_path(self.bridge_dir)
        path.write_text(json.dumps({"timestamp": time.time()}), encoding="utf-8")
        self.assertTrue(watchdog.heartbeat_is_fresh(self.bridge_dir))
        path.write_text(json.dumps({"timestamp": time.time() - 1000}), encoding="utf-8")
        self.assertFalse(watchdog.heartbeat_is_fresh(self.bridge_dir))

    def test_heal_peer_urls_repairs_drifted_tailscale_ip(self) -> None:
        class FakeClient:
            def __init__(self, url, token):
                self.url = url

            def request_json(self, method, path, payload=None, timeout_s=8.0):
                if self.url.startswith("http://100.104.82.80"):
                    return {
                        "ok": True,
                        "listen_port": 8766,
                        "ips": {"tailscale_ips": ["100.123.82.104"], "lan_ips": ["192.168.1.14"]},
                    }
                return {"ok": True, "listen_port": 8766, "ips": {}}

        with mock.patch.object(watchdog, "PeerClient", FakeClient), mock.patch.object(
            watchdog, "save_config"
        ) as save:
            changes = watchdog.heal_peer_urls(self.cfg, self.bridge_dir)

        self.assertEqual(len(changes), 1)
        self.assertEqual(changes[0]["to"], "http://100.123.82.104:8766")
        self.assertEqual(self.cfg.peers["dhruv"].url, "http://100.123.82.104:8766")
        save.assert_called_once()

    def test_run_once_writes_heartbeat(self) -> None:
        with mock.patch.object(watchdog, "is_local_daemon_running", return_value=True), mock.patch.object(
            watchdog, "check_firewall_status", return_value={"ok": True, "missing_or_incomplete": []}
        ), mock.patch.object(watchdog, "heal_peer_urls", return_value=[]), mock.patch.object(
            watchdog, "sync_with_peers", return_value={"ok": True}
        ) as sync_mock, mock.patch.object(watchdog, "read_inbox", return_value=[]):
            state = watchdog.run_once(self.cfg, self.bridge_dir)

        self.assertTrue(state["ok"])
        self.assertTrue(state["daemon_running"])
        self.assertTrue(state["firewall_ok"])
        self.assertFalse(state["sync_ok"])
        sync_mock.assert_not_called()
        self.assertTrue(watchdog.watchdog_state_path(self.bridge_dir).exists())

        self.cfg.auto_sync_reminders = True
        with mock.patch.object(watchdog, "is_local_daemon_running", return_value=True), mock.patch.object(
            watchdog, "check_firewall_status", return_value={"ok": True, "missing_or_incomplete": []}
        ), mock.patch.object(watchdog, "heal_peer_urls", return_value=[]), mock.patch.object(
            watchdog, "sync_with_peers", return_value={"ok": True}
        ) as sync_mock_opted_in, mock.patch.object(watchdog, "read_inbox", return_value=[]):
            state_opted_in = watchdog.run_once(self.cfg, self.bridge_dir)
        self.assertTrue(state_opted_in["sync_ok"])
        sync_mock_opted_in.assert_called_once()

    def test_run_once_reports_missing_firewall_without_elevating(self) -> None:
        with mock.patch.object(watchdog, "is_local_daemon_running", return_value=True), mock.patch.object(
            watchdog,
            "check_firewall_status",
            return_value={"ok": False, "missing_or_incomplete": ["TCP 8766"], "manual_command": "netsh ..."},
        ), mock.patch.object(watchdog, "heal_peer_urls", return_value=[]), mock.patch.object(
            watchdog, "sync_with_peers", return_value={"ok": True}
        ), mock.patch.object(watchdog, "read_inbox", return_value=[]):
            state = watchdog.run_once(self.cfg, self.bridge_dir)

        self.assertFalse(state["ok"])
        self.assertEqual(state["firewall_missing"], ["TCP 8766"])
        self.assertEqual(state["firewall_command"], "netsh ...")

    def test_ensure_watchdog_running_respects_fresh_heartbeat(self) -> None:
        with mock.patch.object(watchdog, "heartbeat_is_fresh", return_value=False), mock.patch.object(
            watchdog.subprocess, "Popen"
        ) as popen:
            self.assertTrue(watchdog.ensure_watchdog_running(bridge_dir=self.bridge_dir))
            popen.assert_called_once()
        with mock.patch.object(watchdog, "heartbeat_is_fresh", return_value=True), mock.patch.object(
            watchdog.subprocess, "Popen"
        ) as popen:
            self.assertFalse(watchdog.ensure_watchdog_running(bridge_dir=self.bridge_dir))
            popen.assert_not_called()

    def test_install_and_uninstall_autostart(self) -> None:
        target = self.bridge_dir / "Startup" / "watchdog.bat"
        with mock.patch.object(watchdog, "autostart_path", return_value=target):
            path = watchdog.install_autostart(bridge_dir=self.bridge_dir, interval_s=45)
            self.assertEqual(path, target)
            self.assertIn("--watch", path.read_text(encoding="utf-8"))
            self.assertTrue(watchdog.uninstall_autostart())
            self.assertFalse(target.exists())

    def test_sync_reminder_dedupes_and_watchdog_ignores_solo_app_edits(self) -> None:
        from tools.peer_bridge.config import append_inbox_message, read_inbox

        first = append_inbox_message(
            sender="dhruv-pc:sync-watch",
            subject="Sync update from dhruv-pc: main@ce32c96b",
            body="heartbeat",
            kind="sync_reminder",
            bridge_dir=self.bridge_dir,
        )
        second = append_inbox_message(
            sender="dhruv-pc:sync-watch",
            subject="Sync update from dhruv-pc: main@ce32c96b",
            body="heartbeat duplicate",
            kind="sync_reminder",
            bridge_dir=self.bridge_dir,
        )
        self.assertEqual(first["id"], second["id"])
        self.assertEqual(len(read_inbox(unread_only=True, bridge_dir=self.bridge_dir)), 1)

        solo_audit = {"unclaimed": ["main.py", "debug_events.py"], "blocked_by_other": []}
        with mock.patch.object(watchdog, "is_local_daemon_running", return_value=True), mock.patch.object(
            watchdog, "check_firewall_status", return_value={"ok": True, "missing_or_incomplete": []}
        ), mock.patch.object(watchdog, "heal_peer_urls", return_value=[]), mock.patch.object(
            watchdog, "sync_with_peers", return_value={"ok": True}
        ), mock.patch(
            "tools.peer_bridge.claim_guard.audit_workspace", return_value=solo_audit
        ) as _:
            state = watchdog.run_once(self.cfg, self.bridge_dir)
        self.assertEqual(state["unclaimed_dirty"], [])
        self.assertEqual(len(read_inbox(unread_only=True, bridge_dir=self.bridge_dir)), 1)


if __name__ == "__main__":
    unittest.main()

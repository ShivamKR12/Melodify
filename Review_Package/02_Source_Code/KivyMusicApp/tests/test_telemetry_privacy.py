"""Regression tests for telemetry HTTP privacy defaults & lazy runtime toggle (OI-023)."""
import json
import os
import sys
import tempfile
import unittest
import urllib.error
import urllib.request

os.environ["KIVY_HEADLESS"] = "1"
os.environ["KIVY_NO_ARGS"] = "1"
os.environ["KIVY_LOG_MODE"] = "PYTHON"

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from app_core.settings_coordinator import SettingsCoordinator
from main import MusicApp
from services.activity_telemetry import ActivityTelemetry
from services.telemetry_http import TelemetryHTTPServer


class _DummyApp:
    def __init__(self):
        self.telemetry_enabled = True
        self.telemetry_http_enabled = False
        self.telemetry_port = 0
        self.telemetry_host = "127.0.0.1"
        self.toasts = []

    def show_toast(self, msg):
        self.toasts.append(msg)


class TelemetryPrivacyTests(unittest.TestCase):
    def test_opt_in_default_and_localhost_bind_default(self):
        self.assertFalse(bool(MusicApp.telemetry_http_enabled.defaultvalue))
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            tel = ActivityTelemetry(base_dir=tmp)
            srv = TelemetryHTTPServer(tel, port=0)
            self.assertEqual(srv.host, "127.0.0.1")
            tel.stop()

    def test_bearer_header_and_query_token_auth(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            tel = ActivityTelemetry(base_dir=tmp)
            tel.start()
            srv = TelemetryHTTPServer(tel, port=0)
            self.assertTrue(srv.start())
            port = srv._server.server_address[1]
            url = f"http://127.0.0.1:{port}/health"
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            try:
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    opener.open(url, timeout=5)
                self.assertEqual(ctx.exception.code, 401)

                req = urllib.request.Request(url, headers={"Authorization": f"Bearer {srv.token}"})
                with opener.open(req, timeout=5) as resp:
                    payload = json.loads(resp.read().decode("utf-8"))
                self.assertTrue(payload["ok"])
            finally:
                srv.stop()
                tel.stop()

    def test_toggle_telemetry_http_lazily_creates_and_toggles_server(self):
        app = _DummyApp()
        coord = SettingsCoordinator(app)
        orig_headless = os.environ.get("KIVY_HEADLESS")
        os.environ["KIVY_HEADLESS"] = "0"
        try:
            coord.toggle_telemetry_http()
            self.assertTrue(app.telemetry_http_enabled)
            srv = getattr(app, "_telemetry_http", None)
            self.assertIsNotNone(srv)
            self.assertTrue(srv.info()["running"])
            self.assertEqual(srv.host, "127.0.0.1")

            coord.toggle_telemetry_http()
            self.assertFalse(app.telemetry_http_enabled)
            self.assertFalse(srv.info()["running"])
        finally:
            srv = getattr(app, "_telemetry_http", None)
            if srv is not None:
                srv.stop()
            if orig_headless is None:
                os.environ.pop("KIVY_HEADLESS", None)
            else:
                os.environ["KIVY_HEADLESS"] = orig_headless


if __name__ == "__main__":
    unittest.main(verbosity=2)

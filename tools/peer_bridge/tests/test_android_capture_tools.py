"""OI-027: Android Perfetto capture + crash report tools exist and validate input."""
import os
import sys
import unittest
from unittest import mock

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from tools.peer_bridge import android_tools, mcp_stdio


class TestAndroidCaptureTools(unittest.TestCase):
    def test_functions_exist(self):
        self.assertTrue(callable(android_tools.android_capture_perfetto))
        self.assertTrue(callable(android_tools.android_crash_reports))

    def test_tools_registered_in_mcp_catalog(self):
        names = {t["name"] for t in mcp_stdio.TOOLS}
        self.assertIn("android_capture_perfetto", names)
        self.assertIn("android_crash_reports", names)

    def test_perfetto_rejects_bad_categories_without_adb(self):
        with self.assertRaises(ValueError):
            android_tools.android_capture_perfetto(categories=["bad;rm -rf /"], sdk_root="")

    def test_perfetto_clamps_duration(self):
        # Mock adb discovery so no real device trace is started.
        with mock.patch.object(android_tools, "find_adb_executable", return_value=None):
            res = android_tools.android_capture_perfetto(seconds=999, sdk_root="")
        self.assertEqual(res.get("seconds"), 60)

    def test_crash_reports_shape(self):
        res = android_tools.android_crash_reports(sdk_root="")
        self.assertIn("ok", res)
        self.assertIn("sources", res)


if __name__ == "__main__":
    unittest.main(verbosity=2)

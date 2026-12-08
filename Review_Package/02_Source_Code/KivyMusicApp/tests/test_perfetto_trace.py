"""DEC-026 part 4: debug-gated Perfetto trace sections."""
import os
import sys
import unittest
from unittest import mock

os.environ.setdefault("KIVY_HEADLESS", "1")
os.environ.setdefault("KIVY_NO_ARGS", "1")

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

from services.perfetto_trace import PerfettoTraceService


class FakeApi:
    def __init__(self):
        self.begins = []
        self.ends = 0

    def beginSection(self, name):  # noqa: N802
        self.begins.append(name)

    def endSection(self):  # noqa: N802
        self.ends += 1


class TestPerfettoTrace(unittest.TestCase):
    def test_disabled_service_is_noop(self):
        api = FakeApi()
        svc = PerfettoTraceService(enabled=False, trace_api=api)
        with svc.section("should_not_emit"):
            pass
        self.assertFalse(svc.trace_first_tap())
        self.assertEqual(api.begins, [])
        self.assertEqual(api.ends, 0)
        self.assertEqual(svc.records(), [])

    def test_enabled_section_records_duration(self):
        api = FakeApi()
        svc = PerfettoTraceService(enabled=True, trace_api=api)
        with svc.section("screen_build:library"):
            pass
        self.assertEqual(api.begins, ["screen_build:library"])
        self.assertEqual(api.ends, 1)
        records = svc.records()
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["section"], "screen_build:library")
        self.assertGreaterEqual(records[0]["duration_ms"], 0.0)

    def test_begin_ends_previous_section(self):
        api = FakeApi()
        svc = PerfettoTraceService(enabled=True, trace_api=api)
        svc.begin("first")
        svc.begin("second")
        self.assertEqual(api.begins, ["first", "second"])
        self.assertEqual(api.ends, 1)
        svc.end()
        self.assertEqual(api.ends, 2)

    def test_first_tap_is_one_shot(self):
        api = FakeApi()
        svc = PerfettoTraceService(enabled=True, trace_api=api)
        self.assertTrue(svc.trace_first_tap())
        self.assertFalse(svc.trace_first_tap())
        svc.end()
        self.assertEqual(api.begins, ["first_tap"])

    def test_records_are_bounded(self):
        svc = PerfettoTraceService(enabled=True, trace_api=FakeApi(), max_records=3)
        for i in range(10):
            with svc.section(f"s{i}"):
                pass
        self.assertEqual(len(svc.records()), 3)

    def test_clear_resets_state(self):
        svc = PerfettoTraceService(enabled=True, trace_api=FakeApi())
        svc.trace_first_tap()
        with svc.section("x"):
            pass
        svc.clear()
        self.assertEqual(svc.records(), [])
        self.assertTrue(svc.trace_first_tap())

    def test_auto_mode_disabled_off_device(self):
        from services.perfetto_trace import PerfettoTraceService as Svc

        old = os.environ.pop("MELODIFY_PERFETTO", None)
        try:
            self.assertFalse(Svc().enabled)
        finally:
            if old is not None:
                os.environ["MELODIFY_PERFETTO"] = old

    def test_capture_doc_exists(self):
        path = os.path.join(ROOT, "docs", "performance", "PERFETTO_CAPTURE.md")
        self.assertTrue(os.path.exists(path), "Perfetto capture instructions must be documented")
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        self.assertIn("perfetto -o", text)
        self.assertIn("MELODIFY_PERFETTO=1", text)


if __name__ == "__main__":
    unittest.main(verbosity=2)

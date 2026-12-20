"""Headless unit tests for the pinned OpenCode session helper."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

_REPO_ROOT = Path(__file__).resolve().parents[3]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from tools.peer_bridge import opencode_session as session_mod  # noqa: E402


class _Response:
    def __init__(self, payload: bytes) -> None:
        self._payload = payload

    def read(self) -> bytes:
        return self._payload

    def __enter__(self):
        return self

    def __exit__(self, *args) -> None:
        return None


class PinnedSessionTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.bridge_dir = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_get_or_create_reuses_pinned_session(self) -> None:
        calls = []

        def fake_request(base_url, method, path, payload=None, timeout_s=10.0):
            calls.append((method, path))
            if method == "GET":
                return {"data": {"id": "ses_peer_bridge_pinned"}}
            return {"data": {"id": "ses_peer_bridge_pinned"}}

        with mock.patch.object(session_mod, "api_request", side_effect=fake_request):
            first = session_mod.get_or_create_session(bridge_dir=self.bridge_dir)
            second = session_mod.get_or_create_session(bridge_dir=self.bridge_dir)

        self.assertEqual(first["session_id"], "ses_peer_bridge_pinned")
        self.assertTrue(first["created"])
        self.assertEqual(second["session_id"], first["session_id"])
        self.assertFalse(second["created"])
        self.assertEqual(sum(1 for method, _ in calls if method == "POST"), 1)
        self.assertEqual(sum(1 for method, _ in calls if method == "GET"), 1)

    def test_prompt_posts_to_same_session(self) -> None:
        calls = []

        def fake_request(base_url, method, path, payload=None, timeout_s=10.0):
            calls.append((method, path, payload))
            if method == "POST" and path.endswith("/prompt"):
                return {"data": {"id": "msg_1"}}
            if method == "GET":
                return {"data": {"id": "ses_peer_bridge_pinned"}}
            return {"data": {"id": "ses_peer_bridge_pinned"}}

        with mock.patch.object(session_mod, "api_request", side_effect=fake_request):
            first = session_mod.prompt_pinned_session("first", bridge_dir=self.bridge_dir)
            second = session_mod.prompt_pinned_session("follow-up", bridge_dir=self.bridge_dir)

        self.assertEqual(first["session_id"], second["session_id"])
        prompt_paths = [path for method, path, _ in calls if method == "POST" and path.endswith("/prompt")]
        self.assertEqual(len(prompt_paths), 2)
        self.assertEqual(prompt_paths[0], prompt_paths[1])
        self.assertEqual(calls[-1][2]["text"], "follow-up")

    def test_reset_clears_pin(self) -> None:
        with mock.patch.object(session_mod, "api_request", return_value={"data": {"id": "ses_x"}}):
            session_mod.get_or_create_session(bridge_dir=self.bridge_dir)
        self.assertTrue(session_mod.pinned_session_path(self.bridge_dir).exists())
        result = session_mod.reset_pinned_session(bridge_dir=self.bridge_dir)
        self.assertTrue(result["reset"])
        self.assertFalse(session_mod.pinned_session_path(self.bridge_dir).exists())

    def test_session_exists_false_on_error(self) -> None:
        with mock.patch.object(session_mod, "api_request", side_effect=RuntimeError("404")):
            self.assertFalse(session_mod.session_exists("http://example", "ses_missing"))

    def test_prompt_rejects_empty_text(self) -> None:
        with self.assertRaises(ValueError):
            session_mod.prompt_pinned_session("  ", bridge_dir=self.bridge_dir)

    def test_adopts_active_workspace_session_when_unpinned(self) -> None:
        calls = []

        def fake_request(base_url, method, path, payload=None, timeout_s=10.0):
            calls.append((method, path))
            if method == "GET" and path == "/api/session/ses_live_active":
                return {"data": {"id": "ses_live_active"}}
            raise AssertionError(f"Unexpected request {method} {path}")

        with mock.patch.object(session_mod, "api_request", side_effect=fake_request), \
             mock.patch.object(session_mod, "_discover_active_session_id", return_value="ses_live_active"):
            res = session_mod.get_or_create_session(bridge_dir=self.bridge_dir, directory=r"C:\tmp\repo")

        self.assertEqual(res["session_id"], "ses_live_active")
        self.assertFalse(res["created"])
        self.assertEqual(session_mod.load_pinned_session(self.bridge_dir)["session_id"], "ses_live_active")

    def test_pin_session_switches_target_id(self) -> None:
        with mock.patch.object(session_mod, "api_request", return_value={"data": {"id": "ses_fresh"}}):
            res = session_mod.pin_session("ses_fresh", bridge_dir=self.bridge_dir)
        self.assertTrue(res["pinned"])
        self.assertEqual(session_mod.load_pinned_session(self.bridge_dir)["session_id"], "ses_fresh")

    def test_resolve_opencode_bin_prefers_exe_over_cmd(self) -> None:
        cmd_dir = Path(self._tmp.name)
        cmd_path = cmd_dir / "opencode.CMD"
        exe_path = cmd_dir / "node_modules" / "@opencode" / "cli" / "bin" / "opencode.exe"
        exe_path.parent.mkdir(parents=True, exist_ok=True)
        cmd_path.write_text("", encoding="utf-8")
        exe_path.write_text("", encoding="utf-8")
        with mock.patch.dict("os.environ", {"OPENCODE_BIN": ""}, clear=False), \
             mock.patch("tools.peer_bridge.opencode_session.shutil.which", return_value=str(cmd_path)):
            self.assertEqual(session_mod.resolve_opencode_bin(), str(exe_path))


class AntigravityThreadTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.bridge_dir = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_thread_anchor_keeps_first_conversation(self) -> None:
        from tools.peer_bridge.antigravity_runner import save_thread_anchor, load_thread_anchor

        first = save_thread_anchor("dhruv-pc:opencode", conversation_id="conv-1", turns=1, bridge_dir=self.bridge_dir)
        second = save_thread_anchor("dhruv-pc:opencode", conversation_id="conv-2", turns=2, bridge_dir=self.bridge_dir)
        self.assertEqual(first["anchor_conversation_id"], "conv-1")
        self.assertEqual(second["anchor_conversation_id"], "conv-1")
        self.assertEqual(second["last_conversation_id"], "conv-2")
        self.assertEqual(load_thread_anchor("dhruv-pc:opencode", self.bridge_dir)["turns"], 2)

    def test_thread_history_roundtrip(self) -> None:
        from tools.peer_bridge.antigravity_runner import (
            _append_thread_turn,
            load_thread_history,
        )

        for idx in (1, 2, 3):
            _append_thread_turn(
                sender="peer",
                prompt=f"q{idx}",
                reply=f"a{idx}",
                conversation_id=f"conv-{idx}",
                bridge_dir=self.bridge_dir,
            )
        turns = load_thread_history("peer", self.bridge_dir, max_turns=2)
        self.assertEqual([t["prompt"] for t in turns], ["q2", "q3"])

    def test_ask_local_agent_passes_history_and_archives_transient(self) -> None:
        from tools.peer_bridge import antigravity_runner as runner

        runner._append_thread_turn(
            sender="peer", prompt="old q", reply="old a", conversation_id="conv-0", bridge_dir=self.bridge_dir
        )
        seen = {}

        def fake_rpc(ls_address, csrf_token, method, payload, timeout_s=10.0):
            seen.setdefault(method, []).append(payload)
            if method == "CreateConversation":
                return {"conversation": {"id": "conv-new"}}
            if method == "GetConversation":
                return {"state": {"runState": "RUN_STATE_IDLE"}}
            return {}

        with mock.patch.object(runner, "load_runtime", return_value={"ls_address": "localhost:1", "csrf_token": "t"}), \
             mock.patch.object(runner, "_conversation_rpc", side_effect=fake_rpc), \
             mock.patch.object(runner, "extract_final_reply_from_transcript", return_value="answer"), \
             mock.patch.object(runner, "frame_peer_prompt", side_effect=lambda **kw: kw) as framed:
            result = runner.ask_local_agent(sender="peer", prompt="follow-up", bridge_dir=self.bridge_dir)

        self.assertEqual(result["conversation_id"], "conv-new")
        self.assertEqual(result["thread_turns"], 2)
        self.assertEqual(result["anchor_conversation_id"], "conv-new")
        self.assertTrue(result["archived_transient"])
        self.assertEqual(len(framed.call_args.kwargs["history"]), 1)
        self.assertEqual(seen["CreateConversation"][0]["tags"][-1], "peer-thread-peer")
        self.assertEqual(seen["UpdateConversation"][0]["annotations"], {"archived": True})


if __name__ == "__main__":
    unittest.main()

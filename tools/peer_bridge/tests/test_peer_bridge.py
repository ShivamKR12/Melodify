"""Unit and bidirectional integration tests for Melodify Peer Bridge."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[3]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from tools.peer_bridge.config import (  # noqa: E402
    BridgeConfig,
    PeerEntry,
    ack_inbox,
    append_inbox_message,
    atomic_write_json,
    read_inbox,
    runtime_path,
    save_config,
)
from tools.peer_bridge.install import install_plugin_bundle  # noqa: E402
from tools.peer_bridge.peer_daemon import PeerClient, start_server_in_thread  # noqa: E402
from tools.peer_bridge.security import (  # noqa: E402
    frame_peer_prompt,
    redact_sensitive_text,
    resolve_safe_read_path,
    verify_bearer_token,
)


class _FakeConversationServer(ThreadingHTTPServer):
    """Minimal mock of Antigravity ConversationService writing real transcript JSONL."""

    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, node_label: str, brain_dir: Path) -> None:
        self.node_label = node_label
        self.brain_dir = brain_dir
        self.conversations: dict[str, dict] = {}
        super().__init__(("127.0.0.1", 0), _FakeConversationHandler)


class _FakeConversationHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args) -> None:
        return

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length", "0"))
        body = json.loads(self.rfile.read(length).decode("utf-8") or "{}")
        srv: _FakeConversationServer = self.server  # type: ignore[assignment]

        if self.path.endswith("/CreateConversation"):
            cid = str(uuid.uuid4())
            prompt_items = body.get("prompt") or []
            prompt_text = str(prompt_items[0].get("text", "")) if prompt_items else ""
            srv.conversations[cid] = {
                "id": cid,
                "state": {"runState": "RUN_STATE_IDLE", "summary": "Answered"},
            }
            logs_dir = srv.brain_dir / cid / ".system_generated" / "logs"
            logs_dir.mkdir(parents=True, exist_ok=True)
            reply_entry = {
                "step_index": 2,
                "source": "MODEL",
                "type": "PLANNER_RESPONSE",
                "status": "DONE",
                "content": f"[{srv.node_label} reply] Received: {prompt_text.splitlines()[-1]}",
            }
            (logs_dir / "transcript.jsonl").write_text(
                json.dumps(reply_entry) + "\n",
                encoding="utf-8",
            )
            resp = {"conversation": srv.conversations[cid]}
        elif self.path.endswith("/GetConversation"):
            cid = str(body.get("conversationId") or "")
            resp = srv.conversations.get(cid, {"id": cid, "state": {"runState": "RUN_STATE_IDLE"}})
        else:
            self.send_response(404)
            self.end_headers()
            return

        payload = json.dumps(resp).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


class SecurityTests(unittest.TestCase):
    def test_bearer_token_verification(self) -> None:
        self.assertTrue(verify_bearer_token("Bearer abc123", "abc123"))
        self.assertTrue(verify_bearer_token("bearer abc123", "abc123"))
        self.assertFalse(verify_bearer_token("Bearer wrong", "abc123"))
        self.assertFalse(verify_bearer_token("Basic abc123", "abc123"))
        self.assertFalse(verify_bearer_token("", "abc123"))

    def test_redaction(self) -> None:
        raw = (
            "Authorization: Bearer super_secret_tok\n"
            "x-antigravity-csrf-token: csrf_999\n"
            "https://example.com/audio?po_token=xyz123&sig=aaa\n"
            "ghp_1234567890abcdefghij1234567890"
        )
        cleaned = redact_sensitive_text(raw)
        self.assertNotIn("super_secret_tok", cleaned)
        self.assertNotIn("csrf_999", cleaned)
        self.assertNotIn("xyz123", cleaned)
        self.assertNotIn("ghp_1234567890", cleaned)

    def test_safe_read_path_blocks_traversal_and_secrets(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp) / "repo"
            ws.mkdir()
            (ws / "notes.md").write_text("hello\n", encoding="utf-8")
            (ws / ".env").write_text("SECRET=1\n", encoding="utf-8")
            (ws / "cookies.txt").write_text("cookie\n", encoding="utf-8")
            (ws / "music_app.db").write_text("sqlite\n", encoding="utf-8")
            (ws / ".git").mkdir()
            (ws / ".git" / "config").write_text("[core]\n", encoding="utf-8")
            outside = Path(tmp) / "outside.txt"
            outside.write_text("nope\n", encoding="utf-8")

            resolved = resolve_safe_read_path("notes.md", str(ws), [str(ws)])
            self.assertEqual(resolved, (ws / "notes.md").resolve())

            for blocked in (".env", "cookies.txt", "music_app.db", ".git/config", "../outside.txt"):
                with self.assertRaises(PermissionError, msg=f"Expected block for {blocked}"):
                    resolve_safe_read_path(blocked, str(ws), [str(ws)])

    def test_frame_peer_prompt_includes_read_only_guardrail(self) -> None:
        framed = frame_peer_prompt(
            sender="dhruv-pc",
            prompt="Check token=secret123 in main.py",
            git_context={"branch": "main", "head_sha": "abcdef1234567890"},
        )
        self.assertIn("From: dhruv-pc", framed)
        self.assertIn("READ_ONLY", framed)
        self.assertNotIn("secret123", framed)


class BidirectionalBridgeTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        root = Path(self._tmp.name)

        self.ws_dhruv = root / "ws_dhruv"
        self.ws_shivam = root / "ws_shivam"
        self.ws_dhruv.mkdir()
        self.ws_shivam.mkdir()
        (self.ws_dhruv / "README.md").write_text("Dhruv workspace\ntoken=hidden_val\n", encoding="utf-8")
        (self.ws_shivam / "NOTES.md").write_text("Shivam workspace\nSimpMusic parity\n", encoding="utf-8")

        self.dir_dhruv = root / "bridge_dhruv"
        self.dir_shivam = root / "bridge_shivam"
        self.brain_dhruv = root / "brain_dhruv"
        self.brain_shivam = root / "brain_shivam"

        self.ls_dhruv = _FakeConversationServer("dhruv-agent", self.brain_dhruv)
        self.ls_shivam = _FakeConversationServer("shivam-agent", self.brain_shivam)
        threading.Thread(target=self.ls_dhruv.serve_forever, daemon=True).start()
        threading.Thread(target=self.ls_shivam.serve_forever, daemon=True).start()

        atomic_write_json(
            runtime_path(self.dir_dhruv),
            {"ls_address": f"127.0.0.1:{self.ls_dhruv.server_address[1]}", "csrf_token": "c_dhruv"},
        )
        atomic_write_json(
            runtime_path(self.dir_shivam),
            {"ls_address": f"127.0.0.1:{self.ls_shivam.server_address[1]}", "csrf_token": "c_shivam"},
        )

        self.cfg_dhruv = BridgeConfig(
            node_name="dhruv-pc",
            listen_host="127.0.0.1",
            listen_port=0,
            auth_token="tok-dhruv",
            workspace_root=str(self.ws_dhruv),
        )
        self.cfg_shivam = BridgeConfig(
            node_name="shivam-pc",
            listen_host="127.0.0.1",
            listen_port=0,
            auth_token="tok-shivam",
            workspace_root=str(self.ws_shivam),
        )

        self.srv_dhruv, _ = start_server_in_thread(
            self.cfg_dhruv, bridge_dir=self.dir_dhruv, brain_dir=self.brain_dhruv
        )
        self.srv_shivam, _ = start_server_in_thread(
            self.cfg_shivam, bridge_dir=self.dir_shivam, brain_dir=self.brain_shivam
        )

        self.port_dhruv = self.srv_dhruv.server_address[1]
        self.port_shivam = self.srv_shivam.server_address[1]
        self.cfg_dhruv.listen_port = self.port_dhruv
        self.cfg_shivam.listen_port = self.port_shivam

        self.cfg_dhruv.peers["shivam"] = PeerEntry(
            url=f"http://127.0.0.1:{self.port_shivam}",
            token="tok-shivam",
        )
        self.cfg_shivam.peers["dhruv"] = PeerEntry(
            url=f"http://127.0.0.1:{self.port_dhruv}",
            token="tok-dhruv",
        )
        save_config(self.cfg_dhruv, self.dir_dhruv)
        save_config(self.cfg_shivam, self.dir_shivam)

    def tearDown(self) -> None:
        self.srv_dhruv.shutdown()
        self.srv_dhruv.server_close()
        self.srv_shivam.shutdown()
        self.srv_shivam.server_close()
        self.ls_dhruv.shutdown()
        self.ls_dhruv.server_close()
        self.ls_shivam.shutdown()
        self.ls_shivam.server_close()
        # Windows can briefly keep a handle on the temp workspace after the
        # git/adb probe subprocesses finish; retry before giving up.
        for _attempt in range(10):
            try:
                self._tmp.cleanup()
                break
            except PermissionError:
                time.sleep(0.2)

    def test_auth_required_and_two_way_ask_and_inbox(self) -> None:
        # Unauthorized request must fail
        bad_client = PeerClient(f"http://127.0.0.1:{self.port_shivam}", "wrong-token")
        unauth = bad_client.request_json("GET", "/v1/status")
        self.assertEqual(unauth.get("http_status"), 401)

        # Dhruv -> Shivam
        dhruv_to_shivam = PeerClient(f"http://127.0.0.1:{self.port_shivam}", "tok-shivam")
        ask_res = dhruv_to_shivam.request_json(
            "POST",
            "/v1/ask",
            payload={"from": "dhruv-pc", "prompt": "What is the SimpMusic baseline?"},
        )
        self.assertEqual(ask_res["status"], "answered")
        self.assertIn("[shivam-agent reply]", ask_res["reply"])
        self.assertIn("What is the SimpMusic baseline?", ask_res["reply"])

        note_res = dhruv_to_shivam.request_json(
            "POST",
            "/v1/message",
            payload={"from": "dhruv-pc", "subject": "Branch ready", "body": "Pushed fix"},
        )
        self.assertTrue(note_res["ok"])
        shivam_unread = read_inbox(unread_only=True, bridge_dir=self.dir_shivam)
        self.assertEqual(len(shivam_unread), 1)
        self.assertEqual(shivam_unread[0]["subject"], "Branch ready")
        self.assertEqual(ack_inbox(bridge_dir=self.dir_shivam), 1)
        self.assertEqual(read_inbox(unread_only=True, bridge_dir=self.dir_shivam), [])

        # Shivam -> Dhruv (reverse direction)
        shivam_to_dhruv = PeerClient(f"http://127.0.0.1:{self.port_dhruv}", "tok-dhruv")
        rev_ask = shivam_to_dhruv.request_json(
            "POST",
            "/v1/ask",
            payload={"from": "shivam-pc", "prompt": "Did headless tests pass?"},
        )
        self.assertEqual(rev_ask["status"], "answered")
        self.assertIn("[dhruv-agent reply]", rev_ask["reply"])
        self.assertIn("Did headless tests pass?", rev_ask["reply"])

        file_res = shivam_to_dhruv.request_json(
            "POST",
            "/v1/read_file",
            payload={"path": "README.md", "start_line": 1, "end_line": 10},
        )
        self.assertTrue(file_res["ok"])
        self.assertIn("Dhruv workspace", file_res["content"])
        self.assertNotIn("hidden_val", file_res["content"])

    def test_ask_falls_back_to_inbox_when_runtime_missing(self) -> None:
        runtime_path(self.dir_shivam).unlink()
        client = PeerClient(f"http://127.0.0.1:{self.port_shivam}", "tok-shivam")
        res = client.request_json(
            "POST",
            "/v1/ask",
            payload={"from": "dhruv-pc", "prompt": "Are you online?"},
        )
        self.assertEqual(res["status"], "queued_in_inbox")
        unread = read_inbox(unread_only=True, bridge_dir=self.dir_shivam)
        self.assertEqual(len(unread), 1)
        self.assertEqual(unread[0]["kind"], "ask_fallback")

    def test_mcp_stdio_end_to_end_both_directions(self) -> None:
        def call_mcp(bridge_dir: Path, calls: list[dict]) -> list[dict]:
            env = dict(os.environ)
            for k in (
                "ANTIGRAVITY_LS_ADDRESS",
                "ANTIGRAVITY_CSRF_TOKEN",
                "ANTIGRAVITY_PROJECT_ID",
                "ANTIGRAVITY_CONVERSATION_ID",
            ):
                env.pop(k, None)
            env["MELODIFY_PEER_BRIDGE_DIR"] = str(bridge_dir)
            stdin_data = "\n".join(json.dumps(c) for c in calls) + "\n"
            proc = subprocess.run(
                [sys.executable, str(_REPO_ROOT / "tools" / "peer_bridge" / "mcp_stdio.py")],
                input=stdin_data,
                capture_output=True,
                text=True,
                encoding="utf-8",
                env=env,
                timeout=15,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            return [json.loads(line) for line in proc.stdout.splitlines() if line.strip()]

        # Dhruv MCP calling Shivam
        dhruv_out = call_mcp(
            self.dir_dhruv,
            [
                {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}},
                {"jsonrpc": "2.0", "method": "notifications/initialized"},
                {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
                {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "peer_status", "arguments": {}}},
                {
                    "jsonrpc": "2.0",
                    "id": 4,
                    "method": "tools/call",
                    "params": {"name": "ask_peer_agent", "arguments": {"prompt": "Hello from Dhruv MCP"}},
                },
                {
                    "jsonrpc": "2.0",
                    "id": 5,
                    "method": "tools/call",
                    "params": {"name": "send_peer_note", "arguments": {"subject": "Sync", "body": "Ready to review"}},
                },
            ],
        )
        by_id = {r["id"]: r for r in dhruv_out}
        tool_names = {t["name"] for t in by_id[2]["result"]["tools"]}
        self.assertTrue({"list_peers", "peer_status", "ask_peer_agent", "send_peer_note", "read_local_inbox", "read_peer_file"} <= tool_names)

        status_payload = json.loads(by_id[3]["result"]["content"][0]["text"])
        self.assertEqual(status_payload["node"], "shivam-pc")
        ask_payload = json.loads(by_id[4]["result"]["content"][0]["text"])
        self.assertIn("Hello from Dhruv MCP", ask_payload["reply"])

        # Shivam MCP reading inbox and answering back to Dhruv
        shivam_out = call_mcp(
            self.dir_shivam,
            [
                {
                    "jsonrpc": "2.0",
                    "id": 10,
                    "method": "tools/call",
                    "params": {"name": "read_local_inbox", "arguments": {"unread_only": True, "mark_read": True}},
                },
                {
                    "jsonrpc": "2.0",
                    "id": 11,
                    "method": "tools/call",
                    "params": {"name": "ask_peer_agent", "arguments": {"prompt": "Hello back from Shivam MCP"}},
                },
            ],
        )
        s_by_id = {r["id"]: r for r in shivam_out}
        inbox_payload = json.loads(s_by_id[10]["result"]["content"][0]["text"])
        self.assertEqual(inbox_payload["count"], 1)
        self.assertEqual(inbox_payload["acked"], 1)
        self.assertEqual(inbox_payload["messages"][0]["subject"], "Sync")

        rev_payload = json.loads(s_by_id[11]["result"]["content"][0]["text"])
        self.assertIn("Hello back from Shivam MCP", rev_payload["reply"])

    def test_session_hook_and_plugin_bundle(self) -> None:
        env = dict(os.environ)
        env["MELODIFY_PEER_BRIDGE_DIR"] = str(self.dir_dhruv)
        env["MELODIFY_PEER_BRIDGE_NO_DAEMON"] = "1"
        env["ANTIGRAVITY_LS_ADDRESS"] = "127.0.0.1:55999"
        env["ANTIGRAVITY_CSRF_TOKEN"] = "hook-csrf"

        hook_script = str(_REPO_ROOT / "tools" / "peer_bridge" / "session_hook.py")
        p1 = subprocess.run(
            [sys.executable, hook_script],
            input=json.dumps({"conversationId": "conv-123"}),
            capture_output=True,
            text=True,
            encoding="utf-8",
            env=env,
            timeout=10,
        )
        self.assertEqual(p1.returncode, 0, p1.stderr)
        self.assertEqual(json.loads(p1.stdout), {"injectSteps": []})

        rt = json.loads(runtime_path(self.dir_dhruv).read_text(encoding="utf-8"))
        self.assertEqual(rt["ls_address"], "127.0.0.1:55999")
        self.assertEqual(rt["last_conversation_id"], "conv-123")

        append_inbox_message(
            sender="shivam-pc",
            subject="Check PR",
            body="Please review",
            bridge_dir=self.dir_dhruv,
        )
        p2 = subprocess.run(
            [sys.executable, hook_script],
            input="{}",
            capture_output=True,
            text=True,
            encoding="utf-8",
            env=env,
            timeout=10,
        )
        self.assertEqual(p2.returncode, 0, p2.stderr)
        out2 = json.loads(p2.stdout)
        self.assertEqual(len(out2["injectSteps"]), 1)
        self.assertIn("shivam-pc", out2["injectSteps"][0]["systemMessage"]["systemMessage"])

        plugin_dir = Path(self._tmp.name) / "plugin_out"
        install_plugin_bundle(plugin_dir=plugin_dir)
        self.assertTrue((plugin_dir / "plugin.json").exists())
        self.assertTrue((plugin_dir / "mcp_config.json").exists())
        self.assertTrue((plugin_dir / "hooks.json").exists())
        self.assertTrue((plugin_dir / "skills" / "peer-collab" / "SKILL.md").exists())
        self.assertTrue((plugin_dir / "rules" / "AGENTS.md").exists())


if __name__ == "__main__":
    unittest.main()

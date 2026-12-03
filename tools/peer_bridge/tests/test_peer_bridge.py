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

from unittest import mock

from tools.peer_bridge.config import (  # noqa: E402
    BridgeConfig,
    PeerEntry,
    ack_inbox,
    append_inbox_message,
    atomic_write_json,
    load_runtime,
    read_inbox,
    runtime_path,
    save_config,
    save_runtime_from_env,
)
from tools.peer_bridge.install import install_plugin_bundle  # noqa: E402
from tools.peer_bridge.local_sync import (  # noqa: E402
    ask_local_opencode,
    ask_local_peer,
    claim_workspace,
    get_opencode_context,
    get_sync_status,
    list_active_claims,
    publish_handoff,
    release_workspace,
)
from tools.peer_bridge.peer_daemon import PeerClient, start_server_in_thread  # noqa: E402
from tools.peer_bridge.quota_manager import QuotaManager  # noqa: E402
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
        self.created_prompts: list[tuple[str, str]] = []
        self.archived_cids: list[str] = []
        self.rpc_methods: list[str] = []
        super().__init__(("127.0.0.1", 0), _FakeConversationHandler)


class _FakeConversationHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args) -> None:
        return

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length", "0"))
        body = json.loads(self.rfile.read(length).decode("utf-8") or "{}")
        srv: _FakeConversationServer = self.server  # type: ignore[assignment]
        method = self.path.rsplit("/", 1)[-1]
        srv.rpc_methods.append(method)

        if method == "CreateConversation":
            cid = str(uuid.uuid4())
            prompt_items = body.get("prompt") or []
            prompt_text = str(prompt_items[0].get("text", "")) if prompt_items else ""
            srv.created_prompts.append((cid, prompt_text))
            srv.conversations[cid] = {
                "id": cid,
                "annotations": {"archived": False},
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
        elif method == "GetConversation":
            cid = str(body.get("conversationId") or "")
            resp = srv.conversations.get(cid, {"id": cid, "state": {"runState": "RUN_STATE_IDLE"}})
        elif method == "UpdateConversation":
            cid = str(body.get("conversationId") or "")
            conv = srv.conversations.setdefault(cid, {"id": cid, "annotations": {}})
            ann = dict(conv.get("annotations") or {})
            ann.update(body.get("annotations") or {})
            conv["annotations"] = ann
            if ann.get("archived"):
                srv.archived_cids.append(cid)
            resp = {"conversation": conv}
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
            env["MELODIFY_PEER_BRIDGE_NO_DAEMON"] = "1"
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
                {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "get_status", "arguments": {"peer": "shivam"}}},
                {
                    "jsonrpc": "2.0",
                    "id": 4,
                    "method": "tools/call",
                    "params": {"name": "coordinate_remote", "arguments": {"action": "ask", "prompt": "Hello from Dhruv MCP"}},
                },
                {
                    "jsonrpc": "2.0",
                    "id": 5,
                    "method": "tools/call",
                    "params": {"name": "coordinate_remote", "arguments": {"action": "send", "subject": "Sync", "body": "Ready to review"}},
                },
            ],
        )
        by_id = {r["id"]: r for r in dhruv_out}
        tool_names = {t["name"] for t in by_id[2]["result"]["tools"]}
        self.assertTrue({"get_status", "coordinate_local", "coordinate_remote", "manage_workspace", "run_script"} <= tool_names)

        status_text = by_id[3]["result"]["content"][0]["text"]
        self.assertIn("peer_health: shivam: reachable", status_text)
        ask_text = by_id[4]["result"]["content"][0]["text"]
        self.assertIn("Hello from Dhruv MCP", ask_text)
        self.assertIn("Delivered to shivam", by_id[5]["result"]["content"][0]["text"])

        # Shivam MCP reading inbox and answering back to Dhruv
        shivam_out = call_mcp(
            self.dir_shivam,
            [
                {
                    "jsonrpc": "2.0",
                    "id": 10,
                    "method": "tools/call",
                    "params": {"name": "coordinate_local", "arguments": {"action": "read", "unread_only": True, "mark_read": True}},
                },
                {
                    "jsonrpc": "2.0",
                    "id": 11,
                    "method": "tools/call",
                    "params": {"name": "coordinate_remote", "arguments": {"action": "ask", "prompt": "Hello back from Shivam MCP"}},
                },
            ],
        )
        s_by_id = {r["id"]: r for r in shivam_out}
        inbox_text = s_by_id[10]["result"]["content"][0]["text"]
        self.assertIn("Count: 1/1", inbox_text)
        self.assertIn("Acked: 1", inbox_text)
        self.assertIn("Sync", inbox_text)

        rev_text = s_by_id[11]["result"]["content"][0]["text"]
        self.assertIn("Hello back from Shivam MCP", rev_text)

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


class LocalSyncAndRecoveryTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        root = Path(self._tmp.name)
        self.ws = root / "ws"
        self.ws.mkdir()
        (self.ws / "main.py").write_text("print('melodify')\n", encoding="utf-8")
        self.bridge_dir = root / "bridge"
        self.brain_dir = root / "brain"
        self.oc_db = root / "opencode.db"

        # Seed a realistic OpenCode sqlite schema with one active session + secret-bearing turn
        import sqlite3
        conn = sqlite3.connect(str(self.oc_db))
        conn.execute(
            "CREATE TABLE session_v2 (id TEXT, title TEXT, directory TEXT, agent TEXT, model TEXT, time_updated INTEGER, idle_outcome TEXT, time_archived INTEGER)"
        )
        conn.execute(
            "CREATE TABLE session_message (id TEXT, session_id TEXT, type TEXT, seq INTEGER, time_created INTEGER, time_updated INTEGER, data TEXT)"
        )
        conn.execute(
            "INSERT INTO session_v2 VALUES (?, ?, ?, ?, ?, ?, ?, NULL)",
            ("ses_oc_1", "Audit UI", str(self.ws), "build", json.dumps({"id": "hy4-flash"}), 2000, "succeeded"),
        )
        conn.execute(
            "INSERT INTO session_message VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                "msg_1",
                "ses_oc_1",
                "assistant",
                1,
                2000,
                2000,
                json.dumps({"content": [{"type": "text", "text": "Ready token=secret_oc_123 in playback"}]}),
            ),
        )
        conn.commit()
        conn.close()

        # Seed Antigravity conversation + LS mock
        self.ls = _FakeConversationServer("ag-local", self.brain_dir)
        threading.Thread(target=self.ls.serve_forever, daemon=True).start()
        self.conv_id = "ag-conv-1"
        logs_dir = self.brain_dir / self.conv_id / ".system_generated" / "logs"
        logs_dir.mkdir(parents=True, exist_ok=True)
        (logs_dir / "transcript.jsonl").write_text(
            json.dumps({"type": "PLANNER_RESPONSE", "status": "DONE", "content": "Finished CI fix"}) + "\n",
            encoding="utf-8",
        )
        atomic_write_json(
            runtime_path(self.bridge_dir),
            {
                "ls_address": f"127.0.0.1:{self.ls.server_address[1]}",
                "csrf_token": "ag-csrf",
                "last_conversation_id": self.conv_id,
            },
        )
        self.cfg = BridgeConfig(
            node_name="shivam-pc",
            listen_host="127.0.0.1",
            listen_port=0,
            auth_token="local-tok",
            workspace_root=str(self.ws),
        )
        save_config(self.cfg, self.bridge_dir)
        self.srv, _ = start_server_in_thread(self.cfg, bridge_dir=self.bridge_dir, brain_dir=self.brain_dir)
        self.port = self.srv.server_address[1]

    def tearDown(self) -> None:
        self.srv.shutdown()
        self.srv.server_close()
        self.ls.shutdown()
        self.ls.server_close()
        for _attempt in range(10):
            try:
                self._tmp.cleanup()
                break
            except PermissionError:
                time.sleep(0.2)

    def test_targeted_inbox_separation(self) -> None:
        append_inbox_message(
            sender="local:antigravity",
            to="opencode",
            subject="For OC",
            body="Claim playback",
            bridge_dir=self.bridge_dir,
        )
        append_inbox_message(
            sender="local:opencode",
            to="antigravity",
            subject="For AG",
            body="CI log ready",
            bridge_dir=self.bridge_dir,
        )
        append_inbox_message(
            sender="dhruv-pc",
            to="all",
            subject="Broadcast",
            body="Hello both",
            bridge_dir=self.bridge_dir,
        )

        ag_msgs = read_inbox(unread_only=True, recipient="antigravity", bridge_dir=self.bridge_dir)
        self.assertEqual([m["subject"] for m in ag_msgs], ["For AG", "Broadcast"])
        # Acking for antigravity must leave opencode's direct note unread!
        self.assertEqual(ack_inbox(recipient="antigravity", bridge_dir=self.bridge_dir), 2)
        oc_msgs = read_inbox(unread_only=True, recipient="opencode", bridge_dir=self.bridge_dir)
        self.assertEqual([m["subject"] for m in oc_msgs], ["For OC"])

    def test_workspace_claim_conflict_takeover_and_handoff(self) -> None:
        c1 = claim_workspace(
            client="opencode",
            task="Prewarm queue",
            files=["app_core/playback_ui_coordinator.py", "app_core/bootstrap.py"],
            branch="shivam/consolidated-device-pass",
            workspace_root=str(self.ws),
            bridge_dir=self.bridge_dir,
        )
        self.assertTrue(c1["ok"])

        # Overlapping directory/file claim from antigravity must be blocked
        blocked = claim_workspace(
            client="antigravity",
            task="Edit app_core",
            files=["app_core/*"],
            workspace_root=str(self.ws),
            bridge_dir=self.bridge_dir,
        )
        self.assertFalse(blocked["ok"])
        self.assertTrue(blocked["conflict"])
        self.assertEqual(blocked["conflicts"][0]["held_by"], "opencode")

        # Non-overlapping file claim from antigravity succeeds in parallel!
        ok_parallel = claim_workspace(
            client="antigravity",
            task="CI workflow fix",
            files=[".github/workflows/build.yml"],
            workspace_root=str(self.ws),
            bridge_dir=self.bridge_dir,
        )
        self.assertTrue(ok_parallel["ok"])

        # Handoff from opencode releases its lock and notifies antigravity
        ho = publish_handoff(
            from_client="opencode",
            to_client="antigravity",
            summary="A1-A3 ready for battery check",
            in_progress="Need full test run",
            next_steps=["Run python tests/run_all_tests.py"],
            owned_files=["app_core/playback_ui_coordinator.py"],
            verification={"unit": "passed", "device": "not tested"},
            lock_action="release",
            workspace_root=str(self.ws),
            bridge_dir=self.bridge_dir,
        )
        self.assertTrue(ho["ok"])
        self.assertEqual(ho["lock_result"]["released"], 1)

        # Now antigravity can claim app_core/playback_ui_coordinator.py freely
        c2 = claim_workspace(
            client="antigravity",
            task="Verify playback_ui",
            files=["app_core/playback_ui_coordinator.py"],
            workspace_root=str(self.ws),
            bridge_dir=self.bridge_dir,
        )
        self.assertTrue(c2["ok"])
        release_workspace(client="antigravity", clear_all=True, bridge_dir=self.bridge_dir)
        self.assertEqual(list_active_claims(bridge_dir=self.bridge_dir), [])

    def test_opencode_context_and_http_and_mcp_sync_roundtrip(self) -> None:
        oc_ctx = get_opencode_context(workspace_root=str(self.ws), opencode_db_path=self.oc_db)
        self.assertTrue(oc_ctx["available"])
        self.assertEqual(len(oc_ctx["sessions"]), 1)
        snippet = oc_ctx["sessions"][0]["recent_turns"][0]["snippet"]
        self.assertNotIn("secret_oc_123", snippet)

        status = get_sync_status(
            client_id="antigravity",
            workspace_root=str(self.ws),
            bridge_dir=self.bridge_dir,
            brain_dir=self.brain_dir,
            opencode_db_path=self.oc_db,
        )
        self.assertTrue(status["antigravity"]["backend_ready"])
        self.assertEqual(status["antigravity"]["last_conversation_id"], self.conv_id)
        self.assertEqual(status["opencode"]["sessions"][0]["id"], "ses_oc_1")

        # HTTP daemon sync routes
        client = PeerClient(f"http://127.0.0.1:{self.port}", "local-tok")
        claim_res = client.request_json(
            "POST",
            "/v1/sync/claim",
            payload={"client": "opencode", "task": "Test HTTP claim", "files": ["main.py"]},
        )
        self.assertTrue(claim_res["ok"])
        # OpenCode asking local Antigravity via /v1/local/ask
        ask_res = client.request_json(
            "POST",
            "/v1/local/ask",
            payload={"from": "local:opencode", "target": "antigravity", "prompt": "What changed in CI?"},
        )
        self.assertEqual(ask_res["status"], "answered")
        self.assertIn("[ag-local reply]", ask_res["reply"])

        # MCP stdio subprocess as OpenCode calling get_status, manage_workspace, coordinate_local, and run_script
        env = dict(os.environ)
        for k in ("ANTIGRAVITY_LS_ADDRESS", "ANTIGRAVITY_CSRF_TOKEN", "ANTIGRAVITY_PROJECT_ID", "ANTIGRAVITY_CONVERSATION_ID"):
            env.pop(k, None)
        env["MELODIFY_PEER_BRIDGE_DIR"] = str(self.bridge_dir)
        env["MELODIFY_PEER_BRIDGE_NO_DAEMON"] = "1"
        env["MELODIFY_BRAIN_DIR"] = str(self.brain_dir)
        env["MELODIFY_PEER_BRIDGE_CLIENT"] = "opencode"
        env["OPENCODE_DB_PATH"] = str(self.oc_db)

        calls = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "get_status", "arguments": {}}},
            {
                "jsonrpc": "2.0",
                "id": 4,
                "method": "tools/call",
                "params": {"name": "coordinate_local", "arguments": {"action": "send", "subject": "Quota low", "body": "Please run tests"}},
            },
            {
                "jsonrpc": "2.0",
                "id": 5,
                "method": "tools/call",
                "params": {"name": "manage_workspace", "arguments": {"action": "claim", "task": "Edit main", "files": ["main.py"]}},
            },
            {
                "jsonrpc": "2.0",
                "id": 6,
                "method": "tools/call",
                "params": {"name": "run_script", "arguments": {"code": "print(client_id, Path(workspace_root).name)"}},
            },
        ]
        proc = subprocess.run(
            [sys.executable, str(_REPO_ROOT / "tools" / "peer_bridge" / "mcp_stdio.py")],
            input="\n".join(json.dumps(c) for c in calls) + "\n",
            capture_output=True,
            text=True,
            encoding="utf-8",
            env=env,
            timeout=15,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        by_id = {r["id"]: r for r in (json.loads(ln) for ln in proc.stdout.splitlines() if ln.strip())}
        tool_names = {t["name"] for t in by_id[2]["result"]["tools"]}
        self.assertTrue({"get_status", "coordinate_local", "coordinate_remote", "manage_workspace", "run_script"} <= tool_names)
        status_text = by_id[3]["result"]["content"][0]["text"]
        self.assertIn("client: opencode", status_text)
        self.assertIn("git: branch=", status_text)
        note_text = by_id[4]["result"]["content"][0]["text"]
        self.assertIn("Sent to antigravity:", note_text)
        ag_inbox = read_inbox(unread_only=True, recipient="antigravity", bridge_dir=self.bridge_dir)
        self.assertTrue(any(m["subject"] == "Quota low" for m in ag_inbox))
        claim_text = by_id[5]["result"]["content"][0]["text"]
        self.assertIn("Claimed:", claim_text)
        self.assertNotIn("None", claim_text)
        script_text = by_id[6]["result"]["content"][0]["text"]
        self.assertEqual(script_text.strip(), "opencode ws")

    def test_ask_local_opencode_infers_model_spec_and_reuses_bridge_session(self) -> None:
        # Update OC seed row to include providerID + id so model_spec is provider/model
        import sqlite3
        conn = sqlite3.connect(str(self.oc_db))
        conn.execute(
            "UPDATE session_v2 SET model = ? WHERE id = ?",
            (json.dumps({"id": "deepseek-v4.1-flash-free", "providerID": "opencode"}), "ses_oc_1"),
        )
        conn.commit()
        conn.close()

        captured_cmds: list[list[str]] = []
        captured_kwargs: dict = {}

        class _FakeProc:
            pid = 99999
            returncode = 0

            def communicate(self, timeout=None):
                payload = json.dumps({
                    "type": "text",
                    "sessionID": "ses_oc_reply_1",
                    "part": {"type": "text", "text": "OPENCODE_OK"},
                })
                return payload + "\n", ""

        def _fake_popen(cmd, **kwargs):
            captured_cmds.append(cmd)
            captured_kwargs.update(kwargs)
            return _FakeProc()

        with mock.patch("tools.peer_bridge.local_sync.get_workspace_state", return_value={"branch": "shivam/consolidated-device-pass"}), mock.patch("tools.peer_bridge.local_sync.subprocess.Popen", side_effect=_fake_popen):
            res1 = ask_local_opencode(
                sender="local:antigravity",
                prompt="Check CI status",
                workspace_root=str(self.ws),
                opencode_bin="opencode.exe",
                opencode_db_path=self.oc_db,
                bridge_dir=self.bridge_dir,
            )
            # Second call with no explicit session_id must reuse ses_oc_reply_1 WITHOUT --fork
            res2 = ask_local_opencode(
                sender="local:antigravity",
                prompt="Follow up on CI",
                workspace_root=str(self.ws),
                opencode_bin="opencode.exe",
                opencode_db_path=self.oc_db,
                bridge_dir=self.bridge_dir,
            )
            # Explicit caller session_id keeps --fork protection
            ask_local_opencode(
                sender="local:antigravity",
                prompt="Check live TUI session",
                session_id="ses_interactive_tui",
                fork=True,
                workspace_root=str(self.ws),
                opencode_bin="opencode.exe",
                opencode_db_path=self.oc_db,
                bridge_dir=self.bridge_dir,
            )

        self.assertEqual(res1["session_id"], "ses_oc_reply_1")
        self.assertEqual(res1["reply"], "OPENCODE_OK")
        self.assertIn("--auto", captured_cmds[0])
        self.assertIn("--model", captured_cmds[0])
        idx = captured_cmds[0].index("--model")
        self.assertEqual(captured_cmds[0][idx + 1], "opencode/deepseek-v4.1-flash-free")
        self.assertIs(captured_kwargs.get("stdin"), subprocess.DEVNULL)

        self.assertEqual(res2["session_id"], "ses_oc_reply_1")
        self.assertIn("--session", captured_cmds[1])
        self.assertEqual(captured_cmds[1][captured_cmds[1].index("--session") + 1], "ses_oc_reply_1")
        self.assertNotIn("--fork", captured_cmds[1])

        self.assertIn("--session", captured_cmds[2])
        self.assertEqual(captured_cmds[2][captured_cmds[2].index("--session") + 1], "ses_interactive_tui")
        self.assertIn("--fork", captured_cmds[2])

        # Calling ask_local_peer(..., target='opencode', model='flash') must not pass Antigravity alias 'flash'
        with mock.patch("tools.peer_bridge.local_sync.ask_local_opencode") as m_oc:
            m_oc.return_value = {"session_id": "ses_x", "reply": "ok"}
            out = ask_local_peer(
                sender="local:antigravity",
                target="opencode",
                prompt="Hi",
                model="flash",
                workspace_root=str(self.ws),
                bridge_dir=self.bridge_dir,
            )
            self.assertEqual(out["status"], "answered")
            self.assertEqual(m_oc.call_args.kwargs["model"], "")

    def test_antigravity_rolling_context_and_archive_without_sendmessage(self) -> None:
        from tools.peer_bridge.antigravity_runner import ask_local_agent

        r1 = ask_local_agent(
            sender="local:opencode",
            prompt="First question: what is the APK version?",
            git_context={"branch": "shivam/consolidated-device-pass", "head_sha": "f74ad2e"},
            bridge_dir=self.bridge_dir,
            brain_dir=self.brain_dir,
        )
        r2 = ask_local_agent(
            sender="local:opencode",
            prompt="Second question: did it pass?",
            git_context={"branch": "shivam/consolidated-device-pass", "head_sha": "f74ad2e"},
            bridge_dir=self.bridge_dir,
            brain_dir=self.brain_dir,
        )

        self.assertNotIn("SendMessage", self.ls.rpc_methods)
        self.assertEqual(len(self.ls.created_prompts), 2)
        second_cid, second_prompt = self.ls.created_prompts[1]
        self.assertEqual(second_cid, r2["conversation_id"])
        self.assertIn("Prior Peer Bridge History", second_prompt)
        self.assertIn("First question: what is the APK version?", second_prompt)
        self.assertIn(r1["conversation_id"], self.ls.archived_cids)

        with QuotaManager(quota_dir=self.bridge_dir) as qm:
            self.assertEqual(qm.db_path, self.bridge_dir / "quota.db")
            turns = qm.get_recent_bridge_turns("antigravity:local:opencode", limit=5)
            self.assertEqual(len(turns), 2)

    def test_pinned_project_id_blocks_legacy_override(self) -> None:
        cfg = BridgeConfig(
            node_name="shivam-pc",
            listen_host="127.0.0.1",
            listen_port=0,
            auth_token="local-tok",
            workspace_root=str(self.ws),
            pinned_project_id="proj-melodify",
        )
        save_config(cfg, self.bridge_dir)
        atomic_write_json(
            runtime_path(self.bridge_dir),
            {"project_id": "proj-melodify", "last_conversation_id": "conv-melodify"},
        )
        with mock.patch.dict(
            os.environ,
            {
                "ANTIGRAVITY_LS_ADDRESS": "127.0.0.1:59999",
                "ANTIGRAVITY_CSRF_TOKEN": "new-csrf",
                "ANTIGRAVITY_PROJECT_ID": "proj-legacy-music",
                "ANTIGRAVITY_CONVERSATION_ID": "conv-legacy-music",
            },
        ):
            save_runtime_from_env(extra={"last_conversation_id": "conv-legacy-music"}, bridge_dir=self.bridge_dir)
        rt = load_runtime(self.bridge_dir)
        self.assertEqual(rt["project_id"], "proj-melodify")
        self.assertEqual(rt["last_conversation_id"], "conv-melodify")
        self.assertEqual(rt["csrf_token"], "new-csrf")


if __name__ == "__main__":
    unittest.main()

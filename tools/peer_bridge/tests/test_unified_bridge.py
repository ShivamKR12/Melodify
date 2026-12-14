"""Unified 5-agent tests: Android Studio HTTP MCP, SDK/IDE/CLI tools, sync reminders, and remote OpenCode/sync."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

_REPO_ROOT = Path(__file__).resolve().parents[3]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from tools.peer_bridge import android_tools, cli_tools, network_setup, sync_manager  # noqa: E402
from tools.peer_bridge.config import BridgeConfig, PeerEntry, read_inbox, save_config  # noqa: E402
from tools.peer_bridge.ide_bridge import is_tool_allowed  # noqa: E402
from tools.peer_bridge.install import install_android_studio_mcp  # noqa: E402
from tools.peer_bridge.mcp_stdio import handle_tool_call  # noqa: E402
from tools.peer_bridge.peer_client import PeerClient  # noqa: E402
from tools.peer_bridge.peer_daemon import start_server_in_thread  # noqa: E402


class _FakeJetBrainsMcpServer(ThreadingHTTPServer):
    """Minimal mock of JetBrains / Android Studio MCP Server supporting JSON and SSE."""

    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, use_sse: bool = False) -> None:
        self.use_sse = use_sse
        super().__init__(("127.0.0.1", 0), _FakeJetBrainsMcpHandler)


class _FakeJetBrainsMcpHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args) -> None:
        return

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length", "0"))
        body = json.loads(self.rfile.read(length).decode("utf-8") or "{}")
        method = body.get("method")
        msg_id = body.get("id")
        srv: _FakeJetBrainsMcpServer = self.server  # type: ignore[assignment]

        if method and str(method).startswith("notifications/"):
            self.send_response(202)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return

        if method == "initialize":
            resp = {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "jetbrains-mcp-mock", "version": "1.0.0"},
                },
            }
        elif method == "tools/list":
            resp = {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {
                    "tools": [
                        {"name": "get_file_problems", "description": "Read IDE diagnostics"},
                        {"name": "get_open_in_editor_files", "description": "List open files"},
                        {"name": "execute_terminal_command", "description": "Run terminal command"},
                    ]
                },
            }
        elif method == "tools/call":
            params = body.get("params") or {}
            tname = params.get("name")
            targs = params.get("arguments") or {}
            resp = {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {
                    "content": [
                        {
                            "type": "text",
                            "text": f"IDE tool={tname} args={json.dumps(targs)} token=secret_ide_tok",
                        }
                    ]
                },
            }
        else:
            resp = {"jsonrpc": "2.0", "id": msg_id, "error": {"code": -32601, "message": "unknown"}}

        if srv.use_sse:
            raw = f"event: message\ndata: {json.dumps(resp)}\n\n".encode("utf-8")
            ctype = "text/event-stream"
        else:
            raw = json.dumps(resp).encode("utf-8")
            ctype = "application/json"

        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Mcp-Session-Id", "jb-sess-001")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


class AndroidStudioAndSdkTests(unittest.TestCase):
    def setUp(self) -> None:
        import urllib.error
        import urllib.request

        self._urllib_request = urllib.request
        self._urllib_error = urllib.error
        self._tmp = tempfile.TemporaryDirectory()
        root = Path(self._tmp.name)
        self.ws_dhruv = root / "ws_dhruv"
        self.ws_shivam = root / "ws_shivam"
        (self.ws_dhruv / "bin").mkdir(parents=True)
        (self.ws_shivam / "bin").mkdir(parents=True)
        (self.ws_shivam / "bin" / "melodify-debug.apk").write_bytes(b"PK\x03\x04dummy-apk")

        self.dir_dhruv = root / "bridge_dhruv"
        self.dir_shivam = root / "bridge_shivam"

        self.jb_ide = _FakeJetBrainsMcpServer(use_sse=True)
        threading.Thread(target=self.jb_ide.serve_forever, daemon=True).start()
        ide_url = f"http://127.0.0.1:{self.jb_ide.server_address[1]}/mcp"

        self.cfg_dhruv = BridgeConfig(
            node_name="dhruv-pc",
            listen_host="127.0.0.1",
            listen_port=0,
            auth_token="tok-dhruv",
            workspace_root=str(self.ws_dhruv),
            android_studio_mcp_url=ide_url,
        )
        self.cfg_shivam = BridgeConfig(
            node_name="shivam-pc",
            listen_host="127.0.0.1",
            listen_port=0,
            auth_token="tok-shivam",
            workspace_root=str(self.ws_shivam),
            android_studio_mcp_url=ide_url,
            allow_ide_actions=False,
        )

        self.srv_dhruv, _ = start_server_in_thread(self.cfg_dhruv, bridge_dir=self.dir_dhruv)
        self.srv_shivam, _ = start_server_in_thread(self.cfg_shivam, bridge_dir=self.dir_shivam)
        self.cfg_dhruv.listen_port = self.srv_dhruv.server_address[1]
        self.cfg_shivam.listen_port = self.srv_shivam.server_address[1]

        self.cfg_dhruv.peers["shivam"] = PeerEntry(
            url=f"http://127.0.0.1:{self.cfg_shivam.listen_port}",
            token="tok-shivam",
        )
        save_config(self.cfg_dhruv, self.dir_dhruv)
        save_config(self.cfg_shivam, self.dir_shivam)

    def tearDown(self) -> None:
        self.srv_dhruv.shutdown()
        self.srv_dhruv.server_close()
        self.srv_shivam.shutdown()
        self.srv_shivam.server_close()
        self.jb_ide.shutdown()
        self.jb_ide.server_close()
        for _ in range(10):
            try:
                self._tmp.cleanup()
                break
            except PermissionError:
                time.sleep(0.1)

    def _post_mcp(self, port: int, token: str, payload: dict, session_id: str = "") -> tuple[int, dict, str]:
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        if token:
            headers["Authorization"] = f"Bearer {token}"
        if session_id:
            headers["Mcp-Session-Id"] = session_id
        req = self._urllib_request.Request(
            f"http://127.0.0.1:{port}/mcp",
            data=json.dumps(payload).encode("utf-8"),
            method="POST",
            headers=headers,
        )
        opener = self._urllib_request.build_opener(self._urllib_request.ProxyHandler({}))
        try:
            with opener.open(req, timeout=5.0) as resp:
                raw = resp.read().decode("utf-8")
                return resp.status, (json.loads(raw) if raw else {}), resp.headers.get("Mcp-Session-Id", "")
        except self._urllib_error.HTTPError as exc:
            raw = exc.read().decode("utf-8")
            return exc.code, (json.loads(raw) if raw else {}), ""

    def test_streamable_http_mcp_for_android_studio(self) -> None:
        port = self.cfg_dhruv.listen_port
        status_unauth, _, _ = self._post_mcp(port, "wrong", {"jsonrpc": "2.0", "id": 1, "method": "initialize"})
        self.assertEqual(status_unauth, 401)

        s1, init_res, sid = self._post_mcp(
            port,
            "tok-dhruv",
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}},
        )
        self.assertEqual(s1, 200)
        self.assertTrue(sid)
        self.assertEqual(init_res["result"]["serverInfo"]["name"], "melodify-peer-bridge")

        s2, _, _ = self._post_mcp(
            port,
            "tok-dhruv",
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            session_id=sid,
        )
        self.assertEqual(s2, 202)

        s3, list_res, _ = self._post_mcp(
            port,
            "tok-dhruv",
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            session_id=sid,
        )
        self.assertEqual(s3, 200)
        names = {t["name"] for t in list_res["result"]["tools"]}
        self.assertTrue(
            {
                "android_devices",
                "android_logcat",
                "android_media_session",
                "android_apk_summary",
                "ide_status",
                "ide_tools",
                "ide_call",
                "git_exec",
                "gh_exec",
                "adb_exec",
                "sync_with_peers",
                "opencode_chat",
                "opencode_session_status",
                "opencode_session_reset",
            }
            <= names
        )

        s4, lp_res, _ = self._post_mcp(
            port,
            "tok-dhruv",
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "list_peers", "arguments": {}}},
            session_id=sid,
        )
        self.assertEqual(s4, 200)
        lp_data = json.loads(lp_res["result"]["content"][0]["text"])
        self.assertEqual(lp_data["origin"], "dhruv-pc:android-studio")

        # DELETE /mcp closes session cleanly
        del_req = self._urllib_request.Request(
            f"http://127.0.0.1:{port}/mcp",
            method="DELETE",
            headers={"Authorization": "Bearer tok-dhruv", "Mcp-Session-Id": sid},
        )
        opener = self._urllib_request.build_opener(self._urllib_request.ProxyHandler({}))
        with opener.open(del_req, timeout=5.0) as resp:
            self.assertEqual(resp.status, 200)

    def test_ide_proxy_local_and_peer_with_read_only_guardrail(self) -> None:
        self.assertTrue(is_tool_allowed("get_file_problems", False))
        self.assertFalse(is_tool_allowed("execute_terminal_command", False))
        self.assertTrue(is_tool_allowed("execute_terminal_command", True))

        st = handle_tool_call("ide_status", {}, bridge_dir=self.dir_dhruv)
        self.assertTrue(st["ide_mcp_connected"])
        self.assertIn("get_file_problems", st["tools"])

        remote_call = handle_tool_call(
            "ide_call",
            {"peer": "shivam", "tool_name": "get_file_problems", "arguments": {"file": "MediaSessionBridge.java"}},
            bridge_dir=self.dir_dhruv,
        )
        self.assertTrue(remote_call["ok"])
        self.assertEqual(remote_call["peer_alias"], "shivam")
        dumped = json.dumps(remote_call["result"])
        self.assertIn("MediaSessionBridge.java", dumped)
        self.assertNotIn("secret_ide_tok", dumped)

        blocked = PeerClient(f"http://127.0.0.1:{self.cfg_shivam.listen_port}", "tok-shivam").request_json(
            "POST",
            "/v1/ide/call",
            payload={"tool_name": "execute_terminal_command", "arguments": {"cmd": "rm -rf"}},
        )
        self.assertEqual(blocked.get("http_status"), 403)

    def test_android_sdk_tools_local_and_peer(self) -> None:
        def fake_cmd(args, cwd=".", timeout_s=3.0):
            joined = " ".join(args)
            if "devices -l" in joined:
                return 0, "List of devices attached\nRF8M1234 device product:a52 model:SM_A525F device:a52q\n"
            if "ro.build.version.release" in joined:
                return 0, "14"
            if "ro.build.version.sdk" in joined:
                return 0, "34"
            if "logcat" in joined:
                return 0, "12-01 16:00:00.123 I/python (123): Authorization: Bearer leak_tok\n12-01 16:00:01.000 D/python (123): MediaSession started"
            if "dumpsys media_session" in joined:
                return 0, "MediaSessionService\n  Sessions Stack - have 1 sessions:\n  org.shivam.music/MediaSession token=abc_secret\n"
            if "apk summary" in joined:
                return 0, "org.shivam.music 1 1.0"
            if "manifest permissions" in joined:
                return 0, "android.permission.INTERNET\nandroid.permission.FOREGROUND_SERVICE_MEDIA_PLAYBACK"
            return 1, ""

        with mock.patch.object(android_tools, "find_adb_executable", return_value="adb"), mock.patch.object(
            android_tools, "find_apkanalyzer_executable", return_value="apkanalyzer"
        ), mock.patch.object(android_tools, "_run_short_cmd", side_effect=fake_cmd):
            devs = handle_tool_call("android_devices", {"peer": "shivam"}, bridge_dir=self.dir_dhruv)
            self.assertTrue(devs["ok"])
            self.assertEqual(devs["devices"][0]["model"], "SM_A525F")
            self.assertEqual(devs["devices"][0]["api_level"], "34")

            logs = handle_tool_call(
                "android_logcat",
                {"peer": "shivam", "filter_tag": "python", "lines": 50, "level": "I"},
                bridge_dir=self.dir_dhruv,
            )
            self.assertTrue(logs["ok"])
            self.assertIn("MediaSession started", logs["content"])
            self.assertNotIn("leak_tok", logs["content"])

            ms = handle_tool_call("android_media_session", {"peer": "shivam"}, bridge_dir=self.dir_dhruv)
            self.assertTrue(ms["ok"])
            self.assertIn("org.shivam.music/MediaSession", ms["content"])
            self.assertNotIn("abc_secret", ms["content"])

            apk = handle_tool_call("android_apk_summary", {"peer": "shivam"}, bridge_dir=self.dir_dhruv)
            self.assertTrue(apk["ok"])
            self.assertIn("android.permission.FOREGROUND_SERVICE_MEDIA_PLAYBACK", apk["permissions"])

        with self.assertRaises(ValueError):
            android_tools.android_logcat(filter_tag="bad;rm -rf")

    def test_android_profiling_and_debug_tools_local_and_peer(self) -> None:
        def fake_cmd(args, cwd=".", timeout_s=3.0):
            joined = " ".join(args)
            if "pidof -s" in joined:
                return 0, "3210\n"
            if "dumpsys cpuinfo" in joined:
                return 0, "CPU usage 12% org.shivam.music\nAuthorization: Bearer leak_tok\n"
            if "dumpsys meminfo" in joined:
                return 0, "TOTAL 45000K\n"
            if "dumpsys gfxinfo" in joined:
                return 0, "RAM: 12000K\n"
            if "dumpsys batterystats" in joined:
                return 0, "Battery history\n"
            if "dumpsys netstats" in joined:
                return 0, "Network stats\n"
            if "ps -T -p" in joined:
                return 0, "USER PID TID S NAME\nu0_a123 3210 3210 S org.shivam.music\nu0_a123 3210 3214 S RenderThread\n"
            if "debuggerd -b" in joined:
                return 0, "stack #00 pc abcdef\n"
            if "dumpsys package" in joined:
                return 0, "Package [org.shivam.music]\n  flags=[DEBUGGABLE HAS_CODE] versionName=0.1.16\n"
            if "resolve-activity" in joined:
                return 0, "org.shivam.music/.MainActivity\n"
            if "jdwp" in joined:
                return 0, "3210\n"
            return 1, ""

        with mock.patch.object(android_tools, "find_adb_executable", return_value="adb"), mock.patch.object(
            android_tools, "_run_short_cmd", side_effect=fake_cmd
        ):
            profile = handle_tool_call(
                "android_app_profile",
                {"peer": "shivam", "package": "org.shivam.music", "sections": ["cpu", "memory"], "max_lines": 5},
                bridge_dir=self.dir_dhruv,
            )
            self.assertTrue(profile["ok"])
            self.assertEqual(profile["pid"], "3210")
            self.assertNotIn("leak_tok", "\n".join(profile["sections"]["cpu"]["lines"]))

            threads = handle_tool_call(
                "android_java_threads",
                {"peer": "shivam", "include_native": True},
                bridge_dir=self.dir_dhruv,
            )
            self.assertEqual(threads["count"], 2)
            self.assertTrue(threads["native_backtrace"]["ok"])

            debug = handle_tool_call("android_debug_attach_info", {"peer": "shivam"}, bridge_dir=self.dir_dhruv)
            self.assertTrue(debug["debuggable"])
            self.assertIn("am start -D", debug["commands"]["start_suspended"])
            self.assertIn("jdwp:3210", debug["commands"]["forward_jdwp"])

        with self.assertRaises(ValueError):
            android_tools.android_app_profile(package="bad;rm -rf")

    def test_debug_attach_falls_back_when_no_activity_is_resolved(self) -> None:
        def fake_cmd(args, cwd=".", timeout_s=3.0):
            joined = " ".join(args)
            if "pidof -s" in joined:
                return 0, "3210\n"
            if "resolve-activity" in joined:
                return 0, "No activity found\n"
            if "dumpsys package" in joined:
                return 0, "Package [org.shivam.music]\n  versionName=0.1.16\n"
            if "jdwp" in joined:
                return 0, ""
            return 1, ""

        with mock.patch.object(android_tools, "find_adb_executable", return_value="adb"), mock.patch.object(
            android_tools, "_run_short_cmd", side_effect=fake_cmd
        ):
            info = android_tools.android_debug_attach_info(package="org.shivam.music")
        self.assertEqual(info["component"], "")
        self.assertIn("-a android.intent.action.MAIN", info["commands"]["start_suspended"])
        self.assertNotIn("No activity found", info["commands"]["start_suspended"])
        self.assertIn("not marked DEBUGGABLE", info["note"])

    def test_install_android_studio_mcp_preserves_existing_servers(self) -> None:
        studio_dir = Path(self._tmp.name) / "AndroidStudio2026.1.4"
        studio_dir.mkdir(parents=True)
        existing = {
            "mcpServers": {"other-tool": {"httpUrl": "http://127.0.0.1:9999/mcp"}},
            "disabledServers": ["melodify-peer-bridge", "other-disabled"],
        }
        (studio_dir / "mcp.json").write_text(json.dumps(existing), encoding="utf-8")

        written = install_android_studio_mcp(self.cfg_dhruv, config_dirs=[studio_dir])
        self.assertEqual(len(written), 1)
        updated = json.loads((studio_dir / "mcp.json").read_text(encoding="utf-8"))
        self.assertIn("other-tool", updated["mcpServers"])
        bridge_entry = updated["mcpServers"]["melodify-peer-bridge"]
        self.assertEqual(bridge_entry["command"], sys.executable)
        self.assertTrue(bridge_entry["args"][0].endswith("mcp_stdio.py"))
        self.assertEqual(bridge_entry["env"]["MELODIFY_PEER_BRIDGE_CLIENT"], "android-studio")
        self.assertTrue(bridge_entry["enabled"])
        self.assertTrue(bridge_entry["trust"])
        self.assertEqual(updated["disabledServers"], ["other-disabled"])

    def test_cli_tools_git_gh_adb_local_peer_and_policy(self) -> None:
        real_git = handle_tool_call("git_exec", {"args": ["--version"]}, bridge_dir=self.dir_dhruv)
        self.assertTrue(real_git["ok"])
        self.assertIn("git version", real_git["stdout"].lower())

        client = PeerClient(f"http://127.0.0.1:{self.cfg_shivam.listen_port}", "tok-shivam")
        for path, args in (
            ("/v1/cli/gh", ["auth", "token"]),
            ("/v1/cli/git", ["credential", "fill"]),
            ("/v1/cli/git", ["push", "--force", "origin", "main"]),
            ("/v1/cli/git", ["reset", "--hard", "HEAD~1"]),
            ("/v1/cli/gh", ["repo", "delete", "ShivamKR12/Melodify"]),
            ("/v1/cli/adb", ["reboot", "bootloader"]),
        ):
            blocked = client.request_json("POST", path, payload={"args": args})
            self.assertEqual(blocked.get("http_status"), 403, f"Expected 403 for {path} {args}")

        def fake_hidden(args, cwd=".", timeout_s=30.0):
            exe_name = Path(args[0]).name.lower()
            if "git" in exe_name:
                return 0, "On branch main\ntoken=should_redact_git", ""
            if "gh" in exe_name:
                return 0, "12345  build.yml  completed  success", ""
            if "adb" in exe_name:
                return 0, "Success", ""
            return 1, "", "unexpected"

        with mock.patch.object(cli_tools, "find_git_executable", return_value="git"), mock.patch.object(
            cli_tools, "find_gh_executable", return_value="gh"
        ), mock.patch.object(cli_tools, "find_adb_executable", return_value="adb"), mock.patch.object(
            cli_tools, "run_hidden_process", side_effect=fake_hidden
        ):
            g_res = handle_tool_call("git_exec", {"peer": "shivam", "args": ["status", "-sb"]}, bridge_dir=self.dir_dhruv)
            self.assertTrue(g_res["ok"])
            self.assertIn("On branch main", g_res["stdout"])
            self.assertNotIn("should_redact_git", g_res["stdout"])

            gh_res = handle_tool_call("gh_exec", {"peer": "shivam", "args": ["run", "list", "--limit", "3"]}, bridge_dir=self.dir_dhruv)
            self.assertTrue(gh_res["ok"])
            self.assertIn("build.yml", gh_res["stdout"])

            adb_res = handle_tool_call(
                "adb_exec",
                {"peer": "shivam", "serial": "RF8M1234", "args": ["install", "-r", "bin/app.apk"]},
                bridge_dir=self.dir_dhruv,
            )
            self.assertTrue(adb_res["ok"])
            self.assertEqual(adb_res["stdout"], "Success")

        with self.assertRaises(PermissionError):
            cli_tools.run_cli_tool("git", ["pull"], cli_access_mode="read_only")

    def test_sync_reminders_both_directions_and_pre_invocation_hook(self) -> None:
        snap_v1 = {
            "workspace_root": str(self.ws_dhruv),
            "branch": "main",
            "head_sha": "11111111aaaa",
            "head_subject": "Initial",
            "dirty_files": [],
            "dirty_count": 0,
            "dirty_sig": "",
            "ahead_upstream": 0,
            "behind_upstream": 0,
            "adb_devices": [],
        }
        snap_v2 = {
            **snap_v1,
            "head_sha": "22222222bbbb",
            "head_subject": "Add feature X",
        }

        with mock.patch.object(sync_manager, "build_local_sync_snapshot", return_value=snap_v1):
            disabled_res = sync_manager.announce_changes_if_needed(self.cfg_dhruv, bridge_dir=self.dir_dhruv)
            self.assertFalse(disabled_res["announced"])
            self.assertEqual(disabled_res["reason"], "auto_sync_reminders_disabled")

        self.cfg_dhruv.auto_sync_reminders = True
        with mock.patch.object(sync_manager, "build_local_sync_snapshot", return_value=snap_v1):
            base = sync_manager.announce_changes_if_needed(self.cfg_dhruv, bridge_dir=self.dir_dhruv)
            self.assertFalse(base["announced"])
            self.assertEqual(base["reason"], "baseline_recorded")

        with mock.patch.object(sync_manager, "build_local_sync_snapshot", return_value=snap_v2):
            sent = sync_manager.announce_changes_if_needed(self.cfg_dhruv, bridge_dir=self.dir_dhruv)
            self.assertTrue(sent["announced"])
            self.assertIn("new_commit", sent["reasons"])

        shivam_unread = read_inbox(unread_only=True, bridge_dir=self.dir_shivam)
        self.assertEqual(len(shivam_unread), 1)
        self.assertEqual(shivam_unread[0]["kind"], "sync_reminder")
        self.assertIn("22222222", shivam_unread[0]["subject"])

        env = dict(os.environ)
        env["MELODIFY_PEER_BRIDGE_DIR"] = str(self.dir_shivam)
        env["MELODIFY_PEER_BRIDGE_NO_DAEMON"] = "1"
        hook_script = str(_REPO_ROOT / "tools" / "peer_bridge" / "session_hook.py")

        p1 = subprocess.run(
            [sys.executable, hook_script, "--event", "pre_invocation"],
            input=json.dumps({"invocationNum": 1}),
            capture_output=True,
            text=True,
            encoding="utf-8",
            env=env,
            timeout=10,
        )
        self.assertEqual(p1.returncode, 0, p1.stderr)
        out1 = json.loads(p1.stdout)
        self.assertEqual(len(out1["injectSteps"]), 1)
        self.assertIn("Sync Reminder", out1["injectSteps"][0]["systemMessage"]["systemMessage"])

        p2 = subprocess.run(
            [sys.executable, hook_script, "--event", "pre_invocation"],
            input=json.dumps({"invocationNum": 2}),
            capture_output=True,
            text=True,
            encoding="utf-8",
            env=env,
            timeout=10,
        )
        self.assertEqual(p2.returncode, 0, p2.stderr)
        self.assertEqual(json.loads(p2.stdout), {"injectSteps": [], "terminationBehavior": ""})

        sync_res = handle_tool_call(
            "sync_with_peers",
            {"message": "Pulled latest changes", "peer": "shivam"},
            bridge_dir=self.dir_dhruv,
        )
        self.assertTrue(sync_res["ok"])
        self.assertTrue(sync_res["announced"]["shivam"]["ok"])

    def test_remote_sync_and_target_opencode_proxying(self) -> None:
        # Remote claim + sync_status via mcp_stdio handle_tool_call
        claimed = handle_tool_call(
            "claim_workspace",
            {"peer": "shivam", "task": "Remote editing", "files": ["main.py"]},
            bridge_dir=self.dir_dhruv,
            force_client="antigravity",
        )
        self.assertTrue(claimed["ok"])
        self.assertEqual(claimed["peer_alias"], "shivam")

        st = handle_tool_call("sync_status", {"peer": "shivam"}, bridge_dir=self.dir_dhruv)
        self.assertEqual(st["peer_alias"], "shivam")
        self.assertEqual(len(st["active_claims"]), 1)
        self.assertEqual(st["active_claims"][0]["client"], "antigravity")

        released = handle_tool_call("release_workspace", {"peer": "shivam"}, bridge_dir=self.dir_dhruv)
        self.assertTrue(released["ok"])
        self.assertEqual(released["peer_alias"], "shivam")

    def test_cross_platform_firewall_checks_and_idempotent_elevation(self) -> None:
        ps = network_setup.build_windows_firewall_ps_script(
            8766,
            python_exes=[r"C:\Python313\python.exe", r"C:\Python313\pythonw.exe"],
        )
        self.assertIn("-LocalPort $port -Action Allow -Profile Any", ps)
        self.assertIn("python.exe", ps)
        self.assertIn("pythonw.exe", ps)

        healthy_port_rule = (
            "Rule Name:                            Melodify Peer Bridge (TCP 8766)\n"
            "Enabled:                              Yes\n"
            "Direction:                            In\n"
            "Profiles:                             Domain,Private,Public\n"
            "Action:                               Allow\n"
            "LocalPort:                            8766\n"
        )
        healthy_exe_rule = (
            "Enabled:                              Yes\n"
            "Direction:                            In\n"
            "Profiles:                             Domain,Private,Public\n"
            "Action:                               Allow\n"
        )

        # Already configured -> zero UAC prompt
        def all_good_runner(args, cwd=".", timeout_s=5.0):
            return 0, (healthy_port_rule if "TCP 8766" in " ".join(args) else healthy_exe_rule), ""

        elevated_calls = []
        res_ok = network_setup.apply_firewall_rules(
            8766,
            interactive=True,
            platform_name="win32",
            _runner=all_good_runner,
            _elevate_fn=lambda p: elevated_calls.append(p) or True,
        )
        self.assertTrue(res_ok["ok"])
        self.assertTrue(res_ok["already_configured"])
        self.assertEqual(elevated_calls, [])

        # Missing rule -> triggers single UAC elevation, then becomes healthy
        state = {"installed": False}

        def toggling_runner(args, cwd=".", timeout_s=5.0):
            if not state["installed"]:
                return 1, "No rules match the specified criteria.", ""
            return 0, (healthy_port_rule if "TCP 8766" in " ".join(args) else healthy_exe_rule), ""

        def fake_elevate(ps_path):
            elevated_calls.append(ps_path)
            state["installed"] = True
            return True

        res_fixed = network_setup.apply_firewall_rules(
            8766,
            interactive=True,
            platform_name="win32",
            _runner=toggling_runner,
            _elevate_fn=fake_elevate,
        )
        self.assertTrue(res_fixed["ok"])
        self.assertTrue(res_fixed["changed"])
        self.assertEqual(len(elevated_calls), 1)

        # Linux ufw check works cleanly
        with mock.patch.object(network_setup.shutil, "which", return_value="/usr/sbin/ufw"):
            linux_blocked = network_setup.check_firewall_status(
                8766,
                platform_name="linux",
                _runner=lambda args, cwd=".", timeout_s=5.0: (0, "Status: active\n22/tcp ALLOW Anywhere", ""),
            )
            self.assertFalse(linux_blocked["ok"])
            self.assertIn("sudo ufw allow 8766/tcp", linux_blocked["manual_command"])

        # peer_network_status MCP tool works locally and across peer
        local_net = handle_tool_call("peer_network_status", {}, bridge_dir=self.dir_dhruv)
        self.assertTrue(local_net["ok"])
        self.assertEqual(local_net["node_name"], "dhruv-pc")
        remote_net = handle_tool_call("peer_network_status", {"peer": "shivam"}, bridge_dir=self.dir_dhruv)
        self.assertTrue(remote_net["ok"])
        self.assertEqual(remote_net["node_name"], "shivam-pc")

    def test_one_way_relay_fallback_when_peer_inbound_blocked(self) -> None:
        # Simulate dhruv trying to send_peer_note to an unreachable peer alias 'offline-shivam',
        # and then shivam polling dhruv via /v1/relay/pull over its outbound connection.
        self.cfg_dhruv.peers["offline-shivam"] = PeerEntry(
            url="http://127.0.0.1:1",  # unused closed port
            token="tok-shivam",
        )
        save_config(self.cfg_dhruv, self.dir_dhruv)

        self.cfg_shivam.peers["dhruv"] = PeerEntry(
            url=f"http://127.0.0.1:{self.cfg_dhruv.listen_port}",
            token="tok-dhruv",
        )
        save_config(self.cfg_shivam, self.dir_shivam)

        note_res = handle_tool_call(
            "send_peer_note",
            {
                "peer": "offline-shivam",
                "subject": "Relay test token=secret_abc_123",
                "body": "Please pull latest branch changes!",
            },
            bridge_dir=self.dir_dhruv,
        )
        self.assertFalse(note_res["ok"])
        self.assertTrue(note_res["queued_for_relay"])

        # Shivam's outbound poll hits dhruv's /v1/status + /v1/relay/pull -> delivers redacted message
        polled = sync_manager.poll_peers_for_changes(self.cfg_shivam, bridge_dir=self.dir_shivam)
        self.assertTrue(polled["dhruv-pc"]["ok"])
        self.assertGreaterEqual(polled["dhruv-pc"]["relayed_pulled"], 1)

        inbox_items = read_inbox(unread_only=True, bridge_dir=self.dir_shivam)
        subjects = [m["subject"] for m in inbox_items]
        self.assertTrue(any("Relay test" in s for s in subjects))
        self.assertTrue(all("secret_abc_123" not in json.dumps(m) for m in inbox_items))


if __name__ == "__main__":
    unittest.main()

"""Symmetric HTTP daemon and client for Antigravity Peer Bridge."""

from __future__ import annotations

import argparse
import json
import sys
import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, Optional
from urllib.parse import parse_qs, urlparse

# Allow direct execution (`python tools/peer_bridge/peer_daemon.py`) as well as
# import from the repo root; the detached session hook launches it directly.
_REPO_ROOT = str(Path(__file__).resolve().parents[2])
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from tools.peer_bridge import __version__  # noqa: E402
from tools.peer_bridge.antigravity_runner import (
    RunnerError,
    ask_local_agent,
    get_workspace_state,
    is_runtime_ready,
)
from tools.peer_bridge.config import (
    BridgeConfig,
    ack_inbox,
    append_inbox_message,
    get_bridge_dir,
    load_config,
    read_inbox,
)
from tools.peer_bridge.local_sync import (
    ask_local_peer,
    claim_workspace,
    get_sync_status,
    publish_handoff,
    release_workspace,
)
from tools.peer_bridge.security import (
    redact_sensitive_text,
    resolve_safe_read_path,
    verify_bearer_token,
)

MAX_REQUEST_BYTES = 256 * 1024
MAX_READ_LINES = 300


class PeerBridgeHTTPServer(ThreadingHTTPServer):
    """ThreadingHTTPServer carrying explicit config and storage paths."""

    daemon_threads = True
    allow_reuse_address = True

    def __init__(
        self,
        server_address: tuple[str, int],
        config: BridgeConfig,
        bridge_dir: Optional[Path] = None,
        brain_dir: Optional[Path] = None,
    ) -> None:
        self.bridge_config = config
        self.bridge_dir = bridge_dir or get_bridge_dir()
        self.brain_dir = brain_dir
        super().__init__(server_address, PeerBridgeHandler)


class PeerBridgeHandler(BaseHTTPRequestHandler):
    """Authenticated HTTP endpoints for peer status, agent Q&A, inbox, and safe file reads."""

    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: Any) -> None:
        return

    def _send_json(self, status: int, payload: Dict[str, Any]) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _read_json_body(self) -> Dict[str, Any]:
        length_raw = self.headers.get("Content-Length", "0")
        try:
            length = int(length_raw)
        except ValueError as exc:
            raise ValueError("Invalid Content-Length") from exc
        if length < 0 or length > MAX_REQUEST_BYTES:
            raise ValueError(f"Request body too large (max {MAX_REQUEST_BYTES} bytes).")
        raw = self.rfile.read(length) if length > 0 else b"{}"
        if not raw.strip():
            return {}
        data = json.loads(raw.decode("utf-8"))
        if not isinstance(data, dict):
            raise ValueError("JSON body must be an object.")
        return data

    def _require_auth(self) -> bool:
        cfg: BridgeConfig = self.server.bridge_config  # type: ignore[attr-defined]
        header = self.headers.get("Authorization", "")
        if verify_bearer_token(header, cfg.auth_token):
            return True
        self._send_json(401, {"ok": False, "error": "unauthorized"})
        return False

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        cfg: BridgeConfig = self.server.bridge_config  # type: ignore[attr-defined]
        bridge_dir: Path = self.server.bridge_dir  # type: ignore[attr-defined]

        if parsed.path == "/health":
            self._send_json(
                200,
                {
                    "ok": True,
                    "node": cfg.node_name,
                    "version": __version__,
                    "backend_ready": is_runtime_ready(bridge_dir),
                },
            )
            return

        if not self._require_auth():
            return

        if parsed.path == "/v1/status":
            unread = read_inbox(unread_only=True, limit=0, bridge_dir=bridge_dir)
            self._send_json(
                200,
                {
                    "ok": True,
                    "node": cfg.node_name,
                    "version": __version__,
                    "agent_backend": cfg.agent_backend,
                    "backend_ready": is_runtime_ready(bridge_dir),
                    "inbox_unread": len(unread),
                    "workspace": get_workspace_state(cfg.workspace_root),
                },
            )
            return

        if parsed.path == "/v1/inbox":
            qs = parse_qs(parsed.query)
            unread_only = qs.get("unread_only", ["true"])[0].lower() != "false"
            recipient = qs.get("recipient", [""])[0]
            items = read_inbox(unread_only=unread_only, limit=50, recipient=recipient, bridge_dir=bridge_dir)
            self._send_json(200, {"ok": True, "node": cfg.node_name, "messages": items})
            return

        if parsed.path == "/v1/sync/status":
            qs = parse_qs(parsed.query)
            caller = qs.get("client", [""])[0]
            status = get_sync_status(
                client_id=caller,
                workspace_root=cfg.workspace_root,
                bridge_dir=bridge_dir,
                brain_dir=self.server.brain_dir,  # type: ignore[attr-defined]
            )
            status["node"] = cfg.node_name
            self._send_json(200, status)
            return

        self._send_json(404, {"ok": False, "error": "not_found"})

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        if not self._require_auth():
            return

        try:
            body = self._read_json_body()
        except (ValueError, json.JSONDecodeError) as exc:
            self._send_json(400, {"ok": False, "error": str(exc)})
            return

        cfg: BridgeConfig = self.server.bridge_config  # type: ignore[attr-defined]
        bridge_dir: Path = self.server.bridge_dir  # type: ignore[attr-defined]
        brain_dir: Optional[Path] = self.server.brain_dir  # type: ignore[attr-defined]

        if parsed.path == "/v1/message":
            sender = str(body.get("from") or "peer")
            to_target = str(body.get("to") or "all")
            subject = redact_sensitive_text(str(body.get("subject") or "Note from peer"))[:160]
            content = redact_sensitive_text(str(body.get("body") or "")).strip()
            if not content:
                self._send_json(400, {"ok": False, "error": "body must not be empty"})
                return
            entry = append_inbox_message(
                sender=sender,
                to=to_target,
                subject=subject,
                body=content,
                kind=str(body.get("kind") or "note"),
                metadata=body.get("git_context") if isinstance(body.get("git_context"), dict) else {},
                bridge_dir=bridge_dir,
            )
            self._send_json(200, {"ok": True, "node": cfg.node_name, "message": entry})
            return

        if parsed.path == "/v1/local/message":
            sender = str(body.get("from") or "local")
            to_target = str(body.get("to") or "all")
            subject = redact_sensitive_text(str(body.get("subject") or "Local sync note"))[:160]
            content = redact_sensitive_text(str(body.get("body") or "")).strip()
            if not content:
                self._send_json(400, {"ok": False, "error": "body must not be empty"})
                return
            entry = append_inbox_message(
                sender=sender,
                to=to_target,
                subject=subject,
                body=content,
                kind=str(body.get("kind") or "local_note"),
                metadata=body.get("metadata") if isinstance(body.get("metadata"), dict) else {},
                bridge_dir=bridge_dir,
            )
            self._send_json(200, {"ok": True, "node": cfg.node_name, "message": entry})
            return

        if parsed.path == "/v1/local/ask":
            sender = str(body.get("from") or "local")
            target = str(body.get("target") or "").strip().lower()
            prompt = str(body.get("prompt") or "").strip()
            if not prompt:
                self._send_json(400, {"ok": False, "error": "prompt must not be empty"})
                return
            if target not in ("antigravity", "opencode"):
                self._send_json(400, {"ok": False, "error": "target must be 'antigravity' or 'opencode'"})
                return
            res = ask_local_peer(
                sender=sender,
                target=target,
                prompt=prompt,
                session_id=str(body.get("session_id") or ""),
                fork=bool(body.get("fork", True)),
                model=str(body.get("model") or cfg.default_model or "flash"),
                timeout_s=float(body.get("timeout_s") or 120.0),
                workspace_root=cfg.workspace_root,
                bridge_dir=bridge_dir,
                brain_dir=brain_dir,
            )
            status_code = 200 if res.get("status") == "answered" else 202
            self._send_json(status_code, {"node": cfg.node_name, **res})
            return

        if parsed.path == "/v1/sync/claim":
            res = claim_workspace(
                client=str(body.get("client") or "unknown"),
                task=str(body.get("task") or ""),
                files=body.get("files") if isinstance(body.get("files"), list) else None,
                branch=str(body.get("branch") or ""),
                worktree=str(body.get("worktree") or ""),
                session_id=str(body.get("session_id") or ""),
                mode=str(body.get("mode") or "exclusive"),
                ttl_minutes=float(body.get("ttl_minutes") or 90.0),
                force=bool(body.get("force", False)),
                workspace_root=cfg.workspace_root,
                bridge_dir=bridge_dir,
            )
            self._send_json(200 if res.get("ok") else 409, res)
            return

        if parsed.path == "/v1/sync/release":
            res = release_workspace(
                client=str(body.get("client") or "unknown"),
                files=body.get("files") if isinstance(body.get("files"), list) else None,
                clear_all=bool(body.get("clear_all", False)),
                bridge_dir=bridge_dir,
            )
            self._send_json(200, res)
            return

        if parsed.path == "/v1/sync/handoff":
            summary = str(body.get("summary") or "").strip()
            if not summary:
                self._send_json(400, {"ok": False, "error": "summary must not be empty"})
                return
            res = publish_handoff(
                from_client=str(body.get("from_client") or "unknown"),
                to_client=str(body.get("to_client") or "any"),
                summary=summary,
                in_progress=str(body.get("in_progress") or ""),
                next_steps=body.get("next_steps") if isinstance(body.get("next_steps"), list) else None,
                owned_files=body.get("owned_files") if isinstance(body.get("owned_files"), list) else None,
                verification=body.get("verification") if isinstance(body.get("verification"), dict) else None,
                notes=str(body.get("notes") or ""),
                session_id=str(body.get("session_id") or ""),
                lock_action=str(body.get("lock_action") or "release"),
                notify_inbox=bool(body.get("notify_inbox", True)),
                workspace_root=cfg.workspace_root,
                bridge_dir=bridge_dir,
            )
            self._send_json(200, res)
            return

        if parsed.path == "/v1/inbox/ack":
            ids = body.get("ids")
            if ids is not None and not isinstance(ids, list):
                self._send_json(400, {"ok": False, "error": "ids must be a list"})
                return
            count = ack_inbox(
                [str(i) for i in ids] if ids else None,
                recipient=str(body.get("recipient") or ""),
                bridge_dir=bridge_dir,
            )
            self._send_json(200, {"ok": True, "acked": count})
            return

        if parsed.path == "/v1/read_file":
            rel_path = str(body.get("path") or "").strip()
            start_line = max(1, int(body.get("start_line") or 1))
            requested_end = int(body.get("end_line") or (start_line + 149))
            end_line = min(requested_end, start_line + MAX_READ_LINES - 1)
            try:
                resolved = resolve_safe_read_path(
                    rel_path,
                    cfg.workspace_root,
                    cfg.allowed_read_roots,
                )
            except PermissionError as exc:
                self._send_json(403, {"ok": False, "error": str(exc)})
                return
            except FileNotFoundError as exc:
                self._send_json(404, {"ok": False, "error": str(exc)})
                return
            except ValueError as exc:
                self._send_json(400, {"ok": False, "error": str(exc)})
                return

            lines = resolved.read_text(encoding="utf-8", errors="replace").splitlines()
            total_lines = len(lines)
            slice_lines = lines[start_line - 1 : end_line]
            snippet = "\n".join(
                f"{idx}: {redact_sensitive_text(text)}"
                for idx, text in enumerate(slice_lines, start=start_line)
            )
            self._send_json(
                200,
                {
                    "ok": True,
                    "node": cfg.node_name,
                    "path": str(resolved),
                    "start_line": start_line,
                    "end_line": min(end_line, total_lines),
                    "total_lines": total_lines,
                    "content": snippet,
                },
            )
            return

        if parsed.path == "/v1/ask":
            sender = str(body.get("from") or "peer")
            prompt = str(body.get("prompt") or "").strip()
            model = str(body.get("model") or cfg.default_model or "flash")
            timeout_s = float(body.get("timeout_s") or 120.0)
            git_context = body.get("git_context") if isinstance(body.get("git_context"), dict) else {}

            if not prompt:
                self._send_json(400, {"ok": False, "error": "prompt must not be empty"})
                return

            if cfg.agent_backend == "inbox":
                queued = append_inbox_message(
                    sender=sender,
                    subject="Peer question (inbox-only mode)",
                    body=redact_sensitive_text(prompt),
                    kind="ask_queued",
                    metadata=git_context,
                    bridge_dir=bridge_dir,
                )
                self._send_json(
                    202,
                    {
                        "ok": True,
                        "status": "queued_in_inbox",
                        "node": cfg.node_name,
                        "message_id": queued["id"],
                        "reply": (
                            f"{cfg.node_name} is in inbox-only mode. "
                            f"Your question was queued as {queued['id']}."
                        ),
                    },
                )
                return

            try:
                result = ask_local_agent(
                    sender=sender,
                    prompt=prompt,
                    git_context=git_context,
                    model=model,
                    timeout_s=timeout_s,
                    bridge_dir=bridge_dir,
                    brain_dir=brain_dir,
                )
                self._send_json(
                    200,
                    {
                        "ok": True,
                        "status": "answered",
                        "node": cfg.node_name,
                        "workspace": get_workspace_state(cfg.workspace_root),
                        **result,
                    },
                )
            except RunnerError as exc:
                queued = append_inbox_message(
                    sender=sender,
                    subject=f"Unanswered peer question ({exc.code})",
                    body=redact_sensitive_text(prompt),
                    kind="ask_fallback",
                    metadata={**git_context, "error_code": exc.code},
                    bridge_dir=bridge_dir,
                )
                self._send_json(
                    202,
                    {
                        "ok": True,
                        "status": "queued_in_inbox",
                        "node": cfg.node_name,
                        "error_code": exc.code,
                        "error_detail": exc.message,
                        "message_id": queued["id"],
                        "workspace": get_workspace_state(cfg.workspace_root),
                        "reply": (
                            f"{cfg.node_name}'s live Antigravity runtime could not answer right now "
                            f"({exc.code}: {exc.message}). Question queued in {cfg.node_name}'s inbox "
                            f"as {queued['id']}."
                        ),
                    },
                )
            return

        self._send_json(404, {"ok": False, "error": "not_found"})


class PeerClient:
    """HTTP client used by local MCP tools to call a remote peer's daemon."""

    def __init__(self, base_url: str, token: str) -> None:
        self.base_url = base_url.rstrip("/")
        self.token = token

    def request_json(
        self,
        method: str,
        path: str,
        payload: Optional[Dict[str, Any]] = None,
        timeout_s: float = 15.0,
        require_auth: bool = True,
    ) -> Dict[str, Any]:
        url = f"{self.base_url}{path}"
        headers: Dict[str, str] = {"Accept": "application/json"}
        data: Optional[bytes] = None
        if require_auth and self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        if payload is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(payload).encode("utf-8")

        req = urllib.request.Request(url, data=data, method=method, headers=headers)
        try:
            # Peer Bridge connects directly to loopback/LAN/Tailscale daemons; bypass HTTP proxy.
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with opener.open(req, timeout=timeout_s) as resp:
                raw = resp.read().decode("utf-8")
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:400]
            try:
                parsed = json.loads(detail)
                if isinstance(parsed, dict):
                    parsed.setdefault("http_status", exc.code)
                    return parsed
            except json.JSONDecodeError:
                pass
            raise RuntimeError(f"Peer returned HTTP {exc.code}: {detail}") from exc
        except (urllib.error.URLError, OSError) as exc:
            raise RuntimeError(f"Could not reach peer at {self.base_url}: {exc}") from exc


def start_server_in_thread(
    cfg: BridgeConfig,
    bridge_dir: Optional[Path] = None,
    brain_dir: Optional[Path] = None,
) -> tuple[PeerBridgeHTTPServer, threading.Thread]:
    """Start the daemon on a background thread (useful for tests & embedding)."""
    server = PeerBridgeHTTPServer(
        (cfg.listen_host, int(cfg.listen_port)),
        cfg,
        bridge_dir=bridge_dir,
        brain_dir=brain_dir,
    )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, thread


def is_local_daemon_running(port: int, timeout_s: float = 0.8) -> bool:
    """Return True if a local peer daemon responds on 127.0.0.1:<port>/health."""
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(f"http://127.0.0.1:{int(port)}/health", timeout=timeout_s) as resp:
            return resp.status == 200
    except (urllib.error.URLError, OSError):
        return False


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Run the Melodify Antigravity Peer Bridge daemon.")
    parser.add_argument("--host", default="", help="Override listen host")
    parser.add_argument("--port", type=int, default=0, help="Override listen port")
    args = parser.parse_args(argv)

    cfg = load_config()
    if args.host:
        cfg.listen_host = args.host
    if args.port:
        cfg.listen_port = args.port

    server = PeerBridgeHTTPServer((cfg.listen_host, int(cfg.listen_port)), cfg)
    print(
        f"[peer_daemon] node={cfg.node_name} listening on {cfg.listen_host}:{cfg.listen_port}",
        file=sys.stderr,
        flush=True,
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

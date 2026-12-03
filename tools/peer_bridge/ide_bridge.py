"""Android Studio / JetBrains IDE inspection and MCP proxy adapter."""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional

from tools.peer_bridge.security import redact_sensitive_text

DEFAULT_IDE_MCP_CANDIDATES = (
    "http://127.0.0.1:64342/mcp",
    "http://127.0.0.1:63342/mcp",
    "http://127.0.0.1:9876/mcp",
)

# Read-only tool prefixes/names permitted when allow_ide_actions=False.
_READ_ONLY_TOOL_PREFIXES = (
    "get_",
    "list_",
    "find_",
    "search_",
    "read_",
    "inspect_",
    "show_",
    "open_file",
    "get",
    "list",
    "find",
    "search",
)
_BLOCKED_ACTION_KEYWORDS = (
    "execute",
    "run_configuration",
    "terminal",
    "shell",
    "write",
    "edit",
    "replace",
    "create_new_file",
    "delete",
    "refactor",
    "rename",
)


def discover_android_studio_profiles() -> List[Dict[str, Any]]:
    """Locate local Android Studio config directories and their mcp.json status."""
    bases: List[Path] = []
    appdata = os.environ.get("APPDATA", "")
    if appdata:
        bases.append(Path(appdata) / "Google")
    bases.extend(
        [
            Path.home() / "AppData" / "Roaming" / "Google",
            Path.home() / ".config" / "Google",
            Path.home() / "Library" / "Application Support" / "Google",
        ]
    )

    seen: set[Path] = set()
    profiles: List[Dict[str, Any]] = []
    for base in bases:
        if not base.exists() or not base.is_dir():
            continue
        for entry in sorted(base.glob("AndroidStudio*"), reverse=True):
            resolved = entry.resolve()
            if resolved in seen or not resolved.is_dir():
                continue
            seen.add(resolved)
            mcp_file = resolved / "mcp.json"
            profiles.append(
                {
                    "version": resolved.name,
                    "config_dir": str(resolved),
                    "mcp_json_path": str(mcp_file),
                    "mcp_json_exists": mcp_file.exists(),
                    "gemini_installed": (resolved / "options" / "studiobot-v2.xml").exists(),
                }
            )
    return profiles


def _parse_mcp_http_response(raw_bytes: bytes, content_type: str) -> Dict[str, Any]:
    text = raw_bytes.decode("utf-8", errors="replace").strip()
    if not text:
        return {}
    if "text/event-stream" in content_type.lower() or text.startswith("event:") or text.startswith("data:"):
        data_lines: List[str] = []
        last_obj: Dict[str, Any] = {}
        for line in text.splitlines():
            if line.startswith("data:"):
                payload = line[5:].strip()
                if payload:
                    data_lines.append(payload)
            elif not line.strip() and data_lines:
                try:
                    last_obj = json.loads("\n".join(data_lines))
                except json.JSONDecodeError:
                    pass
                data_lines.clear()
        if data_lines:
            try:
                last_obj = json.loads("\n".join(data_lines))
            except json.JSONDecodeError:
                pass
        return last_obj
    return json.loads(text)


class IdeMcpClient:
    """Minimal Streamable HTTP JSON-RPC 2.0 client for JetBrains/Android Studio MCP Server."""

    def __init__(self, url: str, token: str = "", timeout_s: float = 5.0) -> None:
        self.url = url.rstrip("/")
        self.token = token
        self.timeout_s = timeout_s
        self.session_id = ""
        self._req_id = 0

    def _post(self, payload: Dict[str, Any], timeout_s: Optional[float] = None) -> tuple[int, Dict[str, Any]]:
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        }
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        if self.session_id:
            headers["Mcp-Session-Id"] = self.session_id

        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(self.url, data=data, method="POST", headers=headers)
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(req, timeout=timeout_s or self.timeout_s) as resp:
            sid = resp.headers.get("Mcp-Session-Id") or resp.headers.get("mcp-session-id")
            if sid:
                self.session_id = sid.strip()
            ctype = resp.headers.get("Content-Type", "application/json")
            raw = resp.read()
            return resp.status, _parse_mcp_http_response(raw, ctype)

    def initialize(self, timeout_s: Optional[float] = None) -> Dict[str, Any]:
        self._req_id += 1
        _, res = self._post(
            {
                "jsonrpc": "2.0",
                "id": self._req_id,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {},
                    "clientInfo": {"name": "melodify-peer-bridge-ide-proxy", "version": "0.1.0"},
                },
            },
            timeout_s=timeout_s,
        )
        try:
            self._post({"jsonrpc": "2.0", "method": "notifications/initialized"}, timeout_s=timeout_s)
        except Exception:
            pass
        return res

    def list_tools(self) -> List[Dict[str, Any]]:
        self.initialize()
        self._req_id += 1
        _, res = self._post({"jsonrpc": "2.0", "id": self._req_id, "method": "tools/list"})
        result = res.get("result") or {}
        tools = result.get("tools") or []
        return tools if isinstance(tools, list) else []

    def call_tool(self, name: str, arguments: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        self.initialize()
        self._req_id += 1
        _, res = self._post(
            {
                "jsonrpc": "2.0",
                "id": self._req_id,
                "method": "tools/call",
                "params": {"name": name, "arguments": arguments or {}},
            },
            timeout_s=15.0,
        )
        if "error" in res:
            raise RuntimeError(str(res["error"]))
        return res.get("result") or {}


def resolve_ide_endpoint(configured_url: str = "", token: str = "") -> Optional[str]:
    """Return configured IDE MCP URL, or probe common localhost JetBrains MCP ports."""
    if configured_url and configured_url.strip():
        return configured_url.strip().rstrip("/")
    for cand in DEFAULT_IDE_MCP_CANDIDATES:
        try:
            client = IdeMcpClient(cand, token=token, timeout_s=0.45)
            resp = client.initialize(timeout_s=0.45)
            if isinstance(resp, dict) and "result" in resp:
                return cand
        except Exception:
            continue
    return None


def is_tool_allowed(tool_name: str, allow_ide_actions: bool) -> bool:
    """Enforce read-only IDE tool safety unless allow_ide_actions=True."""
    if allow_ide_actions:
        return True
    normalized = re.sub(r"[^a-z0-9_]", "", (tool_name or "").strip().lower())
    if not normalized:
        return False
    for blocked in _BLOCKED_ACTION_KEYWORDS:
        if blocked in normalized:
            return False
    return any(normalized.startswith(prefix) for prefix in _READ_ONLY_TOOL_PREFIXES)


def ide_status(configured_url: str = "", token: str = "") -> Dict[str, Any]:
    """Report Android Studio profile status and live JetBrains MCP Server reachability."""
    profiles = discover_android_studio_profiles()
    endpoint = resolve_ide_endpoint(configured_url, token=token)
    if not endpoint:
        return {
            "ok": True,
            "ide_mcp_connected": False,
            "configured_url": configured_url,
            "profiles": profiles,
            "hint": (
                "Android Studio JetBrains MCP Server is not reachable on localhost. "
                "Install/enable the JetBrains MCP Server plugin in Android Studio "
                "(Settings -> Tools -> AI -> MCP Server) or set android_studio_mcp_url."
            ),
        }

    try:
        tools = IdeMcpClient(endpoint, token=token, timeout_s=3.0).list_tools()
        return {
            "ok": True,
            "ide_mcp_connected": True,
            "endpoint": endpoint,
            "tool_count": len(tools),
            "tools": [t.get("name") for t in tools if isinstance(t, dict)],
            "profiles": profiles,
        }
    except (urllib.error.URLError, OSError, ValueError, RuntimeError) as exc:
        return {
            "ok": False,
            "ide_mcp_connected": False,
            "endpoint": endpoint,
            "error": str(exc),
            "profiles": profiles,
        }


def ide_list_tools(configured_url: str = "", token: str = "") -> Dict[str, Any]:
    endpoint = resolve_ide_endpoint(configured_url, token=token)
    if not endpoint:
        return {
            "ok": False,
            "error": "Android Studio IDE MCP Server is not running or not configured.",
            "tools": [],
        }
    tools = IdeMcpClient(endpoint, token=token, timeout_s=4.0).list_tools()
    return {"ok": True, "endpoint": endpoint, "tools": tools}


def ide_call_tool(
    *,
    tool_name: str,
    arguments: Optional[Dict[str, Any]] = None,
    configured_url: str = "",
    token: str = "",
    allow_ide_actions: bool = False,
) -> Dict[str, Any]:
    if not is_tool_allowed(tool_name, allow_ide_actions):
        raise PermissionError(
            f"IDE tool '{tool_name}' is blocked while allow_ide_actions=False (read-only mode)."
        )
    endpoint = resolve_ide_endpoint(configured_url, token=token)
    if not endpoint:
        raise RuntimeError("Android Studio IDE MCP Server is not running or not configured.")

    raw_result = IdeMcpClient(endpoint, token=token, timeout_s=15.0).call_tool(
        tool_name, arguments or {}
    )
    sanitized = json.loads(redact_sensitive_text(json.dumps(raw_result, ensure_ascii=False)))
    return {
        "ok": True,
        "endpoint": endpoint,
        "tool": tool_name,
        "result": sanitized,
    }

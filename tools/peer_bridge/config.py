"""Local configuration, runtime state, and persistent inbox for Peer Bridge."""

from __future__ import annotations

import json
import os
import secrets
import socket
import threading
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

DEFAULT_PORT = 8766
_IO_LOCK = threading.Lock()


def get_bridge_dir() -> Path:
    """Return the local (non-repo) directory storing config, runtime, and inbox."""
    override = os.environ.get("MELODIFY_PEER_BRIDGE_DIR", "").strip()
    if override:
        return Path(override).expanduser().resolve()
    return (Path.home() / ".gemini" / "melodify_peer_bridge").resolve()


def get_brain_dir() -> Path:
    """Return the Antigravity brain root directory."""
    override = os.environ.get("MELODIFY_BRAIN_DIR", "").strip()
    if override:
        return Path(override).expanduser().resolve()
    return (Path.home() / ".gemini" / "antigravity" / "brain").resolve()


def default_workspace_root() -> str:
    """Infer the Melodify repo root from this module's location."""
    return str(Path(__file__).resolve().parents[2])


def _chmod_private(path: Path) -> None:
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def atomic_write_json(path: Path, payload: Dict[str, Any]) -> None:
    """Write JSON atomically to avoid partial reads across processes."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    tmp_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    _chmod_private(tmp_path)
    os.replace(tmp_path, path)
    _chmod_private(path)


@dataclass
class PeerEntry:
    """Connection info for a remote collaborator's bridge daemon."""

    url: str
    token: str
    description: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "PeerEntry":
        return cls(
            url=str(data.get("url", "")).rstrip("/"),
            token=str(data.get("token", "")),
            description=str(data.get("description", "")),
        )


@dataclass
class BridgeConfig:
    """Machine-local configuration for this PC's peer bridge."""

    node_name: str = field(default_factory=socket.gethostname)
    listen_host: str = "0.0.0.0"
    listen_port: int = DEFAULT_PORT
    auth_token: str = field(default_factory=lambda: secrets.token_urlsafe(24))
    workspace_root: str = field(default_factory=default_workspace_root)
    allowed_read_roots: List[str] = field(default_factory=list)
    agent_backend: str = "auto"  # "auto" | "conversation_service" | "inbox"
    default_model: str = "flash"
    pinned_project_id: str = ""
    android_studio_mcp_url: str = ""
    android_studio_mcp_token: str = ""
    android_sdk_root: str = ""
    allow_ide_actions: bool = False
    cli_access_mode: str = "full"  # "full" | "verify" | "read_only" | "disabled"
    allow_destructive_cli: bool = False
    auto_sync_reminders: bool = False
    sync_poll_interval_s: int = 45
    sync_dirty_cooldown_s: int = 300
    peers: Dict[str, PeerEntry] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.allowed_read_roots and self.workspace_root:
            self.allowed_read_roots = [self.workspace_root]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "node_name": self.node_name,
            "listen_host": self.listen_host,
            "listen_port": int(self.listen_port),
            "auth_token": self.auth_token,
            "workspace_root": self.workspace_root,
            "allowed_read_roots": list(self.allowed_read_roots),
            "agent_backend": self.agent_backend,
            "default_model": self.default_model,
            "pinned_project_id": self.pinned_project_id,
            "android_studio_mcp_url": self.android_studio_mcp_url,
            "android_studio_mcp_token": self.android_studio_mcp_token,
            "android_sdk_root": self.android_sdk_root,
            "allow_ide_actions": bool(self.allow_ide_actions),
            "cli_access_mode": self.cli_access_mode,
            "allow_destructive_cli": bool(self.allow_destructive_cli),
            "auto_sync_reminders": bool(self.auto_sync_reminders),
            "sync_poll_interval_s": int(self.sync_poll_interval_s),
            "sync_dirty_cooldown_s": int(self.sync_dirty_cooldown_s),
            "peers": {k: v.to_dict() for k, v in self.peers.items()},
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "BridgeConfig":
        raw_peers = data.get("peers") or {}
        peers = {
            str(name): PeerEntry.from_dict(entry)
            for name, entry in raw_peers.items()
            if isinstance(entry, dict)
        }
        return cls(
            node_name=str(data.get("node_name") or socket.gethostname()),
            listen_host=str(data.get("listen_host") or "0.0.0.0"),
            listen_port=int(data.get("listen_port") or DEFAULT_PORT),
            auth_token=str(data.get("auth_token") or secrets.token_urlsafe(24)),
            workspace_root=str(data.get("workspace_root") or default_workspace_root()),
            allowed_read_roots=[
                str(p) for p in (data.get("allowed_read_roots") or []) if str(p).strip()
            ],
            agent_backend=str(data.get("agent_backend") or "auto"),
            default_model=str(data.get("default_model") or "flash"),
            pinned_project_id=str(data.get("pinned_project_id") or "").strip(),
            android_studio_mcp_url=str(data.get("android_studio_mcp_url") or "").rstrip("/"),
            android_studio_mcp_token=str(data.get("android_studio_mcp_token") or ""),
            android_sdk_root=str(data.get("android_sdk_root") or ""),
            allow_ide_actions=bool(data.get("allow_ide_actions", False)),
            cli_access_mode=str(data.get("cli_access_mode") or "full"),
            allow_destructive_cli=bool(data.get("allow_destructive_cli", False)),
            auto_sync_reminders=bool(data.get("auto_sync_reminders", False)),
            sync_poll_interval_s=int(data.get("sync_poll_interval_s") or 45),
            sync_dirty_cooldown_s=int(data.get("sync_dirty_cooldown_s") or 300),
            peers=peers,
        )

    def resolve_peer(self, peer_name: str = "") -> tuple[str, PeerEntry]:
        """Resolve a configured peer by name, or default if exactly one peer exists."""
        if not self.peers:
            raise KeyError(
                "No peers configured. Run `python tools/peer_bridge/install.py` "
                "with your teammate's URL and token first."
            )
        target = (peer_name or "").strip()
        if target:
            if target in self.peers:
                return target, self.peers[target]
            lower_map = {k.lower(): (k, v) for k, v in self.peers.items()}
            if target.lower() in lower_map:
                return lower_map[target.lower()]
            available = ", ".join(sorted(self.peers.keys()))
            raise KeyError(f"Unknown peer '{target}'. Configured peers: {available}")
        if len(self.peers) == 1:
            name, entry = next(iter(self.peers.items()))
            return name, entry
        available = ", ".join(sorted(self.peers.keys()))
        raise KeyError(f"Multiple peers configured ({available}); specify `peer` explicitly.")


def config_path(bridge_dir: Optional[Path] = None) -> Path:
    return (bridge_dir or get_bridge_dir()) / "config.json"


def runtime_path(bridge_dir: Optional[Path] = None) -> Path:
    return (bridge_dir or get_bridge_dir()) / "runtime.json"


def inbox_path(bridge_dir: Optional[Path] = None) -> Path:
    return (bridge_dir or get_bridge_dir()) / "inbox.jsonl"


def sync_state_path(bridge_dir: Optional[Path] = None) -> Path:
    return (bridge_dir or get_bridge_dir()) / "sync_state.json"


def peer_sync_state_path(bridge_dir: Optional[Path] = None) -> Path:
    return (bridge_dir or get_bridge_dir()) / "peer_sync_state.json"


def handoff_path(bridge_dir: Optional[Path] = None) -> Path:
    return (bridge_dir or get_bridge_dir()) / "handoff.json"


def handoffs_log_path(bridge_dir: Optional[Path] = None) -> Path:
    return (bridge_dir or get_bridge_dir()) / "handoffs.jsonl"


def load_config(bridge_dir: Optional[Path] = None) -> BridgeConfig:
    path = config_path(bridge_dir)
    if not path.exists():
        return BridgeConfig()
    data = json.loads(path.read_text(encoding="utf-8"))
    return BridgeConfig.from_dict(data)


def save_config(cfg: BridgeConfig, bridge_dir: Optional[Path] = None) -> Path:
    path = config_path(bridge_dir)
    with _IO_LOCK:
        atomic_write_json(path, cfg.to_dict())
    return path


def load_runtime(bridge_dir: Optional[Path] = None) -> Dict[str, Any]:
    path = runtime_path(bridge_dir)
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def save_runtime_from_env(
    extra: Optional[Dict[str, Any]] = None,
    bridge_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    """Persist active Antigravity Language Server info if present in environment."""
    ls_address = os.environ.get("ANTIGRAVITY_LS_ADDRESS", "").strip()
    csrf_token = os.environ.get("ANTIGRAVITY_CSRF_TOKEN", "").strip()
    project_id = os.environ.get("ANTIGRAVITY_PROJECT_ID", "").strip()
    conversation_id = os.environ.get("ANTIGRAVITY_CONVERSATION_ID", "").strip()

    cfg = load_config(bridge_dir)
    pinned_pid = (cfg.pinned_project_id or "").strip()
    existing = load_runtime(bridge_dir)
    updated = dict(existing)
    if ls_address:
        updated["ls_address"] = ls_address
    if csrf_token:
        updated["csrf_token"] = csrf_token

    legacy_caller = bool(pinned_pid and project_id and project_id != pinned_pid)
    if pinned_pid and not updated.get("project_id"):
        updated["project_id"] = pinned_pid
    if not legacy_caller:
        if project_id:
            updated["project_id"] = project_id
        if conversation_id:
            updated["last_conversation_id"] = conversation_id
    if extra:
        for k, v in extra.items():
            if not v:
                continue
            if legacy_caller and k in ("last_conversation_id", "project_id"):
                continue
            updated[k] = v

    if updated:
        updated["updated_at"] = time.time()
        with _IO_LOCK:
            atomic_write_json(runtime_path(bridge_dir), updated)
    return updated


def _matches_recipient(item: Dict[str, Any], recipient: str) -> bool:
    """Return True when an inbox entry is addressed to ``recipient``."""
    target = (recipient or "").strip().lower()
    if not target or target in ("any", "*"):
        return True
    msg_to = str(item.get("to") or "all").strip().lower()
    if msg_to in ("", "all", "*"):
        return True
    return msg_to == target


def append_inbox_message(
    *,
    sender: str,
    subject: str,
    body: str,
    kind: str = "note",
    to: str = "all",
    metadata: Optional[Dict[str, Any]] = None,
    bridge_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    """Append a persistent message to the local inbox (deduping unread sync_reminders)."""
    to_norm = (to or "all").strip().lower()
    entry = {
        "id": uuid.uuid4().hex[:12],
        "timestamp": time.time(),
        "iso_time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "sender": sender,
        "to": to_norm,
        "kind": kind,
        "subject": subject,
        "body": body,
        "metadata": metadata or {},
        "read": False,
    }
    path = inbox_path(bridge_dir)
    with _IO_LOCK:
        path.parent.mkdir(parents=True, exist_ok=True)
        if kind == "sync_reminder" and path.exists():
            for line in reversed(path.read_text(encoding="utf-8").splitlines()):
                if not line.strip():
                    continue
                try:
                    existing = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if (
                    not existing.get("read")
                    and existing.get("kind") == kind
                    and existing.get("sender") == sender
                    and existing.get("subject") == subject
                    and str(existing.get("to") or "all").strip().lower() == to_norm
                ):
                    return existing
        with path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry) + "\n")
        _chmod_private(path)
    return entry


def read_inbox(
    *,
    unread_only: bool = True,
    limit: int = 50,
    recipient: str = "",
    bridge_dir: Optional[Path] = None,
) -> List[Dict[str, Any]]:
    path = inbox_path(bridge_dir)
    if not path.exists():
        return []
    with _IO_LOCK:
        lines = path.read_text(encoding="utf-8").splitlines()
    items: List[Dict[str, Any]] = []
    for line in lines:
        if not line.strip():
            continue
        try:
            item = json.loads(line)
        except json.JSONDecodeError:
            continue
        if unread_only and item.get("read"):
            continue
        if not _matches_recipient(item, recipient):
            continue
        items.append(item)
    if limit > 0:
        items = items[-limit:]
    return items


def ack_inbox(
    message_ids: Optional[List[str]] = None,
    recipient: str = "",
    bridge_dir: Optional[Path] = None,
) -> int:
    """Mark specific message IDs (or all matching unread messages if None) as read."""
    path = inbox_path(bridge_dir)
    if not path.exists():
        return 0
    target_set = set(message_ids) if message_ids else None
    updated_count = 0
    with _IO_LOCK:
        lines = path.read_text(encoding="utf-8").splitlines()
        new_lines: List[str] = []
        for line in lines:
            if not line.strip():
                continue
            try:
                item = json.loads(line)
            except json.JSONDecodeError:
                continue
            matches_id = target_set is None or item.get("id") in target_set
            if not item.get("read") and matches_id and _matches_recipient(item, recipient):
                item["read"] = True
                item["read_at"] = time.time()
                updated_count += 1
            new_lines.append(json.dumps(item))
        tmp_path = path.with_name(f".{path.name}.{os.getpid()}.tmp")
        tmp_path.write_text(("\n".join(new_lines) + "\n") if new_lines else "", encoding="utf-8")
        _chmod_private(tmp_path)
        os.replace(tmp_path, path)
        _chmod_private(path)
    return updated_count

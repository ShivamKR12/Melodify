"""Daily Model Quota Manager with Auto-Switch & Context Compression Support.

Handles:
- Per-model token quota tracking
- Automatic fallback to backup models on quota exhaustion
- Context window adaptation (different models have different limits)
- Context compression/summary generation for cross-model handoffs
- **Persistent session reuse** for Antigravity & OpenCode (single stable chat)

Usage:
    from quota_manager import QuotaManager, get_backup_chain

    manager = QuotaManager()
    manager.record_tokens("flash", 1000)
    if manager.get_remaining("flash") < 0:
        model = get_backup_chain("flash")  # "deepseek", "claude"
        manager.set_active_model(model)
"""

from __future__ import annotations

import json
import os
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional


QUOTA_DB = Path("~/.local/share/melodify_peer_bridge/quota.db").expanduser()
SESSION_DB = Path("~/.local/share/melodify_peer_bridge/sessions.db").expanduser()


@dataclass
class ModelInfo:
    """Context window information for a model."""
    name: str
    input_tokens: int  # Max context input
    output_tokens: int  # Max context output
    quota_per_day: int  # Free tier default (actual quota from config)
    tier: str  # "free", "pro", "enterprise"


@dataclass
class UsageRecord:
    """Single usage record."""
    model: str
    tokens_used: int
    timestamp: datetime


@dataclass
class QuotaState:
    """Current quota state for a model."""
    model: str
    remaining: int
    total_used_today: int
    next_reset: datetime
    active: bool = True


@dataclass
class PersistentSession:
    """Persistent session for a client (antigravity/opencode)."""
    client: str
    session_id: str
    conversation_id: str = ""  # Antigravity conversation ID
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    last_used: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    model: str = ""
    is_active: bool = True


# Pre-provided model context windows (approximate)
MODELS: Dict[str, ModelInfo] = {
    "flash": ModelInfo("flash", 128000, 4096, 200000, "free"),
    "deepseek": ModelInfo("deepseek", 128000, 8192, 300000, "free"),
    "claude": ModelInfo("claude", 200000, 8192, 500000, "free"),
    "gpt4": ModelInfo("gpt4", 128000, 4096, 600000, "enterprise"),
}


FALLBACK_CHAINS: Dict[str, List[str]] = {
    "flash": ["deepseek", "claude", "gpt4"],
    "deepseek": ["claude", "gpt4", "flash"],
    "claude": ["deepseek", "gpt4", "flash"],
    "gpt4": ["claude", "deepseek", "flash"],
}


def _resolve_db_paths(quota_dir: Path | str | None) -> tuple[Path, Path]:
    """Resolve quota and session SQLite paths, isolating per directory when provided."""
    if quota_dir is None:
        return QUOTA_DB, SESSION_DB
    target = Path(quota_dir).expanduser()
    if target.suffix.lower() == ".db":
        return target, target.with_name("sessions.db")
    return target / "quota.db", target / "sessions.db"


def _init_db(db_path: Path = QUOTA_DB):
    """Initialize quota SQLite database."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS quota_usage (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            model TEXT NOT NULL,
            tokens_used INTEGER NOT NULL,
            timestamp TEXT NOT NULL
        )
    """)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_model_date ON quota_usage(model, DATE(timestamp))")
    conn.commit()
    return conn


def _init_session_db(db_path: Path = SESSION_DB):
    """Initialize session persistence and rolling bridge history database."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS persistent_sessions (
            client TEXT PRIMARY KEY,
            session_id TEXT NOT NULL,
            conversation_id TEXT DEFAULT '',
            model TEXT DEFAULT '',
            created_at TEXT NOT NULL,
            last_used TEXT NOT NULL,
            is_active INTEGER DEFAULT 1
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS bridge_turns (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            client TEXT NOT NULL,
            conversation_id TEXT DEFAULT '',
            prompt_summary TEXT NOT NULL,
            reply_summary TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
    """)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_bridge_turns_client ON bridge_turns(client, id)")
    conn.commit()
    return conn


class QuotaManager:
    """Track per-model daily token quotas, persistent sessions, and rolling bridge history."""

    def __init__(self, quota_dir: Path | str | None = None):
        self.db_path, self.session_db_path = _resolve_db_paths(quota_dir)
        self.conn = _init_db(self.db_path)
        self.session_conn = _init_session_db(self.session_db_path)
        self._active_model: Optional[str] = None

    def close(self) -> None:
        """Close SQLite connections cleanly."""
        for attr in ("conn", "session_conn"):
            conn = getattr(self, attr, None)
            if conn is not None:
                try:
                    conn.close()
                except sqlite3.Error:
                    pass
                setattr(self, attr, None)

    def __enter__(self) -> "QuotaManager":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

    def _get_model_info(self, model: str) -> ModelInfo:
        """Get model info (fallback to defaults)."""
        return MODELS.get(model, ModelInfo(model, 8192, 2048, 50000, "free"))

    def _check_reset(self, model: str) -> int:
        """Check if quota reset is needed and return today's used tokens."""
        today = datetime.now(timezone.utc).date()
        cursor = self.conn.execute(
            """SELECT SUM(tokens_used) FROM quota_usage
               WHERE model = ? AND DATE(timestamp) = ?""",
            (model, str(today))
        )
        row = cursor.fetchone()
        return row[0] or 0

    def record_tokens(self, model: str, tokens: int) -> None:
        """Record token usage for a model."""
        today = datetime.now(timezone.utc)
        self.conn.execute(
            """INSERT INTO quota_usage (model, tokens_used, timestamp)
               VALUES (?, ?, ?)""",
            (model, tokens, today.isoformat())
        )
        self.conn.commit()

    def get_remaining(self, model: str) -> int:
        """Get remaining tokens for a model today."""
        model_info = self._get_model_info(model)
        used = self._check_reset(model)
        return max(0, model_info.quota_per_day - used)

    def set_active_model(self, model: str) -> None:
        """Set the active model for the current session."""
        self._active_model = model

    def get_active_model(self) -> str:
        """Get current active model (or fallback)."""
        if self._active_model:
            if self.get_remaining(self._active_model) > 0:
                return self._active_model
        # Fallback to first available with quota
        model_info = self._get_model_info(self._active_model or "flash")
        for backup in FALLBACK_CHAINS.get(self._active_model or "flash", [model_info.name]):
            if self.get_remaining(backup) > 0:
                return backup
        return model_info.name

    def get_state(self) -> Dict[str, QuotaState]:
        """Get quota state for all models."""
        return {
            model: QuotaState(
                model=model,
                remaining=self.get_remaining(model),
                total_used_today=self._check_reset(model),
                next_reset=datetime.now(timezone.utc).date()
            )
            for model in MODELS.keys()
        }

    # ──────────────────────────────────────────────────────────────────
    # Persistent Session Management (single stable chat per client)
    # ──────────────────────────────────────────────────────────────────

    def get_persistent_session(self, client: str) -> Optional[PersistentSession]:
        """Get persistent session for a client (antigravity/opencode)."""
        cursor = self.session_conn.execute(
            """SELECT client, session_id, conversation_id, model, created_at, last_used, is_active
               FROM persistent_sessions WHERE client = ? AND is_active = 1""",
            (client.lower(),)
        )
        row = cursor.fetchone()
        if row:
            return PersistentSession(
                client=row[0],
                session_id=row[1],
                conversation_id=row[2],
                model=row[3],
                created_at=datetime.fromisoformat(row[4]),
                last_used=datetime.fromisoformat(row[5]),
                is_active=bool(row[6])
            )
        return None

    def set_persistent_session(
        self,
        client: str,
        session_id: str = "",
        conversation_id: str = "",
        model: str = ""
    ) -> PersistentSession:
        """Create or update persistent session for a client."""
        now = datetime.now(timezone.utc).isoformat()
        existing = self.get_persistent_session(client)

        if existing:
            # Update existing
            self.session_conn.execute(
                """UPDATE persistent_sessions
                   SET session_id = COALESCE(?, session_id),
                       conversation_id = COALESCE(?, conversation_id),
                       model = COALESCE(?, model),
                       last_used = ?,
                       is_active = 1
                   WHERE client = ?""",
                (session_id or existing.session_id,
                 conversation_id or existing.conversation_id,
                 model or existing.model,
                 now,
                 client.lower())
            )
        else:
            # Create or reactivate inactive row cleanly
            self.session_conn.execute(
                """INSERT INTO persistent_sessions
                   (client, session_id, conversation_id, model, created_at, last_used, is_active)
                   VALUES (?, ?, ?, ?, ?, ?, 1)
                   ON CONFLICT(client) DO UPDATE SET
                       session_id = CASE WHEN excluded.session_id != '' THEN excluded.session_id ELSE persistent_sessions.session_id END,
                       conversation_id = CASE WHEN excluded.conversation_id != '' THEN excluded.conversation_id ELSE persistent_sessions.conversation_id END,
                       model = CASE WHEN excluded.model != '' THEN excluded.model ELSE persistent_sessions.model END,
                       last_used = excluded.last_used,
                       is_active = 1""",
                (client.lower(),
                 session_id or "",
                 conversation_id or "",
                 model or "",
                 now, now)
            )
        self.session_conn.commit()
        return self.get_persistent_session(client)

    def get_or_create_session(self, client: str, model: str = "") -> PersistentSession:
        """Get existing session or create new one for a client."""
        session = self.get_persistent_session(client)
        if session:
            # Update last_used
            self.session_conn.execute(
                "UPDATE persistent_sessions SET last_used = ? WHERE client = ?",
                (datetime.now(timezone.utc).isoformat(), client.lower())
            )
            self.session_conn.commit()
            return session

        # Create new session (leave model empty unless explicitly set so caller can infer provider/model)
        return self.set_persistent_session(
            client=client,
            session_id="",
            conversation_id="",
            model=model or "",
        )

    def clear_persistent_session(self, client: str) -> bool:
        """Deactivate (but preserve) a client's persistent session."""
        cursor = self.session_conn.execute(
            "UPDATE persistent_sessions SET is_active = 0 WHERE client = ?",
            (client.lower(),)
        )
        self.session_conn.commit()
        return cursor.rowcount > 0

    def record_bridge_turn(
        self,
        client: str,
        prompt: str,
        reply: str,
        conversation_id: str = "",
        max_keep: int = 12,
    ) -> None:
        """Store a compact turn summary so new Antigravity peer chats retain prior context."""
        key = client.lower().strip()
        if not key or not (prompt.strip() or reply.strip()):
            return
        now = datetime.now(timezone.utc).isoformat()
        self.session_conn.execute(
            """INSERT INTO bridge_turns (client, conversation_id, prompt_summary, reply_summary, created_at)
               VALUES (?, ?, ?, ?, ?)""",
            (key, conversation_id or "", prompt.strip()[:600], reply.strip()[:1000], now),
        )
        if max_keep > 0:
            self.session_conn.execute(
                """DELETE FROM bridge_turns
                   WHERE client = ? AND id NOT IN (
                       SELECT id FROM bridge_turns WHERE client = ? ORDER BY id DESC LIMIT ?
                   )""",
                (key, key, int(max_keep)),
            )
        self.session_conn.commit()

    def get_recent_bridge_turns(self, client: str, limit: int = 5) -> List[Dict[str, str]]:
        """Return recent bridge Q&A turns in chronological order for context injection."""
        key = client.lower().strip()
        if not key or limit <= 0:
            return []
        rows = self.session_conn.execute(
            """SELECT conversation_id, prompt_summary, reply_summary, created_at
               FROM bridge_turns WHERE client = ? ORDER BY id DESC LIMIT ?""",
            (key, int(limit)),
        ).fetchall()
        return [
            {
                "conversation_id": str(r[0] or ""),
                "prompt": str(r[1] or ""),
                "reply": str(r[2] or ""),
                "created_at": str(r[3] or ""),
            }
            for r in reversed(rows)
        ]


def get_backup_chain(primary: str) -> List[str]:
    """Get ordered fallback chain for a model."""
    return FALLBACK_CHAINS.get(primary, [])


def summarize_for_model(
    current_context: str,
    source_model: ModelInfo,
    target_model: ModelInfo,
    compression_ratio: float = 0.25
) -> str:
    """
    Summarize context for a model with smaller context window.

    Args:
        current_context: Full context string
        source_model: Current model's context width
        target_model: Target model's context width
        compression_ratio: Ratio of text to keep

    Returns:
        Compressed context string
    """
    if source_model.input_tokens >= target_model.input_tokens:
        return current_context

    chars_to_keep = int(len(current_context) * compression_ratio)
    if chars_to_keep < 250:  # Minimum context size for usability
        chars_to_keep = 250
    return current_context[:chars_to_keep] + "\n\n[... context compressed for smaller model ...]"


if __name__ == "__main__":
    # Demo
    manager = QuotaManager()
    print("Quota State:")
    for model, state in manager.get_state().items():
        print(f"  {model}: {state.remaining} / {state.total_used_today} tokens")
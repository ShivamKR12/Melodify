# Research & Plan — Bidirectional Peer Agent Bridge (Phase 1) (2026-12-01)

## Research (verified locally)

- `AGENTS.md` / `GEMINI.md`: `Melodify/` is the Kivy/KivyMD mobile app; dev collaboration tooling must not be bundled into the app runtime or modify `main.py` / `services/`.
- `.gitignore` excludes `.agents/` and `.env*` / `*token*`, so shared team tooling must live in a tracked directory such as `tools/peer_bridge/`, while machine-local credentials, Tailscale URLs, and session tokens must live outside the repo under `~/.gemini/melodify_peer_bridge/`.
- Antigravity `ConversationService` (`http://$ANTIGRAVITY_LS_ADDRESS/product.v1.ConversationService/{CreateConversation,GetConversation,ListConversations}` with `x-antigravity-csrf-token`) was verified returning HTTP 200 locally (`localhost:55148`).
- `GetConversation` returns metadata/state (`id`, `metadata`, `annotations`, `state.runState`), while the model's final text lives in `~/.gemini/antigravity/brain/<conversationId>/.system_generated/logs/transcript_full.jsonl` (or `transcript.jsonl`) on `PLANNER_RESPONSE` entries with `status == "DONE"`.
- Antigravity plugins under `~/.gemini/config/plugins/<name>/` support `plugin.json`, `mcp_config.json` (Stdio JSON-RPC 2.0 over newline-delimited stdin/stdout), `hooks.json` (`SessionStart` returning `{"injectSteps": [...]}`), `skills/<name>/SKILL.md`, and `rules/AGENTS.md`.
- `services/telemetry_http.py` already uses port `8765`, so the peer bridge daemon defaults to `8766`.

## Design: Symmetric Two-Way Peer Bridge (Phase 1)

Both Dhruv's PC and Shivam's PC run the exact same code and plugin from `tools/peer_bridge/`:

1. **Config & Local State (`tools/peer_bridge/config.py`)**
   - Stores machine-local config at `~/.gemini/melodify_peer_bridge/config.json` (`node_name`, `listen_host`, `listen_port=8766`, `auth_token`, `peers`, `workspace_root`, `allowed_read_roots`, `agent_backend`).
   - Stores local session info (`ls_address`, `csrf_token`, `project_id`, `conversation_id`) in `~/.gemini/melodify_peer_bridge/runtime.json` (never exposed over HTTP).
   - Stores offline/async peer messages in `~/.gemini/melodify_peer_bridge/inbox.jsonl`.

2. **Security & Guardrails (`tools/peer_bridge/security.py`)**
   - Mandatory Bearer token authentication (`hmac.compare_digest`) on all `/v1/*` endpoints.
   - Read-only prompt framing for incoming `ask_peer` requests (wraps sender node, branch, commit SHA, and explicit read-only instructions).
   - Strict read path allowlist + secret/credential blocklist (`.env*`, `cookies*`, `*.keystore`, `*.jks`, `*token*`, `*secret*`, `*.db*`, `.git/config`) and output redaction.

3. **Antigravity Runner (`tools/peer_bridge/antigravity_runner.py`)**
   - Uses local `ConversationService` (`CreateConversation` tagged `["peer-bridge", "from-<sender>"]`, polling `GetConversation` until `RUN_STATE_IDLE`) and extracts the final `PLANNER_RESPONSE` from `transcript_full.jsonl` / `transcript.jsonl`.
   - Falls back cleanly to queueing the request in `inbox.jsonl` when `runtime.json` is missing or the Language Server is offline.
   - Collects safe workspace metadata (`git` branch, `HEAD` SHA, dirty file count, attached `adb` device IDs).

4. **Bidirectional HTTP Daemon (`tools/peer_bridge/peer_daemon.py`)**
   - Pure Python stdlib `ThreadingHTTPServer` listening on `listen_host:listen_port` (default `0.0.0.0:8766` when paired over Tailscale, or `127.0.0.1:8766` for local testing).
   - Endpoints: `GET /health`, `GET /v1/status`, `POST /v1/ask`, `POST /v1/message`, `GET /v1/inbox`, `POST /v1/inbox/ack`, `POST /v1/read_file`.

5. **Stdio MCP Server (`tools/peer_bridge/mcp_stdio.py`)**
   - Pure Python stdlib JSON-RPC 2.0 MCP server exposing:
     `list_peers`, `peer_status`, `ask_peer_agent`, `send_peer_note`, `read_local_inbox`, `read_peer_file`.

6. **Session Hook & Plugin Installer (`tools/peer_bridge/session_hook.py`, `tools/peer_bridge/install.py`)**
   - `SessionStart` hook refreshes `runtime.json`, ensures `peer_daemon.py` is running detached, and surfaces unread peer inbox messages at session start.
   - `install.py` configures `~/.gemini/melodify_peer_bridge/config.json` and writes the Antigravity plugin bundle to `~/.gemini/config/plugins/melodify-peer-bridge/` without touching `~/.gemini/config/config.json`.

## Verification Plan

- **Unit & Integration (`tools/peer_bridge/tests/test_peer_bridge.py`):**
  - Auth rejection/acceptance, secret redaction, path traversal & secret file blocking.
  - Full two-way (`node_a <-> node_b`) round-trip over real localhost HTTP sockets with mock `ConversationService` + real transcript JSONL files + inbox fallback.
  - Real `mcp_stdio.py` subprocess JSON-RPC 2.0 handshake and tool calls.
  - Real `session_hook.py` `SessionStart` stdin/stdout contract.
- **Plugin Discovery Check:** Verify `melodify-peer-bridge` appears in `LanguageServerService/GetAllPlugins`.

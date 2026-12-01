# Research & Plan — Local Antigravity <-> OpenCode Sync, Anti-Collision & Handoff Recovery (2026-12-02)

## 1. Research
- **Current state:** Both Antigravity (`melodify-peer-bridge`) and OpenCode (`melodify-peer-bridge-opencode`, connected inside `C:\Users\Shivam\Desktop\Melodify`) share `tools/peer_bridge/mcp_stdio.py` and `~/.gemini/melodify_peer_bridge/` (`config.json`, `runtime.json`, `inbox.jsonl`, daemon on `127.0.0.1:8766`).
- **Observed gaps:**
  1. `mcp_stdio.py` and `peer_daemon.py` only support *remote* peer PCs (`cfg.peers`, e.g. `dhruv-pc`), with no local Antigravity <-> OpenCode routing or Q&A.
  2. `inbox.jsonl` has no `to` field, so whichever local agent reads/acks messages consumes messages meant for the other.
  3. Concurrent editing in `C:\Users\Shivam\Desktop\Melodify` has no workspace/file claim locks (`shivam/consolidated-device-pass` had simultaneous edits across sessions).
  4. Context recovery across 5-hour quota cutoffs relies on manual 17 MB exports (`docs/handoff/`) rather than live incremental handoffs + live OpenCode (`~/.local/share/opencode/opencode.db` `session_v2`/`session_message`) and Antigravity (`~/.gemini/antigravity/brain/<cid>/`) state inspection.
- **Verified local hooks/APIs:**
  - OpenCode CLI (`opencode.CMD` via `shutil.which("opencode")`) supports `opencode api session.list`, `opencode session export <id>`, `opencode run --format json`.
  - OpenCode SQLite (`~/.local/share/opencode/opencode.db`) stores `session_v2` and `session_message` readable safely with `mode=ro` in <50 ms.
  - Antigravity `ANTIGRAVITY_LS_ADDRESS` (`localhost:56513`), `ANTIGRAVITY_CSRF_TOKEN`, and `ANTIGRAVITY_CONVERSATION_ID` work with `antigravity_runner.ask_local_agent()` once synced to `runtime.json`.

## 2. Plan
1. **`tools/peer_bridge/config.py`**:
   - Add `sync_state_path`, `handoff_path`, `handoffs_log_path`.
   - Add `to: str = "all"` targeting to `append_inbox_message` and `recipient` filtering to `read_inbox` and `ack_inbox` (backward-compatible with legacy entries where `to` is missing/empty).
2. **`tools/peer_bridge/local_sync.py`** (new module):
   - Workspace/file lease claims (`claim_workspace`, `release_workspace`, `list_active_claims`) with TTL expiration, exact/glob/prefix overlap detection across `antigravity` vs `opencode`, `mode="exclusive"|"shared"`, and explicit `force` takeover.
   - Structured handoff checkpoints (`publish_handoff`, `get_latest_handoff`) stored atomically in `handoff.json` + `handoffs.jsonl`, capturing branch, commit SHA, dirty files, summary, in-progress work, next steps, verification tiers, owned files, and optional lock release/transfer + inbox notification.
   - Live cross-tool context readers (`get_antigravity_context`, `get_opencode_context`, `get_sync_status`) with secret redaction via `redact_sensitive_text()`.
   - Live local peer query (`ask_local_opencode` via `opencode run --format json`, defaulting to `--archived` read-only query or forked session so active user chats aren't mutated; `ask_local_peer` routing between `antigravity` and `opencode` with inbox fallback).
3. **`tools/peer_bridge/peer_daemon.py` & `mcp_stdio.py`**:
   - Add `/v1/sync/status`, `/v1/sync/claim`, `/v1/sync/release`, `/v1/sync/handoff`, `/v1/local/message`, `/v1/local/ask`.
   - Expose MCP tools: `sync_status`, `claim_workspace`, `release_workspace`, `publish_handoff`, `send_local_note`, `ask_local_peer`, plus target-aware `read_local_inbox`.
4. **`tools/peer_bridge/session_hook.py` & `install.py` & docs**:
   - Update `session_hook.py` to surface active claims, latest handoff, and recipient-filtered unread messages on `SessionStart`.
   - Update `install.py` plugin skill/rules and re-install the local bundle.
   - Append concise dual-agent sync rules to `AGENTS.md` (preserving existing uncommitted WIP) and add `.opencode/commands/sync.md`.
5. **Verification (`tools/peer_bridge/tests/test_peer_bridge.py` + `tests/run_all_tests.py`)**:
   - Unit + integration tests for claims, conflicts, expiry, handoffs, targeted inbox, SQLite OpenCode context reading, MCP tools, and HTTP endpoints.
   - Re-verify `sync_status`, `claim_workspace`, `send_local_note` live between local Antigravity and the running OpenCode environment.
   - Restart local `peer_daemon.py` so the updated HTTP routes are active on `127.0.0.1:8766`.

## 3. Risks & Rollback
- All coordination state lives in `~/.gemini/melodify_peer_bridge/` (outside git) so git branches/worktrees stay clean.
- OpenCode `opencode.db` is opened strictly `mode=ro` with a 2 s timeout and fallback if locked/missing.
- Uncommitted WIP on `shivam/consolidated-device-pass` in `app_core/`, `GEMINI.md`, etc. is untouched.
- Rollback: `git checkout -- tools/peer_bridge/` and remove new files.

## 4. Verification Status (2026-12-02)
- **Unit & Integration (`tools/peer_bridge/tests/test_peer_bridge.py -v`) — Verified (`12/12 OK`):** Covers targeted `to` inbox routing, workspace claim overlap/conflict/release/handoff, OpenCode SQLite context inspection with secret redaction, `ProxyHandler({})` bypass, `ask_local_opencode` `.exe`/model-spec resolution + `ask_local_peer` alias filtering, HTTP daemon sync routes, and `mcp_stdio.py` subprocess round-trips.
- **Naming & Build Config (`tests/test_naming.py`) — Verified (`ALL MELODIFY NAMING TESTS PASSED`).**
- **Full Headless Battery (`tests/run_all_tests.py`) — `26/30 PASSED`:** `test_comprehensive_audit.py`, `test_ui_interaction_regressions.py`, `test_mini_player_startup_and_swipe_dismiss.py`, `test_app_coordinators.py`, `test_engineering_review_fixes.py`, `test_naming.py`, etc. all passed. Four pre-existing suites failed only on this host's HTTP/TLS proxy environment (`test_audio_dsp_pipeline.py`, `test_youtube_extraction_resilience.py`, `test_activity_telemetry.py` hit `HTTP 400` on `127.0.0.1` loopback via system proxy; `test_multi_source_providers.py` hit `SSL: CERTIFICATE_VERIFY_FAILED` on live YouTube search).
- **Live Same-PC Runtime Verification:**
  - `opencode reload` + `opencode mcp list` -> `melodify-peer-bridge-opencode connected`; OpenCode's persistent MCP server keeps `peer_daemon.py` running on `0.0.0.0:8766`.
  - Live `ask_local_peer(sender="local:antigravity", target="opencode")` completed via `opencode.exe run --auto` and verified OpenCode called `sync_status()` to read Antigravity's live claim and targeted inbox note.
  - Physical APK / cross-PC `dhruv-pc` live test: not re-run in this session.

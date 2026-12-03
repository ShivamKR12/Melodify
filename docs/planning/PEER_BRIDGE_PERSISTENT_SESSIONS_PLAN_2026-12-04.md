# Plan: persistent sessions for MCP "connect" (2026-12-04)

## Problem

Every `ask_peer_agent` / MCP connect produced a brand-new chat, so follow-ups had no
context or history. User asked for one persistent chat instead.

## Research findings (evidence)

- `tools/peer_bridge/antigravity_runner.py:254` calls
  `product.v1.ConversationService/CreateConversation` on every peer query. That RPC
  always creates a new Antigravity conversation; only `CreateConversation` accepts a
  prompt (see `~/.gemini/antigravity/builtin/skills/conversations/SKILL.md:50-90`).
- Documented ConversationService methods: `CreateConversation`, `ListConversations`,
  `GetConversation`, `UpdateConversation`, `DeleteConversation`. No append/send method.
- Probed 13 plausible append RPCs (`SendMessage`, `AddMessage`, `PostMessage`,
  `SubmitMessage`, `CreateMessage`, `SendUserMessage`, `SendPrompt`, `AddPrompt`,
  `ContinueConversation`, `ResumeConversation`, `AppendMessage`, `CreateTurn`,
  `SendConversationMessage`) against the live LS with an empty payload: **all 404**.
  A literal "append to the same Antigravity conversation" is therefore not possible
  through the supported API.
- OpenCode MCP connections do not create sessions. A new OpenCode chat appears only
  when a client calls `POST /api/session` (or ACP `session/new`). OpenCode supports
  reuse via `POST /api/session/{sessionID}/prompt` and ACP `session/load`/`session/resume`.
- Working tree already has uncommitted edits (as of 12:21 AM) adding rolling
  per-sender history (`threads/<sender>.jsonl`, last 6 turns) plus auto-archive of
  the transient conversation. Do not overwrite those edits.

## Design

### 1. Persistent OpenCode session (feasible, implement)

Add `tools/peer_bridge/opencode_session.py`:

- Resolve service URL from `OPENCODE_SERVER` / `OPENCODE_BASE_URL` env, else
  `http://127.0.0.1:28894` (matches `opencode service status`), with override param.
- Pin one session ID in `~/.gemini/melodify_peer_bridge/opencode_session.json`
  (atomic write, under bridge dir).
- `get_or_create_session()`: verify pinned ID with `GET /api/session/{id}`; reuse if
  200, otherwise create with `POST /api/session` and persist the new ID.
- `prompt_pinned_session(text)`: `POST /api/session/{id}/prompt` on the pinned ID.
- `reset_pinned_session()`: clear the pin (next call creates a fresh session).
- Expose as MCP tools `opencode_chat` / `opencode_session_status` in `mcp_core.TOOLS`,
  so MCP clients can send every follow-up into one chat instead of calling
  `session/new` each time. Document that ACP clients should use `session/load`.

### 2. One logical Antigravity thread (closest feasible approximation)

Keep the in-progress rolling-history work and harden it:

- Stable title/tags for all transient chats of a sender: `[Peer: <sender>]` with
  tag `peer-thread-<sender>` so they appear as one searchable thread.
- Persist a per-sender thread anchor (`threads/<sender>.json`) with the first
  conversation ID, last conversation ID, turn count, and last update time.
- Build follow-up prompts from the anchored thread history (last 6 turns is the
  current setting; make the limit configurable with a default of 6).
- Keep auto-archive of transient conversations (`UpdateConversation` with
  `annotations.archived: true`) so only the anchor stays visible.
- Add tests for anchor persistence, history framing, and archiving.

Explicitly document that literal single-conversation reuse is blocked by the LS API;
this gives one continuous, searchable history with context but still opens a new tab
per query.

## Verification

- Unit: extend `tools/peer_bridge/tests/test_peer_bridge.py` with mocked HTTP for the
  new session helper and anchor/thread tests. Run the existing peer bridge test file.
- Integration: `opencode api get /api/session`, then `opencode_chat` twice and confirm
  the same `sessionID` is used both times.
- Not verifiable here: peer PC reachability (both Tailscale and LAN timed out during
  this session) and real Antigravity UI behavior — needs a device/pass with Shivam.

## Risks

- Another agent is editing `tools/peer_bridge/*` concurrently. Re-check mtimes before
  editing; use targeted edits only; never replace those files wholesale.
- New MCP tool names must stay unique after normalization.
- No changes to `main.py` or app code (out of scope).

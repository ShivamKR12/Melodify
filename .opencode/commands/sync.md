---
description: Sync state, check workspace locks, recover context, or publish handoff between OpenCode and Antigravity
subagent: false
---

Target / notes: $ARGUMENTS

Coordinate cleanly with Antigravity using the `melodify-peer-bridge-opencode` MCP tools:

1. Call `sync_status()` and `read_local_inbox(unread_only=True, mark_read=True)`.
2. Summarize:
   - Current git branch, `HEAD`, and dirty files (matching which belong to OpenCode vs Antigravity).
   - Active workspace claims (`active_claims`) and any conflicts.
   - Latest handoff checkpoint (`latest_handoff`) and latest Antigravity conversation context.
3. If `$ARGUMENTS` asks to start work on files, call `claim_workspace(task=..., files=[...])` first.
4. If `$ARGUMENTS` asks to hand off or pause, call `publish_handoff(...)` with summary, in-progress state, next steps, owned files, and verification status, then release locks.

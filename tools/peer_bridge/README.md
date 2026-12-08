# Melodify Bidirectional Peer Bridge (Phase 1)

Connects your Antigravity agent and Shivam's Antigravity agent **both ways** over Tailscale (or LAN) using pure Python stdlib + Antigravity's native MCP plugin & `ConversationService`.

## Architecture

- **Plugin (`melodify-peer-bridge`)**: Installed locally to `~/.gemini/config/plugins/melodify-peer-bridge/`.
- **Stdio MCP Server (`mcp_stdio.py`)**: Gives each Antigravity agent tools:
  - `list_peers`
  - `peer_status`
  - `ask_peer_agent`
  - `send_peer_note`
  - `read_local_inbox`
  - `read_peer_file`
- **Peer HTTP Daemon (`peer_daemon.py`)**: Runs on port `8766`, authenticates incoming peer calls via Bearer token, routes `ask_peer_agent` into the local Antigravity `ConversationService` (read-only framed prompt) or falls back to `inbox.jsonl` if Antigravity isn't open.
- **Session Hook (`session_hook.py`)**: On `SessionStart`, refreshes local `runtime.json`, ensures `peer_daemon.py` is running in the background, and alerts the agent if unread peer notes are waiting.

## Setup (Both Dhruv's PC and Shivam's PC)

### 1. Connect both PCs on Tailscale
Install Tailscale on both PCs and sign in (or share one node via Tailscale Node Sharing). Note each PC's `100.x.y.z` Tailscale IP (`tailscale ip -4`).

### 2. Initialize each PC (run once on each PC)
On **Dhruv's PC**:
```powershell
python tools/peer_bridge/install.py --node-name dhruv-pc --show-pairing
```

On **Shivam's PC** (after `git pull` — optionally allow his local reference dirs read-only):
```powershell
python tools/peer_bridge/install.py --node-name shivam-pc --allow-read-root "D:\SimpMusic" --allow-read-root "C:\Users\Shivam\.gemini\antigravity\brain\3fa220f8-2d51-4ed4-9907-ad9bbebdaeb5" --show-pairing
```

### 3. Exchange pairing commands privately (WhatsApp / Discord DM — never commit tokens!)
- On **Dhruv's PC**, run the pairing command Shivam shared:
  ```powershell
  python tools/peer_bridge/install.py --peer-name shivam --peer-url "http://<SHIVAM_TAILSCALE_IP>:8766" --peer-token "<SHIVAM_TOKEN>"
  ```
- On **Shivam's PC**, run the pairing command Dhruv shared:
  ```powershell
  python tools/peer_bridge/install.py --peer-name dhruv --peer-url "http://<DHRUV_TAILSCALE_IP>:8766" --peer-token "<DHRUV_TOKEN>"
  ```

### 4. One-Click Network, Firewall & 5-Agent Connect (No repeated Admin PowerShell)
Double-click **`tools/peer_bridge/OneClick_Connect_PeerBridge.bat`** on Windows (or run **`tools/peer_bridge/OneClick_Connect_PeerBridge.sh`** on Linux/macOS), or run:
```powershell
python tools/peer_bridge/network_setup.py --one-click
```
- **Idempotent firewall setup:** Checks without elevation whether TCP `8766`, `python.exe`, and `pythonw.exe` are allowed across `Domain`, `Private`, and `Public` profiles (covering both home/office Wi-Fi and Tailscale). Only triggers a single UAC prompt (`RunAs` / `sudo`) if any rule is missing — subsequent runs make zero prompts.
- **Automatic One-Way Relay Fallback (`/v1/relay/pull`):** Even if one PC is temporarily behind a restrictive firewall (hotel Wi-Fi / unconfigured inbound `8766`), notes and `sync_reminder` updates queue safely on the reachable PC and are pulled automatically every 45s over outbound polling.
- **MCP Diagnostics Tool:** Call `peer_network_status` (locally or `peer="..."`) from Antigravity, OpenCode, or Android Studio to inspect Tailscale/LAN IPs, firewall rules, and peer health without triggering UAC.

### 5. Enable the plugin & start a new Antigravity session
- Open Antigravity Customizations and verify **Melodify Peer Bridge** (`melodify-peer-bridge`) is enabled.
- Start a new conversation on both PCs (`SessionStart` automatically starts `peer_daemon.py` on port `8766` and registers the local Antigravity Language Server).
- Test from either PC:
  - *"Call `peer_status` to check our teammate's branch and status."*
  - *"Use `ask_peer_agent` to ask Shivam's agent what changed in `D:\SimpMusic` / his latest device findings."*
  - *"Use `send_peer_note` to leave a handoff note for Dhruv's agent."*

## Two local agents (OpenCode + Antigravity) on one PC

Both agents use the **same** machine-level daemon on port `8766`; only one daemon
runs. They are distinguished by an origin tag so the peer can never confuse a call
from one agent with the other:

- Antigravity plugin → `MELODIFY_PEER_BRIDGE_CLIENT=antigravity` (set in its
  `mcp_config.json` by `install.py`).
- OpenCode MCP server → `MELODIFY_PEER_BRIDGE_CLIENT=opencode`:

```powershell
opencode mcp add melodify-peer-bridge-opencode --global `
  --env MELODIFY_PEER_BRIDGE_CLIENT=opencode `
  --env 'MELODIFY_BRAIN_DIR=C:\Users\Shivam\.gemini\antigravity\brain' `
  -- python 'C:\Users\Shivam\Desktop\Melodify\tools\peer_bridge\mcp_stdio.py'
```

Verify with `opencode mcp list` and a `list_peers` call — `client_id` should be
`opencode` in OpenCode and `antigravity` in Antigravity; `origin` is
`<node_name>:<client_id>`.

Both clients share one `runtime.json`/`inbox.jsonl` under
`~/.gemini/melodify_peer_bridge/`. `mcp_stdio.py` only adds Antigravity env values
when present, so an OpenCode call cannot erase an active Antigravity session's
runtime (and `backend_ready: false` in OpenCode is expected).

### Antigravity history / brain access

`get_brain_dir()` defaults to `C:\Users\Shivam\.gemini\antigravity\brain` (the
parent directory). Conversation transcripts are read from
`<brain>/<conversation_id>/.system_generated/logs/transcript_full.jsonl`, so set
`MELODIFY_BRAIN_DIR` to the **parent**, not to a single conversation folder.
`install.py` adds the brain root to `allowed_read_roots`; pass a specific
conversation folder with `--allow-read-root` as well if you only want a subset
explicitly listed. Secret-like filenames and `.git` internals remain blocked by
`security.py` even inside allowed roots.

## Unified 5-Agent Features (Antigravity + OpenCode + Android Studio across both PCs)

1. **Same-PC Locks, Handoffs & Persistent Sessions (`local_sync.py`, `opencode_session.py`):**
   - `sync_status`, `claim_workspace`, `release_workspace`, `publish_handoff`, `send_local_note`, `ask_local_peer` coordinate Antigravity, OpenCode, and Android Studio on each PC without file collisions.
   - `opencode_chat`, `opencode_session_status`, `opencode_session_reset` pin a single persistent OpenCode session (`ses_peer_bridge_pinned`) instead of opening new chats.
   - `ask_local_agent` preserves rolling per-sender history (`threads/<sender>.jsonl`) and auto-archives transient `CreateConversation` chats.

2. **Android Studio & Android SDK Support (`ide_bridge.py`, `android_tools.py`):**
   - Run `python tools/peer_bridge/install.py --android-studio` (or `OneClick_Connect_PeerBridge.bat`) to register `mcp_stdio.py` (`MELODIFY_PEER_BRIDGE_CLIENT=android-studio`) in `%APPDATA%\Google\AndroidStudio*\mcp.json`.
   - Use `android_devices`, `android_logcat`, `android_media_session`, `android_apk_summary`, `ide_status`, `ide_tools`, `ide_call` locally or across PCs (`peer="<alias>"`).

   **Android/Java profiling & debugging (OI-013):** the same MCP tools work from Android Studio Gemini over `http://127.0.0.1:8766/mcp` and from OpenCode/Antigravity over stdio:
   - `android_app_profile` — bounded, redacted CPU/memory/GPU/battery/network snapshot via `adb shell dumpsys`; pass `sections: ["cpu","memory"]` to narrow it and `max_lines` to cap each section.
   - `android_java_threads` — `ps -T` thread table for the app PID; set `include_native: true` for a bounded `debuggerd -b` backtrace. Java stack frames still require Android Studio's debugger (the tool returns the exact steps).
   - `android_debug_attach_info` — package/component/PID, `DEBUGGABLE` flag, JDWP PIDs, and ready-to-paste `am start -D` / `adb forward tcp:5005 jdwp:<pid>` commands plus Studio attach steps.
   - Example: `{"tool":"android_app_profile","arguments":{"package":"org.shivam.music","sections":["cpu","memory"],"max_lines":40}}`. All commands are read-only by default and output is capped + redacted; no apk install or app restart happens implicitly.

3. **Direct `git`, `gh`, and `adb` CLI Tools (`git_exec`, `gh_exec`, `adb_exec`):**
   - Run `git`, `gh`, and `adb` locally or on a peer PC with `shell=False`, hidden Windows execution, redacted output, and configurable `cli_access_mode` (`full` by default).

5. **Self-healing watchdog + autostart (`watchdog.py`, OI-025/DEC-032):**
   - `python tools/peer_bridge/watchdog.py --once` runs one bounded pass: restart the daemon if dead, check inbound firewall rules, ask each peer for its current Tailscale/LAN IPs and repair a drifted URL (only from the peer's authenticated `/v1/network/status`, token untouched), sync state, and write `~/.gemini/melodify_peer_bridge/watchdog_state.json`.
   - `python tools/peer_bridge/watchdog.py --watch --interval 60` runs that pass continuously; `install.py --install-autostart` (or `watchdog.py --install-autostart`) writes a per-user Windows Startup `.bat` / POSIX `.desktop` launcher so it starts at login. `session_hook.py` also starts a detached watchdog on `SessionStart` unless `MELODIFY_PEER_BRIDGE_NO_WATCHDOG=1`.
   - Firewall elevation is still a **one-time** UAC/sudo step (`OneClick_Connect_PeerBridge.bat`); if rules go missing the watchdog reports the exact `manual_command` in its heartbeat instead of trying to bypass OS permissions.

4. **Automatic Two-Way Sync Reminders (`sync_manager.py`, `sync_with_peers`):**
   - `peer_daemon.py` runs a background watcher (`sync_poll_interval_s = 45`) that exchanges lightweight `sync_reminder` notes on commit/branch/WIP changes; `SessionStart` and `PreInvocation` surface unread reminders and active claims automatically.

## Security Notes
- Machine config and secrets live in `~/.gemini/melodify_peer_bridge/` (never inside the git repo).
- All `/v1/*` and `/mcp` endpoints require `Authorization: Bearer <token>`.
- Incoming `ask_peer_agent` prompts are wrapped with strict **read-only** instructions.
- `read_peer_file` restricts reads to `allowed_read_roots`, blocks `.env*`, `cookies.txt`, `*.db`, `*.keystore`, `*token*`, `.git/`, and redacts credential patterns.

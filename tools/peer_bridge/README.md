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

### 4. Allow port 8766 on Tailscale (Windows Firewall)
On each PC (if Windows Firewall prompts or blocks incoming connections on port `8766`), allow inbound TCP `8766` on the **Tailscale** network interface (or Private profile):
```powershell
New-NetFirewallRule -DisplayName "Melodify Peer Bridge (Tailscale)" -Direction Inbound -Protocol TCP -LocalPort 8766 -Action Allow -InterfaceAlias "Tailscale"
```

### 5. Enable the plugin & start a new Antigravity session
- Open Antigravity Customizations and verify **Melodify Peer Bridge** (`melodify-peer-bridge`) is enabled.
- Start a new conversation on both PCs (`SessionStart` automatically starts `peer_daemon.py` on port `8766` and registers the local Antigravity Language Server).
- Test from either PC:
  - *"Call `peer_status` to check our teammate's branch and status."*
  - *"Use `ask_peer_agent` to ask Shivam's agent what changed in `D:\SimpMusic` / his latest device findings."*
  - *"Use `send_peer_note` to leave a handoff note for Dhruv's agent."*

## Security Notes
- Machine config and secrets live in `~/.gemini/melodify_peer_bridge/` (never inside the git repo).
- All `/v1/*` endpoints require `Authorization: Bearer <token>`.
- Incoming `ask_peer_agent` prompts are wrapped with strict **read-only** instructions.
- `read_peer_file` restricts reads to `allowed_read_roots`, blocks `.env*`, `cookies.txt`, `*.db`, `*.keystore`, `*token*`, `.git/`, and redacts credential patterns.

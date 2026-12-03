# Research & Plan — Android Studio Support for Melodify Peer Bridge (2026-12-01)

## Research (Verified Locally)

- **Android Studio Installation:** `C:\Program Files\Android\Android Studio` (`AndroidStudio2026.1.4`, build `AI-261.26222.65.2614.16379836`, config dir `%APPDATA%\Google\AndroidStudio2026.1.4`).
- **Bundled AI/MCP Support:** `plugins/gemini/lib/` includes `mcp-sdk-libraries.jar`, meaning **Gemini in Android Studio** can act as an **MCP Client** (configured via *Settings -> Tools -> AI -> MCP Servers* or `.gemini/mcp.json`).
- **JetBrains IDE MCP Server (Inbound IDE Tools):** Not bundled in `plugins/` by default on this install; installing JetBrains' **MCP Server** plugin (`com.intellij.mcpServer` / IntelliJ 2025.1+ MCP Server) exposes Android Studio's live IDE tools (open files, symbol search, diagnostics/lints, build/run actions) over local HTTP/SSE/proxy (`http://127.0.0.1:<ide-port>/mcp`).
- **Android SDK Installation:** `C:\Users\dhruv\AppData\Local\Android\Sdk` (`platform-tools/adb.exe`, `build-tools`, `emulator`, `ndk`, `platforms`).
- **Honest Constraint (Gemini in Android Studio Agent):** Unlike Antigravity's `ConversationService`, Gemini in Android Studio (`StudioBot`) does **not** expose a documented public local RPC to programmatically spawn/read headless agent turns. Attempting to call its internal gRPC classes (`aicode_grpc.jar` / `aida_grpc.jar`) would be brittle and unsupported.

## Architecture: Three Clean Integration Layers

```text
  [Shivam's Agents] <──(LAN / Tailscale + Bearer)──> [peer_daemon.py :8766]
                                                          │
      ┌───────────────────────────────────────────────────┼────────────────────────────────────┐
      ▼                                                   ▼                                    ▼
[1. Peer Bridge as MCP Client]               [2. Android Studio IDE Proxy]        [3. Android SDK / ADB Tools]
Gemini in Android Studio                     Local JetBrains MCP Server           adb / logcat / dumpsys /
connects to mcp_stdio.py                     (diagnostics, symbols, open          emulator / apkanalyzer
(MELODIFY_PEER_BRIDGE_CLIENT                 files, Gradle/build status)          (zero IDE UI dependency)
 = "android-studio")                                                              for Melodify & AS projects
```

### Layer 1 — Let Gemini in Android Studio Call Peer Bridge (Easy, High Value)
- Add `--install-android-studio` (or `--client android-studio`) support to `tools/peer_bridge/install.py`:
  - Writes or prints the exact Android Studio `mcp.json` snippet (and optionally writes `.gemini/mcp.json` when targeting an Android Studio project, gitignored) pointing to `pythonw.exe tools/peer_bridge/mcp_stdio.py` with:
    - `MELODIFY_PEER_BRIDGE_CLIENT=android-studio`
    - `MELODIFY_BRAIN_DIR=...`
  - Includes a short Android Studio instruction template so Gemini in Android Studio knows how to call `peer_status`, `ask_peer_agent`, `send_peer_note`, `read_local_inbox`, and `read_peer_file`.
- **Result:** From inside Android Studio, you (and Shivam) can ask Gemini to coordinate with Antigravity/OpenCode on the other PC or check the local inbox.

### Layer 2 — Let Antigravity / OpenCode / Peer Agents Call Android Studio's IDE Tools
- Add an **IDE Bridge adapter** (`tools/peer_bridge/ide_bridge.py`) that discovers and connects to a locally running **JetBrains / Android Studio MCP Server** (`127.0.0.1:<ide-mcp-port>`, configurable in `config.json` as `android_studio_mcp_url` + optional token).
- Expose safe, read-only-first IDE tools via both `peer_daemon.py` (`/v1/ide/*`) and `mcp_stdio.py`:
  - `ide_status()` — checks if Android Studio MCP Server is reachable, open project name, active SDK/build status.
  - `ide_diagnostics(file_path="")` — fetches live Java/Kotlin/XML compiler errors & warnings from Android Studio (great for `android_src/org/shivam/music/MediaSessionBridge.java` or any Android Studio project).
  - `ide_find_symbol(query)` / `ide_open_files()` — queries Android Studio's PSI symbol index and open editor tabs.
  - *(Phase 2 / Opt-in gated)* `ide_run_action` (e.g., Gradle sync/lint) only when local user enables `"allow_ide_actions": true` in `config.json`.

### Layer 3 — Built-in Android SDK / ADB Tools (Works Even Without IDE Plugin)
- Add `tools/peer_bridge/android_tools.py` wrapping `platform-tools/adb.exe`, `apkanalyzer`, and `emulator` (discovered via `ANDROID_HOME` / `ANDROID_SDK_ROOT` / `%LOCALAPPDATA%\Android\Sdk`, all using `CREATE_NO_WINDOW` on Windows):
  - `android_devices()` — lists connected physical/emulator devices with model, Android API level, and battery/screen state.
  - `android_logcat(filter_tag="python", lines=120)` — returns redacted, bounded `logcat` lines (critical for debugging Melodify crashes & `MediaSessionBridge` on Shivam's or Dhruv's phone remotely!).
  - `android_media_session()` — runs `adb shell dumpsys media_session` summary (verifies Tier-3 Melodify lock-screen/Media3 state).
  - `android_apk_summary(apk_path="")` — inspects APK manifest/permissions/size via `apkanalyzer` / `aapt2`.

### How "Talking to the Agent Inside Android Studio" Works Honestly
- **Direct interactive chat in Android Studio:** Gemini in Android Studio connects to `mcp_stdio.py`, reads notes via `read_local_inbox`, and replies via `send_peer_note` (same mailbox pattern already proven with OpenCode).
- **Automated `ask_peer_agent` with full Android Studio context:** When an incoming `ask_peer_agent` hits `peer_daemon.py`, Antigravity's `ConversationService` handles the automated turn **and** has access to `ide_diagnostics`, `ide_open_files`, `android_logcat`, and `android_media_session`—giving you and Shivam automated answers backed by live Android Studio & device state without relying on undocumented StudioBot internals.

## Security & Guardrails
- Keep JetBrains MCP Server bound strictly to `127.0.0.1` (never exposed directly over LAN/Tailscale); all cross-PC access goes through `peer_daemon.py`'s Bearer-authenticated `/v1/ide/*` & `/v1/android/*` endpoints.
- Redact tokens/URLs/credentials in `logcat` output and IDE diagnostics using `security.redact_sensitive_text`.
- Keep write/build/install actions disabled by default (`read_only` first); gate any future `adb install` / Gradle build behind explicit local config opt-in.
- Enforce `CREATE_NO_WINDOW` + `SW_HIDE` on all `adb` / `apkanalyzer` subprocesses on Windows.

## Phased Rollout
1. **Phase A (Android SDK + Android Studio MCP Client Wiring — 1 session):**
   - Add `install.py --android-studio` helper generating the Android Studio `mcp.json` config (using `pythonw.exe`).
   - Add `tools/peer_bridge/android_tools.py` (`android_devices`, `android_logcat`, `android_media_session`) + expose in `peer_daemon.py` & `mcp_stdio.py`.
2. **Phase B (Android Studio IDE Tool Proxy — 1 session):**
   - Install JetBrains **MCP Server** plugin in Android Studio on Dhruv's & Shivam's PCs.
   - Add `tools/peer_bridge/ide_bridge.py` (`ide_status`, `ide_diagnostics`, `ide_open_files`, `ide_find_symbol`) proxied cleanly over `peer_daemon.py` -> `mcp_stdio.py`.
3. **Phase C (Optional Gated Actions):**
   - Opt-in `android_install_apk` / `ide_build` behind explicit host config flags + unit/integration tests.

# Melodify Device Pass - Instructions

## Prerequisites (Complete Before Running)

### 1. Build the APK (Linux/WSL Required)
Buildozer **cannot run on Windows**. You have two options:

**Option A: WSL (Windows Subsystem for Linux)**
```bash
# In PowerShell as Admin:
wsl --install
# Restart, then in WSL:
cd /mnt/c/Users/Shivam/Desktop/Melodify
sudo apt update && sudo apt install -y git zip unzip openjdk-17-jdk python3-pip autoconf libtool pkg-config zlib1g-dev libncurses5-dev libncursesw5-dev libtinfo5 cmake libffi-dev libssl-dev automake
pip3 install --user buildozer cython pydantic
buildozer android debug
```

**Option B: GitHub Actions (Cloud Build)**
Push to the `shivam/consolidated-device-pass` branch - CI will build the APK automatically.

### 2. Connect Physical Device
```bash
# Enable USB Debugging on device (Settings → Developer Options)
# Connect via USB
adb devices
# Should show: RZCY91AQGKW    device
```

## Running the Device Pass

### Windows PowerShell (After APK Built)
```powershell
# From Melodify root:
cd C:\Users\Shivam\Desktop\Melodify
# If using WSL build, APK will be at:
# bin/melodify-0.1.17-armeabi-v7a-debug.apk
./tools/device_pass.ps1 -DeviceSerial "RZCY91AQGKW"
```

### What It Tests (Impossible Behaviors Included)

| Phase | Test | Description |
|-------|------|-------------|
| **0** | Install/Launch | Fresh install, permissions, cold start |
| **1** | Navigation Matrix | Quick-pick, Play All, all nav tabs |
| **2** | **IMPOSSIBLE BEHAVIORS** | See below |
| **3** | Playback/Streaming | Play, seek, next/prev, shuffle, favorite |
| **4** | Telemetry | Pull events.jsonl, verify user_action/app_action |
| **5** | Android Lifecycle | Background, notification, media buttons, noisy |
| **6** | Performance | Scroll stress, rapid switching |
| **7** | Fonts/Devanagari | Hindi lyrics, Hindi search |
| **8** | Evidence Collection | Logcat, meminfo, batterystats |

### Impossible Behavior Tests (Phase 2)

| Test | What It Tries | Expected |
|------|---------------|----------|
| **2.1** | Search on Now Playing | No search affordance - should ignore/stay |
| **2.2** | Back from root (Home/Lib/Search/Settings) | No crash, graceful (exit/minimize) |
| **2.3** | Orphaned dialogs (EQ + Settings) | Only one modal at a time |
| **2.4** | Multiple overlays (sheet + lyrics) | Proper dismissal stack |
| **2.5** | Touch during transitions | No input eating, no crash |
| **2.6** | Rapid play/pause (10x) | No queue corruption |
| **2.7** | Search from track context | Context-aware - no search bar |
| **2.8** | Back from fullscreen lyrics | Returns to Player, not Home |
| **2.9** | Mini-player dismiss during play | Playback continues (notification) |

## Evidence Output

All evidence saved to: `docs/device_pass/YYYYMMDD_HHMMSS/`

Key files to review:
- `*_events.jsonl` - Telemetry (check `user_action`, `app_action`, `domain_event` counts)
- `full_logcat.log` - Search for `FATAL`, `CRASH`, `ANR`, `Exception`
- Screenshots - Visual verification of each test step
- `04_http_events.json` - HTTP telemetry endpoint check

## Updating OPEN_ITEMS.md After Pass

Once device pass completes successfully:

```markdown
| **OI-001** | views/screens.py | P0 crash on tap | **Device-Verified** | Evidence: docs/device_pass/20261202_... |
| **OI-002** | app_core/, views/ | Swipe dismiss + Up Next | **Device-Verified** | Evidence: docs/device_pass/... |
| **OI-003** | Device Pass | Consolidated verification | **Device-Verified** | Evidence: docs/device_pass/... |
| **OI-008** | activity_telemetry | Telemetry coverage | **Device-Verified** | user_action: N, app_action: M rows |
| **OI-009** | views/screens/*.kv | Hidden overlay touches | **Device-Verified** | Quick-pick/Play all/nav all work |
```

## Troubleshooting

| Issue | Fix |
|-------|-----|
| `adb devices` empty | Enable USB Debugging, try different cable/port |
| APK not found | Run buildozer in WSL or wait for CI |
| App crashes on launch | Check logcat: `adb logcat *:E` |
| Permissions denied | Run grant commands manually in Phase 0 |
| Telemetry empty | Check `services/telemetry_http.py` port 8080 |
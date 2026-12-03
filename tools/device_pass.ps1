<# 
.SYNOPSIS
    Melodify Consolidated Device Pass - v0.1.17+ with Impossible Behavior Tests
    Runs on physical device (SM-A176B / RZCY91AQGKW) via ADB.

.DESCRIPTION
    Comprehensive device verification covering:
    1. Basic functionality (taps, nav, playback, search)
    2. IMPOSSIBLE BEHAVIOR TESTS (explicitly requested):
       - Search while on Now Playing screen
       - Back-spiral (back from root screens)
       - Unreachable screens (orphaned dialogs, dead ends)
       - Multiple simultaneous overlays
       - Touch during transitions
       - Rapid repeated actions
    3. Telemetry verification (every action/event logged)
    4. Performance & frame pacing
    5. Audio/streaming & buffering UX
    6. Android lifecycle (background, notification, media controls)

.NOTES
    Requires: ADB device connected, USB debugging ON, Melodify APK installed
    Output: Consolidated evidence package to docs/device_pass/
#>

param(
    [string]$DeviceSerial = "",
    [string]$ApkPath = "bin/melodify-0.1.17-armeabi-v7a-debug.apk",
    [string]$OutDir = "docs/device_pass/$(Get-Date -Format 'yyyyMMdd_HHmmss')"
)

# ──────────────────────────────────────────────────────────────────
# Setup
# ──────────────────────────────────────────────────────────────────
Write-Host "═══════════════════════════════════════════════════════════════" -ForegroundColor Cyan
Write-Host "  MELODIFY DEVICE PASS v0.1.17+ — Impossible Behavior Tests" -ForegroundColor Cyan
Write-Host "═══════════════════════════════════════════════════════════════" -ForegroundColor Cyan

$adb = "adb"
if ($DeviceSerial) { $adb = "adb -s $DeviceSerial" }

# Verify device
$devices = & $adb devices | Select-String "device$"
if (-not $devices) {
    Write-Error "No ADB device found. Connect device with USB debugging enabled."
    exit 1
}
Write-Host "✓ Device: $($devices.Line.Trim())" -ForegroundColor Green

New-Item -ItemType Directory -Force -Path $OutDir | Out-Null

function AdbLogcat($filter, $file, $durationSec = 10) {
    $cmd = "$adb logcat -d -v brief $filter"
    & $cmd > "$OutDir/$file"
    Write-Host "  Logcat → $file"
}

function AdbScreenshot($name) {
    $path = "$OutDir/$name.png"
    & $adb exec-out screencap -p > $path
    Write-Host "  Screenshot → $name.png"
}

function AdbShell($cmd, $file = $null) {
    $full = "$adb shell $cmd"
    if ($file) {
        & $full > "$OutDir/$file"
        Write-Host "  Shell → $file"
    } else {
        & $full
    }
}

# ──────────────────────────────────────────────────────────────────
# PHASE 0: Install / Launch
# ──────────────────────────────────────────────────────────────────
Write-Host "`n=== PHASE 0: Install & Launch ===" -ForegroundColor Yellow

# Check if app is installed
$pkg = "org.shivam.melodify"
$installed = & $adb shell pm list packages $pkg
if ($installed) {
    Write-Host "  App already installed. Reinstalling..."
    & $adb uninstall $pkg > $null
}

# Install APK
if (Test-Path $ApkPath) {
    Write-Host "  Installing $ApkPath..."
    & $adb install -r $ApkPath > "$OutDir/install.log"
} else {
    Write-Warning "APK not found at $ApkPath. Skipping install."
}

# Grant permissions
& $adb shell pm grant $pkg android.permission.READ_EXTERNAL_STORAGE
& $adb shell pm grant $pkg android.permission.WRITE_EXTERNAL_STORAGE
& $adb shell pm grant $pkg android.permission.READ_MEDIA_AUDIO
& $adb shell pm grant $pkg android.permission.POST_NOTIFICATIONS
& $adb shell pm grant $pkg android.permission.FOREGROUND_SERVICE
& $adb shell pm grant $pkg android.permission.FOREGROUND_SERVICE_MEDIA_PLAYBACK
Write-Host "  Permissions granted"

# Clear logcat
& $adb logcat -c

# Launch app
& $adb shell am start -n "$pkg/.MainActivity" > $null
Start-Sleep 3
AdbScreenshot "00_launch_home"

# ──────────────────────────────────────────────────────────────────
# PHASE 1: Basic Navigation & Tap Matrix
# ──────────────────────────────────────────────────────────────────
Write-Host "`n=== PHASE 1: Navigation & Tap Matrix ===" -ForegroundColor Yellow

# Home quick-picks tap (was broken by DEC-015 hidden overlay)
Write-Host "  [1.1] Home quick-pick tap..."
& $adb shell input tap 180 400  # First quick-pick card area
Start-Sleep 1
AdbScreenshot "01_home_quickpick_tap"

# Play All button
Write-Host "  [1.2] Play All button..."
& $adb shell input tap 180 550
Start-Sleep 2
AdbScreenshot "01_play_all_tap"

# Nav tabs: Search
Write-Host "  [1.3] Nav → Search..."
& $adb shell input tap 180 1100
Start-Sleep 1
AdbScreenshot "01_nav_search"

# Nav tabs: Library
Write-Host "  [1.4] Nav → Library..."
& $adb shell input tap 300 1100
Start-Sleep 1
AdbScreenshot "01_nav_library"

# Nav tabs: Home
Write-Host "  [1.5] Nav → Home..."
& $adb shell input tap 60 1100
Start-Sleep 1
AdbScreenshot "01_nav_home"

# ──────────────────────────────────────────────────────────────────
# PHASE 2: IMPOSSIBLE BEHAVIOR TESTS
# ──────────────────────────────────────────────────────────────────
Write-Host "`n=== PHASE 2: IMPOSSIBLE BEHAVIOR TESTS ===" -ForegroundColor Red

# 2.1 Search WHILE on Now Playing screen (should be impossible - search is a separate screen)
Write-Host "  [2.1] IMPOSSIBLE: Search on Now Playing screen..."
# First, play a track to get to Now Playing
& $adb shell input tap 180 400  # Play a track
Start-Sleep 3
AdbScreenshot "02_nowplaying_before_search"

# Try to open search FROM now playing (should not work - no search affordance)
# But user might try: swipe from edge, long press, etc.
& $adb shell input swipe 350 300 50 300 300  # Swipe from right edge
Start-Sleep 1
AdbScreenshot "02_nowplaying_swipe_right"

& $adb shell input swipe 50 300 350 300 300  # Swipe from left edge
Start-Sleep 1
AdbScreenshot "02_nowplaying_swipe_left"

# Try tapping where search bar WOULD be (top of screen)
& $adb shell input tap 180 80
Start-Sleep 1
AdbScreenshot "02_nowplaying_tap_top"

# 2.2 Back-spiral: Back from root screens (Home, Library, Search, Settings)
Write-Host "  [2.2] IMPOSSIBLE: Back-spiral from root screens..."

# Home → Back (should exit app or do nothing)
& $adb shell input tap 60 1100  # Ensure on Home
Start-Sleep 1
& $adb shell input keyevent 4  # BACK
Start-Sleep 1
AdbScreenshot "02_back_from_home"

# Library → Back
& $adb shell input tap 300 1100
Start-Sleep 1
& $adb shell input keyevent 4
Start-Sleep 1
AdbScreenshot "02_back_from_library"

# Search → Back (should clear query or go home)
& $adb shell input tap 180 1100
Start-Sleep 1
& $adb shell input keyevent 4
Start-Sleep 1
AdbScreenshot "02_back_from_search"

# Settings → Back
& $adb shell am start -n "$pkg/.MainActivity" -e screen settings
Start-Sleep 2
& $adb shell input keyevent 4
Start-Sleep 1
AdbScreenshot "02_back_from_settings"

# 2.3 Unreachable screens / Orphaned dialogs
Write-Host "  [2.3] IMPOSSIBLE: Orphaned dialogs & unreachable states..."

# Open equalizer, then try to open another dialog
& $adb shell am start -n "$pkg/.MainActivity" -e screen equalizer
Start-Sleep 2
AdbScreenshot "02_equalizer_open"

# Try to trigger settings dialog while equalizer open
& $adb shell input tap 340 80  # Settings gear (if visible)
Start-Sleep 1
AdbScreenshot "02_equalizer_then_settings"

# Back to dismiss equalizer
& $adb shell input keyevent 4
Start-Sleep 1

# 2.4 Multiple simultaneous overlays
Write-Host "  [2.4] IMPOSSIBLE: Multiple simultaneous overlays..."

# Open playlist options sheet
& $adb shell input tap 180 400
Start-Sleep 1
& $adb shell input tap 300 600  # Long press area / options
Start-Sleep 1
AdbScreenshot "02_playlist_sheet_open"

# While sheet open, try to open lyrics
& $adb shell input tap 180 200  # Lyrics button area
Start-Sleep 1
AdbScreenshot "02_sheet_then_lyrics"

# Back to dismiss
& $adb shell input keyevent 4
Start-Sleep 1

# 2.5 Touch during transitions
Write-Host "  [2.5] IMPOSSIBLE: Touch during screen transitions..."

# Rapid nav taps during transition
& $adb shell input tap 60 1100  # Home
Start-Sleep 0.2
& $adb shell input tap 180 1100  # Search
Start-Sleep 0.2
& $adb shell input tap 300 1100  # Library
Start-Sleep 1
AdbScreenshot "02_rapid_nav_taps"

# 2.6 Rapid repeated actions
Write-Host "  [2.6] IMPOSSIBLE: Rapid repeated play/pause..."
& $adb shell input tap 180 400  # Play track
Start-Sleep 2
for ($i=0; $i -lt 10; $i++) {
    & $adb shell input tap 180 900  # Play/pause area
    Start-Sleep 0.1
}
AdbScreenshot "02_rapid_play_pause"

# 2.7 Search from Library track list (context mismatch)
Write-Host "  [2.7] IMPOSSIBLE: Search from Library track context..."
& $adb shell input tap 300 1100  # Library
Start-Sleep 1
& $adb shell input tap 180 300  # Tap a track
Start-Sleep 1
# Now try to search - no search bar visible
& $adb shell input tap 180 80
Start-Sleep 1
AdbScreenshot "02_library_track_then_search"

# 2.8 Back from fullscreen lyrics (should return to player, not home)
Write-Host "  [2.8] IMPOSSIBLE: Back from fullscreen lyrics..."
& $adb shell am start -n "$pkg/.MainActivity" -e screen lyrics
Start-Sleep 2
AdbScreenshot "02_lyrics_open"
& $adb shell input keyevent 4
Start-Sleep 1
AdbScreenshot "02_lyrics_back"

# 2.9 Mini-player swipe dismiss while playing (should not stop playback)
Write-Host "  [2.9] IMPOSSIBLE: Mini-player dismiss during playback..."
& $adb shell input tap 180 400  # Play track
Start-Sleep 2
& $adb shell input swipe 180 1000 180 500 300  # Swipe down on mini-player
Start-Sleep 1
AdbScreenshot "02_miniplayer_dismiss"
# Verify playback continues (check notification)
AdbLogcat "*MediaSession*" "02_miniplayer_media.log"

# ──────────────────────────────────────────────────────────────────
# PHASE 3: Playback & Streaming
# ──────────────────────────────────────────────────────────────────
Write-Host "`n=== PHASE 3: Playback & Streaming ===" -ForegroundColor Yellow

Write-Host "  [3.1] Play track from Home..."
& $adb shell input tap 60 1100  # Home
Start-Sleep 1
& $adb shell input tap 180 400
Start-Sleep 5  # Wait for buffering/play
AdbScreenshot "03_play_track"

Write-Host "  [3.2] Seek on timeline..."
& $adb shell input swipe 100 850 300 850 500
Start-Sleep 1
AdbScreenshot "03_seek"

Write-Host "  [3.3] Next / Previous..."
& $adb shell input tap 280 900  # Next
Start-Sleep 2
& $adb shell input tap 80 900   # Previous
Start-Sleep 2
AdbScreenshot "03_next_prev"

Write-Host "  [3.4] Shuffle / Repeat..."
& $adb shell input tap 340 900  # Shuffle
Start-Sleep 1
& $adb shell input tap 20 900   # Repeat
Start-Sleep 1
AdbScreenshot "03_shuffle_repeat"

Write-Host "  [3.5] Favorite toggle..."
& $adb shell input tap 340 200  # Favorite button
Start-Sleep 1
AdbScreenshot "03_favorite"

# ──────────────────────────────────────────────────────────────────
# PHASE 4: Telemetry Verification
# ──────────────────────────────────────────────────────────────────
Write-Host "`n=== PHASE 4: Telemetry Verification ===" -ForegroundColor Yellow

Write-Host "  [4.1] Pull telemetry events..."
AdbShell "cat /sdcard/Android/data/$pkg/files/telemetry/events.jsonl" "04_events.jsonl"
AdbShell "cat /sdcard/Android/data/$pkg/files/telemetry/metrics.jsonl" "04_metrics.jsonl"

Write-Host "  [4.2] Check HTTP telemetry endpoint..."
AdbShell "curl -s http://localhost:8080/v1/health" "04_http_health.json"
AdbShell "curl -s http://localhost:8080/v1/events?limit=50" "04_http_events.json"

# Count user_action vs app_action rows
$events = Get-Content "$OutDir/04_events.jsonl" -ErrorAction SilentlyContinue
if ($events) {
    $userActions = ($events | Select-String '"type":"user_action"').Count
    $appActions = ($events | Select-String '"type":"app_action"').Count
    $domainEvents = ($events | Select-String '"type":"domain_event"').Count
    Write-Host "    user_action: $userActions, app_action: $appActions, domain_event: $domainEvents" -ForegroundColor Cyan
}

# ──────────────────────────────────────────────────────────────────
# PHASE 5: Android Lifecycle
# ──────────────────────────────────────────────────────────────────
Write-Host "`n=== PHASE 5: Android Lifecycle ===" -ForegroundColor Yellow

Write-Host "  [5.1] Background app (Home key)..."
& $adb shell input keyevent 3  # HOME
Start-Sleep 3
AdbLogcat "*MusicPlayback*" "05_background_service.log"
AdbScreenshot "05_background"

Write-Host "  [5.2] Foreground via notification tap..."
& $adb shell cmd notification post -S bigtext -t "Melodify" "Test" "Playback" > $null
Start-Sleep 1
& $adb shell am start -n "$pkg/.MainActivity"
Start-Sleep 2
AdbScreenshot "05_foreground_restore"

Write-Host "  [5.3] Media button (headset/Bluetooth simulation)..."
& $adb shell input keyevent 85  # MEDIA_PLAY_PAUSE
Start-Sleep 1
& $adb shell input keyevent 87  # MEDIA_NEXT
Start-Sleep 1
& $adb shell input keyevent 88  # MEDIA_PREVIOUS
Start-Sleep 1
AdbScreenshot "05_media_buttons"

Write-Host "  [5.4] Noisy audio (headphone unplug)..."
& $adb shell am broadcast -a android.media.AUDIO_BECOMING_NOISY
Start-Sleep 2
AdbScreenshot "05_noisy_audio"

# ──────────────────────────────────────────────────────────────────
# PHASE 6: Performance & Frame Pacing
# ──────────────────────────────────────────────────────────────────
Write-Host "`n=== PHASE 6: Performance ===" -ForegroundColor Yellow

Write-Host "  [6.1] Scroll stress test (Home mood chips)..."
& $adb shell input tap 60 1100
Start-Sleep 1
for ($i=0; $i -lt 20; $i++) {
    & $adb shell input swipe 300 300 50 300 50
    Start-Sleep 0.05
}
AdbScreenshot "06_scroll_stress"

Write-Host "  [6.2] Rapid screen switching..."
for ($i=0; $i -lt 10; $i++) {
    & $adb shell input tap 60 1100; Start-Sleep 0.2
    & $adb shell input tap 180 1100; Start-Sleep 0.2
    & $adb shell input tap 300 1100; Start-Sleep 0.2
}
AdbScreenshot "06_rapid_switch"

# ──────────────────────────────────────────────────────────────────
# PHASE 7: Fonts & RTL / Devanagari
# ──────────────────────────────────────────────────────────────────
Write-Host "`n=== PHASE 7: Fonts & Devanagari ===" -ForegroundColor Yellow

Write-Host "  [7.1] Open Hindi lyrics..."
& $adb shell am start -n "$pkg/.MainActivity" -e screen lyrics -e track "hindi"
Start-Sleep 2
AdbScreenshot "07_hindi_lyrics"

Write-Host "  [7.2] Search Hindi..."
& $adb shell input tap 180 1100
Start-Sleep 1
& $adb shell input text "हिंदी गाने"
Start-Sleep 1
& $adb shell input keyevent 66  # Enter
Start-Sleep 3
AdbScreenshot "07_search_hindi"

# ──────────────────────────────────────────────────────────────────
# PHASE 8: Collect Final Evidence
# ──────────────────────────────────────────────────────────────────
Write-Host "`n=== PHASE 8: Evidence Collection ===" -ForegroundColor Yellow

Write-Host "  [8.1] Full logcat dump..."
& $adb logcat -d -v time > "$OutDir/full_logcat.log"

Write-Host "  [8.2] App info & version..."
& $adb shell dumpsys package $pkg > "$OutDir/package_info.log"

Write-Host "  [8.3] Memory info..."
& $adb shell dumpsys meminfo $pkg > "$OutDir/meminfo.log"

Write-Host "  [8.4] Battery stats..."
& $adb shell dumpsys batterystats $pkg > "$OutDir/batterystats.log"

# ──────────────────────────────────────────────────────────────────
# Summary
# ──────────────────────────────────────────────────────────────────
Write-Host "`n═══════════════════════════════════════════════════════════════" -ForegroundColor Cyan
Write-Host "  DEVICE PASS COMPLETE" -ForegroundColor Cyan
Write-Host "  Evidence: $OutDir" -ForegroundColor Cyan
Write-Host "═══════════════════════════════════════════════════════════════" -ForegroundColor Cyan

Write-Host "`nNext steps:" -ForegroundColor Green
Write-Host "  1. Review screenshots in $OutDir"
Write-Host "  2. Check events.jsonl for user_action/app_action coverage"
Write-Host "  3. Verify no crashes in full_logcat.log (grep -i 'fatal\|crash\|anr')"
Write-Host "  4. Update OPEN_ITEMS.md with Device-verified status for OI-001,002,003"
Write-Host "  5. Archive evidence package to docs/archive/"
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
    [string]$ApkPath = "bin/melodify-0.1.17-arm64-v8a-debug.apk",
    [string]$OutDir = "docs/device_pass/$(Get-Date -Format 'yyyyMMdd_HHmmss')"
)

# 
# Setup
# 
Write-Host "---------------------------------------------------------------" -ForegroundColor Cyan
Write-Host "  MELODIFY DEVICE PASS v0.1.17+  Impossible Behavior Tests" -ForegroundColor Cyan
Write-Host "---------------------------------------------------------------" -ForegroundColor Cyan

# Build adb command as array for proper argument handling
$adb = "adb"
$adbArgs = @()
if ($DeviceSerial) { $adbArgs += "-s", $DeviceSerial }

function Invoke-Adb {
    param([string[]]$Args)
    $allArgs = $adbArgs + $Args
    & $adb @allArgs
}

function Invoke-AdbOut {
    param([string[]]$Args, [string]$OutFile)
    $allArgs = $adbArgs + $Args
    & $adb @allArgs > $OutFile
}

function Invoke-AdbLogcat {
    param([string]$Filter, [string]$File, [int]$DurationSec = 10)
    $args = @("logcat", "-d", "-v", "brief", $Filter)
    Invoke-AdbOut -Args $args -OutFile "$OutDir/$File"
    Write-Host "  Logcat  $File"
}

function Invoke-AdbScreenshot {
    param([string]$Name)
    $path = "$OutDir/$Name.png"
    # PowerShell `>` mangles binary screencap output into UTF-16 text; use the
    # Python helper so the evidence package contains real PNGs (OI-013).
    python tools/adb_capture.py $path $DeviceSerial
    if ($LASTEXITCODE -ne 0) {
        Write-Warning "Screenshot failed: $Name.png"
    } else {
        Write-Host "  Screenshot  $Name.png"
    }
}

function Invoke-AdbShell {
    param([string[]]$CmdArgs, [string]$File = $null)
    $args = @("shell") + $CmdArgs
    if ($File) {
        Invoke-AdbOut -Args $args -OutFile "$OutDir/$File"
        Write-Host "  Shell  $File"
    } else {
        Invoke-Adb -Args $args
    }
}

# Verify device
$devices = Invoke-Adb -Args @("devices") | Select-String "device$"
if (-not $devices) {
    Write-Error "No ADB device found. Connect device with USB debugging enabled."
    exit 1
}
Write-Host " Device: $($devices.Line.Trim())" -ForegroundColor Green

New-Item -ItemType Directory -Force -Path $OutDir | Out-Null

$pkg = "org.shivam.music.melodify"

# 
# PHASE 0: Install / Launch
# 
Write-Host [Environment]::NewLine + "=== PHASE 0: Install & Launch ===" -ForegroundColor Yellow

# Check if app is installed
$installed = Invoke-Adb -Args @("shell", "pm", "list", "packages", $pkg)
if ($installed) {
    Write-Host "  App already installed. Reinstalling..."
    Invoke-Adb -Args @("uninstall", $pkg) > $null
}

# Install APK
if (Test-Path $ApkPath) {
    Write-Host "  Installing $ApkPath..."
    Invoke-AdbOut -Args @("install", "-r", $ApkPath) -OutFile "$OutDir/install.log"
} else {
    Write-Warning "APK not found at $ApkPath. Skipping install."
}

# Grant permissions
Invoke-Adb -Args @("shell", "pm", "grant", $pkg, "android.permission.READ_EXTERNAL_STORAGE")
Invoke-Adb -Args @("shell", "pm", "grant", $pkg, "android.permission.WRITE_EXTERNAL_STORAGE")
Invoke-Adb -Args @("shell", "pm", "grant", $pkg, "android.permission.READ_MEDIA_AUDIO")
Invoke-Adb -Args @("shell", "pm", "grant", $pkg, "android.permission.POST_NOTIFICATIONS")
Invoke-Adb -Args @("shell", "pm", "grant", $pkg, "android.permission.FOREGROUND_SERVICE")
Invoke-Adb -Args @("shell", "pm", "grant", $pkg, "android.permission.FOREGROUND_SERVICE_MEDIA_PLAYBACK")
Write-Host "  Permissions granted"

# Clear logcat
Invoke-Adb -Args @("logcat", "-c")

# Launch app
Invoke-Adb -Args @("shell", "am", "start", "-n", "$pkg/org.kivy.android.PythonActivity") > $null
Start-Sleep 3
Invoke-AdbScreenshot "00_launch_home"

# 
# PHASE 1: Basic Navigation & Tap Matrix
# 
Write-Host [Environment]::NewLine + "=== PHASE 1: Navigation & Tap Matrix ===" -ForegroundColor Yellow

# Home quick-picks tap (was broken by DEC-015 hidden overlay)
Write-Host "  [1.1] Home quick-pick tap..."
Invoke-Adb -Args @("shell", "input", "tap", "180", "400")
Start-Sleep 1
Invoke-AdbScreenshot "01_home_quickpick_tap"

# Play All button
Write-Host "  [1.2] Play All button..."
Invoke-Adb -Args @("shell", "input", "tap", "180", "550")
Start-Sleep 2
Invoke-AdbScreenshot "01_play_all_tap"

# Nav tabs: Search
Write-Host "  [1.3] Nav  Search..."
Invoke-Adb -Args @("shell", "input", "tap", "180", "1100")
Start-Sleep 1
Invoke-AdbScreenshot "01_nav_search"

# Nav tabs: Library
Write-Host "  [1.4] Nav  Library..."
Invoke-Adb -Args @("shell", "input", "tap", "300", "1100")
Start-Sleep 1
Invoke-AdbScreenshot "01_nav_library"

# Nav tabs: Home
Write-Host "  [1.5] Nav  Home..."
Invoke-Adb -Args @("shell", "input", "tap", "60", "1100")
Start-Sleep 1
Invoke-AdbScreenshot "01_nav_home"

# 
# PHASE 2: IMPOSSIBLE BEHAVIOR TESTS
# 
Write-Host [Environment]::NewLine + "=== PHASE 2: IMPOSSIBLE BEHAVIOR TESTS ===" -ForegroundColor Red

# 2.1 Search WHILE on Now Playing screen (should be impossible - search is a separate screen)
Write-Host "  [2.1] IMPOSSIBLE: Search on Now Playing screen..."
# First, play a track to get to Now Playing
Invoke-Adb -Args @("shell", "input", "tap", "180", "400")
Start-Sleep 3
Invoke-AdbScreenshot "02_nowplaying_before_search"

# Try to open search FROM now playing (should not work - no search affordance)
# But user might try: swipe from edge, long press, etc.
Invoke-Adb -Args @("shell", "input", "swipe", "350", "300", "50", "300", "300")
Start-Sleep 1
Invoke-AdbScreenshot "02_nowplaying_swipe_right"

Invoke-Adb -Args @("shell", "input", "swipe", "50", "300", "350", "300", "300")
Start-Sleep 1
Invoke-AdbScreenshot "02_nowplaying_swipe_left"

# Try tapping where search bar WOULD be (top of screen)
Invoke-Adb -Args @("shell", "input", "tap", "180", "80")
Start-Sleep 1
Invoke-AdbScreenshot "02_nowplaying_tap_top"

# 2.2 Back-spiral: Back from root screens (Home, Library, Search, Settings)
Write-Host "  [2.2] IMPOSSIBLE: Back-spiral from root screens..."

# Home  Back (should exit app or do nothing)
Invoke-Adb -Args @("shell", "input", "tap", "60", "1100")
Start-Sleep 1
Invoke-Adb -Args @("shell", "input", "keyevent", "4")
Start-Sleep 1
Invoke-AdbScreenshot "02_back_from_home"

# Library  Back
Invoke-Adb -Args @("shell", "input", "tap", "300", "1100")
Start-Sleep 1
Invoke-Adb -Args @("shell", "input", "keyevent", "4")
Start-Sleep 1
Invoke-AdbScreenshot "02_back_from_library"

# Search  Back (should clear query or go home)
Invoke-Adb -Args @("shell", "input", "tap", "180", "1100")
Start-Sleep 1
Invoke-Adb -Args @("shell", "input", "keyevent", "4")
Start-Sleep 1
Invoke-AdbScreenshot "02_back_from_search"

# Settings  Back
Invoke-Adb -Args @("shell", "am", "start", "-n", "$pkg/org.kivy.android.PythonActivity", "-e", "screen", "settings")
Start-Sleep 2
Invoke-Adb -Args @("shell", "input", "keyevent", "4")
Start-Sleep 1
Invoke-AdbScreenshot "02_back_from_settings"

# 2.3 Unreachable screens / Orphaned dialogs
Write-Host "  [2.3] IMPOSSIBLE: Orphaned dialogs and unreachable states..."

# Open equalizer, then try to open another dialog
Invoke-Adb -Args @("shell", "am", "start", "-n", "$pkg/org.kivy.android.PythonActivity", "-e", "screen", "equalizer")
Start-Sleep 2
Invoke-AdbScreenshot "02_equalizer_open"

# Try to trigger settings dialog while equalizer open
Invoke-Adb -Args @("shell", "input", "tap", "340", "80")
Start-Sleep 1
Invoke-AdbScreenshot "02_equalizer_then_settings"

# Back to dismiss equalizer
Invoke-Adb -Args @("shell", "input", "keyevent", "4")
Start-Sleep 1

# 2.4 Multiple simultaneous overlays
Write-Host "  [2.4] IMPOSSIBLE: Multiple simultaneous overlays..."

# Open playlist options sheet
Invoke-Adb -Args @("shell", "input", "tap", "180", "400")
Start-Sleep 1
Invoke-Adb -Args @("shell", "input", "tap", "300", "600")
Start-Sleep 1
Invoke-AdbScreenshot "02_playlist_sheet_open"

# While sheet open, try to open lyrics
Invoke-Adb -Args @("shell", "input", "tap", "180", "200")
Start-Sleep 1
Invoke-AdbScreenshot "02_sheet_then_lyrics"

# Back to dismiss
Invoke-Adb -Args @("shell", "input", "keyevent", "4")
Start-Sleep 1

# 2.5 Touch during transitions
Write-Host "  [2.5] IMPOSSIBLE: Touch during screen transitions..."

# Rapid nav taps during transition
Invoke-Adb -Args @("shell", "input", "tap", "60", "1100")
Start-Sleep 0.2
Invoke-Adb -Args @("shell", "input", "tap", "180", "1100")
Start-Sleep 0.2
Invoke-Adb -Args @("shell", "input", "tap", "300", "1100")
Start-Sleep 1
Invoke-AdbScreenshot "02_rapid_nav_taps"

# 2.6 Rapid repeated actions
Write-Host "  [2.6] IMPOSSIBLE: Rapid repeated play/pause..."
Invoke-Adb -Args @("shell", "input", "tap", "180", "400")
Start-Sleep 2
for ($i=0; $i -lt 10; $i++) {
    Invoke-Adb -Args @("shell", "input", "tap", "180", "900")
    Start-Sleep 0.1
}
Invoke-AdbScreenshot "02_rapid_play_pause"

# 2.7 Search from Library track list (context mismatch)
Write-Host "  [2.7] IMPOSSIBLE: Search from Library track context..."
Invoke-Adb -Args @("shell", "input", "tap", "300", "1100")
Start-Sleep 1
Invoke-Adb -Args @("shell", "input", "tap", "180", "300")
Start-Sleep 1
# Now try to search - no search bar visible
Invoke-Adb -Args @("shell", "input", "tap", "180", "80")
Start-Sleep 1
Invoke-AdbScreenshot "02_library_track_then_search"

# 2.8 Back from fullscreen lyrics (should return to player, not home)
Write-Host "  [2.8] IMPOSSIBLE: Back from fullscreen lyrics..."
Invoke-Adb -Args @("shell", "am", "start", "-n", "$pkg/org.kivy.android.PythonActivity", "-e", "screen", "lyrics")
Start-Sleep 2
Invoke-AdbScreenshot "02_lyrics_open"
Invoke-Adb -Args @("shell", "input", "keyevent", "4")
Start-Sleep 1
Invoke-AdbScreenshot "02_lyrics_back"

# 2.9 Mini-player swipe dismiss while playing (should not stop playback)
Write-Host "  [2.9] IMPOSSIBLE: Mini-player dismiss during playback..."
Invoke-Adb -Args @("shell", "input", "tap", "180", "400")
Start-Sleep 2
Invoke-Adb -Args @("shell", "input", "swipe", "180", "1000", "180", "500", "300")
Start-Sleep 1
Invoke-AdbScreenshot "02_miniplayer_dismiss"
# Verify playback continues (check notification)
Invoke-AdbLogcat "*MediaSession*" "02_miniplayer_media.log"

# 
# PHASE 3: Playback & Streaming
# 
Write-Host [Environment]::NewLine + "=== PHASE 3: Playback and Streaming ===" -ForegroundColor Yellow

Write-Host "  [3.1] Play track from Home..."
Invoke-Adb -Args @("shell", "input", "tap", "60", "1100")
Start-Sleep 1
Invoke-Adb -Args @("shell", "input", "tap", "180", "400")
Start-Sleep 5
Invoke-AdbScreenshot "03_play_track"

Write-Host "  [3.2] Seek on timeline..."
Invoke-Adb -Args @("shell", "input", "swipe", "100", "850", "300", "850", "500")
Start-Sleep 1
Invoke-AdbScreenshot "03_seek"

Write-Host "  [3.3] Next / Previous..."
Invoke-Adb -Args @("shell", "input", "tap", "280", "900")
Start-Sleep 2
Invoke-Adb -Args @("shell", "input", "tap", "80", "900")
Start-Sleep 2
Invoke-AdbScreenshot "03_next_prev"

Write-Host "  [3.4] Shuffle / Repeat..."
Invoke-Adb -Args @("shell", "input", "tap", "340", "900")
Start-Sleep 1
Invoke-Adb -Args @("shell", "input", "tap", "20", "900")
Start-Sleep 1
Invoke-AdbScreenshot "03_shuffle_repeat"

Write-Host "  [3.5] Favorite toggle..."
Invoke-Adb -Args @("shell", "input", "tap", "340", "200")
Start-Sleep 1
Invoke-AdbScreenshot "03_favorite"

# 
# PHASE 4: Telemetry Verification
# 
Write-Host [Environment]::NewLine + "=== PHASE 4: Telemetry Verification ===" -ForegroundColor Yellow

Write-Host "  [4.1] Pull telemetry events..."
Invoke-AdbShell -CmdArgs @("cat", "/sdcard/Android/data/$pkg/files/telemetry/events.jsonl") -File "04_events.jsonl"
Invoke-AdbShell -CmdArgs @("cat", "/sdcard/Android/data/$pkg/files/telemetry/metrics.jsonl") -File "04_metrics.jsonl"

Write-Host "  [4.2] Check HTTP telemetry endpoint..."
Invoke-AdbShell -CmdArgs @("curl", "-s", "http://localhost:8080/v1/health") -File "04_http_health.json"
Invoke-AdbShell -CmdArgs @("curl", "-s", "http://localhost:8080/v1/events?limit=50") -File "04_http_events.json"

# Count user_action vs app_action rows
$events = Get-Content "$OutDir/04_events.jsonl" -ErrorAction SilentlyContinue
if ($events) {
    $userActions = ($events | Select-String '"type":"user_action"').Count
    $appActions = ($events | Select-String '"type":"app_action"').Count
    $domainEvents = ($events | Select-String '"type":"domain_event"').Count
    Write-Host "    user_action: $userActions, app_action: $appActions, domain_event: $domainEvents" -ForegroundColor Cyan
}

# 
# PHASE 5: Android Lifecycle
# 
Write-Host [Environment]::NewLine + "=== PHASE 5: Android Lifecycle ===" -ForegroundColor Yellow

Write-Host "  [5.1] Background app (Home key)..."
Invoke-Adb -Args @("shell", "input", "keyevent", "3")
Start-Sleep 3
Invoke-AdbLogcat "*MusicPlayback*" "05_background_service.log"
Invoke-AdbScreenshot "05_background"

Write-Host "  [5.2] Foreground via notification tap..."
Invoke-Adb -Args @("shell", "cmd", "notification", "post", "-S", "bigtext", "-t", "Melodify", "Test", "Playback") > $null
Start-Sleep 1
Invoke-Adb -Args @("shell", "am", "start", "-n", "$pkg/org.kivy.android.PythonActivity")
Start-Sleep 2
Invoke-AdbScreenshot "05_foreground_restore"

Write-Host "  [5.3] Media button (headset/Bluetooth simulation)..."
Invoke-Adb -Args @("shell", "input", "keyevent", "85")
Start-Sleep 1
Invoke-Adb -Args @("shell", "input", "keyevent", "87")
Start-Sleep 1
Invoke-Adb -Args @("shell", "input", "keyevent", "88")
Start-Sleep 1
Invoke-AdbScreenshot "05_media_buttons"

Write-Host "  [5.4] Noisy audio (headphone unplug)..."
Invoke-Adb -Args @("shell", "am", "broadcast", "-a", "android.media.AUDIO_BECOMING_NOISY")
Start-Sleep 2
Invoke-AdbScreenshot "05_noisy_audio"

# 
# PHASE 6: Performance & Frame Pacing
# 
Write-Host [Environment]::NewLine + "=== PHASE 6: Performance ===" -ForegroundColor Yellow

Write-Host "  [6.1] Scroll stress test (Home mood chips)..."
Invoke-Adb -Args @("shell", "input", "tap", "60", "1100")
Start-Sleep 1
for ($i=0; $i -lt 20; $i++) {
    Invoke-Adb -Args @("shell", "input", "swipe", "300", "300", "50", "300", "50")
    Start-Sleep 0.05
}
Invoke-AdbScreenshot "06_scroll_stress"

Write-Host "  [6.2] Rapid screen switching..."
for ($i=0; $i -lt 10; $i++) {
    Invoke-Adb -Args @("shell", "input", "tap", "60", "1100"); Start-Sleep 0.2
    Invoke-Adb -Args @("shell", "input", "tap", "180", "1100"); Start-Sleep 0.2
    Invoke-Adb -Args @("shell", "input", "tap", "300", "1100"); Start-Sleep 0.2
}
Invoke-AdbScreenshot "06_rapid_switch"

# 
# PHASE 7: Fonts & RTL / Devanagari
# 
Write-Host [Environment]::NewLine + "=== PHASE 7: Fonts and Devanagari ===" -ForegroundColor Yellow

Write-Host "  [7.1] Open Hindi lyrics..."
Invoke-Adb -Args @("shell", "am", "start", "-n", "$pkg/org.kivy.android.PythonActivity", "-e", "screen", "lyrics", "-e", "track", "hindi")
Start-Sleep 2
Invoke-AdbScreenshot "07_hindi_lyrics"

Write-Host "  [7.2] Search Hindi..."
Invoke-Adb -Args @("shell", "input", "tap", "180", "1100")
Start-Sleep 1
Invoke-Adb -Args @("shell", "input", "text", "hindi songs")
Start-Sleep 1
Invoke-Adb -Args @("shell", "input", "keyevent", "66")
Start-Sleep 3
Invoke-AdbScreenshot "07_search_hindi"

# 
# PHASE 8: Collect Final Evidence
# 
Write-Host [Environment]::NewLine + "=== PHASE 8: Evidence Collection ===" -ForegroundColor Yellow

Write-Host "  [8.1] Full logcat dump..."
Invoke-AdbOut -Args @("logcat", "-d", "-v", "time") -OutFile "$OutDir/full_logcat.log"

Write-Host "  [8.2] App info and version..."
Invoke-AdbShell -CmdArgs @("dumpsys", "package", $pkg) -File "package_info.log"

Write-Host "  [8.3] Memory info..."
Invoke-AdbShell -CmdArgs @("dumpsys", "meminfo", $pkg) -File "meminfo.log"

Write-Host "  [8.4] Battery stats..."
Invoke-AdbShell -CmdArgs @("dumpsys", "batterystats", $pkg) -File "batterystats.log"

# 
# Summary
# 
Write-Host [Environment]::NewLine + "---------------------------------------------------------------" -ForegroundColor Cyan
Write-Host "  DEVICE PASS COMPLETE" -ForegroundColor Cyan
Write-Host "  Evidence: $OutDir" -ForegroundColor Cyan
Write-Host "---------------------------------------------------------------" -ForegroundColor Cyan

Write-Host 'Next steps:' -ForegroundColor Green
Write-Host '  1. Review screenshots in output directory'
Write-Host '  2. Check events.jsonl for user_action and app_action coverage'
Write-Host '  3. Verify no crashes in full_logcat.log'
Write-Host '  4. Update OPEN_ITEMS.md with Device-verified status for OI-001,002,003'
Write-Host '  5. Archive evidence package to docs/archive/'
# Consolidated Android device pass for Melodify.
#
# Usage (from the Melodify/ directory):
#   powershell -ExecutionPolicy Bypass -File tools/device_pass.ps1 -Apk C:\path\to\melodify.apk
#   powershell -ExecutionPolicy Bypass -File tools/device_pass.ps1 -SkipInstall
#
# Why a script: every manual pass used to re-derive adb commands, and PowerShell
# `>` redirection writes UTF-16, which silently corrupts PNG/JSONL captures.
# All binary/text pulls below go through `cmd /c` so bytes are preserved.

param(
    [string]$Apk = "",
    [string]$Package = "org.shivam.music.melodify",
    [string]$OutDir = "",
    [switch]$SkipInstall,
    [switch]$SkipUninstall
)

$ErrorActionPreference = "Stop"

if (-not $OutDir) {
    $stamp = Get-Date -Format "yyyy-MM-dd_HHmm"
    $OutDir = Join-Path "Review_Package\06_Runtime_Evidence" "device_pass_$stamp"
}
$OutDir = [System.IO.Path]::GetFullPath($OutDir)
$TelemetryDir = Join-Path $OutDir "telemetry"
$AppLogDir = Join-Path $OutDir "app_logs"
New-Item -ItemType Directory -Force -Path $OutDir, $TelemetryDir, $AppLogDir | Out-Null

function Wait-Device {
    for ($i = 0; $i -lt 40; $i++) {
        $state = (& adb get-state 2>$null)
        if ($state -match "device") { return }
        Start-Sleep -Seconds 1
    }
    throw "No adb device after 40s. Reconnect USB, enable USB debugging, accept the RSA prompt."
}

function Shot([string]$Name) {
    $path = Join-Path $OutDir "$Name.png"
    cmd /c "adb exec-out screencap -p > `"$path`""
    Write-Host "  captured $Name.png"
}

function Tap([int]$X, [int]$Y, [int]$SettleMs = 700) {
    & adb shell input tap $X $Y | Out-Null
    Start-Sleep -Milliseconds $SettleMs
}

function Swipe([int]$X1, [int]$Y1, [int]$X2, [int]$Y2, [int]$DurationMs = 300) {
    & adb shell input swipe $X1 $Y1 $X2 $Y2 $DurationMs | Out-Null
    Start-Sleep -Milliseconds 700
}

function Pull-Text([string]$Cmd, [string]$Path) {
    cmd /c "$Cmd > `"$Path`""
}

Write-Host "Device pass -> $OutDir"
Wait-Device

if (-not $SkipInstall) {
    if (-not $Apk -or -not (Test-Path $Apk)) {
        throw "APK not found: '$Apk'. Pass -Apk <path> (or -SkipInstall to reuse the installed build)."
    }
    if (-not $SkipUninstall) {
        Write-Host "Uninstalling $Package (debug signing key rotates with buildozer.spec changes)"
        & adb uninstall $Package 2>$null | Out-Null
    }
    Write-Host "Installing $Apk"
    & adb install -r $Apk | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "adb install failed ($LASTEXITCODE)" }
}

& adb logcat -c | Out-Null
& adb shell am force-stop $Package | Out-Null
# Start from an empty telemetry log so the summary only reflects this pass.
cmd /c "adb shell run-as $Package rm -f files/telemetry/events.jsonl files/telemetry/metrics.jsonl files/telemetry/errors.jsonl > nul 2>&1"
Write-Host "Launching $Package"
& adb shell monkey -p $Package -c android.intent.category.LAUNCHER 1 | Out-Null
Start-Sleep -Seconds 14
Shot "01_cold_launch_home"

# Quick pick card (Home grid, first tile centre) - the tap that used to kill
# the app and later was swallowed by the hidden full-size loading skeleton.
Tap 285 930 1500
Shot "02_after_quick_pick_1s"
Start-Sleep -Seconds 4
Shot "03_player_after_5s"

# Back to Home, expect the mini player above the nav bar.
& adb shell input keyevent 4 | Out-Null
Start-Sleep -Seconds 1
Shot "04_back_home_miniplayer"

# Bottom navigation: Search, Library, Home.
Tap 540 2100 1200
Shot "05_search_tab"
Tap 900 2100 1200
Shot "06_library_tab"
Tap 180 2100 1200
Shot "07_home_again"

# Swipe the mini player down to dismiss it (must not open the player).
Swipe 540 1930 540 2210 320
Shot "08_miniplayer_swiped_down"

# Player screen: open it again and capture the Up Next / queue sheet.
Tap 540 1930 1500
Shot "09_player_reopened"

# Telemetry + logs (internal files dir requires run-as on a debuggable build).
Write-Host "Pulling telemetry via run-as"
Pull-Text "adb exec-out run-as $Package cat files/telemetry/events.jsonl" (Join-Path $TelemetryDir "events.jsonl")
Pull-Text "adb exec-out run-as $Package cat files/telemetry/metrics.jsonl" (Join-Path $TelemetryDir "metrics.jsonl")
Pull-Text "adb logcat -d" (Join-Path $OutDir "logcat.txt")
# `adb pull` writes progress to stderr; with $ErrorActionPreference = "Stop"
# that used to abort the script even though the file was pulled correctly.
$appLogPath = Join-Path $AppLogDir "kivy_music_app.log"
$prevEap = $ErrorActionPreference
$ErrorActionPreference = "Continue"
& adb pull "/sdcard/Android/data/$Package/files/logs/kivy_music_app.log" $appLogPath *> $null
$ErrorActionPreference = $prevEap

# Summarize: crashes and captured gestures must both be visible here.
$eventsPath = Join-Path $TelemetryDir "events.jsonl"
if (Test-Path $eventsPath) {
    $events = Get-Content $eventsPath | ForEach-Object { try { $_ | ConvertFrom-Json } catch { $null } } | Where-Object { $_ }
    $userActions = @($events | Where-Object { $_.category -eq "user_action" })
    $appActions = @($events | Where-Object { $_.category -eq "app_action" })
    $playback = @($events | Where-Object { $_.category -eq "playback" })
    $settings = @($events | Where-Object { $_.category -eq "settings" })
    $start = @($events | Where-Object { $_.name -eq "app_on_start" }) | Select-Object -Last 1
    Write-Host ""
    Write-Host "TELEMETRY SUMMARY"
    Write-Host "  events:       $($events.Count)"
    Write-Host "  user_action:  $($userActions.Count)"
    Write-Host "  app_action:   $($appActions.Count)"
    Write-Host "  playback:     $($playback.Count)"
    Write-Host "  settings:     $($settings.Count)"
    Write-Host "  touch_hook:   $($start.attrs.touch_hook)"
    Write-Host "  hook_error:   $($start.attrs.touch_hook_error)"
    $names = ($userActions | Group-Object name | Sort-Object Count -Descending | ForEach-Object { "$($_.Name)=$($_.Count)" }) -join ", "
    Write-Host "  gestures:     $names"
    $appNames = ($appActions | Group-Object name | Sort-Object Count -Descending | Select-Object -First 12 | ForEach-Object { "$($_.Name)=$($_.Count)" }) -join ", "
    Write-Host "  app actions:  $appNames"
} else {
    Write-Host "WARNING: no telemetry events pulled (check run-as / package name)."
}

$crashes = Select-String -Path (Join-Path $OutDir "logcat.txt") -Pattern "FATAL EXCEPTION|EXIT_SELF|UNCAUGHT EXCEPTION" -ErrorAction SilentlyContinue
if ($crashes) {
    Write-Host ""
    Write-Host "CRASH SIGNATURES FOUND:"
    $crashes | ForEach-Object { Write-Host "  $($_.Line)" }
} else {
    Write-Host "No crash signatures in logcat."
}

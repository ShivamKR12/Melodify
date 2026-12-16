"""Consolidated binary-safe Android device pass for Melodify.

Why this exists: the PowerShell device pass used `>` redirection, which turned
binary `adb exec-out screencap -p` output into UTF-16 text (all 37 captured
".png" files in the 2026-12-04 evidence package were actually ADB help text).
This helper writes raw bytes, fails loudly on non-PNG output, and records cold
start / tab-switch timing alongside screenshots and telemetry.

Usage:
    python -X utf8 tools/consolidated_device_pass.py <apk-path> [output-dir]
    python -X utf8 tools/consolidated_device_pass.py --phases=search_ime,background_resume [output-dir]
"""
import json
import os
import re
import struct
import subprocess
import sys
import time
from pathlib import Path

PKG = "org.shivam.music.melodify"
ACTIVITY = PKG + "/org.kivy.android.PythonActivity"
PERMS = (
    "android.permission.READ_MEDIA_AUDIO",
    "android.permission.POST_NOTIFICATIONS",
    "android.permission.READ_EXTERNAL_STORAGE",
    "android.permission.WRITE_EXTERNAL_STORAGE",
)


def adb(serial, *args, timeout=60):
    return subprocess.run(
        ["adb", "-s", serial, *args], capture_output=True, timeout=timeout
    )


def screenshot(serial, out_dir, name):
    data = subprocess.run(
        ["adb", "-s", serial, "exec-out", "screencap", "-p"],
        capture_output=True,
        timeout=60,
    ).stdout
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise RuntimeError(f"screencap {name} returned {len(data)} non-PNG bytes: {data[:60]!r}")
    path = os.path.join(out_dir, name + ".png")
    with open(path, "wb") as fh:
        fh.write(data)
    return struct.unpack(">II", data[16:24])


def telemetry(serial):
    for _ in range(3):
        proc = subprocess.run(
            ["adb", "-s", serial, "shell", "run-as", PKG, "cat", "files/telemetry/events.jsonl"],
            capture_output=True,
            timeout=60,
        )
        out = proc.stdout.decode("utf-8", "ignore")
        events = []
        for line in out.splitlines():
            if line.strip().startswith("{"):
                try:
                    events.append(json.loads(line))
                except json.JSONDecodeError:
                    pass
        if proc.returncode == 0 and (events or not out.strip()):
            return events
        time.sleep(0.15)
    return []


def last_telemetry_seq(serial):
    ev = telemetry(serial)
    return max((e.get("seq", 0) for e in ev), default=0)


def events_since(serial, seq):
    return [e for e in telemetry(serial) if e.get("seq", 0) > seq]


def wait_for_home(serial, limit=60):
    """Wait until Home has finished loading (splash_ready) and nav controls are enabled."""
    start = time.monotonic()
    while time.monotonic() - start < limit:
        events = telemetry(serial)
        if any(e.get("name") == "splash_ready" for e in events):
            return round((time.monotonic() - start) * 1000.0, 1)
        if any(
            e.get("attrs", {}).get("to") == "home" for e in events if e.get("name") == "screen_navigate"
        ):
            return round((time.monotonic() - start) * 1000.0, 1)
        time.sleep(0.5)
    return None


def tap(serial, w, h, fx, fy):
    adb(serial, "shell", "input", "tap", str(int(w * fx)), str(int(h * fy)))


def run_system_state_probe(serial, out_dir, trigger):
    """Run tools/system_state_probe.py via subprocess and copy results."""
    script = Path(__file__).parent / "system_state_probe.py"
    cmd = [
        sys.executable, str(script),
        "--serial", serial,
        "--package", PKG,
        "--output", out_dir,
        "--trigger", trigger,
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    if result.returncode != 0:
        print(f"  [system_state_probe] {trigger} failed: {result.stderr[:200]}")
    else:
        # Find and copy the latest probe output
        probe_dirs = sorted(Path(out_dir).glob("probe_*"))
        if probe_dirs:
            latest = probe_dirs[-1]
            target = Path(out_dir) / f"system_state_probe_{trigger}"
            import shutil
            if target.exists():
                shutil.rmtree(target)
            shutil.copytree(latest, target)
            print(f"  [system_state_probe] {trigger} -> {target}")


def install_apk(serial, apk):
    print(f"[install] Uninstalling old APK...")
    adb(serial, "uninstall", PKG)
    print(f"[install] Installing {apk}...")
    inst = adb(serial, "install", "-r", apk)
    if b"Success" not in inst.stdout:
        print("INSTALL FAILED:", inst.stdout.decode(), inst.stderr.decode())
        return False
    for perm in PERMS:
        adb(serial, "shell", "pm", "grant", PKG, perm)
    return True


def cold_start(serial, out_dir):
    """Phase: Cold start"""
    print("[phase] Cold start")
    results = {}
    
    start_result = adb(serial, "shell", "am", "start", "-W", "-n", ACTIVITY)
    results["am_start_W"] = start_result.stdout.decode("utf-8", "ignore").strip()
    home_ms = wait_for_home(serial)
    results["home_visible_ms"] = home_ms
    w, h = screenshot(serial, out_dir, "01_home")
    for i in range(16):
        time.sleep(0.5)
        screenshot(serial, out_dir, f"00_startup_{i:02d}")
    
    run_system_state_probe(serial, out_dir, "cold_start")
    return results, w, h


def nav_timing(serial, out_dir, w, h):
    """Phase: Navigation timing"""
    print("[phase] Navigation timing")
    results = {}
    
    for screen, fx in (("search", 0.5), ("library", 0.82), ("home", 0.18)):
        since_seq = last_telemetry_seq(serial)
        t0 = time.monotonic()
        tap(serial, w, h, fx, 0.885)
        deadline = t0 + 5
        while time.monotonic() < deadline:
            new = events_since(serial, since_seq)
            if any(
                e.get("name") == "screen_navigate" and e.get("attrs", {}).get("to") == screen
                for e in new
            ):
                results[f"switch_to_{screen}_ms"] = round((time.monotonic() - t0) * 1000, 1)
                break
            time.sleep(0.1)
        screenshot(serial, out_dir, f"02_nav_{screen}")
    
    run_system_state_probe(serial, out_dir, "nav")
    return results


def _poll_for_events(serial, since_seq, target_names, deadline_s=3.0, poll_interval=0.1):
    """Poll telemetry for any of the target event names.
    
    OI-065: Shared polling helper with deadline for reliable state detection.
    Returns list of matched event names, or empty list on timeout.
    """
    deadline = time.monotonic() + deadline_s
    while time.monotonic() < deadline:
        ev_slice = events_since(serial, since_seq)
        matched = [e.get("name") for e in ev_slice if e.get("name") in target_names]
        if matched:
            return matched
        time.sleep(poll_interval)
    return []


def library_sub_screens(serial, out_dir, w, h):
    """Phase: Library sub-screens"""
    print("[phase] Library sub-screens")
    results = {}
    
    tap(serial, w, h, 0.83, 0.885)
    time.sleep(1.5)
    for name, fx, fy in (
        ("favorites", 0.50, 0.30), ("artists", 0.17, 0.45),
        ("most_played", 0.50, 0.45), ("downloaded", 0.83, 0.45),
    ):
        since_seq = last_telemetry_seq(serial)
        tap(serial, w, h, fx, fy)
        
        # OI-065: Poll for screen_switch_complete with deadline instead of fixed sleep
        target_events = {
            "favorites": {"screen_switch_complete", "app.show_favorites", "show_favorites"},
            "artists": {"screen_switch_complete", "app.open_artist", "open_artist"},
            "most_played": {"screen_switch_complete", "app.show_downloaded", "show_downloaded"},
            "downloaded": {"screen_switch_complete", "app.show_downloaded", "show_downloaded"},
        }.get(name, {"screen_switch_complete"})
        
        matched = _poll_for_events(serial, since_seq, target_events, deadline_s=3.5)
        time.sleep(0.6)
        results[f"card_{name}"] = [
            e.get("name") for e in events_since(serial, since_seq)
            if e.get("category") in ("app_action", "user_action", "lifecycle")
            and e.get("name") in (
                "app.show_favorites", "app.open_artist", "app.show_downloaded", "app.shelf_play",
                "shelf_play", "screen_navigate", "tap", "screen_switch_complete",
                "show_favorites", "open_artist", "show_downloaded"
            )
        ][:5]
        screenshot(serial, out_dir, f"03_{name}")
        adb(serial, "shell", "input", "keyevent", "4")
        time.sleep(1.2)
    
    run_system_state_probe(serial, out_dir, "library")
    return results


def mini_player_dismiss(serial, out_dir, w, h):
    """Phase: Mini-player swipe-down dismiss

    Polling fix (OI-065): Use telemetry event polling with deadline instead
    of fixed sleeps for more reliable state detection.
    """
    print("[phase] Mini-player swipe-down dismiss")
    results = {}
    
    # Tap mini-player to expand
    tap(serial, w, h, 0.17, 0.885)
    time.sleep(1.0)
    
    # Tap play area
    since_play_seq = last_telemetry_seq(serial)
    tap(serial, w, h, 0.25, 0.44)
    
    # Poll for screen transition with deadline (fixes flaky fixed sleeps)
    entered_player_events = _poll_for_events(
        serial, since_play_seq, 
        {"screen_switch_complete"}, 
        deadline_s=4.0, poll_interval=0.1
    )
    entered_player = any(
        e.get("attrs", {}).get("to") == "player"
        for e in events_since(serial, since_play_seq)
        if e.get("name") == "screen_switch_complete"
    )
    time.sleep(0.5)  # Brief settle
    screenshot(serial, out_dir, "04_player_playing")
    
    if entered_player:
        since_back_seq = last_telemetry_seq(serial)
        adb(serial, "shell", "input", "keyevent", "4")  # Back to mini-player
        _poll_for_events(serial, since_back_seq, {"screen_switch_complete"}, deadline_s=3.0)
        time.sleep(0.5)
    screenshot(serial, out_dir, "04_mini_player_visible")
    
    # Swipe down to dismiss
    since_swipe_seq = last_telemetry_seq(serial)
    adb(serial, "shell", "input", "swipe", str(int(w * 0.5)), str(int(h * 0.81)),
        str(int(w * 0.5)), str(int(h * 0.89)), "350")
    
    # Poll for dismiss events with deadline using shared helper
    dismiss_event_names = {
        "mini_player_dismiss", "app.dismiss_mini_player", 
        "track_play_intent", "app.track_play_intent"
    }
    matched = _poll_for_events(serial, since_swipe_seq, dismiss_event_names, deadline_s=3.0)
    # Also check for dismiss in name
    all_dismiss = matched + [
        e.get("name") for e in events_since(serial, since_swipe_seq)
        if "dismiss" in str(e.get("name", "")).lower()
    ]
    results["swipe_dismiss_events"] = all_dismiss[:5]
    time.sleep(0.5)
    screenshot(serial, out_dir, "05_after_swipe_dismiss")
    
    run_system_state_probe(serial, out_dir, "mini_player")
    return results


def search_ime_focus(serial, out_dir, w, h):
    """Phase: Search focus + IME (OI-064)

    Nav order fix (OI-065): Navigate to Search tab -> tap Search pill ->
    wait for IME -> capture -> type -> capture -> dismiss IME with back key.
    """
    print("[phase] Search IME focus")
    results = {}

    # Step 0: Switch to Search bottom-nav tab first so pill tap targets SearchScreen.
    since_seq = last_telemetry_seq(serial)
    tap(serial, w, h, 0.5, 0.885)
    _poll_for_events(serial, since_seq, {"screen_navigate"}, deadline_s=3.0)
    time.sleep(0.4)
    screenshot(serial, out_dir, "06_search_screen")

    # Step 1: Tap Search pill (top center-left, avoiding filter button) to focus
    tap(serial, w, h, 0.42, 0.08)
    time.sleep(1.0)  # Wait for focus + IME to appear
    
    # Step 2: Capture IME state BEFORE typing (fixes nav order)
    screenshot(serial, out_dir, "06_search_focused")
    run_system_state_probe(serial, out_dir, "search_ime_focused")
    
    # Step 3: Type text
    adb(serial, "shell", "input", "text", "test%ssong")
    time.sleep(0.5)
    screenshot(serial, out_dir, "06_search_typed")
    
    # Step 4: Capture IME state AFTER typing
    run_system_state_probe(serial, out_dir, "search_ime_typed")
    
    # Step 5: Dismiss IME with back key
    adb(serial, "shell", "input", "keyevent", "4")  # Back
    time.sleep(0.5)
    screenshot(serial, out_dir, "06_search_dismissed")
    
    return results


def background_resume(serial, out_dir, w, h):
    """Phase: Background→Resume probe (HOME + 3s wait + am start) (OI-064)"""
    print("[phase] Background→Resume")
    results = {}
    
    # 1. Send HOME key to background app
    print("  Sending HOME key...")
    adb(serial, "shell", "input", "keyevent", "KEYCODE_HOME")
    time.sleep(1)
    screenshot(serial, out_dir, "07_after_home")
    run_system_state_probe(serial, out_dir, "on_pause")
    
    # 2. Wait 3s (simulate background time)
    print("  Sleeping 3s (background)...")
    time.sleep(3)
    
    # 3. Resume via am start (simulates launcher tap)
    print("  Resuming via am start...")
    adb(serial, "shell", "am", "start", "-n", ACTIVITY)
    time.sleep(2)
    
    screenshot(serial, out_dir, "07_after_resume")
    run_system_state_probe(serial, out_dir, "on_resume")
    
    # 4. Wait for repaint/settle
    time.sleep(2)
    screenshot(serial, out_dir, "07_resume_settled")
    run_system_state_probe(serial, out_dir, "resume_settled")
    
    return results


def check_telecom_live_calls(serial):
    """Guard: an active call silently redirects ADB taps to the Phone app."""
    telecom = adb(serial, "shell", "dumpsys", "telecom").stdout.decode("utf-8", "ignore")
    lines = telecom.splitlines()
    live = ""
    try:
        start = next(i for i, l in enumerate(lines) if l.strip().startswith("mCalls:"))
        end = next(i for i, l in enumerate(lines[start + 1:], start + 1) if "mCallAudioManager:" in l)
        live = "\n".join(lines[start + 1:end])
    except StopIteration:
        pass
    active = re.findall(r"state=(ACTIVE|RINGING|DIALING|CONNECTING)", live)
    return active


def main():
    import argparse
    parser = argparse.ArgumentParser(description="Consolidated device pass")
    parser.add_argument("apk", nargs="?", help="APK path (for full install+run)")
    parser.add_argument("out_dir", nargs="?", default="docs/device_pass/final", help="Output directory")
    parser.add_argument("--phases", help="Comma-separated phases to run (search_ime,background_resume)")
    parser.add_argument("--serial", help="Device serial (default MELODIFY_DEVICE env or RZCY91AQGKW)")
    args = parser.parse_args()
    
    out_dir = os.path.abspath(args.out_dir)
    os.makedirs(out_dir, exist_ok=True)
    serial = args.serial or os.environ.get("MELODIFY_DEVICE", "RZCY91AQGKW")
    
    results = {"serial": serial, "checks": {}}
    
    # Telecom guard
    active = check_telecom_live_calls(serial)
    if active:
        print(f"ABORT: {len(active)} live call(s) — wait until the device is free.")
        return 3
    
    # Determine phases to run
    if args.apk:
        # Full pass with install
        if not install_apk(serial, os.path.abspath(args.apk)):
            return 1
        
        cold_results, w, h = cold_start(serial, out_dir)
        results["checks"].update(cold_results)
        
        nav_results = nav_timing(serial, out_dir, w, h)
        results["checks"].update(nav_results)
        
        lib_results = library_sub_screens(serial, out_dir, w, h)
        results["checks"].update(lib_results)
        
        mp_results = mini_player_dismiss(serial, out_dir, w, h)
        results["checks"].update(mp_results)
    else:
        # Get screen dimensions from a screenshot
        w, h = screenshot(serial, out_dir, "_dims")
    
    # Optional phases
    phases_to_run = []
    if args.phases:
        phases_to_run = [p.strip() for p in args.phases.split(",")]
    else:
        # Default to new phases for Wave 2
        phases_to_run = ["search_ime", "background_resume"]
    
    for phase in phases_to_run:
        if phase == "search_ime":
            results["checks"].update(search_ime_focus(serial, out_dir, w, h))
        elif phase == "background_resume":
            results["checks"].update(background_resume(serial, out_dir, w, h))
        else:
            print(f"Unknown phase: {phase}")
    
    # Save telemetry events
    with open(os.path.join(out_dir, "events.jsonl"), "w", encoding="utf-8") as fh:
        for e in telemetry(serial):
            fh.write(json.dumps(e, ensure_ascii=False) + "\n")
    with open(os.path.join(out_dir, "results.json"), "w", encoding="utf-8") as fh:
        json.dump(results, fh, indent=2, ensure_ascii=False)
    print(json.dumps(results, indent=2, ensure_ascii=False))
    
    # Only enforce the 9 full-pass keys on a full APK run (args.apk provided)
    if args.apk:
        missing = [
            k for k in (
                "home_visible_ms", "switch_to_search_ms", "switch_to_library_ms",
                "switch_to_home_ms", "card_favorites", "card_artists",
                "card_most_played", "card_downloaded", "swipe_dismiss_events",
            )
            if not results["checks"].get(k)
        ]
        if missing:
            print("FAILED CHECKS (empty telemetry):", missing)
            return 1
    else:
        print("[consolidated_device_pass] Phase-only run — skipping full-pass key enforcement")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
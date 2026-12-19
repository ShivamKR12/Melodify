"""Consolidated binary-safe Android device pass for Melodify.

Why this exists: the PowerShell device pass used `>` redirection, which turned
binary `adb exec-out screencap -p` output into UTF-16 text (all 37 captured
".png" files in the 2026-12-04 evidence package were actually ADB help text).
This helper writes raw bytes, fails loudly on non-PNG output, and records cold
start / tab-switch timing alongside screenshots and telemetry.

Usage:
    python -X utf8 tools/consolidated_device_pass.py <apk-path> [output-dir]
    python -X utf8 tools/consolidated_device_pass.py --phases=search_ime,background_resume,library_sheet [output-dir]
    python -X utf8 tools/consolidated_device_pass.py --apk <apk-path> [output-dir]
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


def wait_for_home(serial, limit=60, prev_session_ids=None):
    """Wait until Home has finished loading (splash_ready) for the newly launched session."""
    start = time.monotonic()
    stale = set(prev_session_ids or ())
    while time.monotonic() - start < limit:
        events = [e for e in telemetry(serial) if not stale or e.get("session_id") not in stale]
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
    
    prev_sessions = {e.get("session_id") for e in telemetry(serial) if e.get("session_id")}
    start_result = adb(serial, "shell", "am", "start", "-W", "-n", ACTIVITY)
    results["am_start_W"] = start_result.stdout.decode("utf-8", "ignore").strip()
    home_ms = wait_for_home(serial, prev_session_ids=prev_sessions)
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
        deadline = t0 + 6.5
        while time.monotonic() < deadline:
            new = events_since(serial, since_seq)
            if any(
                e.get("name") in ("screen_navigate", "screen_switch_complete")
                and e.get("attrs", {}).get("to") == screen
                for e in new
            ):
                results[f"switch_to_{screen}_ms"] = round((time.monotonic() - t0) * 1000, 1)
                break
            time.sleep(0.15)
        if f"switch_to_{screen}_ms" not in results:
            # One extra flush poll in case the background telemetry writer just rotated/flushed
            time.sleep(0.35)
            new = events_since(serial, since_seq)
            if any(
                e.get("name") in ("screen_navigate", "screen_switch_complete")
                and e.get("attrs", {}).get("to") == screen
                for e in new
            ):
                results[f"switch_to_{screen}_ms"] = round((time.monotonic() - t0) * 1000, 1)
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
    
    # Poll for screen transition with deadline (accept both screen_navigate & screen_switch_complete)
    _poll_for_events(
        serial, since_play_seq,
        {"screen_navigate", "screen_switch_complete"},
        deadline_s=5.0, poll_interval=0.15,
    )
    entered_player = any(
        e.get("attrs", {}).get("to") == "player"
        for e in events_since(serial, since_play_seq)
        if e.get("name") in ("screen_navigate", "screen_switch_complete")
    )
    time.sleep(0.6)  # Brief settle
    screenshot(serial, out_dir, "04_player_playing")

    if entered_player:
        # Leave Player to expose Home + MiniPlayer
        since_back_seq = last_telemetry_seq(serial)
        adb(serial, "shell", "input", "keyevent", "4")
        _poll_for_events(
            serial, since_back_seq,
            {"screen_navigate", "screen_switch_complete"},
            deadline_s=3.5,
        )
        time.sleep(0.6)
    screenshot(serial, out_dir, "04_mini_player_visible")

    # Swipe down to dismiss
    since_swipe_seq = last_telemetry_seq(serial)
    adb(serial, "shell", "input", "swipe", str(int(w * 0.5)), str(int(h * 0.81)),
        str(int(w * 0.5)), str(int(h * 0.89)), "350")

    # Poll for dismiss/pause events with deadline
    dismiss_event_names = {
        "mini_player_dismiss", "dismiss_mini_player", "app.dismiss_mini_player",
        "playback_pause", "track_play_intent", "app.track_play_intent",
    }
    matched = _poll_for_events(serial, since_swipe_seq, dismiss_event_names, deadline_s=4.0, poll_interval=0.15)
    all_dismiss = list(matched)
    for e in events_since(serial, since_swipe_seq):
        ename = str(e.get("name", ""))
        if ("dismiss" in ename.lower() or ename == "playback_pause") and ename not in all_dismiss:
            all_dismiss.append(ename)
    results["swipe_dismiss_events"] = all_dismiss[:5]
    time.sleep(0.5)
    screenshot(serial, out_dir, "05_after_swipe_dismiss")
    
    run_system_state_probe(serial, out_dir, "mini_player")
    return results


def library_sheet(serial, out_dir, w, h):
    """Phase: Sheet dismiss -> touch restoration verification (OI-062 / OI-069).

    Ensures a real MDBottomSheet (Player Track Options or Library Playlist dialog)
    opens, closes cleanly on Back, and leaves underlying touch routing responsive
    when subsequently tapping Library -> Favorites.
    """
    print("[phase] Library & Sheet touch-restore verification (OI-062)")
    results = {}

    # 0. Dismiss IME if left open from Search and return to Home cleanly
    imm_dump = adb(serial, "shell", "dumpsys", "input_method").stdout.decode("utf-8", "ignore")
    if "mInputShown=true" in imm_dump:
        adb(serial, "shell", "input", "keyevent", "4")
        time.sleep(0.5)
    tap(serial, w, h, 0.17, 0.885)
    time.sleep(0.6)
    # 1. Open Player from Home shelf track and launch Track Options bottom sheet
    since_play = last_telemetry_seq(serial)
    tap(serial, w, h, 0.25, 0.44)
    _poll_for_events(serial, since_play, {"screen_navigate", "screen_switch_complete"}, deadline_s=4.0)
    time.sleep(0.5)

    since_sheet = last_telemetry_seq(serial)
    tap(serial, w, h, 0.885, 0.073)  # Top-right dots-vertical on Player
    _poll_for_events(serial, since_sheet, {"show_track_options", "app.show_track_options"}, deadline_s=3.0)
    time.sleep(0.6)
    screenshot(serial, out_dir, "10_sheet_track_options_open")

    # Dismiss sheet with hardware Back
    adb(serial, "shell", "input", "keyevent", "4")
    time.sleep(0.6)
    screenshot(serial, out_dir, "10_sheet_track_options_closed")

    # Tap Player top-left chevron-down to prove touch works immediately after sheet close
    since_back = last_telemetry_seq(serial)
    tap(serial, w, h, 0.115, 0.073)
    back_ok = _poll_for_events(serial, since_back, {"screen_navigate", "screen_switch_complete", "go_back", "app.go_back"}, deadline_s=3.0)
    time.sleep(0.5)

    # 2. Switch to Library tab and tap Favorites card cleanly
    since_lib = last_telemetry_seq(serial)
    tap(serial, w, h, 0.83, 0.885)
    _poll_for_events(serial, since_lib, {"screen_navigate"}, deadline_s=3.0)
    time.sleep(0.5)
    screenshot(serial, out_dir, "10_library_tab")

    since_fav = last_telemetry_seq(serial)
    tap(serial, w, h, 0.50, 0.30)  # Favorites card
    fav_ok = _poll_for_events(serial, since_fav, {"screen_navigate", "screen_switch_complete", "show_favorites", "app.show_favorites"}, deadline_s=3.0)
    time.sleep(0.5)
    screenshot(serial, out_dir, "10_library_favorites_after_sheet")
    adb(serial, "shell", "input", "keyevent", "4")
    time.sleep(0.5)

    results["sheet_back_touch_restored"] = bool(back_ok)
    results["library_favorites_after_sheet"] = bool(fav_ok)
    run_system_state_probe(serial, out_dir, "library_sheet")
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


def _resolve_cli_paths(positionals, apk_flag=None, out_flag=None):
    """Disambiguate optional positional [apk] [out_dir] without mistaking a directory for an APK."""
    apk_path = apk_flag
    out_dir = out_flag
    for item in positionals or ():
        if not item:
            continue
        if item.lower().endswith(".apk") and apk_path is None:
            apk_path = item
        elif out_dir is None:
            out_dir = item
        elif apk_path is None:
            apk_path = item
    return apk_path, (out_dir or "docs/device_pass/final")


def main():
    import argparse
    parser = argparse.ArgumentParser(description="Consolidated device pass")
    parser.add_argument("paths", nargs="*", help="Optional [apk-path] and/or [output-dir]")
    parser.add_argument("--apk", dest="apk_opt", help="Explicit APK path (for full install+run)")
    parser.add_argument("--out-dir", dest="out_opt", help="Explicit output directory")
    parser.add_argument("--phases", help="Comma-separated phases to run (search_ime,background_resume,library_sheet)")
    parser.add_argument("--serial", help="Device serial (default MELODIFY_DEVICE env or RZCY91AQGKW)")
    args = parser.parse_args()

    apk_path, chosen_out_dir = _resolve_cli_paths(args.paths, apk_flag=args.apk_opt, out_flag=args.out_opt)
    out_dir = os.path.abspath(chosen_out_dir)
    os.makedirs(out_dir, exist_ok=True)
    serial = args.serial or os.environ.get("MELODIFY_DEVICE", "RZCY91AQGKW")
    
    results = {"serial": serial, "checks": {}}
    
    # Telecom guard
    active = check_telecom_live_calls(serial)
    if active:
        print(f"ABORT: {len(active)} live call(s) — wait until the device is free.")
        return 3
    
    # Determine phases to run
    if apk_path:
        # Full pass with install
        if not install_apk(serial, os.path.abspath(apk_path)):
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
        # Default phases when APK is installed or running full Wave 2-5 phases
        phases_to_run = ["search_ime", "background_resume", "library_sheet"]
    
    for phase in phases_to_run:
        if phase == "search_ime":
            results["checks"].update(search_ime_focus(serial, out_dir, w, h))
        elif phase == "background_resume":
            results["checks"].update(background_resume(serial, out_dir, w, h))
        elif phase == "library_sheet":
            results["checks"].update(library_sheet(serial, out_dir, w, h))
        else:
            print(f"Unknown phase: {phase}")
    
    # Save telemetry events
    with open(os.path.join(out_dir, "events.jsonl"), "w", encoding="utf-8") as fh:
        for e in telemetry(serial):
            fh.write(json.dumps(e, ensure_ascii=False) + "\n")
    with open(os.path.join(out_dir, "results.json"), "w", encoding="utf-8") as fh:
        json.dump(results, fh, indent=2, ensure_ascii=False)
    print(json.dumps(results, indent=2, ensure_ascii=False))
    
    # Only enforce the 9 full-pass keys on a full APK run (apk_path provided)
    if apk_path:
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
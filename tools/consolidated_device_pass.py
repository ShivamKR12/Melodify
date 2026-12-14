"""Consolidated binary-safe Android device pass for Melodify.

Why this exists: the PowerShell device pass used `>` redirection, which turned
binary `adb exec-out screencap -p` output into UTF-16 text (all 37 captured
".png" files in the 2026-12-04 evidence package were actually ADB help text).
This helper writes raw bytes, fails loudly on non-PNG output, and records cold
start / tab-switch timing alongside screenshots and telemetry.

Usage:
    python -X utf8 tools/consolidated_device_pass.py <apk-path> [output-dir]
"""
import json
import os
import re
import struct
import subprocess
import sys
import time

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
    out = subprocess.run(
        ["adb", "-s", serial, "shell", "run-as", PKG, "cat", "files/telemetry/events.jsonl"],
        capture_output=True,
        timeout=60,
    ).stdout.decode("utf-8", "ignore")
    events = []
    for line in out.splitlines():
        if line.strip().startswith("{"):
            try:
                events.append(json.loads(line))
            except json.JSONDecodeError:
                pass
    return events


def wait_for_home(serial, limit=60):
    """Wait for Home screen to be visible and ready.

    The app starts on "home" (set during bootstrap), so no screen_navigate
    event fires for the initial Home. Use app_on_start as the direct proxy
    since bootstrap completes when Home is ready to render.
    """
    start = time.monotonic()
    while time.monotonic() - start < limit:
        events = telemetry(serial)
        # Signal 1: app_on_start means bootstrap completed and Home is ready
        for e in events:
            if e.get("name") == "app_on_start":
                # Return time since adb start (approximate cold start time)
                return round((time.monotonic() - start) * 1000.0, 1)
        # Signal 2: splash_ready from perf telemetry (DEC-026)
        if any(e.get("name") == "splash_ready" for e in events):
            return round((time.monotonic() - start) * 1000.0, 1)
        # Signal 3: explicit screen_navigate TO home (for non-cold-start cases)
        if any(
            e.get("attrs", {}).get("to") == "home" for e in events if e.get("name") == "screen_navigate"
        ):
            return round((time.monotonic() - start) * 1000.0, 1)
        time.sleep(0.5)
    return None


def tap(serial, w, h, fx, fy):
    adb(serial, "shell", "input", "tap", str(int(w * fx)), str(int(h * fy)))


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    apk = os.path.abspath(sys.argv[1])
    out_dir = os.path.abspath(sys.argv[2] if len(sys.argv) > 2 else "docs/device_pass/final")
    os.makedirs(out_dir, exist_ok=True)
    serial = os.environ.get("MELODIFY_DEVICE", "RZCY91AQGKW")
    results = {"serial": serial, "apk": apk, "checks": {}}

    # Guard: an active call silently redirects ADB taps to the Phone app.
    # Only inspect the LIVE mCalls block — dumpsys telecom also dumps hours of
    # call history with state=ACTIVE strings that cause false positives.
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
    if active:
        print(f"ABORT: {len(active)} live call(s) — wait until the device is free.")
        return 3

    print("[1] Installing", apk)
    adb(serial, "uninstall", PKG)
    inst = adb(serial, "install", "-r", apk)
    if b"Success" not in inst.stdout:
        print("INSTALL FAILED:", inst.stdout.decode(), inst.stderr.decode())
        return 1
    for perm in PERMS:
        adb(serial, "shell", "pm", "grant", PKG, perm)

    print("[2] Cold start")
    start_result = adb(serial, "shell", "am", "start", "-W", "-n", ACTIVITY)
    results["am_start_W"] = start_result.stdout.decode("utf-8", "ignore").strip()
    home_ms = wait_for_home(serial)
    results["checks"]["home_visible_ms"] = home_ms
    w, h = screenshot(serial, out_dir, "01_home")
    for i in range(16):
        time.sleep(0.5)
        screenshot(serial, out_dir, f"00_startup_{i:02d}")

    print("[3] Navigation timing")
    for screen, fx in (("search", 0.5), ("library", 0.82), ("home", 0.18)):
        before = len(telemetry(serial))
        t0 = time.monotonic()
        tap(serial, w, h, fx, 0.885)
        deadline = t0 + 5
        while time.monotonic() < deadline:
            new = telemetry(serial)[before:]
            if any(
                e.get("name") == "screen_navigate" and e.get("attrs", {}).get("to") == screen
                for e in new
            ):
                results["checks"][f"switch_to_{screen}_ms"] = round((time.monotonic() - t0) * 1000, 1)
                break
            time.sleep(0.1)
        screenshot(serial, out_dir, f"02_nav_{screen}")

    print("[4] Library sub-screens")
    tap(serial, w, h, 0.82, 0.885)
    time.sleep(1.5)
    # Corrected coordinates based on actual library.kv layout:
    # Top app bar (small): 48dp, lib_overview_content padding 8dp
    # Favorites card: 120dp at y=56-176dp (center ~0.18 on 640dp)
    # Grid row (3 cols): 112dp at y=188-300dp (center ~0.38)
    #   Artists (col 0): x~0.17, Most Played (col 1): x~0.5, Downloaded (col 2): x~0.83
    for name, fx, fy in (
        ("favorites", 0.50, 0.18), ("artists", 0.17, 0.38),
        ("most_played", 0.50, 0.38), ("downloaded", 0.83, 0.38),
    ):
        before = len(telemetry(serial))
        tap(serial, w, h, fx, fy)
        time.sleep(1.5)
        results["checks"][f"card_{name}"] = [
            e.get("name") for e in telemetry(serial)[before:]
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

    print("[5] Mini-player swipe-down dismiss")
    adb(serial, "shell", "input", "keyevent", "4")
    time.sleep(1)
    # Tap a quick-pick row (header ~150dp + kicker 24dp + title 32dp + grid center 144dp = 350dp / 640dp ≈ 0.55)
    tap(serial, w, h, 0.5, 0.55)
    time.sleep(2.5)
    screenshot(serial, out_dir, "04_mini_player_visible")
    # Mini player at bottom (72dp on 640dp screen): center y ~0.94, swipe DOWN from ~0.90 to ~0.98
    adb(serial, "shell", "input", "swipe", str(int(w * 0.5)), str(int(h * 0.90)),
        str(int(w * 0.5)), str(int(h * 0.98)), "400")
    time.sleep(1.5)
    results["checks"]["swipe_dismiss_events"] = [
        e.get("name") for e in telemetry(serial)[-20:]
        if "dismiss" in str(e.get("name", "")).lower()
        or e.get("name") in ("mini_player_dismiss", "track_play_intent", "app.track_play_intent")
    ]
    screenshot(serial, out_dir, "05_after_swipe_dismiss")

    with open(os.path.join(out_dir, "events.jsonl"), "w", encoding="utf-8") as fh:
        for e in telemetry(serial):
            fh.write(json.dumps(e, ensure_ascii=False) + "\n")
    with open(os.path.join(out_dir, "results.json"), "w", encoding="utf-8") as fh:
        json.dump(results, fh, indent=2, ensure_ascii=False)
    print(json.dumps(results, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

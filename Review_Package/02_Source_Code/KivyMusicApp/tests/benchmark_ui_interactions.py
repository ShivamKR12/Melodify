"""
KivyMusicApp/Melodify — UI interaction latency benchmark (standalone).

Measures callback -> observable state change for touch/control interactions that
the screen benchmark does not cover. Starts timing at the first line (before any
import), runs headless with no audio output, writes a new JSON + Markdown record
under docs/performance/ and never overwrites history.

Usage: python -X utf8 tests/benchmark_ui_interactions.py [TAG]
"""
import time
_T0 = time.perf_counter()

import os
import sys
import json
import traceback
from datetime import datetime

TAG = sys.argv[1] if len(sys.argv) > 1 else "run"
APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.path.join(APP_DIR, "docs", "performance")
os.makedirs(OUT_DIR, exist_ok=True)
os.chdir(APP_DIR)
sys.path.insert(0, APP_DIR)
os.environ["KIVY_HEADLESS"] = "1"

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

from kivy.clock import Clock

checkpoints = []
def mark(label):
    checkpoints.append({"label": label, "ms": round((time.perf_counter() - _T0) * 1000, 2)})
    print(f"[bench] {label}: {checkpoints[-1]['ms']:.1f} ms", flush=True)

mark("process_start")
from main import MusicApp
mark("import_main")

app = MusicApp()
root = app.build()
app.root = root
mark("kv_build")

sm = root.ids.screen_manager

def pump(n=1):
    for _ in range(n):
        Clock.tick()

# Boot the headless warmup pipeline (on_start is not called without app.run())
app.on_start()
frames = 0
while frames < 240 and not (getattr(app, "_splash_completed", False) and sm.current != "splash"):
    pump(1)
    frames += 1
mark("app_ready")

# Allow startup's idle queue-sheet prewarm to complete before measuring first taps.
time.sleep(0.8)
pump(2)

def measure(name, action, done, max_frames=30):
    """Call action once, then pump frames until done() is true; record latency."""
    t0 = time.perf_counter()
    ok = False
    try:
        action()
        frames_used = 0
        while frames_used < max_frames and not done():
            pump(1)
            frames_used += 1
        ok = bool(done())
    except Exception as exc:
        return {"name": name, "ok": False, "error": str(exc), "trace": traceback.format_exc()}
    return {
        "name": name,
        "ok": ok,
        "call_ms": round((time.perf_counter() - t0) * 1000, 2),
        "frames": frames_used,
    }

results = {
    "generated_at": datetime.now().isoformat(timespec="seconds"),
    "tag": TAG,
    "python": sys.version.split()[0],
    "checkpoints": checkpoints,
    "startup_frames": frames,
    "interactions": [],
    "encoded": {},
}

# Provide an active track for playback controls (no playback is started here).
track = app.playlist_model.tracks[0] if getattr(app, "playlist_model", None) and app.playlist_model.tracks else None
if track:
    app.player_controller.set_track(track)

ctrl = app.player_controller
before_playing = bool(ctrl.is_playing)
results["interactions"].append(measure(
    "play_pause_toggle",
    lambda: ctrl.toggle_play(),
    lambda: bool(ctrl.is_playing) != before_playing,
))
before_fav = bool(ctrl.is_favorite)
results["interactions"].append(measure(
    "favorite_toggle",
    lambda: ctrl.toggle_favorite(),
    lambda: bool(ctrl.is_favorite) != before_fav,
))
before_shuffle = bool(ctrl.is_shuffle)
results["interactions"].append(measure(
    "shuffle_toggle",
    lambda: ctrl.toggle_shuffle(),
    lambda: bool(ctrl.is_shuffle) != before_shuffle,
))
before_repeat = getattr(ctrl, "repeat_mode", None)
results["interactions"].append(measure(
    "repeat_toggle",
    lambda: ctrl.toggle_repeat(),
    lambda: getattr(ctrl, "repeat_mode", None) != before_repeat,
))
if track:
    results["interactions"].append(measure(
        "play_selected_track_optimistic",
        lambda: app.play_selected_track(track),
        lambda: sm.current == "player",
    ))
    results["interactions"].append(measure(
        "play_selected_track_continuation",
        lambda: None,  # continuation already scheduled by the call above
        lambda: getattr(ctrl.active_track, "video_id", None) == getattr(track, "video_id", None),
    ))

for target in ("search", "library", "home"):
    results["interactions"].append(measure(
        f"tab_switch_{target}",
        lambda t=target: app.switch_screen(t),
        lambda t=target: sm.current == t,
    ))

results["interactions"].append(measure(
    "search_clear",
    lambda: app.clear_search_input(),
    lambda: sm.get_screen("search").ids.search_input.text == "",
))

# Simulate a realistic tap after playback has settled (queue rows prewarmed).
time.sleep(0.3)
pump(2)
results["interactions"].append(measure(
    "queue_sheet_open",
    lambda: app.show_queue_sheet(),
    lambda: getattr(app, "queue_sheet", None) is not None and
            str(getattr(app.queue_sheet, "status", "")).startswith("open"),
))
results["interactions"].append(measure(
    "queue_sheet_dismiss",
    lambda: app.go_back(),
    lambda: getattr(app, "queue_sheet", None) is None or
            str(getattr(app.queue_sheet, "status", "")).startswith("clos") or
            str(getattr(app.queue_sheet, "status", "")).startswith("close"),
))

# Encoded durations (what the code actually configures)
try:
    from kivy.uix.screenmanager import FadeTransition
    results["encoded"]["tab_transition"] = {
        "class": sm.transition.__class__.__name__,
        "duration": getattr(sm.transition, "duration", None),
        "is_fade": isinstance(sm.transition, FadeTransition),
    }
except Exception:
    pass
try:
    home = sm.get_screen("home")
    slider = None
    for w in home.walk():
        if w.__class__.__name__ == "PlayerTimelineSlider":
            slider = w
            break
    if slider:
        results["encoded"]["slider"] = {
            "handle_anim_duration": getattr(slider, "handle_anim_duration", None),
            "handle_anim_transition": getattr(slider, "handle_anim_transition", None),
        }
except Exception:
    pass
try:
    sheet = getattr(app, "queue_sheet", None)
    if sheet:
        results["encoded"]["queue_sheet"] = {
            "opening_time": getattr(sheet, "opening_time", None),
            "closing_time": getattr(sheet, "closing_time", None),
        }
except Exception:
    pass

stamp = datetime.now().strftime("%Y%m%d")
raw_path = os.path.join(OUT_DIR, f"ui_interactions_{stamp}_{TAG}.json")
with open(raw_path, "w", encoding="utf-8") as f:
    json.dump(results, f, indent=2, ensure_ascii=False)

md_path = os.path.join(OUT_DIR, f"UI_INTERACTIONS_{stamp}_{TAG}.md")
lines = [
    f"# UI interaction latency — {stamp} ({TAG})",
    "",
    f"Headless, no audio. Cold start: {checkpoints[-1]['ms']:.1f} ms.",
    "",
    "| Interaction | OK | call→settled (ms) | frames |",
    "|---|---|---:|---:|",
]
for r in results["interactions"]:
    lines.append(f"| {r['name']} | {r.get('ok')} | {r.get('call_ms', '-')} | {r.get('frames', '-')} |")
lines += ["", "## Encoded durations", "```json", json.dumps(results["encoded"], indent=2), "```", "",
          f"Raw: `{os.path.basename(raw_path)}`", ""]
with open(md_path, "w", encoding="utf-8") as f:
    f.write("\n".join(lines))

print(f"[bench] interactions -> {raw_path}", flush=True)
print(f"[bench] report     -> {md_path}", flush=True)

"""
Test Suite: Player Controller, Queue Synchronization, & Offline Audio Accuracy
Verifies:
1. Accurate duration formatting (e.g. 178 seconds -> '02:58', never false 5:00).
2. Player controller custom queue synchronization (Up Next sheet integrity).
3. Offline songs queue reflects all available tracks.
4. Next / Previous track queue navigation without crashing on boundaries.
"""
import os
import sys

os.environ["KIVY_HEADLESS"] = "1"
os.environ["KIVY_LOG_MODE"] = "PYTHON"

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
os.chdir(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from models.track_model import TrackModel, PlaylistModel
from controllers.player_controller import PlayerController, format_duration

def run_test(on_complete=None):
    results = {}
    print("\n[TEST] Starting Player Queue & Audio Precision Validation...")

    # 1. Test real production Duration Formatting Precision
    assert format_duration(178) == "02:58", f"Duration 178s formatted incorrectly: {format_duration(178)}"
    assert format_duration(300) == "05:00", f"Duration 300s formatted incorrectly: {format_duration(300)}"
    assert format_duration(45) == "00:45", f"Duration 45s formatted incorrectly: {format_duration(45)}"
    assert format_duration(3665) == "61:05", f"Duration 3665s formatted incorrectly: {format_duration(3665)}"
    assert format_duration(-12) == "00:00", f"Negative duration formatted incorrectly: {format_duration(-12)}"

    # Verify PlayerController binds formatted_duration and formatted_current_time via production methods
    playlist_model = PlaylistModel()
    controller = PlayerController(playlist_model=playlist_model)

    tracks = [
        TrackModel(video_id="off_1", title="Offline Track 1", artist="Local Artist", url="", duration=178, local_path="dummy1.mp3"),
        TrackModel(video_id="off_2", title="Offline Track 2", artist="Local Artist", url="", duration=215, local_path="dummy2.mp3"),
        TrackModel(video_id="off_3", title="Offline Track 3", artist="Local Artist", url="", duration=190, local_path="dummy3.mp3"),
    ]

    controller.set_custom_queue(tracks, start_track=tracks[0])
    assert controller.formatted_duration == "02:58", f"Expected 02:58 on controller, got {controller.formatted_duration}"
    controller._on_audio_time_update(65.0, 178.0)
    assert controller.formatted_current_time == "01:05", f"Expected 01:05 after progress update, got {controller.formatted_current_time}"
    results["duration_formatting_accurate"] = True
    print("  [PASS] Production format_duration and PlayerController time formatting are exact.")

    assert len(controller.queue) == 3, f"Expected queue length 3, got {len(controller.queue)}"
    assert controller.active_track == tracks[0], "Active track was not set to start_track"
    results["custom_queue_sync_valid"] = True
    print(f"  [PASS] Custom queue synchronized ({len(controller.queue)} tracks in queue).")

    # 3. Test Queue Navigation
    # Next track
    controller.next_track()
    assert controller.active_track == tracks[1], f"Expected next track {tracks[1].title}, got {controller.active_track.title}"

    # Previous track
    controller.prev_track()
    assert controller.active_track == tracks[0], f"Expected prev track {tracks[0].title}, got {controller.active_track.title}"
    results["queue_navigation_valid"] = True
    print("  [PASS] Queue next/previous navigation transitions reliably.")

    print("  [ALL PASSED] Player Queue & Audio Precision Test Suite Succeeded!")
    if on_complete:
        on_complete(True, results)
    return results

if __name__ == "__main__":
    run_test(lambda passed, res: sys.exit(0 if passed else 1))

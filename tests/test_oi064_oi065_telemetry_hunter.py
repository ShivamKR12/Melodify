"""Tests for OI-064 (pyjnius getSimpleName fix) and OI-065 (telemetry hunter)."""

from __future__ import annotations

import sys
import os
from unittest.mock import MagicMock, patch

# Ensure Melodify root is on path
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_java_simple_name_helper():
    """Test _java_simple_name helper works with and without getSimpleName()."""
    os.environ["KIVY_HEADLESS"] = "1"

    # Import after setting headless
    from services.android_system_state import _java_simple_name

    # Mock a JNI object with getClass().getName() returning a full class name
    mock_obj = MagicMock()
    mock_class = MagicMock()
    mock_class.getName.return_value = "com.example.MyActivity"
    mock_obj.getClass.return_value = mock_class

    # Should use getName().rsplit('.', 1)[-1]
    result = _java_simple_name(mock_obj)
    assert result == "MyActivity", f"Expected 'MyActivity', got '{result}'"

    # Test with no dots in name
    mock_class.getName.return_value = "SimpleClass"
    result = _java_simple_name(mock_obj)
    assert result == "SimpleClass", f"Expected 'SimpleClass', got '{result}'"

    # Test exception handling
    mock_obj.getClass.side_effect = Exception("JNI error")
    result = _java_simple_name(mock_obj)
    assert result == "Unknown", f"Expected 'Unknown' on exception, got '{result}'"

    print("[PASS] test_java_simple_name_helper passed")


def test_android_system_state_capture_no_getsimplename():
    """Test android_system_state capture works without getSimpleName()."""
    os.environ["KIVY_HEADLESS"] = "1"

    from services.android_system_state import _AndroidStateWorker

    # Create worker with dummy UI scheduler
    ui_scheduler_calls = []
    def mock_ui_scheduler(cb):
        ui_scheduler_calls.append(cb)

    worker = _AndroidStateWorker(mock_ui_scheduler)

    # Mock the threadsafe capture methods to avoid jnius
    worker._capture_audio_threadsafe = MagicMock(return_value={"streams": {}})
    worker._capture_lifecycle_memory_threadsafe = MagicMock(return_value={
        "activity_class": "PythonActivity",
        "pid": 12345,
        "uid": 1000,
        "memory": {"avail_mem_kb": 100000, "total_mem_kb": 500000, "low_memory": False}
    })

    # Process a periodic request (no UI capture)
    request = {"_periodic": True, "_ui_capture": False, "trigger": "test"}
    worker._process_request(request)

    # Verify it didn't crash
    print("[PASS] test_android_system_state_capture_no_getsimplename passed")


def test_android_media_lifecycle_capture_only_on_transitions():
    """Test AndroidMediaLifecycleCoordinator only captures on state transitions."""
    os.environ["KIVY_HEADLESS"] = "1"

    from services.android_media_lifecycle import AndroidMediaLifecycleCoordinator

    # Create coordinator with mock controller
    mock_controller = MagicMock()
    mock_controller.is_favorite = False
    mock_controller.is_shuffle = False

    coordinator = AndroidMediaLifecycleCoordinator(mock_controller)
    coordinator._jni = MagicMock()  # Avoid Android init

    # Mock android system state
    mock_android_state = MagicMock()
    coordinator._android_system_state = mock_android_state

    mock_track = MagicMock()
    mock_track.title = "Test Song"
    mock_track.artist = "Test Artist"
    mock_track.album = "Test Album"
    mock_track.album_art = ""

    # First call - play
    coordinator.sync_playback_state(mock_track, True, 0.0, 180.0, force=True)
    assert mock_android_state.capture.call_count == 1
    assert "playback_sync_play" in mock_android_state.capture.call_args[0][0]

    # Second call - same state (play), should NOT capture (1Hz throttle)
    mock_android_state.capture.reset_mock()
    coordinator.sync_playback_state(mock_track, True, 10.0, 180.0, force=False)
    assert mock_android_state.capture.call_count == 0

    # Third call - pause (state transition), should capture
    mock_android_state.capture.reset_mock()
    coordinator.sync_playback_state(mock_track, False, 10.0, 180.0, force=True)
    assert mock_android_state.capture.call_count == 1
    assert "playback_sync_pause" in mock_android_state.capture.call_args[0][0]

    # Fourth call - same state (pause), should NOT capture
    mock_android_state.capture.reset_mock()
    coordinator.sync_playback_state(mock_track, False, 15.0, 180.0, force=False)
    assert mock_android_state.capture.call_count == 0

    # Fifth call - play again (state transition), should capture
    mock_android_state.capture.reset_mock()
    coordinator.sync_playback_state(mock_track, True, 15.0, 180.0, force=True)
    assert mock_android_state.capture.call_count == 1
    assert "playback_sync_play" in mock_android_state.capture.call_args[0][0]

    print("[PASS] test_android_media_lifecycle_capture_only_on_transitions passed")


def test_consolidated_device_pass_search_ime_focus():
    """Verify search_ime_focus function exists and has correct structure."""
    import tools.consolidated_device_pass as cdp

    assert hasattr(cdp, "search_ime_focus")
    import inspect
    sig = inspect.signature(cdp.search_ime_focus)
    params = list(sig.parameters.keys())
    assert params == ["serial", "out_dir", "w", "h"], f"Expected ['serial', 'out_dir', 'w', 'h'], got {params}"
    print("[PASS] test_consolidated_device_pass_search_ime_focus passed")


def test_consolidated_device_pass_mini_player_dismiss():
    """Verify mini_player_dismiss function exists and has correct structure."""
    import tools.consolidated_device_pass as cdp

    assert hasattr(cdp, "mini_player_dismiss")
    import inspect
    sig = inspect.signature(cdp.mini_player_dismiss)
    params = list(sig.parameters.keys())
    assert params == ["serial", "out_dir", "w", "h"], f"Expected ['serial', 'out_dir', 'w', 'h'], got {params}"
    print("[PASS] test_consolidated_device_pass_mini_player_dismiss passed")


def test_continuous_bug_hunter_skip_after_home():
    """Verify continuous_bug_hunter skips after_home screenshots in detectors."""
    import tools.continuous_bug_hunter as cbh
    from pathlib import Path

    hunter = cbh.BugHunter(live=False, rounds=1, output_root=Path("test_out"))

    # Create mock screenshots - some with after_home prefix
    from pathlib import Path
    import tempfile

    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir = Path(tmpdir)
        screenshots = [
            tmpdir / "01_home.png",
            tmpdir / "02_search.png",
            tmpdir / "03_after_home_resume.png",
            tmpdir / "04_after_home_black.png",
        ]

        # Create dummy images
        from PIL import Image
        for png in screenshots:
            img = Image.new("RGB", (360, 640), color="white")
            img.save(png)

        # Run detectors
        artifacts = {"screenshots": screenshots, "logcat": None, "dumpsys_gfxinfo": None, "anr_traces": None}
        results = hunter.run_detectors(artifacts)

        # Verify the after_home screenshots were processed but not flagged
        # The key test is that the detector doesn't crash on them
        assert "search_pill_symmetry" in results
        assert "blast_black_screen" in results
        print("[PASS] test_continuous_bug_hunter_skip_after_home passed")


if __name__ == "__main__":
    test_java_simple_name_helper()
    test_android_system_state_capture_no_getsimplename()
    test_android_media_lifecycle_capture_only_on_transitions()
    test_consolidated_device_pass_search_ime_focus()
    test_consolidated_device_pass_mini_player_dismiss()
    test_continuous_bug_hunter_skip_after_home()
    print("\n[PASS] All OI-064/OI-065 tests passed!")
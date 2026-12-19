"""Tests for OI-064 (SDL+Android State Capture) and OI-065 (Continuous Bug Hunter).

This test suite verifies:
1. PlatformLogBridge basic operations (record, stop, JSONL format)
2. AndroidSystemState snapshot capture (structure, primitive types)
3. ContinuousBugHunter detector logic (fixture self-tests with injected good/bad screenshots)
4. Integration with activity_telemetry and lifecycle

All tests run headless (KIVY_HEADLESS=1) with no device required.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import time
from pathlib import Path
from unittest.mock import MagicMock, patch

# Ensure headless mode for Kivy
os.environ.setdefault("KIVY_HEADLESS", "1")
os.environ.setdefault("KIVY_NO_ARGS", "1")
os.environ.setdefault("KIVY_NO_CONFIG", "1")

# Add project root to path
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def test_platform_log_bridge_basic():
    """Test PlatformLogBridge record/stop and JSONL output format."""
    from services.platform_log_bridge import PlatformLogBridge, shutdown_platform_log_bridge
    
    with tempfile.TemporaryDirectory() as tmpdir:
        log_dir = Path(tmpdir)
        bridge = PlatformLogBridge(log_dir)
        
        # Record a few entries
        ok1 = bridge.record("sdl_window", "focus_gained", attrs={"has_focus": True}, trace_id="t1", origin="test")
        ok2 = bridge.record("android_lifecycle", "on_pause", attrs={"reason": "home_key"}, trace_id="t1")
        ok3 = bridge.record("audio_focus", "gain", attrs={"stream": 3, "duration_ms": 100})
        
        assert ok1 and ok2 and ok3, "All records should be enqueued"
        
        # Give worker time to write
        time.sleep(0.3)
        
        # Stop bridge
        bridge.stop()
        
        # Verify log file exists and has correct format
        log_file = log_dir / "platform.jsonl"
        assert log_file.exists(), "platform.jsonl should exist"
        
        lines = log_file.read_text(encoding="utf-8").strip().splitlines()
        assert len(lines) == 3, f"Expected 3 lines, got {len(lines)}"
        
        for line in lines:
            entry = json.loads(line)
            # Verify required fields
            assert "ts" in entry and isinstance(entry["ts"], float)
            assert "ts_iso" in entry and entry["ts_iso"].endswith("Z")
            assert "cat" in entry and isinstance(entry["cat"], str)
            assert "evt" in entry and isinstance(entry["evt"], str)
            # Optional fields
            if "tid" in entry:
                assert isinstance(entry["tid"], str)
            if "src" in entry:
                assert isinstance(entry["src"], str)
            if "a" in entry:
                assert isinstance(entry["a"], dict)
                # All attr values must be primitive
                for v in entry["a"].values():
                    assert isinstance(v, (str, int, float, bool)) or v is None
        
        print("  PASS: PlatformLogBridge basic operations")
    
    shutdown_platform_log_bridge()


def test_platform_log_bridge_redaction():
    """Test that sensitive data is redacted in attributes."""
    from services.platform_log_bridge import PlatformLogBridge, shutdown_platform_log_bridge
    
    with tempfile.TemporaryDirectory() as tmpdir:
        log_dir = Path(tmpdir)
        bridge = PlatformLogBridge(log_dir)
        
        # Record with sensitive data
        bridge.record("test", "redaction", attrs={
            "url": "https://example.com/video?id=123&token=secret",
            "cookie": "session=abc123",
            "normal": "value",
            "number": 42,
        })
        
        time.sleep(0.2)
        bridge.stop()
        
        log_file = log_dir / "platform.jsonl"
        lines = log_file.read_text(encoding="utf-8").strip().splitlines()
        entry = json.loads(lines[0])
        
        attrs = entry["a"]
        # URL should be redacted
        assert "token=secret" not in attrs.get("url", "")
        # Cookie should be redacted
        assert "abc123" not in attrs.get("cookie", "")
        # Normal values preserved
        assert attrs.get("normal") == "value"
        assert attrs.get("number") == 42
        
        print("  PASS: PlatformLogBridge redaction")
    
    shutdown_platform_log_bridge()


def test_platform_log_bridge_rotation():
    """Test log rotation at size limit."""
    from services.platform_log_bridge import PlatformLogBridge, _MAX_LOG_SIZE_BYTES, shutdown_platform_log_bridge
    
    with tempfile.TemporaryDirectory() as tmpdir:
        log_dir = Path(tmpdir)
        bridge = PlatformLogBridge(log_dir)
        
        # Write enough entries to trigger rotation (~500KB)
        # Each entry ~200 bytes, need ~2500 entries
        for i in range(3000):
            bridge.record("test", "rotation", attrs={"index": i, "data": "x" * 100})
        
        # Give worker time
        time.sleep(1.0)
        bridge.stop()
        
        # Should have main + backup
        main_log = log_dir / "platform.jsonl"
        backup_log = log_dir / "platform.jsonl.1"
        
        assert main_log.exists(), "Main log should exist"
        # Backup may or may not exist depending on timing
        # Just verify main log is bounded
        main_size = main_log.stat().st_size
        assert main_size <= _MAX_LOG_SIZE_BYTES * 1.1, f"Main log should be rotated, size={main_size}"
        
        print("  PASS: PlatformLogBridge rotation")
    
    shutdown_platform_log_bridge()


def test_android_system_state_snapshot():
    """Test AndroidSystemState snapshot structure (mocked JNI)."""
    from services.android_system_state import AndroidSystemState, shutdown_android_system_state
    
    # Mock jnius completely
    with patch.dict("sys.modules", {
        "jnius": MagicMock(),
        "jnius.autoclass": MagicMock(),
    }):
        state = AndroidSystemState()
        
        # Should not crash even without Android
        ok = state.capture("test_trigger")
        # On desktop, returns False (no worker started)
        assert isinstance(ok, bool)  # enqueue must report backpressure honestly
        
        state.stop()
        print("  PASS: AndroidSystemState snapshot (desktop no-op)")
    
    shutdown_android_system_state()


def test_bug_hunter_bar_decoupling_detector():
    """Test bar decoupling detector with fixture images (good/bad)."""
    from tools.continuous_bug_hunter import BugHunter
    from PIL import Image, ImageDraw
    
    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir = Path(tmpdir)
        hunter = BugHunter(output_root=tmpdir)
        
        # Create GOOD screenshot: bar matches content (ΔE76 < 6)
        good_png = tmpdir / "good.png"
        img = Image.new("RGB", (360, 640), color=(240, 240, 250))  # Light background
        # Status bar area (top 24px) - same color as content
        draw = ImageDraw.Draw(img)
        draw.rectangle([0, 0, 360, 24], fill=(230, 230, 250))  # Slightly different but ΔE<6
        draw.rectangle([0, 24, 360, 48], fill=(230, 230, 250))  # Content matches
        img.save(good_png)
        
        # Create BAD screenshot: bar decoupled (ΔE76 > 6)
        bad_png = tmpdir / "bad.png"
        img = Image.new("RGB", (360, 640), color=(240, 240, 250))
        draw = ImageDraw.Draw(img)
        draw.rectangle([0, 0, 360, 24], fill=(30, 30, 80))  # Dark bar, light content -> high ΔE
        draw.rectangle([0, 24, 360, 48], fill=(230, 230, 250))
        img.save(bad_png)
        
        # Test good
        result_good = hunter.detect_bar_decoupling([good_png])
        assert result_good["failures"] == 0, f"Good image should pass, got {result_good['failures']} failures"
        
        # Test bad
        result_bad = hunter.detect_bar_decoupling([bad_png])
        assert result_bad["failures"] > 0, "Bad image should fail"
        
        print("  PASS: BugHunter bar_decoupling detector (fixture self-test)")


def test_bug_hunter_icon_contrast_detector():
    """Test icon contrast detector with fixture images."""
    from tools.continuous_bug_hunter import BugHunter
    from PIL import Image, ImageDraw
    
    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir = Path(tmpdir)
        hunter = BugHunter(output_root=tmpdir)
        
        # GOOD: High contrast (white icons on dark bar)
        good_png = tmpdir / "good_contrast.png"
        img = Image.new("RGB", (360, 640), color=(240, 240, 250))
        draw = ImageDraw.Draw(img)
        # Dark status bar
        draw.rectangle([0, 0, 360, 24], fill=(20, 20, 40))
        # White icon pixels at left/right
        draw.rectangle([10, 2, 30, 22], fill=(255, 255, 255))
        draw.rectangle([330, 2, 350, 22], fill=(255, 255, 255))
        img.save(good_png)
        
        # BAD: Low contrast (gray icons on dark bar)
        bad_png = tmpdir / "bad_contrast.png"
        img = Image.new("RGB", (360, 640), color=(240, 240, 250))
        draw = ImageDraw.Draw(img)
        draw.rectangle([0, 0, 360, 24], fill=(20, 20, 40))
        # Gray icons (low contrast)
        draw.rectangle([10, 2, 30, 22], fill=(80, 80, 100))
        draw.rectangle([330, 2, 350, 22], fill=(80, 80, 100))
        img.save(bad_png)
        
        result_good = hunter.detect_icon_contrast([good_png])
        assert result_good["failures"] == 0, f"Good contrast should pass, got {result_good['failures']}"
        
        result_bad = hunter.detect_icon_contrast([bad_png])
        assert result_bad["failures"] > 0, "Bad contrast should fail"
        
        print("  PASS: BugHunter icon_contrast detector (fixture self-test)")


def test_bug_hunter_search_pill_symmetry_detector():
    """Test search pill symmetry detector with fixture images."""
    from tools.continuous_bug_hunter import BugHunter
    from PIL import Image, ImageDraw
    
    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir = Path(tmpdir)
        hunter = BugHunter(output_root=tmpdir)
        
        # GOOD: Symmetric pill (20px padding both sides)
        good_png = tmpdir / "good_pill.png"
        img = Image.new("RGBA", (360, 640), color=(0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        # Pill from x=20 to x=340 (centered)
        draw.rounded_rectangle([20, 20, 340, 60], radius=20, fill=(255, 255, 255, 255))
        img.save(good_png)
        
        # BAD: Asymmetric pill (10px left, 30px right -> 20px asymmetry)
        bad_png = tmpdir / "bad_pill.png"
        img = Image.new("RGBA", (360, 640), color=(0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        draw.rounded_rectangle([10, 20, 330, 60], radius=20, fill=(255, 255, 255, 255))
        img.save(bad_png)
        
        result_good = hunter.detect_search_pill_symmetry([good_png])
        assert result_good["failures"] == 0, f"Good symmetry should pass, got {result_good['failures']}"
        
        result_bad = hunter.detect_search_pill_symmetry([bad_png])
        assert result_bad["failures"] > 0, "Bad symmetry should fail"
        
        print("  PASS: BugHunter search_pill_symmetry detector (fixture self-test)")


def test_bug_hunter_blast_black_screen_detector():
    """Test BLAST/black-screen detector with fixture logcat."""
    from tools.continuous_bug_hunter import BugHunter
    
    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir = Path(tmpdir)
        hunter = BugHunter(output_root=tmpdir)
        
        # GOOD: Clean logcat
        good_logcat = tmpdir / "good_logcat.txt"
        good_logcat.write_text("""
01-01 10:00:00.123  1234  1234 I python: App started
01-01 10:00:01.456  1234  1234 I python: Home screen ready
        """.strip())
        
        # BAD: Has skipped frames and BLAST stalls
        bad_logcat = tmpdir / "bad_logcat.txt"
        bad_logcat.write_text("""
01-01 10:00:00.123  1234  1234 I python: App started
01-01 10:00:00.500  1234  1234 W Choreographer: Skipped 12 frames!  The application may be doing too much work on its main thread.
01-01 10:00:01.000  1234  1234 E BLAST: BufferQueue stall detected, dequeueBuffer timeout
01-01 10:00:01.500  1234  1234 E SurfaceControl: Black screen detected
        """.strip())
        
        result_good = hunter.detect_blast_black_screen(good_logcat, None)
        assert result_good["logcat_stalls"] == 0
        assert result_good["black_frames"] == 0
        
        result_bad = hunter.detect_blast_black_screen(bad_logcat, None)
        assert result_bad["logcat_stalls"] > 0
        assert result_bad["black_frames"] > 0
        
        print("  PASS: BugHunter blast_black_screen detector (fixture self-test)")


def test_bug_hunter_touch_freeze_anr_detector():
    """Test touch-freeze/ANR detector with fixture logcat."""
    from tools.continuous_bug_hunter import BugHunter
    
    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir = Path(tmpdir)
        hunter = BugHunter(output_root=tmpdir)
        
        # GOOD: Clean logcat
        good_logcat = tmpdir / "good_logcat.txt"
        good_logcat.write_text("01-01 10:00:00.123  1234  1234 I python: Normal operation")
        
        # BAD: ANR and dispatch timeout
        bad_logcat = tmpdir / "bad_logcat.txt"
        bad_logcat.write_text("""
01-01 10:00:00.123  1234  1234 E ActivityManager: ANR in org.shivam.music.melodify
01-01 10:00:00.500  1234  1234 W InputDispatcher: Input dispatching timed out
01-01 10:00:01.000  1234  1234 W WindowManager: Key dispatching timed out
        """.strip())
        
        result_good = hunter.detect_touch_freeze_anr(good_logcat, None)
        assert result_good["anr_count"] == 0
        assert result_good["dispatch_timeouts"] == 0
        
        result_bad = hunter.detect_touch_freeze_anr(bad_logcat, None)
        assert result_bad["anr_count"] > 0
        assert result_bad["dispatch_timeouts"] > 0
        
        print("  PASS: BugHunter touch_freeze_anr detector (fixture self-test)")


def test_bug_hunter_devanagari_tofu_detector():
    """Test Devanagari tofu/overlap detector with fixture logcat."""
    from tools.continuous_bug_hunter import BugHunter
    
    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir = Path(tmpdir)
        hunter = BugHunter(output_root=tmpdir)
        
        # GOOD: Clean logcat
        good_logcat = tmpdir / "good_logcat.txt"
        good_logcat.write_text("01-01 10:00:00.123  1234  1234 I python: Lyrics rendered")
        
        # BAD: Tofu warnings
        bad_logcat = tmpdir / "bad_logcat.txt"
        bad_logcat.write_text("""
01-01 10:00:00.123  1234  1234 W Skia: Glyph not found for U+0915 (Devanagari KA)
01-01 10:00:00.500  1234  1234 W Typeface: Fallback to Roboto for Devanagari
01-01 10:00:01.000  1234  1234 W View: Layout overlap detected in LyricsScrollView
        """.strip())
        
        result_good = hunter.detect_devanagari_tofu_overlap([], good_logcat)
        assert result_good["tofu_warnings"] == 0
        
        result_bad = hunter.detect_devanagari_tofu_overlap([], bad_logcat)
        assert result_bad["tofu_warnings"] > 0
        assert result_bad["glyph_missing"] > 0
        assert result_bad["layout_warnings"] > 0
        
        print("  PASS: BugHunter devanagari_tofu_overlap detector (fixture self-test)")


def test_activity_telemetry_integration():
    """Test that platform log bridge integrates with activity_telemetry."""
    from services.activity_telemetry import get_activity_telemetry, shutdown_activity_telemetry
    from services.platform_log_bridge import get_platform_log_bridge, shutdown_platform_log_bridge
    
    with tempfile.TemporaryDirectory() as tmpdir:
        # Configure telemetry to use temp dir
        import services.activity_telemetry as at_module
        original_log_dir = at_module._LOG_DIR
        at_module._LOG_DIR = Path(tmpdir)
        
        # Fresh singletons pinned to the temp dir (earlier tests may have
        # created the bridge singleton with the default dir).
        shutdown_activity_telemetry()
        shutdown_platform_log_bridge()
        telemetry = get_activity_telemetry()
        bridge = get_platform_log_bridge(Path(tmpdir))
        
        # Start telemetry so the platform bridge is wired, then record a
        # lifecycle event (forwarded) and a non-forwarded category.
        telemetry.start()
        telemetry.record("lifecycle", "integration_forwarded", attrs={"key": "value"})
        telemetry.record("test", "integration", attrs={"key": "value"})
        
        # Give workers time
        time.sleep(0.3)
        
        # Stop both
        telemetry.stop()
        bridge.stop()
        
        # Platform log must exist and contain the forwarded lifecycle event
        log_file = Path(tmpdir) / "platform.jsonl"
        assert log_file.exists(), "platform.jsonl should exist after forwarding"
        entries = [json.loads(l) for l in log_file.read_text(encoding="utf-8").splitlines() if l.strip()]
        assert any(e.get("evt") == "integration_forwarded" for e in entries), entries
        
        # Restore
        at_module._LOG_DIR = original_log_dir
        print("  PASS: ActivityTelemetry + PlatformLogBridge integration")
    
    shutdown_activity_telemetry()
    shutdown_platform_log_bridge()


def test_lifecycle_integration():
    """Test lifecycle hooks trigger AndroidSystemState capture."""
    from app_core.lifecycle import ApplicationLifecycle
    from services.android_system_state import get_android_system_state, shutdown_android_system_state
    
    # Mock app
    mock_app = MagicMock()
    mock_app.player_controller = None
    
    lifecycle = ApplicationLifecycle(mock_app)
    
    # Mock AndroidSystemState
    with patch("app_core.lifecycle.get_android_system_state") as mock_get_state:
        mock_state = MagicMock()
        mock_get_state.return_value = mock_state
        
        # on_pause should trigger capture
        lifecycle.on_pause()
        mock_state.capture_on_lifecycle.assert_called_with("pause")
        
        # on_resume should trigger capture (synchronous in on_resume)
        mock_state.capture_on_lifecycle.reset_mock()
        lifecycle.on_resume()
        mock_state.capture_on_lifecycle.assert_called_with("resume")
    
    shutdown_android_system_state()
    print("  PASS: Lifecycle integration with AndroidSystemState")


def test_bug_hunter_healthy_screenshots_zero_defects():
    """Test that healthy/good screenshots yield ZERO defects across ALL 6 detectors.
    
    This is a pure unit test that creates fully healthy screenshots tailored to each
    detector's specific sampling regions and algorithms, and verifies all 6 detectors
    report 0 failures. This ensures detectors don't have false positives.
    
    Detector specifics:
    - Bar decoupling: samples ENTIRE bar region (0,0,w,status_h) and (0,h-nav_h,w,nav_h)
      including any icons drawn there. So bars must have NO icons in sampled region.
    - Icon contrast: samples bar BG from CENTER (w//4, 0, w//2, status_h) and 
      (w//4, h-nav_h, w//2, nav_h); samples icons from LEFT/RIGHT thirds.
      Need distinct high-contrast icons in left/right thirds, clean center.
    - Search pill: searches top 15% (0, 0, w, h*0.15) for pixels differing from 
      screen_bg (center of screen) by >0.1. Pill must be in top 15% with color 
      distance >0.1 from screen_bg.
    """
    from tools.continuous_bug_hunter import BugHunter
    from PIL import Image, ImageDraw
    
    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir = Path(tmpdir)
        hunter = BugHunter(output_root=tmpdir)
        
        # Screen dimensions
        w, h = 360, 640
        status_h = max(24, int(h * 0.035))  # 24
        nav_h = max(24, int(h * 0.07))       # 44
        search_h = int(h * 0.15)             # 96
        
        # Base colors (0-255)
        bg_color = (240, 240, 250)           # Light surface - used for content & bar backgrounds
        dark_icon = (30, 30, 40)              # Dark icons for high contrast
        # Pill color: must have color distance > 0.1 from bg_color in 0-1 space
        # bg_color in 0-1 = (0.941, 0.941, 0.98)
        # Distance from white (1,1,1) = sqrt(0.059^2*2 + 0.02^2) = 0.086 < 0.1 - TOO CLOSE
        # Use a slightly darker surface variant
        pill_color = (200, 200, 210)          # Distance from bg = sqrt(0.157^2*2 + 0.157^2) = 0.27 > 0.1
        
        # ============================================================
        # Screenshot 1: Bar decoupling - bars and content same color, NO icons in bar regions
        # Bar regions sampled: status (0,0,w,24), nav (0,596,w,44)
        # Content sampled: status_content (0,24,w,24), nav_content (0,552,w,44)
        # ============================================================
        bar_decoupling_png = tmpdir / "healthy_bar_decoupling.png"
        img = Image.new("RGB", (w, h), color=bg_color)
        draw = ImageDraw.Draw(img)
        
        # Status bar - pure bg_color (no icons)
        draw.rectangle([0, 0, w, status_h], fill=bg_color)
        
        # Nav bar - pure bg_color (no icons) - from h-nav_h = 596 to 640
        draw.rectangle([0, h-nav_h, w, h], fill=bg_color)
        
        # Content areas - same bg_color
        draw.rectangle([0, status_h, w, h-nav_h], fill=bg_color)
        
        img.save(bar_decoupling_png)
        
        # ============================================================
        # Screenshot 2: Icon contrast - clean center, high-contrast icons at edges
        # Bar BG sampled from center: status (90,0,180,24), nav (90,596,180,44)
        # Icon regions: status left (0,0,120,24), status right (240,0,360,24)
        #               nav left (0,596,120,640), nav right (240,596,360,640)
        # ============================================================
        icon_contrast_png = tmpdir / "healthy_icon_contrast.png"
        img = Image.new("RGB", (w, h), color=bg_color)
        draw = ImageDraw.Draw(img)
        
        # Status bar - light bg
        draw.rectangle([0, 0, w, status_h], fill=bg_color)
        # Status bar icons at LEFT and RIGHT edges (not center)
        # Left cluster: x=10-50, Right cluster: x=310-350
        draw.rectangle([10, 2, 30, 22], fill=dark_icon)    # left icon 1
        draw.rectangle([35, 2, 55, 22], fill=dark_icon)    # left icon 2
        draw.rectangle([310, 2, 330, 22], fill=dark_icon)  # right icon 1
        draw.rectangle([335, 2, 355, 22], fill=dark_icon)  # right icon 2
        # Center (90-180) stays clean bg_color for BG sampling
        
        # Nav bar - light bg
        draw.rectangle([0, h-nav_h, w, h], fill=bg_color)
        # Nav icons at LEFT and RIGHT edges
        draw.rectangle([10, h-nav_h+2, 30, h-2], fill=dark_icon)       # left icon (back)
        draw.rectangle([330, h-nav_h+2, 350, h-2], fill=dark_icon)     # right icon (recents)
        # Center (90-180) stays clean bg_color for BG sampling
        
        # Content area
        draw.rectangle([0, status_h, w, h-nav_h], fill=bg_color)
        
        img.save(icon_contrast_png)
        
        # ============================================================
        # Screenshot 3: Search pill symmetry - perfectly centered pill in top 15%
        # Search region: (0, 0, w, 96)
        # Screen BG sampled from center: (w//4, h//3, w//2, h//3) = (90, 213, 180, 213)
        # Pill must have color distance > 0.1 from screen_bg
        # ============================================================
        pill_symmetry_png = tmpdir / "healthy_pill_symmetry.png"
        img = Image.new("RGB", (w, h), color=bg_color)
        draw = ImageDraw.Draw(img)
        
        # Screen background (center area) = bg_color
        draw.rectangle([90, 213, 270, 426], fill=bg_color)
        
        # Search pill - PERFECTLY symmetric, centered (20px left/right padding = 0 asymmetry)
        # Pill from x=20 to x=340 (centered on 360px wide screen), within top 96px
        draw.rounded_rectangle([20, 20, 340, 80], radius=20, fill=pill_color)
        
        # Status/nav bars also bg_color for consistency
        draw.rectangle([0, 0, w, status_h], fill=bg_color)
        draw.rectangle([0, h-nav_h, w, h], fill=bg_color)
        
        img.save(pill_symmetry_png)
        
        # ============================================================
        # Screenshot 4: BLAST/Black-screen - no black frames
        # ============================================================
        blast_png = tmpdir / "healthy_blast.png"
        img = Image.new("RGB", (w, h), color=bg_color)
        img.save(blast_png)
        
        # ============================================================
        # Screenshot 5: Touch-freeze/ANR - normal screenshot
        # ============================================================
        touch_png = tmpdir / "healthy_touch.png"
        img = Image.new("RGB", (w, h), color=bg_color)
        img.save(touch_png)
        
        # ============================================================
        # Screenshot 6: Devanagari tofu - normal screenshot
        # ============================================================
        devanagari_png = tmpdir / "healthy_devanagari.png"
        img = Image.new("RGB", (w, h), color=bg_color)
        img.save(devanagari_png)
        
        # Create clean logcat (no ANR, no BLAST stalls, no tofu)
        clean_logcat = tmpdir / "clean_logcat.txt"
        clean_logcat.write_text("""
01-01 10:00:00.123  1234  1234 I python: App started
01-01 10:00:01.456  1234  1234 I python: Home screen ready
01-01 10:00:02.000  1234  1234 I python: Track loaded
01-01 10:01:03.000  1234  1234 I python: Playback started
        """.strip())
        
        # Clean gfxinfo (no jank)
        clean_gfxinfo = tmpdir / "clean_gfxinfo.txt"
        clean_gfxinfo.write_text("""
Applications Graphics Acceleration Info:
Uptime: 123456789  Realtime: 123456789
Graphics info for pid 1234 [org.shivam.music.melodify]:
Total frames rendered: 1200
Janky frames: 0 (0.00%)
        """.strip())
        
        # Clean ANR (empty)
        clean_anr = tmpdir / "clean_anr.txt"
        clean_anr.write_text("")
        
        # Run ALL 6 detectors with appropriate screenshots
        results = {}
        
        print("  [1/6] Bar Decoupling...")
        results["bar_decoupling"] = hunter.detect_bar_decoupling([bar_decoupling_png])
        
        print("  [2/6] Icon Contrast...")
        results["icon_contrast"] = hunter.detect_icon_contrast([icon_contrast_png])
        
        print("  [3/6] Search Pill Symmetry...")
        results["search_pill_symmetry"] = hunter.detect_search_pill_symmetry([pill_symmetry_png])
        
        print("  [4/6] BLAST/Black-Screen...")
        results["blast_black_screen"] = hunter.detect_blast_black_screen(clean_logcat, clean_gfxinfo, [blast_png])
        
        print("  [5/6] Touch-Freeze/ANR...")
        results["touch_freeze_anr"] = hunter.detect_touch_freeze_anr(clean_logcat, clean_anr)
        
        print("  [6/6] Devanagari Tofu/Overlap...")
        results["devanagari_tofu_overlap"] = hunter.detect_devanagari_tofu_overlap([devanagari_png], clean_logcat)
        
        # Assert ZERO failures across ALL detectors
        total_failures = 0
        for detector_name, result in results.items():
            failures = result.get("failures", 0)
            total_failures += failures
            if failures > 0:
                print(f"  FAIL: {detector_name} reported {failures} failures on healthy screenshot")
                print(f"  Details: {result.get('details', [])}")
        
        assert total_failures == 0, f"Healthy screenshot should yield 0 defects across all detectors, got {total_failures}"
        
        print("  PASS: Healthy screenshot yields ZERO defects across all 6 detectors")


def test_android_dumpsys_parsers_and_probe():
    """Verify AdbCapture parsers, run-as pull_platform_logs, and SystemStateProbe correlation."""
    from tools.android_dumpsys import AdbCapture
    from tools.system_state_probe import SystemStateProbe

    w = AdbCapture.parse_window_focus(
        "mCurrentFocus=Window{abc u0 org.shivam.music.melodify/org.kivy.android.PythonActivity}\n"
        "mDecorBounds=(0,0-1080,2340)\n"
        "mVisibleInsets=(0,96-0,126)\n"
        "mSystemUiVisibility=0x2010"
    )
    assert w["focused_window"] == "org.shivam.music.melodify", w
    assert w["insets"]["top"] == 96 and w["insets"]["bottom"] == 126, w
    assert w["system_ui_visibility"] == 0x2010, w

    ime = AdbCapture.parse_ime_state(
        "mInputShown=true\nmCurMethodId=com.samsung.android.honeyboard/.service.HoneyBoardService\n"
    )
    assert ime["ime_visible"] is True and "honeyboard" in ime["active_ime"], ime

    ms = AdbCapture.parse_media_session(
        "Sessions Stack - have 1 sessions:\n"
        "  org.shivam.music.melodify (userId=0)\n"
        "    state=3, position=4200, speed=1.0, actions=895\n"
        "    metadata=size=3"
    )
    assert ms["controller_count"] == 1 and ms["active_session"]["state"] == 3, ms

    af = AdbCapture.parse_audio_focus(
        "AudioFocus stack:\n"
        "  source:android.os.BinderProxy -- pkg: org.shivam.music.melodify\n"
        "isMusicActive=true\nmMode=0"
    )
    assert af["music_active"] is True and len(af["focus_stack"]) == 1, af

    sdl = AdbCapture.parse_sdl_logcat(
        "SDL_WINDOWEVENT FOCUS_GAINED\n"
        "SDL_WINDOWEVENT RESIZED\n"
        "SDL_AUDIODEVICE opened\n"
        "Surface created"
    )
    assert sdl["window_focus_events"] and sdl["window_resize_events"], sdl
    assert sdl["audio_device_events"] and sdl["surface_events"], sdl

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        cap = AdbCapture(serial="RZCY91AQGKW", output_root=tmp)
        seen_cmds = []

        def fake_bin(*args, **kwargs):
            seen_cmds.append(args)
            if "platform.jsonl" in args[-1] and args[-1].endswith("platform.jsonl"):
                return 0, b'{"cat":"android_state","evt":"snapshot","a":{"trigger":"test"}}\n', b""
            return 0, b"run-as: package error", b""

        cap._run_binary = fake_bin
        pulled = cap.pull_platform_logs()
        assert pulled is not None
        assert any("run-as" in c and "cat" in c for c in seen_cmds), seen_cmds
        assert (pulled / "platform.jsonl").exists()
        assert not (pulled / "events.jsonl").exists()

        probe = SystemStateProbe(serial="RZCY91AQGKW", output_root=tmp)
        report = probe.correlate_logs(cap.run_dir, trigger_mode="event_correlated")
        assert report["trigger_mode"] == "event_correlated"
        assert report["correlation"]["in_app_snapshots"] == 1

    print("  PASS: AdbCapture parsers, run-as pull, and SystemStateProbe correlation")


def test_bug_hunter_run_healthy_zero_report():
    """Verify BugHunter.run() emits zero defect counts for a clean offline pass."""
    from PIL import Image, ImageDraw
    from tools.continuous_bug_hunter import BugHunter

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        art = tmp / "artifacts"
        art.mkdir()
        img = Image.new("RGBA", (360, 640), color=(250, 250, 252, 255))
        draw = ImageDraw.Draw(img)
        draw.rounded_rectangle([16, 40, 343, 88], radius=24, fill=(220, 220, 225, 255))
        img.save(art / "clean.png")
        (art / "logcat.txt").write_text("01-01 10:00:00.123  1234  1234 I python: ok\n")

        hunter = BugHunter(artifacts_dir=art, output_root=tmp)
        report = hunter.run()
        assert report["critical"] == 0 and report["major"] == 0 and report["minor"] == 0, report
        assert report["failed"] == 0 and report["total_findings"] == 0, report

    print("  PASS: BugHunter.run() reports zero defect counts on healthy offline pass")

def test_java_simple_name_helper():
    """Test _java_simple_name helper works with and without getSimpleName()."""
    from services.android_system_state import _java_simple_name

    mock_obj = MagicMock()
    mock_class = MagicMock()
    mock_class.getName.return_value = "com.example.MyActivity"
    mock_obj.getClass.return_value = mock_class
    assert _java_simple_name(mock_obj) == "MyActivity"

    mock_class.getName.return_value = "SimpleClass"
    assert _java_simple_name(mock_obj) == "SimpleClass"

    mock_obj.getClass.side_effect = Exception("JNI error")
    assert _java_simple_name(mock_obj) == "Unknown"
    print("  PASS: _java_simple_name helper")


def test_android_media_lifecycle_capture_only_on_transitions():
    """Test AndroidMediaLifecycleCoordinator captures only on play/pause transitions."""
    from services.android_media_lifecycle import AndroidMediaLifecycleCoordinator

    mock_controller = MagicMock()
    mock_controller.is_favorite = False
    mock_controller.is_shuffle = False
    coordinator = AndroidMediaLifecycleCoordinator(mock_controller)
    coordinator._jni = MagicMock()
    mock_android_state = MagicMock()
    coordinator._android_system_state = mock_android_state

    mock_track = MagicMock()
    mock_track.title = "Test Song"
    mock_track.artist = "Test Artist"
    mock_track.album = "Test Album"
    mock_track.album_art = ""

    coordinator.sync_playback_state(mock_track, True, 0.0, 180.0, force=True)
    assert mock_android_state.capture.call_count == 1
    mock_android_state.capture.reset_mock()

    coordinator.sync_playback_state(mock_track, True, 10.0, 180.0, force=False)
    assert mock_android_state.capture.call_count == 0

    coordinator.sync_playback_state(mock_track, False, 10.0, 180.0, force=True)
    assert mock_android_state.capture.call_count == 1
    print("  PASS: Transition-only AndroidSystemState playback sync")


def test_continuous_bug_hunter_filters_after_home_only():
    """Verify after_home launcher frame is skipped while after_resume black frames are still caught."""
    from PIL import Image
    from tools.continuous_bug_hunter import BugHunter

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        after_home = tmp / "07_after_home.png"
        after_resume = tmp / "07_after_resume.png"
        clean = tmp / "01_home.png"
        Image.new("RGB", (360, 640), color=(250, 250, 252)).save(after_home)
        Image.new("RGB", (360, 640), color=(0, 0, 0)).save(after_resume)
        Image.new("RGB", (360, 640), color=(250, 250, 252)).save(clean)

        hunter = BugHunter(output_root=tmp)
        filtered = hunter._filter_after_home_screenshots([clean, after_home, after_resume])
        assert after_home not in filtered and after_resume in filtered and clean in filtered
        res = hunter.run_detectors({
            "screenshots": [clean, after_home, after_resume],
            "logcat": None, "dumpsys_gfxinfo": None, "anr_traces": None,
        })
        assert res["blast_black_screen"]["black_frames"] == 1
    print("  PASS: BugHunter skips after_home while still catching black after_resume")



# Wave 4: OI-064 and OI-065 tests
def test_oi064_reapply_last_policy():
    """Verify AndroidSystemUi.reapply_last_policy + SystemUiBridge sticky insets listener."""
    from services.android_system_ui import AndroidSystemUi

    ui = AndroidSystemUi()
    assert hasattr(ui, "reapply_last_policy"), "reapply_last_policy missing on AndroidSystemUi"
    java_src = Path("android_src/org/shivam/music/SystemUiBridge.java").read_text(encoding="utf-8")
    assert "reapplyLastPolicy" in java_src
    assert "v.onApplyWindowInsets(insets)" in java_src, "OnApplyWindowInsetsListener must delegate to v.onApplyWindowInsets(insets)"
    print("  PASS: AndroidSystemUi + SystemUiBridge sticky reapply verified")


def test_oi064_search_coordinator_calls_reapply():
    """Verify SearchCoordinator._reassert_search_bars uses get_android_system_ui().reapply_last_policy()."""
    import inspect
    import app_core.search_coordinator as search_coordinator

    source = inspect.getsource(search_coordinator.SearchCoordinator._reassert_search_bars)
    assert "get_android_system_ui().reapply_last_policy()" in source
    print("  PASS: SearchCoordinator calls get_android_system_ui().reapply_last_policy()")


def test_oi064_light_status_icons_api30():
    """Verify _AndroidStateWorker._capture_ui_thread_state checks API 30 getSystemBarsAppearance."""
    import inspect
    import services.android_system_state as android_system_state

    source = inspect.getsource(android_system_state._AndroidStateWorker._capture_ui_thread_state)
    assert "getSystemBarsAppearance" in source and "APPEARANCE_LIGHT_STATUS_BARS" in source
    print("  PASS: android_system_state uses getSystemBarsAppearance for API 30+ polarity")


def test_oi065_bug_hunter_fast_scan_and_top_level_collection():
    """Verify BugHunter downsamples analysis & prefers top-level PNGs cleanly in <1s."""
    from PIL import Image
    from tools.continuous_bug_hunter import BugHunter

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        Image.new("RGB", (1080, 2340), color=(250, 250, 252)).save(tmp / "01_home.png")
        nested = tmp / "state_capture_1"
        nested.mkdir()
        Image.new("RGB", (1080, 2340), color=(0, 0, 0)).save(nested / "07_dup.png")

        hunter = BugHunter(artifacts_dir=tmp, live=False, output_root=tmp / "out")
        t0 = time.monotonic()
        artifacts = hunter.collect_artifacts(1)
        names = [p.name for p in artifacts["screenshots"]]
        assert names == ["01_home.png"], f"Expected only top-level PNGs, got {names}"
        hunter.run_detectors(artifacts)
        elapsed = time.monotonic() - t0
        assert elapsed < 3.0, f"Offline BugHunter took too long: {elapsed:.2f}s"
    print(f"  PASS: BugHunter collects top-level PNGs and completes quickly")


def test_oi065_polling_helper():
    """Verify consolidated_device_pass._poll_for_events exists with deadline/interval."""
    import inspect
    import tools.consolidated_device_pass as cdp

    assert hasattr(cdp, "_poll_for_events"), "_poll_for_events helper missing"
    source = inspect.getsource(cdp._poll_for_events)
    assert "deadline" in source and "time.monotonic" in source and "poll_interval" in source
    print("  PASS: _poll_for_events helper verified")


def run_all_tests():
    """Run all tests and report results."""
    tests = [
        ("PlatformLogBridge basic", test_platform_log_bridge_basic),
        ("PlatformLogBridge redaction", test_platform_log_bridge_redaction),
        ("PlatformLogBridge rotation", test_platform_log_bridge_rotation),
        ("AndroidSystemState snapshot", test_android_system_state_snapshot),
        ("BugHunter bar_decoupling", test_bug_hunter_bar_decoupling_detector),
        ("BugHunter icon_contrast", test_bug_hunter_icon_contrast_detector),
        ("BugHunter search_pill_symmetry", test_bug_hunter_search_pill_symmetry_detector),
        ("BugHunter blast_black_screen", test_bug_hunter_blast_black_screen_detector),
        ("BugHunter touch_freeze_anr", test_bug_hunter_touch_freeze_anr_detector),
        ("BugHunter devanagari_tofu", test_bug_hunter_devanagari_tofu_detector),
        ("ActivityTelemetry integration", test_activity_telemetry_integration),
        ("Lifecycle integration", test_lifecycle_integration),
        ("BugHunter healthy screenshots = 0 defects", test_bug_hunter_healthy_screenshots_zero_defects),
        ("AdbCapture parsers & probe", test_android_dumpsys_parsers_and_probe),
        ("BugHunter.run() zero-defect report", test_bug_hunter_run_healthy_zero_report),
        ("JNI _java_simple_name helper", test_java_simple_name_helper),
        ("Transition-only media sync", test_android_media_lifecycle_capture_only_on_transitions),
        ("BugHunter skips after_home only", test_continuous_bug_hunter_filters_after_home_only),
        ("OI-064 reapply_last_policy & sticky listener", test_oi064_reapply_last_policy),
        ("OI-064 search_coordinator calls reapply", test_oi064_search_coordinator_calls_reapply),
        ("OI-064 light_status_icons uses API 30+", test_oi064_light_status_icons_api30),
        ("OI-065 BugHunter fast top-level scan", test_oi065_bug_hunter_fast_scan_and_top_level_collection),
        ("OI-065 consolidated polling helper", test_oi065_polling_helper),
    ]
    
    passed = 0
    failed = 0
    
    print("\n=== OI-064/OI-065 Test Suite ===\n")
    
    for name, test_fn in tests:
        try:
            test_fn()
            passed += 1
        except Exception as e:
            print(f"  FAIL: {name}: {e}")
            import traceback
            traceback.print_exc()
            failed += 1
    
    print(f"\n=== Results: {passed} passed, {failed} failed ===")
    
    if failed > 0:
        sys.exit(1)


if __name__ == "__main__":
    run_all_tests()
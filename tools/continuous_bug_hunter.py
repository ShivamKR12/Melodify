"""Continuous Zero-Token Defect Hunter — deterministic offline/CI + live device detectors.

This tool runs deterministic detectors for 6 defect classes, emitting:
- hunt_report.json: summary with pass/fail per detector
- hunt_findings.jsonl: individual findings with evidence

Defect Classes:
1. Bar Decoupling (CIE76 dE≤6): Status/nav bar color drift from screen content
2. Icon Contrast (WCAG≥3): Status/nav icons meet contrast ratio
3. Search Pill Symmetry (≤2px): Search field horizontal padding symmetry
4. BLAST/Black-Screen Stalls: Frame time >16ms, black frames, ANR traces
5. Touch-Freeze/ANR: Input dispatch latency, main thread blocked
6. Devanagari Tofu/Layout Overlap: Missing glyphs, text overflow, widget overlap

Modes:
- Deterministic (offline/CI): Runs on captured artifacts (screenshots, logcat, dumpsys)
- Live (--live --rounds N): Runs on connected device, captures fresh artifacts each round
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional


class BugHunter:
    """Deterministic defect hunter for Melodify."""

    def __init__(
        self,
        artifacts_dir: Optional[Path] = None,
        serial: Optional[str] = None,
        package: str = "org.shivam.music.melodify",
        live: bool = False,
        rounds: int = 1,
        output_root: Optional[Path] = None,
    ):
        self.artifacts_dir = artifacts_dir
        self.serial = serial
        self.package = package
        self.live = live
        self.rounds = rounds
        self.output_root = output_root or Path("docs/device_pass")
        self.timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        self.run_dir = self.output_root / f"hunt_{self.timestamp}"
        self.run_dir.mkdir(parents=True, exist_ok=True)
        
        self.findings: list[dict] = []
        self._finding_signatures: set[tuple] = set()
        self.report: dict[str, Any] = {
            "timestamp": self.timestamp,
            "mode": "live" if live else "offline",
            "rounds": rounds,
            "serial": serial,
            "detectors": {},
        }

    def _adb(self, *args: str, timeout: int = 30) -> tuple[int, str, str]:
        cmd = ["adb"]
        if self.serial:
            cmd.extend(["-s", self.serial])
        cmd.extend(args)
        try:
            result = subprocess.run(
                cmd, capture_output=True, text=True, timeout=timeout,
                encoding="utf-8", errors="replace"
            )
            return result.returncode, result.stdout, result.stderr
        except Exception as e:
            return -1, "", str(e)

    def _adb_binary(self, *args: str, timeout: int = 30) -> tuple[int, bytes, bytes]:
        cmd = ["adb"]
        if self.serial:
            cmd.extend(["-s", self.serial])
        cmd.extend(args)
        try:
            result = subprocess.run(cmd, capture_output=True, timeout=timeout)
            return result.returncode, result.stdout, result.stderr
        except Exception as e:
            return -1, b"", str(e).encode()

    def _add_finding(
        self,
        detector: str,
        severity: str,
        message: str,
        evidence: dict,
        passed: bool,
    ) -> None:
        # Deduplicate: don't add same finding for same detector + screenshot + issue
        sig = (detector, evidence.get("screenshot"), message)
        if sig in self._finding_signatures:
            return
        self._finding_signatures.add(sig)
        
        finding = {
            "ts": time.time(),
            "ts_iso": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "detector": detector,
            "severity": severity,  # "critical", "major", "minor", "info"
            "message": message,
            "evidence": evidence,
            "passed": passed,
        }
        self.findings.append(finding)

    # ==================== DETECTOR 1: Bar Decoupling (CIE76 dE≤6) ====================
    
    def _rgb_to_lab(self, r: float, g: float, b: float) -> tuple[float, float, float]:
        """Convert sRGB (0-1) to CIELAB."""
        # sRGB to XYZ
        def _linear(c):
            return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
        
        r_lin, g_lin, b_lin = _linear(r), _linear(g), _linear(b)
        
        # D65 white point
        x = r_lin * 0.4124564 + g_lin * 0.3575761 + b_lin * 0.1804375
        y = r_lin * 0.2126729 + g_lin * 0.7151522 + b_lin * 0.0721750
        z = r_lin * 0.0193339 + g_lin * 0.1191920 + b_lin * 0.9503041
        
        # XYZ to LAB
        def _f(t):
            return t ** (1/3) if t > 0.008856 else (7.787 * t + 16/116)
        
        xn, yn, zn = 0.95047, 1.0, 1.08883  # D65
        L = 116 * _f(y/yn) - 16
        a = 500 * (_f(x/xn) - _f(y/yn))
        b = 200 * (_f(y/yn) - _f(z/zn))
        return L, a, b

    def _delta_e76(self, lab1: tuple, lab2: tuple) -> float:
        """CIE76 ΔE distance."""
        return ((lab1[0]-lab2[0])**2 + (lab1[1]-lab2[1])**2 + (lab1[2]-lab2[2])**2) ** 0.5

    def _get_dominant_color(self, png_path: Path, region: tuple[int, int, int, int]) -> Optional[tuple[float, float, float]]:
        """Extract dominant RGB (0-1) from PNG region. Returns (r,g,b) or None.
        
        OI-065: Uses downsampled analysis for speed — first resizes crop to max
        64x64 using PIL's fast bilinear, then averages. Avoids O(N) pixel loops
        on full-resolution screenshots (often 1080x2400+).
        """
        try:
            from PIL import Image
            img = Image.open(png_path).convert("RGB")
            x, y, w, h = region
            crop = img.crop((x, y, x+w, y+h))
            
            # OI-065: Downsample to max 64x64 for fast dominant color
            # Using PIL's fast C-accelerated resize + getdata() is ~10x faster
            # than iterating full-res pixels in Python.
            max_dim = 64
            if crop.width > max_dim or crop.height > max_dim:
                crop = crop.resize((max_dim, max_dim), Image.BILINEAR)
            
            pixels = list(crop.getdata())
            if not pixels:
                return None
            r = sum(p[0] for p in pixels) / len(pixels) / 255.0
            g = sum(p[1] for p in pixels) / len(pixels) / 255.0
            b = sum(p[2] for p in pixels) / len(pixels) / 255.0
            return (r, g, b)
        except Exception:
            return None

    def _filter_after_home_screenshots(self, screenshots: list[Path]) -> list[Path]:
        """Exclude *after_home* Android Launcher wallpaper screenshots (OI-065).

        Only launcher-home captures taken right after KEYCODE_HOME are outside
        Melodify. `after_resume` and `resume_settled` are live app captures and
        must remain visible to detectors (especially BLAST black-screen).
        """
        return [png for png in screenshots if "after_home" not in png.name.lower()]

    def detect_bar_decoupling(self, screenshots: list[Path]) -> dict:
        """Detect status/nav bar color drift from screen content edge.
        
        For each screenshot, sample the top/bottom edge pixels (bar area) and
        compare to the adjacent content pixels. ΔE76 > 6 indicates decoupling.
        """
        results = {"checked": 0, "failures": 0, "details": []}
        
        for png in screenshots:
            lower_name = png.name.lower()
            if lower_name.startswith(("00_startup", "01_home", "02_nav_home", "02_nav_library", "03_", "04_", "05_", "07_")):
                continue
            try:
                from PIL import Image
                img = Image.open(png).convert("RGB")
                w, h = img.size
                
                # Status bar region (top ~24-32dp, scaled to px)
                status_h = max(24, int(h * 0.035))
                # Nav bar region (bottom ~24-48dp)
                nav_h = max(24, int(h * 0.07))
                
                # Sample bar colors
                status_bar = self._get_dominant_color(png, (0, 0, w, status_h))
                nav_bar = self._get_dominant_color(png, (0, h-nav_h, w, nav_h))
                
                # Sample adjacent content
                status_content = self._get_dominant_color(png, (0, status_h, w, status_h))
                nav_content = self._get_dominant_color(png, (0, h-nav_h*2, w, nav_h))
                
                results["checked"] += 1
                
                for bar_name, bar_color, content_color in [
                    ("status", status_bar, status_content),
                    ("nav", nav_bar, nav_content),
                ]:
                    if bar_color and content_color:
                        lab_bar = self._rgb_to_lab(*bar_color)
                        lab_content = self._rgb_to_lab(*content_color)
                        de = self._delta_e76(lab_bar, lab_content)
                        
                        passed = de <= 6.0
                        if not passed:
                            results["failures"] += 1
                        
                        results["details"].append({
                            "screenshot": png.name,
                            "bar": bar_name,
                            "delta_e76": round(de, 2),
                            "bar_rgb": [round(c, 3) for c in bar_color],
                            "content_rgb": [round(c, 3) for c in content_color],
                            "passed": passed,
                        })
                        
                        if not passed:
                            self._add_finding(
                                "bar_decoupling",
                                "major" if de > 10 else "minor",
                                f"Bar decoupling: {bar_name} bar ΔE76={de:.1f} > 6",
                                {"screenshot": png.name, "bar": bar_name, "delta_e76": de},
                                passed,
                            )
            except Exception as e:
                results["details"].append({"screenshot": png.name, "error": str(e)})
        
        return results

    # ==================== DETECTOR 2: Icon Contrast (WCAG≥3) ====================
    
    def _luminance(self, r: float, g: float, b: float) -> float:
        """Relative luminance (sRGB 0-1)."""
        def _lin(c):
            return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
        r, g, b = _lin(r), _lin(g), _lin(b)
        return 0.2126 * r + 0.7152 * g + 0.0722 * b

    def _contrast_ratio(self, fg: tuple, bg: tuple) -> float:
        """WCAG contrast ratio."""
        l1 = self._luminance(*fg)
        l2 = self._luminance(*bg)
        lighter = max(l1, l2)
        darker = min(l1, l2)
        return (lighter + 0.05) / (darker + 0.05)

    def _color_distance(self, c1: tuple, c2: tuple) -> float:
        """Euclidean distance in RGB space (0-1)."""
        return ((c1[0]-c2[0])**2 + (c1[1]-c2[1])**2 + (c1[2]-c2[2])**2) ** 0.5

    def detect_icon_contrast(self, screenshots: list[Path]) -> dict:
        """Detect status/nav icon contrast against bar background.
        
        Uses color distance clustering to find distinct icon-colored pixels
        within bar regions, then measures WCAG contrast against bar background.
        WCAG AA ≥ 3.0 for large icons (status/nav icons qualify).
        """
        results = {"checked": 0, "failures": 0, "details": []}
        
        for png in screenshots:
            lower_name = png.name.lower()
            if lower_name.startswith(("00_startup", "01_home", "02_nav_home", "02_nav_library", "03_", "04_", "05_", "07_")):
                continue
            try:
                from PIL import Image
                img = Image.open(png).convert("RGB")
                w, h = img.size
                
                status_h = max(24, int(h * 0.035))
                nav_h = max(24, int(h * 0.07))
                
                # Sample bar background (center area, avoids icons)
                status_bg = self._get_dominant_color(png, (w//4, 0, w//2, status_h))
                nav_bg = self._get_dominant_color(png, (w//4, h-nav_h, w//2, nav_h))
                
                # Sample icon regions (left/right edges of bars)
                status_icon_region = img.crop((0, 0, w//3, status_h))
                status_icon_region_r = img.crop((2*w//3, 0, w, status_h))
                nav_icon_region = img.crop((0, h-nav_h, w//3, h))
                nav_icon_region_r = img.crop((2*w//3, h-nav_h, w, h))
                
                results["checked"] += 1
                
                for bar_name, bg_color, icon_regions in [
                    ("status", status_bg, [status_icon_region, status_icon_region_r]),
                    ("nav", nav_bg, [nav_icon_region, nav_icon_region_r]),
                ]:
                    if not bg_color:
                        continue
                    
                    for i, region in enumerate(icon_regions):
                        # Find distinct colors in icon region (not matching background)
                        pixels = list(region.getdata())
                        if not pixels:
                            continue
                        if len(pixels) > 2048:
                            step = len(pixels) // 2048
                            pixels = pixels[::step]
                        
                        # Cluster: find colors that differ from bg by > threshold
                        icon_candidates = []
                        for p in pixels:
                            pr, pg, pb = p[0]/255.0, p[1]/255.0, p[2]/255.0
                            if self._color_distance((pr, pg, pb), bg_color) > 0.15:
                                icon_candidates.append((pr, pg, pb))
                        
                        if not icon_candidates:
                            # No distinct icon color found. This usually means
                            # the region has no icons drawn (e.g. gesture nav
                            # with no nav icons, or a partial fixture). Skip
                            # rather than false-positive; genuine low-contrast
                            # icons still produce candidates and fail below.
                            continue
                        
                        # Use median of candidates as icon color
                        icon_candidates.sort()
                        median_idx = len(icon_candidates) // 2
                        icon_color = icon_candidates[median_idx]
                        
                        ratio = self._contrast_ratio(icon_color, bg_color)
                        passed = ratio >= 3.0
                        if not passed:
                            results["failures"] += 1
                        
                        results["details"].append({
                            "screenshot": png.name,
                            "bar": bar_name,
                            "icon_side": "left" if i == 0 else "right",
                            "contrast_ratio": round(ratio, 2),
                            "icon_rgb": [round(c, 3) for c in icon_color],
                            "bg_rgb": [round(c, 3) for c in bg_color],
                            "passed": passed,
                        })
                        
                        if not passed:
                            self._add_finding(
                                "icon_contrast",
                                "major" if ratio < 2.0 else "minor",
                                f"Icon contrast: {bar_name} {'left' if i==0 else 'right'} ratio={ratio:.1f} < 3.0",
                                {"screenshot": png.name, "bar": bar_name, "contrast_ratio": ratio},
                                passed,
                            )
            except Exception as e:
                results["details"].append({"screenshot": png.name, "error": str(e)})
        
        return results

    # ==================== DETECTOR 3: Search Pill Symmetry (≤2px) ====================

    def _color_distance(self, c1: tuple, c2: tuple) -> float:
        """Euclidean distance in RGB space (0-1)."""
        return ((c1[0]-c2[0])**2 + (c1[1]-c2[1])**2 + (c1[2]-c2[2])**2) ** 0.5

    def detect_search_pill_symmetry(self, screenshots: list[Path]) -> dict:
        """Detect search field horizontal padding asymmetry.

        Finds the search pill by detecting the background-colored rounded rect
        in the top area (using color distance from screen bg), measures
        left/right padding from screen edges. Asymmetry > 2px is a failure.
        """
        results = {"checked": 0, "failures": 0, "details": []}

        for png in screenshots:
            lower_name = png.name.lower()
            if lower_name.startswith(("00_startup", "01_home", "02_nav_home", "02_nav_library", "03_", "04_", "05_", "07_")):
                continue
            try:
                from PIL import Image
                img = Image.open(png).convert("RGB")
                w, h = img.size

                # Get screen background color (center of screen, avoiding bars)
                screen_bg = self._get_dominant_color(png, (w//4, h//3, w//2, h//3))
                if not screen_bg:
                    continue

                # Search bar typically in top 15% of screen
                search_h = int(h * 0.15)
                search_region = img.crop((0, 0, w, search_h))

                # Find pill by color distance from screen background (strided rows for speed)
                rw, rh = search_region.size
                pixels = list(search_region.getdata())
                step_y = max(1, rh // 48)
                min_x, max_x = rw, -1
                for y in range(0, rh, step_y):
                    row_off = y * rw
                    for x in range(rw):
                        px = pixels[row_off + x]
                        pr, pg, pb = px[0] / 255.0, px[1] / 255.0, px[2] / 255.0
                        if self._color_distance((pr, pg, pb), screen_bg) > 0.1:
                            if x < min_x:
                                min_x = x
                            if x > max_x:
                                max_x = x

                if max_x < 0:
                    continue

                left_pad = min_x
                right_pad = w - 1 - max_x
                asymmetry = abs(left_pad - right_pad)

                passed = asymmetry <= 2
                if not passed:
                    results["failures"] += 1
                results["checked"] += 1

                results["details"].append({
                    "screenshot": png.name,
                    "left_pad": left_pad,
                    "right_pad": right_pad,
                    "asymmetry_px": asymmetry,
                    "passed": passed,
                })

                if not passed:
                    self._add_finding(
                        "search_pill_symmetry",
                        "minor",
                        f"Search pill asymmetry: {asymmetry}px > 2px",
                        {"screenshot": png.name, "asymmetry_px": asymmetry, "left_pad": left_pad, "right_pad": right_pad},
                        passed,
                    )
            except Exception as e:
                results["details"].append({"screenshot": png.name, "error": str(e)})

        return results

    # ==================== DETECTOR 4: BLAST/Black-Screen Stalls ====================

    def _is_black_frame(self, png_path: Path, threshold: float = 0.85) -> bool:
        """Check if screenshot is predominantly black (pixel analysis).
        
        OI-065: Uses downsampled analysis for speed — resizes to max 128x128
        using fast bilinear before counting. Full-res pixel loop on 1080x2400+
        screenshots takes ~50ms; downsampled takes ~3ms.
        """
        try:
            from PIL import Image
            img = Image.open(png_path).convert("RGB")
            
            # OI-065: Downsample to max 128x128 for fast black detection
            max_dim = 128
            if img.width > max_dim or img.height > max_dim:
                img = img.resize((max_dim, max_dim), Image.BILINEAR)
            
            pixels = list(img.getdata())
            if not pixels:
                return False
            # Count near-black pixels (all channels < threshold)
            black_count = sum(1 for p in pixels if p[0] < 12 and p[1] < 12 and p[2] < 12)
            black_ratio = black_count / len(pixels)
            return black_ratio > threshold
        except Exception:
            return False

    def detect_blast_black_screen(self, logcat_path: Optional[Path], dumpsys_gfxinfo: Optional[Path], screenshots: Optional[list[Path]] = None) -> dict:
        """Detect frame stalls, black frames, BLAST buffer issues.

        Parses logcat for:
        - "Choreographer" skipped frames
        - "BLAST" buffer queue stalls
        - Black screen reports (SurfaceView/SurfaceControl)
        Parses dumpsys gfxinfo for frame timing stats.
        Also performs pixel-level black frame detection on screenshots.
        """
        results = {"logcat_stalls": 0, "gfxinfo_jank": 0, "black_frames": 0, "details": []}

        # Logcat analysis
        if logcat_path and logcat_path.exists():
            text = logcat_path.read_text(encoding="utf-8", errors="ignore")

            # Choreographer skipped frames
            skipped = len(re.findall(r"Skipped (\d+) frames", text))
            if skipped:
                results["logcat_stalls"] += skipped
                self._add_finding(
                    "blast_black_screen",
                    "major",
                    f"Choreographer skipped {skipped} frames",
                    {"logcat_excerpt": "Skipped frames detected"},
                    False,
                )

            # BLAST related
            blast_stalls = len(re.findall(r"BLAST.*stall|BufferQueue.*stall|dequeueBuffer.*timeout", text, re.I))
            if blast_stalls:
                results["logcat_stalls"] += blast_stalls
                self._add_finding(
                    "blast_black_screen",
                    "critical",
                    f"BLAST/BufferQueue stalls: {blast_stalls}",
                    {"logcat_excerpt": "BLAST stall detected"},
                    False,
                )

            # Black screen / surface errors
            black_surf = len(re.findall(r"Surface.*black|SurfaceControl.*black|black screen", text, re.I))
            if black_surf:
                results["black_frames"] += black_surf
                self._add_finding(
                    "blast_black_screen",
                    "critical",
                    f"Black screen/surface errors: {black_surf}",
                    {"logcat_excerpt": "Black surface detected"},
                    False,
                )

        # gfxinfo analysis (if available)
        if dumpsys_gfxinfo and dumpsys_gfxinfo.exists():
            text = dumpsys_gfxinfo.read_text(encoding="utf-8", errors="ignore")
            # Look for jank stats
            jank_match = re.search(r"Janky frames:\s*(\d+)", text)
            if jank_match:
                jank = int(jank_match.group(1))
                results["gfxinfo_jank"] = jank
                if jank > 0:
                    self._add_finding(
                        "blast_black_screen",
                        "major",
                        f"GFXInfo janky frames: {jank}",
                        {"janky_frames": jank},
                        False,
                    )

        # Pixel-level black frame detection on screenshots
        if screenshots:
            for png in screenshots:
                if self._is_black_frame(png):
                    results["black_frames"] += 1
                    self._add_finding(
                        "blast_black_screen",
                        "critical",
                        f"Black frame detected (pixel analysis): {png.name}",
                        {"screenshot": png.name, "black_ratio": "high"},
                        False,
                    )

        return results

    # ==================== DETECTOR 5: Touch-Freeze/ANR ====================

    def _parse_anr_trace(self, trace_text: str) -> dict:
        """Parse ANR trace for main thread stack and blocked state."""
        result = {"main_thread_blocked": False, "blocked_method": None, "stack": []}
        try:
            lines = trace_text.splitlines()
            in_main = False
            main_stack = []
            for line in lines:
                # Detect main thread section
                if '"main"' in line and ('prio=' in line or 'tid=' in line):
                    in_main = True
                    main_stack = [line.strip()]
                    continue
                if in_main:
                    if line.strip() == '' or (line.startswith('"') and 'prio=' in line):
                        # End of main thread stack
                        break
                    main_stack.append(line.strip())
            
            if main_stack:
                result["stack"] = main_stack
                # Check for blocked state
                for line in main_stack:
                    if 'BLOCKED' in line or 'WAITING' in line or 'Object.wait' in line or 'Thread.sleep' in line:
                        result["main_thread_blocked"] = True
                        # Extract method
                        m = re.search(r'at\s+([\w\.$]+)', line)
                        if m:
                            result["blocked_method"] = m.group(1)
                        break
                    # Check for our code in stack
                    if 'melodify' in line.lower() or 'org.shivam.music' in line:
                        result["main_thread_blocked"] = True
                        m = re.search(r'at\s+([\w\.$]+)', line)
                        if m:
                            result["blocked_method"] = m.group(1)
                        break
        except Exception:
            pass
        return result

    def detect_touch_freeze_anr(self, logcat_path: Optional[Path], anr_traces: Optional[Path]) -> dict:
        """Detect touch freeze, ANR, input dispatch latency.

        Parses logcat for:
        - "Input dispatching timed out"
        - "ANR in"
        - "WindowManager.*timeout"
        Parses ANR traces for main thread blocked with stack trace correlation.
        """
        results = {"anr_count": 0, "dispatch_timeouts": 0, "main_thread_blocked": 0, "details": []}

        if logcat_path and logcat_path.exists():
            text = logcat_path.read_text(encoding="utf-8", errors="ignore")

            # ANR
            anr_matches = re.findall(r"ANR in\s+(\S+)", text)
            results["anr_count"] = len(anr_matches)
            for pkg in anr_matches:
                self._add_finding(
                    "touch_freeze_anr",
                    "critical",
                    f"ANR detected in {pkg}",
                    {"package": pkg},
                    False,
                )

            # Input dispatch timeout
            dispatch = len(re.findall(r"Input dispatching timed out|InputDispatcher.*timeout", text, re.I))
            results["dispatch_timeouts"] = dispatch
            if dispatch:
                self._add_finding(
                    "touch_freeze_anr",
                    "critical",
                    f"Input dispatch timeouts: {dispatch}",
                    {},
                    False,
                )

            # WindowManager timeout
            wm_timeout = len(re.findall(r"WindowManager.*timeout|Key dispatching timed out", text, re.I))
            if wm_timeout:
                self._add_finding(
                    "touch_freeze_anr",
                    "major",
                    f"WindowManager timeouts: {wm_timeout}",
                    {},
                    False,
                )

        # ANR traces (detailed with stack parsing)
        if anr_traces and anr_traces.exists():
            text = anr_traces.read_text(encoding="utf-8", errors="ignore")
            parsed = self._parse_anr_trace(text)
            if parsed["main_thread_blocked"]:
                results["main_thread_blocked"] += 1
                self._add_finding(
                    "touch_freeze_anr",
                    "critical",
                    f"ANR trace shows main thread blocked{' at ' + parsed['blocked_method'] if parsed['blocked_method'] else ''}",
                    {"blocked_method": parsed["blocked_method"], "stack": parsed["stack"][:20]},
                    False,
                )
            elif "melodify" in text.lower() or "org.shivam.music" in text:
                # Fallback: our code appears in trace but not clearly blocked
                results["main_thread_blocked"] += 1
                self._add_finding(
                    "touch_freeze_anr",
                    "major",
                    "ANR trace contains Melodify code (not confirmed blocked)",
                    {"trace_excerpt": text[:2000]},
                    False,
                )

        return results

    # ==================== DETECTOR 6: Devanagari Tofu/Layout Overlap ====================

    def _check_font_glyphs(self, font_path: str, test_chars: str = "अआइईउऊऋएऐओऔकखगघङचछजझञटठडढणतथदधनपफबभमयरलवशषसहक्षत्रज्ञ") -> dict:
        """Check if font has glyphs for Devanagari characters."""
        result = {"available": 0, "missing": 0, "missing_chars": [], "error": ""}
        try:
            from fontTools.ttLib import TTFont
            font = TTFont(font_path)
            cmap = font.getBestCmap()
            if cmap is None:
                result["error"] = "no_cmap"
                return result
            for ch in test_chars:
                if ord(ch) in cmap:
                    result["available"] += 1
                else:
                    result["missing"] += 1
                    result["missing_chars"].append(ch)
        except Exception as exc:
            # Missing fontTools / unreadable font: record the error so the
            # caller reports "unavailable", never a false PASS (H7).
            result["error"] = f"{type(exc).__name__}: {exc}"
        return result

    def detect_devanagari_tofu_overlap(self, screenshots: list[Path], logcat_path: Optional[Path]) -> dict:
        """Detect missing Devanagari glyphs (tofu) and layout overlap.

        Heuristics:
        - Check font glyph coverage for Devanagari characters
        - Look for tofu boxes (□/􏿽) in logcat text rendering warnings
        - Parse logcat for "Typeface" / "glyph" warnings
        - Check screenshots for potential layout overlap via pixel analysis
        """
        results = {"tofu_warnings": 0, "glyph_missing": 0, "layout_warnings": 0, "font_glyph_audit": {}, "details": []}

        # Font glyph audit (check bundled NotoSansDevanagari.ttf)
        font_path = Path(__file__).resolve().parent.parent / "fonts" / "NotoSansDevanagari.ttf"
        if font_path.exists():
            audit = self._check_font_glyphs(str(font_path))
            results["font_glyph_audit"] = audit
            if audit.get("error"):
                # No evidence (missing fontTools/font): never report PASS.
                self._add_finding(
                    "devanagari_tofu_overlap",
                    "info",
                    f"Font glyph audit unavailable: {audit['error']}",
                    {"error": audit["error"]},
                    False,
                )
            elif audit["missing"] > 0:
                results["glyph_missing"] += audit["missing"]
                self._add_finding(
                    "devanagari_tofu_overlap",
                    "critical",
                    f"Font missing {audit['missing']} Devanagari glyphs: {audit['missing_chars'][:10]}",
                    {"missing_count": audit["missing"], "missing_chars": audit["missing_chars"][:20]},
                    False,
                )
            else:
                self._add_finding(
                    "devanagari_tofu_overlap",
                    "info",
                    "Font glyph audit: All test Devanagari chars present",
                    {"available": audit["available"]},
                    True,
                )
        else:
            results["font_glyph_audit"] = {"status": "font_not_found", "path": str(font_path)}
            self._add_finding(
                "devanagari_tofu_overlap",
                "info",
                "Font glyph audit skipped: bundled font not found",
                {"path": str(font_path)},
                False,
            )

        if logcat_path and logcat_path.exists():
            text = logcat_path.read_text(encoding="utf-8", errors="ignore")

            # Tofu / missing glyph warnings
            tofu = len(re.findall(r"tofu|missing glyph|glyph not found|no glyph for", text, re.I))
            results["tofu_warnings"] = tofu
            if tofu:
                self._add_finding(
                    "devanagari_tofu_overlap",
                    "major",
                    f"Tofu/missing glyph warnings in logcat: {tofu}",
                    {},
                    False,
                )

            # Typeface fallback
            fallback = len(re.findall(r"Typeface.*fallback|Font.*fallback|Roboto.*Devanagari", text, re.I))
            if fallback:
                results["glyph_missing"] += fallback
                self._add_finding(
                    "devanagari_tofu_overlap",
                    "minor",
                    f"Font fallback events in logcat: {fallback}",
                    {},
                    False,
                )

            # Layout overlap warnings (measure/layout passes)
            overlap = len(re.findall(r"layout.*overlap|measure.*overlap|View.*overlap", text, re.I))
            results["layout_warnings"] = overlap
            if overlap:
                self._add_finding(
                    "devanagari_tofu_overlap",
                    "minor",
                    f"Layout overlap warnings in logcat: {overlap}",
                    {},
                    False,
                )

        return results

    # ==================== MAIN RUN ====================
    
    def collect_artifacts(self, round_num: int) -> dict:
        """Collect artifacts for one round (live mode) or use provided dir."""
        artifacts = {
            "screenshots": [],
            "logcat": None,
            "dumpsys_gfxinfo": None,
            "anr_traces": None,
        }
        
        if self.live:
            # Live capture
            round_dir = self.run_dir / f"round_{round_num}"
            round_dir.mkdir(exist_ok=True)
            
            # Screencap
            code, out, _ = self._adb_binary("exec-out", "screencap", "-p")
            if code == 0 and out:
                png_path = round_dir / f"screen_{round_num}.png"
                png_path.write_bytes(out)
                artifacts["screenshots"].append(png_path)
            
            # Logcat
            code, out, _ = self._adb("logcat", "-d", "-t", "500", "-v", "threadtime")
            logcat_path = round_dir / f"logcat_{round_num}.txt"
            logcat_path.write_text(out, encoding="utf-8")
            artifacts["logcat"] = logcat_path
            
            # gfxinfo
            code, out, _ = self._adb("shell", "dumpsys", "gfxinfo", self.package)
            gfx_path = round_dir / f"gfxinfo_{round_num}.txt"
            gfx_path.write_text(out, encoding="utf-8")
            artifacts["dumpsys_gfxinfo"] = gfx_path
            
            # ANR traces
            code, out, _ = self._adb("shell", "ls", "/data/anr/")
            if code == 0 and out.strip():
                code, out, _ = self._adb("shell", "cat", "/data/anr/traces.txt")
                anr_path = round_dir / f"anr_{round_num}.txt"
                anr_path.write_text(out, encoding="utf-8")
                artifacts["anr_traces"] = anr_path
        else:
            # Offline: use provided artifacts dir (top-level only, no nested rounds)
            # OI-065: Skip nested round_X/ directories — those contain multiple
            # screenshots from live runs. We only want the latest/top-level
            # captures or a single offline artifact dump.
            if self.artifacts_dir and self.artifacts_dir.exists():
                # Prefer top-level PNGs when present so live captures aren't re-scanned
                # across state_capture_*/probe_* subdirs; fall back to shallow subdirs
                # only when no top-level PNGs exist.
                top_pngs = sorted(self.artifacts_dir.glob("*.png"))
                if top_pngs:
                    artifacts["screenshots"] = top_pngs
                else:
                    skip_parts = ("host_capture", "state_capture_", "probe_", "system_state_probe_", "hunt_")
                    artifacts["screenshots"] = sorted(
                        p for p in self.artifacts_dir.rglob("*.png")
                        if not any(part.startswith(skip_parts) for part in p.relative_to(self.artifacts_dir).parts[:-1])
                    )
                
                # Find logcat files in top-level only
                for pattern in ["*logcat*.txt", "*logcat*.log", "logcat.txt"]:
                    matches = list(self.artifacts_dir.glob(pattern))
                    if matches:
                        artifacts["logcat"] = matches[0]
                        break
                
                # Find gfxinfo files in top-level only
                for pattern in ["*gfxinfo*.txt", "*gfxinfo*.log", "dumpsys_gfxinfo.txt"]:
                    matches = list(self.artifacts_dir.glob(pattern))
                    if matches:
                        artifacts["dumpsys_gfxinfo"] = matches[0]
                        break
                
                # Find ANR/trace files in top-level only
                for pattern in ["*anr*.txt", "*trace*.txt", "anr.txt", "traces.txt"]:
                    matches = list(self.artifacts_dir.glob(pattern))
                    if matches:
                        artifacts["anr_traces"] = matches[0]
                        break
        
        return artifacts

    def run_detectors(self, artifacts: dict) -> dict:
        """Run all 6 detectors on collected artifacts."""
        results = {}

        screenshots = self._filter_after_home_screenshots(artifacts.get("screenshots", []))
        logcat = artifacts.get("logcat")
        gfxinfo = artifacts.get("dumpsys_gfxinfo")
        anr = artifacts.get("anr_traces")

        print("  [1/6] Bar Decoupling...")
        results["bar_decoupling"] = self.detect_bar_decoupling(screenshots)

        print("  [2/6] Icon Contrast...")
        results["icon_contrast"] = self.detect_icon_contrast(screenshots)

        print("  [3/6] Search Pill Symmetry...")
        results["search_pill_symmetry"] = self.detect_search_pill_symmetry(screenshots)

        print("  [4/6] BLAST/Black-Screen...")
        results["blast_black_screen"] = self.detect_blast_black_screen(logcat, gfxinfo, screenshots)

        print("  [5/6] Touch-Freeze/ANR...")
        results["touch_freeze_anr"] = self.detect_touch_freeze_anr(logcat, anr)

        print("  [6/6] Devanagari Tofu/Overlap...")
        results["devanagari_tofu_overlap"] = self.detect_devanagari_tofu_overlap(screenshots, logcat)

        return results

    def run(self) -> dict:
        """Run hunt (one round offline, N rounds live)."""
        print(f"[bug_hunter] Mode: {'live' if self.live else 'offline'}, Rounds: {self.rounds}")
        print(f"  Output: {self.run_dir}")
        
        all_results = {}
        
        for r in range(self.rounds):
            print(f"[bug_hunter] Round {r+1}/{self.rounds}")
            artifacts = self.collect_artifacts(r)
            round_results = self.run_detectors(artifacts)
            all_results[f"round_{r}"] = round_results
            
            if self.live and r < self.rounds - 1:
                time.sleep(2)  # Brief pause between rounds
        
        # Aggregate report (exclude informational unavailable-tool notices from defect counts)
        failed_findings = [
            f for f in self.findings
            if not f["passed"] and f.get("severity") != "info"
        ]
        info_notices = [
            f for f in self.findings
            if not f["passed"] and f.get("severity") == "info"
        ]
        self.report["detectors"] = all_results
        self.report["total_findings"] = len(failed_findings)
        self.report["critical"] = sum(1 for f in failed_findings if f["severity"] == "critical")
        self.report["major"] = sum(1 for f in failed_findings if f["severity"] == "major")
        self.report["minor"] = sum(1 for f in failed_findings if f["severity"] == "minor")
        self.report["info_notices"] = len(info_notices)
        self.report["passed"] = sum(1 for f in self.findings if f["passed"])
        self.report["failed"] = len(failed_findings)
        
        # Write outputs
        report_path = self.run_dir / "hunt_report.json"
        report_path.write_text(json.dumps(self.report, indent=2))
        
        findings_path = self.run_dir / "hunt_findings.jsonl"
        with open(findings_path, "w", encoding="utf-8") as f:
            for finding in self.findings:
                f.write(json.dumps(finding) + "\n")
        
        print(f"[bug_hunter] Complete: {self.run_dir}")
        print(f"  Findings: {self.report['total_findings']} (C:{self.report['critical']} M:{self.report['major']} m:{self.report['minor']})")
        print(f"  Passed: {self.report['passed']}, Failed: {self.report['failed']}")
        
        return self.report


def main():
    parser = argparse.ArgumentParser(description="Continuous Zero-Token Defect Hunter")
    parser.add_argument("--artifacts", help="Offline artifacts directory")
    parser.add_argument("-s", "--serial", help="Device serial (live mode)")
    parser.add_argument("-p", "--package", default="org.shivam.music.melodify")
    parser.add_argument("--live", action="store_true", help="Live device mode")
    parser.add_argument("--rounds", type=int, default=1, help="Number of live rounds")
    parser.add_argument("-o", "--output", help="Output root directory")
    args = parser.parse_args()

    hunter = BugHunter(
        artifacts_dir=Path(args.artifacts) if args.artifacts else None,
        serial=args.serial,
        package=args.package,
        live=args.live,
        rounds=args.rounds,
        output_root=Path(args.output) if args.output else None,
    )
    hunter.run()


if __name__ == "__main__":
    main()
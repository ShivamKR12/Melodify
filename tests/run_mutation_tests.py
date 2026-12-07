"""
Parallel Mutation Testing Runner for Melodify Critical Subsystems.

Creates isolated temporary copies of mutated source modules (never modifying repo
files in place), prepends the mutant directory via PYTHONPATH, runs the mapped
unit/integration suite with an isolated temporary MELODIFY_DB_PATH, and asserts
that test suites KILLED each semantic mutant.

Usage:
    python tests/run_mutation_tests.py [--workers 4]
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
import os
import shutil
import subprocess
import sys
import tempfile
import time
from typing import List


ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
TEST_DIR = os.path.dirname(os.path.abspath(__file__))


@dataclass
class MutantSpec:
    mutant_id: str
    rel_file: str
    target: str
    replacement: str
    test_script: str
    description: str


MUTANTS: List[MutantSpec] = [
    # 1. Database worker & sanitizer
    MutantSpec(
        "MUT-DB-01",
        "models/db_worker.py",
        'if cat[0] in ("L", "M", "N", "P") or cat in ("Zs", "Sc", "Sm"):',
        'if cat[0] in ("L", "N", "P") or cat in ("Zs", "Sc", "Sm"):',
        "tests/test_db_worker_wal_fk_unicode.py",
        "Drop combining mark category 'M' from sanitize_text",
    ),
    MutantSpec(
        "MUT-DB-02",
        "models/db_worker.py",
        "if code >= 0x1F000 or (0xFE00 <= code <= 0xFE0F) or (0x2600 <= code <= 0x27BF):",
        "if False:",
        "tests/test_fuzz_property_based.py",
        "Disable emoji/variation-selector stripping in sanitize_text",
    ),
    MutantSpec(
        "MUT-DB-03",
        "models/db_worker.py",
        '"PRAGMA foreign_keys = ON;",',
        '"PRAGMA foreign_keys = OFF;",',
        "tests/test_db_worker_wal_fk_unicode.py",
        "Disable SQLite foreign_keys enforcement",
    ),
    # 2. Content filters
    MutantSpec(
        "MUT-CF-01",
        "utils/content_filters.py",
        "if duration > MAX_SONG_SECONDS:",
        "if duration > MAX_SONG_SECONDS * 100:",
        "tests/test_fuzz_property_based.py",
        "Relax >15 min compilation gate",
    ),
    MutantSpec(
        "MUT-CF-02",
        "utils/content_filters.py",
        'if media_type == "podcast":\n        return False',
        'if media_type == "podcast":\n        return True',
        "tests/test_fuzz_property_based.py",
        "Break podcast exemption in content_filters",
    ),
    MutantSpec(
        "MUT-CF-03",
        "utils/content_filters.py",
        "if not include_ai and is_ai_generated(track):",
        "if include_ai and is_ai_generated(track):",
        "tests/test_fuzz_property_based.py",
        "Invert AI song filter toggle",
    ),
    # 3. Recommendation math
    MutantSpec(
        "MUT-REC-01",
        "services/recommendation_scoring.py",
        "return max(0.0, min(1.0, 1.0 - math.exp(-dt / tau)))",
        "return max(0.0, min(1.0, math.exp(-dt / tau)))",
        "tests/test_dynamic_recommendation_engine.py",
        "Invert novelty exponential sign (historical bug regression)",
    ),
    MutantSpec(
        "MUT-REC-02",
        "services/recommendation_scoring.py",
        "if dt_sec < min_dt_seconds:\n        return 0.0",
        "if dt_sec > min_dt_seconds * 1000:\n        return 0.0",
        "tests/test_dynamic_recommendation_engine.py",
        "Bypass min observation span guard in compute_trending_velocity",
    ),
    MutantSpec(
        "MUT-REC-03",
        "services/recommendation_scoring.py",
        "return max(0.0, min(1.0, skips / denom))",
        "return 0.0",
        "tests/test_dynamic_recommendation_engine.py",
        "Zero out Bayesian skip penalty",
    ),
    # 4. BufferManager & audio container header validation
    MutantSpec(
        "MUT-BUF-01",
        "services/buffer_manager.py",
        "if os.path.getsize(path) < 1024:",
        "if os.path.getsize(path) < 1:",
        "tests/test_fuzz_property_based.py",
        "Disable 1KB minimum file size validation in is_valid_audio_header",
    ),
    MutantSpec(
        "MUT-BUF-02",
        "services/buffer_manager.py",
        "self.metrics.buffer_safety_seconds = max(\n                0.0, self.metrics.playable_buffer_seconds - self._playhead_seconds\n            )",
        "self.metrics.buffer_safety_seconds = self.metrics.playable_buffer_seconds - self._playhead_seconds",
        "tests/test_fuzz_property_based.py",
        "Allow negative buffer_safety_seconds",
    ),
    MutantSpec(
        "MUT-BUF-03",
        "services/buffer_manager.py",
        "if isinstance(exc, _HTTPStatusError) and exc.status_code in (403, 410) and on_refresh_stream and attempt <= max_retries:",
        "if False:",
        "tests/test_fuzz_property_based.py",
        "Disable 403/410 stream URL refresh retry hook",
    ),
    # 5. YouTube extraction resilience & secret redaction
    MutantSpec(
        "MUT-YT-01",
        "services/youtube_extractor.py",
        's = _SECRET_KV_RE.sub(r"\\1=<redacted>", s)',
        "pass",
        "tests/test_youtube_extraction_resilience.py",
        "Disable secret key/token redaction in redact_sensitive_text",
    ),
    MutantSpec(
        "MUT-YT-02",
        "services/youtube_extractor.py",
        'if "403" in low or "410" in low or "forbidden" in low or "expired" in low or "signature extraction failed" in low or "nsig" in low:\n        return (\n            ExtractionErrorCode.STREAM_EXPIRED,',
        'if False:\n        return (\n            ExtractionErrorCode.STREAM_EXPIRED,',
        "tests/test_youtube_extraction_resilience.py",
        "Drop STREAM_EXPIRED classification for 403/410 errors",
    ),
    MutantSpec(
        "MUT-YT-03",
        "services/youtube_extractor.py",
        "if exp <= 0.0:\n        return False",
        "if exp <= 0.0:\n        return True",
        "tests/test_youtube_extraction_resilience.py",
        "Flag non-expiring URLs as expired",
    ),
    # 6. Recycled row tap dispatch & hidden-container guard
    MutantSpec(
        "MUT-UI-01",
        "views/screens.py",
        'getattr(node, "opacity", 1) <= 0',
        "False",
        "tests/test_fuzz_property_based.py",
        "Drop opacity <= 0 check in _hidden_in_tree",
    ),
    MutantSpec(
        "MUT-UI-02",
        "views/screens.py",
        "if abs(touch.x - start[0]) > dp(10) or abs(touch.y - start[1]) > dp(10):",
        "if abs(touch.x - start[0]) > dp(1000) or abs(touch.y - start[1]) > dp(1000):",
        "tests/test_screen_touch_fallback.py",
        "Break drag-vs-tap slop threshold in dispatch_recycled_row_tap",
    ),
    MutantSpec(
        "MUT-UI-03",
        "views/screens.py",
        'if getattr(view, "_last_release_time", 0.0) >= touch.time_start:\n            return False  # normal on_release already fired; avoid duplicate',
        "if False:\n            return False",
        "tests/test_screen_touch_fallback.py",
        "Remove double-tap guard in dispatch_recycled_row_tap",
    ),
    # 7. OI-023 Repeat modes, MediaStore content://, worker generation guard & telemetry privacy
    MutantSpec(
        "MUT-REP-01",
        "controllers/player_controller.py",
        'if self.repeat_mode == "all":\n                next_idx = 0',
        'if self.repeat_mode in ("all", "off"):\n                next_idx = 0',
        "tests/test_repeat_modes.py",
        "Re-introduce Repeat Off wrap-around bug at queue end",
    ),
    MutantSpec(
        "MUT-REP-02",
        "controllers/player_controller.py",
        'if self.repeat_mode == "one":\n            if self.active_track:',
        "if self.is_repeat:\n            if self.active_track:",
        "tests/test_repeat_modes.py",
        "Re-introduce Repeat All track replay bug on natural track end",
    ),
    MutantSpec(
        "MUT-MS-01",
        "utils/local_audio_utils.py",
        'path_val = f"content://media/external/audio/media/{ms_id}"',
        'path_val = path_val or f"content://media/external/audio/media/{ms_id}"',
        "tests/test_mediastore_uri_playback.py",
        "Break unreachable MediaStore _data content:// fallback replacement",
    ),
    MutantSpec(
        "MUT-GEN-01",
        "services/audio_engine.py",
        "if req_gen is not None and req_gen != self._request_generation:\n            return False",
        "if False:\n            return False",
        "tests/test_playback_worker_cancellation.py",
        "Disable monotonic _request_generation staleness guard in AudioEngine",
    ),
    MutantSpec(
        "MUT-TEL-01",
        "services/telemetry_http.py",
        'def __init__(self, telemetry: ActivityTelemetry, host: str = "127.0.0.1", port: int = 8765):',
        'def __init__(self, telemetry: ActivityTelemetry, host: str = "0.0.0.0", port: int = 8765):',
        "tests/test_telemetry_privacy.py",
        "Revert TelemetryHTTPServer default bind host back to 0.0.0.0",
    ),
    MutantSpec(
        "MUT-TEL-02",
        "main.py",
        "telemetry_http_enabled = BooleanProperty(False)",
        "telemetry_http_enabled = BooleanProperty(True)",
        "tests/test_telemetry_privacy.py",
        "Revert telemetry_http_enabled default back to True",
    ),
]


def _run_one_mutant(spec: MutantSpec, work_root: str, idx: int) -> dict:
    src_path = os.path.join(ROOT, spec.rel_file.replace("/", os.sep))
    with open(src_path, "r", encoding="utf-8") as f:
        original = f.read()

    if spec.target not in original:
        return {
            "id": spec.mutant_id,
            "status": "INVALID_TARGET",
            "elapsed": 0.0,
            "detail": f"Target snippet not found in {spec.rel_file}",
        }

    mutated = original.replace(spec.target, spec.replacement, 1)
    mut_dir = os.path.join(work_root, f"m_{idx}_{spec.mutant_id}")
    mut_file = os.path.join(mut_dir, spec.rel_file.replace("/", os.sep))
    os.makedirs(os.path.dirname(mut_file), exist_ok=True)
    with open(mut_file, "w", encoding="utf-8") as f:
        f.write(mutated)

    # Ensure package __init__.py markers exist in mut_dir so submodules import cleanly
    parts = spec.rel_file.split("/")[:-1]
    cur = mut_dir
    src_cur = ROOT
    for part in parts:
        cur = os.path.join(cur, part)
        src_cur = os.path.join(src_cur, part)
        os.makedirs(cur, exist_ok=True)
        src_init = os.path.join(src_cur, "__init__.py")
        dst_init = os.path.join(cur, "__init__.py")
        if os.path.exists(src_init) and not os.path.exists(dst_init):
            shutil.copy2(src_init, dst_init)
        elif not os.path.exists(dst_init):
            open(dst_init, "w", encoding="utf-8").close()

    # Copy sibling modules into mutated package folder so `from pkg import mod` still resolves
    pkg_src = os.path.join(ROOT, *parts)
    pkg_dst = os.path.join(mut_dir, *parts)
    for entry in os.listdir(pkg_src):
        if entry.endswith(".py"):
            sp = os.path.join(pkg_src, entry)
            dp = os.path.join(pkg_dst, entry)
            if os.path.isfile(sp) and not os.path.exists(dp):
                shutil.copy2(sp, dp)

    env = os.environ.copy()
    env["KIVY_HEADLESS"] = "1"
    env["KIVY_LOG_MODE"] = "PYTHON"
    env["KIVY_NO_ARGS"] = "1"
    env["NO_PROXY"] = "127.0.0.1,localhost"
    env["no_proxy"] = "127.0.0.1,localhost"
    env["MELODIFY_DB_PATH"] = os.path.join(mut_dir, "mutant.db")
    old_pp = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = mut_dir + os.pathsep + ROOT + (os.pathsep + old_pp if old_pp else "")

    test_path = os.path.join(ROOT, spec.test_script.replace("/", os.sep))
    mod_name = spec.rel_file[:-3].replace("/", ".")
    # Preload mutated module directly into sys.modules (and parent pkg attribute) so
    # test scripts calling sys.path.insert(0, ROOT) cannot bypass the mutant.
    wrapper_code = (
        f"import importlib, importlib.util, sys, runpy; "
        f"sys.path.insert(0, {ROOT!r}); "
        f"mod_name = {mod_name!r}; "
        f"pkg_name, _, attr = mod_name.rpartition('.'); "
        f"pkg = importlib.import_module(pkg_name) if pkg_name else None; "
        f"sp = importlib.util.spec_from_file_location(mod_name, {mut_file!r}); "
        f"m = importlib.util.module_from_spec(sp); "
        f"sys.modules[mod_name] = m; "
        f"(setattr(pkg, attr, m) if pkg is not None else None); "
        f"sp.loader.exec_module(m); "
        f"runpy.run_path({test_path!r}, run_name='__main__')"
    )
    t0 = time.perf_counter()
    proc = subprocess.run(
        [sys.executable, "-c", wrapper_code],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=90,
    )
    elapsed = time.perf_counter() - t0
    killed = proc.returncode != 0
    return {
        "id": spec.mutant_id,
        "status": "KILLED" if killed else "SURVIVED",
        "elapsed": elapsed,
        "returncode": proc.returncode,
        "desc": spec.description,
        "test": spec.test_script,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Melodify parallel AST/line mutation test runner")
    parser.add_argument("--workers", type=int, default=min(6, os.cpu_count() or 4))
    args = parser.parse_args()

    print("=" * 70)
    print(f"MELODIFY MUTATION TEST SUITE ({len(MUTANTS)} mutants, workers={args.workers})")
    print("=" * 70)

    t0 = time.perf_counter()
    results = []
    with tempfile.TemporaryDirectory(prefix="melodify_mutants_") as work_root:
        with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
            futs = {
                pool.submit(_run_one_mutant, m, work_root, idx): m
                for idx, m in enumerate(MUTANTS)
            }
            for fut in as_completed(futs):
                res = fut.result()
                results.append(res)
                print(
                    f"  [{res['status']:<14}] {res['id']:<11} ({res['elapsed']:.2f}s) "
                    f"- {res.get('desc') or res.get('detail', '')}",
                    flush=True,
                )

    results.sort(key=lambda r: r["id"])
    killed = sum(1 for r in results if r["status"] == "KILLED")
    invalid = sum(1 for r in results if r["status"] == "INVALID_TARGET")
    survived = [r for r in results if r["status"] == "SURVIVED"]
    score = (100.0 * killed / len(MUTANTS)) if MUTANTS else 100.0
    total_sec = time.perf_counter() - t0

    print("-" * 70)
    print(
        f"Mutation Score: {killed}/{len(MUTANTS)} killed ({score:.1f}%), "
        f"survived={len(survived)}, invalid={invalid} in {total_sec:.2f}s"
    )
    if survived or invalid:
        for s in survived:
            print(f"  SURVIVED: {s['id']} ({s['desc']}) against {s['test']}")
        return 1
    print("OVERALL RESULT: 100% MUTANTS KILLED!")
    return 0


if __name__ == "__main__":
    sys.exit(main())

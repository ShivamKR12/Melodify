"""
Melodify Master Parallel Test Suite Runner.

Executes unit, integration, property-fuzzing, KB parity, peer-bridge, and
optional mutation suites concurrently across isolated subprocess workers, each
with its own temporary MELODIFY_DB_PATH and loopback NO_PROXY isolation.

Usage:
    python tests/run_all_tests.py                  # Core parallel run (unit + integration + fuzz)
    python tests/run_all_tests.py --all            # Core + KB + Peer Bridge + Mutation tests
    python tests/run_all_tests.py --workers 6      # Override worker pool concurrency
    python tests/run_all_tests.py --seq            # Sequential execution fallback
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time

TEST_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.abspath(os.path.join(TEST_DIR, ".."))

CORE_MODULES = [
    ("Lyrics Engine & Centering Math", "tests/test_lyrics_engine_and_math.py"),
    ("Player Queue & Audio Precision", "tests/test_player_queue_and_offline.py"),
    ("Audio PCM DSP & Buffer State Machine", "tests/test_audio_dsp_pipeline.py"),
    ("Interactive Widgets Action Binding", "tests/test_interactive_widgets_audit.py"),
    ("Settings & SQLite Persistence", "tests/test_settings_and_persistence.py"),
    ("SQLite Database Worker, WAL, FK & Unicode", "tests/test_db_worker_wal_fk_unicode.py"),
    ("Android Media Lifecycle & MediaStore Bridges", "tests/test_android_media_lifecycle_and_mediastore.py"),
    ("Android AudioEffect Bridge (Mocked JNI, OI-034)", "tests/test_android_audio_effects.py"),
    ("Listen Together Loopback Protocol (OI-035)", "tests/test_listen_together_protocol.py"),
    ("5-Level Logging System & Kivy Wiring", "tests/test_five_level_logger.py"),
    ("Artwork Cleanliness & Geometry", "tests/test_artwork_and_ui_geometry.py"),
    ("Artist & Album Dynamic Invariants", "tests/test_artist_and_album_dynamic.py"),
    ("Podcasts & Trending Invariants", "tests/test_podcasts_and_trending.py"),
    ("Playlist Async Population (OI-032)", "tests/test_playlist_async_population.py"),
    ("Backend & SQLite Integration", "tests/test_backend_integration.py"),
    ("Historical Verification Battery", "tests/test_battery_fixes.py"),
    ("SimpMusic Features & Dynamic Playlists", "tests/test_simpmusic_features_and_dynamic_playlists.py"),
    ("Multi-Source Providers (YouTube, Spotify, JioSaavn)", "tests/test_multi_source_providers.py"),
    ("SimpMusic UI/UX Parity & Fluid Transitions", "tests/test_simpmusic_ui_ux_parity.py"),
    ("SimpMusic Dynamic Palette & Theming", "tests/test_simpmusic_color_palette.py"),
    ("Mini Player Startup & Swipe Dismiss", "tests/test_mini_player_startup_and_swipe_dismiss.py"),
    ("Screen Touch Fallback (P0 crash guard)", "tests/test_screen_touch_fallback.py"),
    ("YouTube Buffering & Progressive Streaming", "tests/test_youtube_buffering_and_progressive_streaming.py"),
    ("Spinner & Shimmer Loading Effects", "tests/test_loading_effects.py"),
    ("Hidden Touch Blockers (all screens)", "tests/test_hidden_touch_blockers_audit.py"),
    ("Performance Principles & Frame Budget", "tests/test_performance_principles.py"),
    ("YouTube Extraction Resilience & PO-Token Hooks", "tests/test_youtube_extraction_resilience.py"),
    ("Dynamic Multi-Provider Recommendation Engine", "tests/test_dynamic_recommendation_engine.py"),
    ("Performance Telemetry & Runtime Counters", "tests/test_telemetry_service.py"),
    ("Modular App Coordinators & Delegation", "tests/test_app_coordinators.py"),
    ("Comprehensive 13-Suite UI/UX Audit", "tests/test_comprehensive_audit.py"),
    ("UI Interaction Regressions (2026-11-27)", "tests/test_ui_interaction_regressions.py"),
    ("OI-020 Search Filters & DB Path Guard", "tests/test_oi020_search_filters.py"),
    ("OI-022 Artist, Anti-Tofu, Lyrics & Home Regressions", "tests/test_oi022_regressions.py"),
    ("OI-048..OI-058 User-Report Regressions (script, gestures, queue, bars)", "tests/test_oi048_oi058_user_reports.py"),
    ("OI-059..OI-063 Wave 1 (startup gap, pills, bars, sheets, resume)", "tests/test_oi059_oi063_wave1.py"),
    ("OI-064/OI-065 SDL+Android State Capture & Bug Hunter", "tests/test_oi064_oi065_telemetry_hunter.py"),
    ("OI-067..OI-069 Wave 5 (IME bar, paused spin, lazy prewarm, M3 ripple, SleeveFan)", "tests/test_wave5_regressions.py"),
    ("OI-023 Repeat Mode Transitions", "tests/test_repeat_modes.py"),
    ("OI-023 MediaStore Content URI Playback", "tests/test_mediastore_uri_playback.py"),
    ("OI-023 Unicode Multilingual Matching", "tests/test_unicode_provider_matching.py"),
    ("OI-023 Playback Worker Cancellation Race", "tests/test_playback_worker_cancellation.py"),
    ("OI-023 Telemetry Privacy & Toggle", "tests/test_telemetry_privacy.py"),
    ("OI-024 Hypothesis Property & Stateful Fuzzing", "tests/test_hypothesis_properties.py"),
    ("OI-024 Offline Provider Contracts", "tests/test_provider_contracts.py"),
    ("OI-024 Mutmut 6-Shard Partition & Config Guard", "tests/test_mutmut_shards.py"),
    ("DEC-026 Adaptive Bitrate Decision", "tests/test_adaptive_bitrate.py"),
    ("DEC-026 Keyset Pagination", "tests/test_keyset_pagination.py"),
    ("DEC-026 Perfetto Trace Service", "tests/test_perfetto_trace.py"),
    ("OI-026 Dynamic Text Font Coverage", "tests/test_font_coverage.py"),
    ("OI-028 Clean Player Gradient Default", "tests/test_animated_bg_default.py"),
    ("OI-029 Zero-Jank Transition Contracts", "tests/test_transition_jank.py"),
    ("OI-030 Icon-Font Presplash Asset", "tests/test_presplash_asset.py"),
    ("Unified Activity/Trace/Metric Telemetry", "tests/test_activity_telemetry.py"),
    ("Telemetry Coverage Contract (taps + domain events)", "tests/test_telemetry_coverage.py"),
    ("Engineering Review Phase 1 Fixes", "tests/test_engineering_review_fixes.py"),
    ("Melodify Unified Naming", "tests/test_naming.py"),
    ("Property-Based Boundary Fuzzing", "tests/test_fuzz_property_based.py"),
]

# Legacy export kept for external tools inspecting TEST_MODULES
TEST_MODULES = [(t, os.path.basename(p)) for t, p in CORE_MODULES]

EXTRA_MODULES = [
    ("KB Auto-Sync & Rules Parity", "tests/test_kb_sync.py"),
    ("Peer Claim Protocol Enforcement (pre-commit + watchdog)", "tools/peer_bridge/tests/test_claim_guard.py"),
    ("Peer Bridge Core", "tools/peer_bridge/tests/test_peer_bridge.py"),
    ("OpenCode Session Pinning", "tools/peer_bridge/tests/test_opencode_session.py"),
    ("Unified 5-Agent Bridge", "tools/peer_bridge/tests/test_unified_bridge.py"),
]


def _prepare_template_db(db_root: str) -> str:
    """Create a schema-ready (and desktop-populated if present) template SQLite DB once."""
    template_db = os.path.join(db_root, "template.db")
    src_db = os.path.join(REPO_ROOT, "music_app.db")
    if os.path.exists(src_db):
        src_conn = sqlite3.connect(src_db, timeout=10.0)
        dst_conn = sqlite3.connect(template_db)
        try:
            src_conn.backup(dst_conn)
        finally:
            dst_conn.close()
            src_conn.close()
    init_env = os.environ.copy()
    init_env["KIVY_HEADLESS"] = "1"
    init_env["KIVY_LOG_MODE"] = "PYTHON"
    init_env["MELODIFY_DB_PATH"] = template_db
    subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "from models.database import init_db, flush_db_writes, get_connection; "
                "init_db(); flush_db_writes(); "
                "c = get_connection(); c.execute('PRAGMA wal_checkpoint(TRUNCATE)'); c.commit(); c.close()"
            ),
        ],
        cwd=REPO_ROOT,
        env=init_env,
        capture_output=True,
        check=True,
    )
    return template_db


def _run_suite(index: int, title: str, relpath: str, db_root: str, template_db: str) -> dict:
    filepath = os.path.join(REPO_ROOT, relpath.replace("/", os.sep))
    if not os.path.exists(filepath):
        return {
            "index": index,
            "title": title,
            "relpath": relpath,
            "status": "NOT FOUND",
            "returncode": 2,
            "elapsed": 0.0,
            "stdout": "",
            "stderr": f"Missing test file: {filepath}",
        }

    worker_db = os.path.join(db_root, f"suite_{index:02d}.db")
    shutil.copy2(template_db, worker_db)

    start_t = time.perf_counter()
    env = os.environ.copy()
    env["KIVY_HEADLESS"] = "1"
    env["KIVY_LOG_MODE"] = "PYTHON"
    env["KIVY_NO_ARGS"] = "1"
    env["NO_PROXY"] = "127.0.0.1,localhost"
    env["no_proxy"] = "127.0.0.1,localhost"
    env["MELODIFY_DB_PATH"] = worker_db

    proc = subprocess.run(
        [sys.executable, "-u", filepath],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    elapsed = time.perf_counter() - start_t
    return {
        "index": index,
        "title": title,
        "relpath": relpath,
        "status": "PASSED" if proc.returncode == 0 else f"FAILED (code {proc.returncode})",
        "returncode": proc.returncode,
        "elapsed": elapsed,
        "stdout": proc.stdout or "",
        "stderr": proc.stderr or "",
    }


def main():
    parser = argparse.ArgumentParser(description="Melodify parallel master test runner")
    parser.add_argument("--workers", type=int, default=min(4, os.cpu_count() or 4))
    parser.add_argument("--seq", action="store_true", help="Run suites sequentially")
    parser.add_argument("--all", action="store_true", help="Also run KB sync, Peer Bridge & Mutation tests")
    parser.add_argument("--include-mutation", action="store_true", help="Run AST/line mutation tests after suites")
    args = parser.parse_args()

    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    workers = 1 if args.seq else max(1, args.workers)
    suites = list(CORE_MODULES)
    if args.all:
        suites.extend(EXTRA_MODULES)

    print("=" * 70)
    print(f"MELODIFY MASTER HEADLESS TEST SUITE ({len(suites)} suites, workers={workers})")
    print(f"Python: {sys.version.split()[0]} | Repo Root: {REPO_ROOT}")
    print("=" * 70)

    overall_start = time.perf_counter()
    results = []

    with tempfile.TemporaryDirectory(prefix="melodify_test_dbs_") as db_root:
        template_db = _prepare_template_db(db_root)
        if workers == 1:
            for i, (title, relpath) in enumerate(suites):
                print(f"\n>>> Running: {title} ({relpath})...", flush=True)
                res = _run_suite(i, title, relpath, db_root, template_db)
                results.append(res)
                if res["stdout"]:
                    print(res["stdout"].strip())
                if res["returncode"] != 0 and res["stderr"]:
                    print("--- STDERR ---")
                    print(res["stderr"].strip())
                tag = "[PASSED]" if res["returncode"] == 0 else "[FAILED]"
                print(f"{tag} {title} in {res['elapsed']:.2f}s", flush=True)
        else:
            # Run latency-sensitive micro-benchmarks after parallel suites finish so CPU contention
            # does not skew millisecond thresholds (e.g., <25ms UI return checks).
            timing_sensitive = {"tests/test_audio_dsp_pipeline.py"}
            parallel_items = [(i, title, rel) for i, (title, rel) in enumerate(suites) if rel not in timing_sensitive]
            serial_items = [(i, title, rel) for i, (title, rel) in enumerate(suites) if rel in timing_sensitive]
            with ThreadPoolExecutor(max_workers=workers) as pool:
                futs = {
                    pool.submit(_run_suite, i, title, relpath, db_root, template_db): (i, title, relpath)
                    for i, title, relpath in parallel_items
                }
                for fut in as_completed(futs):
                    res = fut.result()
                    results.append(res)
                    tag = "PASS" if res["returncode"] == 0 else "FAIL"
                    print(
                        f"  [{tag}] ({len(results):02d}/{len(suites):02d}) "
                        f"{res['title']} ({res['elapsed']:.2f}s)",
                        flush=True,
                    )
            for i, title, relpath in serial_items:
                res = _run_suite(i, title, relpath, db_root, template_db)
                results.append(res)
                tag = "PASS" if res["returncode"] == 0 else "FAIL"
                print(
                    f"  [{tag}] ({len(results):02d}/{len(suites):02d}) "
                    f"{res['title']} ({res['elapsed']:.2f}s)",
                    flush=True,
                )

    results.sort(key=lambda r: r["index"])
    failures = [r for r in results if r["returncode"] != 0]

    for res in failures:
        print("\n" + "!" * 70)
        print(f"FAILURE OUTPUT: {res['title']} ({res['relpath']})")
        print("!" * 70)
        if res["stdout"].strip():
            print(res["stdout"].strip())
        if res["stderr"].strip():
            print("--- STDERR ---")
            print(res["stderr"].strip())

    mutation_rc = 0
    if args.all or args.include_mutation:
        print("\n>>> Running Parallel Mutation Test Suite...")
        mut_proc = subprocess.run(
            [sys.executable, "-u", os.path.join(TEST_DIR, "run_mutation_tests.py"), "--workers", str(workers)],
            cwd=REPO_ROOT,
        )
        mutation_rc = mut_proc.returncode

    total_time = time.perf_counter() - overall_start
    print("\n" + "=" * 70)
    print("MASTER TEST SUITE SUMMARY")
    print("=" * 70)
    for res in results:
        print(f"  {res['title']:<48} : {res['status']:<16} ({res['elapsed']:.2f}s)")
    print("-" * 70)
    passed_count = len(results) - len(failures)
    print(f"Passed: {passed_count}/{len(results)} | Wall Time: {total_time:.2f}s | Workers: {workers}")

    if not failures and mutation_rc == 0:
        print("OVERALL RESULT: 100% OF TESTS PASSED WITH ZERO CRASHES OR REGRESSIONS!")
        print("=" * 70)
        sys.exit(0)
    else:
        print("OVERALL RESULT: ONE OR MORE SUITES FAILED. CHECK LOGS ABOVE.")
        print("=" * 70)
        sys.exit(1)


if __name__ == "__main__":
    main()

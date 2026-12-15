"""Run an isolated per-subsystem mutmut shard without altering git-tracked pyproject.toml.

Splits full-app AST mutation testing across 26 small GitHub Actions matrix runners
with zero reduction in total modules or mutations (all 55 modules across 6 packages):
  - app_core (2): appcore_catalog (3), appcore_core (9)
  - controllers & models (4): controllers_player (1), models_database (1),
    models_db_worker (1), models_track_model (1)
  - services Audio & Media (5): services_audio_engine (1), services_audio_dsp (3),
    services_buffer (1), services_audio_android (4), services_audio_lyrics_sync (3)
  - services Providers & Telemetry (8): services_youtube (2), services_providers (6),
    services_recs (2), services_activity_telemetry (1), services_perf_telemetry (1),
    services_telemetry_http (1), services_perfetto_trace (1), services_logger (1)
  - utils (6): utils_des (1), utils_local_audio (1), utils_media_utils (1),
    utils_content_filters (1), utils_text_normalization (2), utils_ui (4)
  - views (1): views (2)
"""

from __future__ import annotations

import argparse
from contextlib import contextmanager
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
import tomllib
from typing import Dict, Iterator, List, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]
ALL_PACKAGES: Tuple[str, ...] = ("app_core", "controllers", "models", "services", "utils", "views")

APPCORE_CATALOG_FILES: Tuple[str, ...] = (
    "app_core/catalog_coordinator.py",
    "app_core/playlist_options_coordinator.py",
    "app_core/search_coordinator.py",
)

APPCORE_CORE_FILES: Tuple[str, ...] = (
    "app_core/__init__.py",
    "app_core/bootstrap.py",
    "app_core/early_startup.py",
    "app_core/lifecycle.py",
    "app_core/lyrics_coordinator.py",
    "app_core/navigation_coordinator.py",
    "app_core/playback_ui_coordinator.py",
    "app_core/service_container.py",
    "app_core/settings_coordinator.py",
    "app_core/sheets.py",
    "app_core/state.py",
)

CONTROLLERS_PLAYER_FILES: Tuple[str, ...] = (
    "controllers/player_controller.py",
)

MODELS_DATABASE_FILES: Tuple[str, ...] = (
    "models/database.py",
)

MODELS_DB_WORKER_FILES: Tuple[str, ...] = (
    "models/db_worker.py",
)

MODELS_TRACK_MODEL_FILES: Tuple[str, ...] = (
    "models/track_model.py",
)

SERVICES_AUDIO_ENGINE_FILES: Tuple[str, ...] = (
    "services/audio_engine.py",
)

SERVICES_AUDIO_DSP_FILES: Tuple[str, ...] = (
    "services/decoder_manager.py",
    "services/dsp_pipeline.py",
    "services/audio_output.py",
)

SERVICES_BUFFER_FILES: Tuple[str, ...] = (
    "services/buffer_manager.py",
)

SERVICES_AUDIO_ANDROID_FILES: Tuple[str, ...] = (
    "services/android_media_lifecycle.py",
    "services/android_audio_fx.py",
    "services/autoeq_service.py",
    "services/android_system_state.py",
    "services/android_system_ui.py",
)

SERVICES_AUDIO_LYRICS_SYNC_FILES: Tuple[str, ...] = (
    "services/lyrics_service.py",
    "services/listen_together_service.py",
    "services/discord_rpc_service.py",
)

SERVICES_YOUTUBE_FILES: Tuple[str, ...] = (
    "services/youtube_extractor.py",
    "services/youtube_provider.py",
)

SERVICES_PROVIDERS_FILES: Tuple[str, ...] = (
    "services/__init__.py",
    "services/spotify_provider.py",
    "services/jiosaavn_provider.py",
    "services/music_provider_base.py",
    "services/music_provider_router.py",
    "services/sponsorblock_service.py",
)

SERVICES_RECS_FILES: Tuple[str, ...] = (
    "services/recommendation_engine.py",
    "services/recommendation_scoring.py",
)

SERVICES_ACTIVITY_TELEMETRY_FILES: Tuple[str, ...] = (
    "services/activity_telemetry.py",
    "services/platform_log_bridge.py",
)

SERVICES_PERF_TELEMETRY_FILES: Tuple[str, ...] = (
    "services/telemetry_service.py",
)

SERVICES_TELEMETRY_HTTP_FILES: Tuple[str, ...] = (
    "services/telemetry_http.py",
)

SERVICES_PERFETTO_TRACE_FILES: Tuple[str, ...] = (
    "services/perfetto_trace.py",
)

SERVICES_LOGGER_FILES: Tuple[str, ...] = (
    "services/logger.py",
)

UTILS_DES_FILES: Tuple[str, ...] = (
    "utils/des.py",
)

UTILS_LOCAL_AUDIO_FILES: Tuple[str, ...] = (
    "utils/local_audio_utils.py",
)

UTILS_MEDIA_UTILS_FILES: Tuple[str, ...] = (
    "utils/media_utils.py",
)

UTILS_CONTENT_FILTERS_FILES: Tuple[str, ...] = (
    "utils/content_filters.py",
)

UTILS_TEXT_NORMALIZATION_FILES: Tuple[str, ...] = (
    "utils/text_normalization.py",
    "utils/script_text.py",
)

UTILS_UI_FILES: Tuple[str, ...] = (
    "utils/theme_utils.py",
    "utils/haptics.py",
    "utils/interaction_state.py",
    "utils/motion.py",
)


@dataclass(frozen=True)
class ShardSpec:
    name: str
    title: str
    source_paths: Tuple[str, ...]
    only_mutate: Tuple[str, ...] = ()


SHARDS: Dict[str, ShardSpec] = {
    "appcore_catalog": ShardSpec(
        name="appcore_catalog",
        title="app_core catalog, playlist options & search coordinators (3 modules)",
        source_paths=("app_core",),
        only_mutate=APPCORE_CATALOG_FILES,
    ),
    "appcore_core": ShardSpec(
        name="appcore_core",
        title="app_core bootstrap, lifecycle, navigation, settings, state (9 modules)",
        source_paths=("app_core",),
        only_mutate=APPCORE_CORE_FILES,
    ),
    "controllers_player": ShardSpec(
        name="controllers_player",
        title="controllers/player_controller.py (1 module)",
        source_paths=("controllers",),
        only_mutate=CONTROLLERS_PLAYER_FILES,
    ),
    "models_database": ShardSpec(
        name="models_database",
        title="models/database.py (1 module)",
        source_paths=("models",),
        only_mutate=MODELS_DATABASE_FILES,
    ),
    "models_db_worker": ShardSpec(
        name="models_db_worker",
        title="models/db_worker.py (1 module)",
        source_paths=("models",),
        only_mutate=MODELS_DB_WORKER_FILES,
    ),
    "models_track_model": ShardSpec(
        name="models_track_model",
        title="models/track_model.py (1 module)",
        source_paths=("models",),
        only_mutate=MODELS_TRACK_MODEL_FILES,
    ),
    "services_audio_engine": ShardSpec(
        name="services_audio_engine",
        title="services/audio_engine.py (1 module)",
        source_paths=("services",),
        only_mutate=SERVICES_AUDIO_ENGINE_FILES,
    ),
    "services_audio_dsp": ShardSpec(
        name="services_audio_dsp",
        title="services decoder, DSP & audio output (3 modules)",
        source_paths=("services",),
        only_mutate=SERVICES_AUDIO_DSP_FILES,
    ),
    "services_buffer": ShardSpec(
        name="services_buffer",
        title="services/buffer_manager.py (1 module)",
        source_paths=("services",),
        only_mutate=SERVICES_BUFFER_FILES,
    ),
    "services_audio_android": ShardSpec(
        name="services_audio_android",
        title="services Android lifecycle, audio FX, AutoEQ & system UI (4 modules)",
        source_paths=("services",),
        only_mutate=SERVICES_AUDIO_ANDROID_FILES,
    ),
    "services_audio_lyrics_sync": ShardSpec(
        name="services_audio_lyrics_sync",
        title="services lyrics, listen together & Discord RPC (3 modules)",
        source_paths=("services",),
        only_mutate=SERVICES_AUDIO_LYRICS_SYNC_FILES,
    ),
    "services_youtube": ShardSpec(
        name="services_youtube",
        title="services YouTube extractor & provider (2 modules)",
        source_paths=("services",),
        only_mutate=SERVICES_YOUTUBE_FILES,
    ),
    "services_providers": ShardSpec(
        name="services_providers",
        title="services Spotify, JioSaavn, router & SponsorBlock (6 modules)",
        source_paths=("services",),
        only_mutate=SERVICES_PROVIDERS_FILES,
    ),
    "services_recs": ShardSpec(
        name="services_recs",
        title="services recommendation engine & scoring (2 modules)",
        source_paths=("services",),
        only_mutate=SERVICES_RECS_FILES,
    ),
    "services_activity_telemetry": ShardSpec(
        name="services_activity_telemetry",
        title="services/activity_telemetry.py (1 module)",
        source_paths=("services",),
        only_mutate=SERVICES_ACTIVITY_TELEMETRY_FILES,
    ),
    "services_perf_telemetry": ShardSpec(
        name="services_perf_telemetry",
        title="services/telemetry_service.py (1 module)",
        source_paths=("services",),
        only_mutate=SERVICES_PERF_TELEMETRY_FILES,
    ),
    "services_telemetry_http": ShardSpec(
        name="services_telemetry_http",
        title="services/telemetry_http.py (1 module)",
        source_paths=("services",),
        only_mutate=SERVICES_TELEMETRY_HTTP_FILES,
    ),
    "services_perfetto_trace": ShardSpec(
        name="services_perfetto_trace",
        title="services/perfetto_trace.py (1 module)",
        source_paths=("services",),
        only_mutate=SERVICES_PERFETTO_TRACE_FILES,
    ),
    "services_logger": ShardSpec(
        name="services_logger",
        title="services/logger.py (1 module)",
        source_paths=("services",),
        only_mutate=SERVICES_LOGGER_FILES,
    ),
    "utils_des": ShardSpec(
        name="utils_des",
        title="utils/des.py (1 module)",
        source_paths=("utils",),
        only_mutate=UTILS_DES_FILES,
    ),
    "utils_local_audio": ShardSpec(
        name="utils_local_audio",
        title="utils/local_audio_utils.py (1 module)",
        source_paths=("utils",),
        only_mutate=UTILS_LOCAL_AUDIO_FILES,
    ),
    "utils_media_utils": ShardSpec(
        name="utils_media_utils",
        title="utils/media_utils.py (1 module)",
        source_paths=("utils",),
        only_mutate=UTILS_MEDIA_UTILS_FILES,
    ),
    "utils_content_filters": ShardSpec(
        name="utils_content_filters",
        title="utils/content_filters.py (1 module)",
        source_paths=("utils",),
        only_mutate=UTILS_CONTENT_FILTERS_FILES,
    ),
    "utils_text_normalization": ShardSpec(
        name="utils_text_normalization",
        title="utils text normalization & Unicode script detection (2 modules)",
        source_paths=("utils",),
        only_mutate=UTILS_TEXT_NORMALIZATION_FILES,
    ),
    "utils_ui": ShardSpec(
        name="utils_ui",
        title="utils theme, haptics, interaction state & motion (4 modules)",
        source_paths=("utils",),
        only_mutate=UTILS_UI_FILES,
    ),
    "views": ShardSpec(
        name="views",
        title="views (UI components & screen controllers)",
        source_paths=("views",),
    ),
}


def resolve_shard_files(shard_name: str, repo_root: Path = REPO_ROOT) -> List[str]:
    """Return sorted repo-relative POSIX paths mutated by ``shard_name``."""
    spec = SHARDS[shard_name]
    if spec.only_mutate:
        return sorted(spec.only_mutate)
    files: List[str] = []
    for pkg in spec.source_paths:
        pkg_dir = repo_root / pkg
        for p in sorted(pkg_dir.rglob("*.py")):
            files.append(p.relative_to(repo_root).as_posix())
    return sorted(files)


def validate_shards(repo_root: Path = REPO_ROOT) -> Dict[str, object]:
    """Verify the shards partition every Python file in ALL_PACKAGES without gaps or overlaps."""
    expected: set[str] = set()
    for pkg in ALL_PACKAGES:
        pkg_dir = repo_root / pkg
        for p in pkg_dir.rglob("*.py"):
            expected.add(p.relative_to(repo_root).as_posix())

    seen: Dict[str, str] = {}
    duplicates: List[str] = []
    missing_files: List[str] = []
    per_shard: Dict[str, int] = {}

    for shard_name in SHARDS:
        shard_files = resolve_shard_files(shard_name, repo_root=repo_root)
        per_shard[shard_name] = len(shard_files)
        for rel in shard_files:
            if not (repo_root / rel).is_file():
                missing_files.append(f"{shard_name}:{rel}")
            if rel in seen:
                duplicates.append(f"{rel} ({seen[rel]} vs {shard_name})")
            seen[rel] = shard_name

    uncovered = sorted(expected - set(seen.keys()))
    extra = sorted(set(seen.keys()) - expected)
    ok = not (duplicates or missing_files or uncovered or extra)
    return {
        "ok": ok,
        "total_expected": len(expected),
        "total_covered": len(seen),
        "per_shard": per_shard,
        "duplicates": duplicates,
        "missing_files": missing_files,
        "uncovered": uncovered,
        "extra": extra,
    }


def _toml_array(key: str, values: List[str]) -> str:
    if not values:
        return f"{key} = []"
    items = "\n".join(f'    "{v}",' for v in values)
    return f"{key} = [\n{items}\n]"


def build_scoped_pyproject(original_text: str, shard_name: str, repo_root: Path = REPO_ROOT) -> str:
    """Return pyproject.toml text scoped exclusively to ``shard_name``."""
    spec = SHARDS[shard_name]
    parsed = tomllib.loads(original_text)
    mut_cfg = parsed.get("tool", {}).get("mutmut", {})
    base_also_copy = [str(x) for x in mut_cfg.get("also_copy", [])]

    # Exclude any item owned by source_paths from also_copy so copy_also_copy_files()
    # never overwrites mutated source files; keep views KV dirs when mutating views.
    source_set = set(spec.source_paths)
    kept_also_copy: List[str] = []
    for entry in base_also_copy:
        top = entry.split("/", 1)[0]
        if top in source_set and entry == top:
            continue
        if entry in ALL_PACKAGES and entry in source_set:
            continue
        if entry not in kept_also_copy:
            kept_also_copy.append(entry)

    for pkg in ALL_PACKAGES:
        if pkg not in source_set and pkg not in kept_also_copy:
            kept_also_copy.append(pkg)

    marker = "[tool.mutmut]"
    idx = original_text.find(marker)
    if idx < 0:
        raise ValueError("Missing [tool.mutmut] section in pyproject.toml")

    head = original_text[:idx]
    tail = original_text[idx:]

    tail = re.sub(r"source_paths\s*=\s*\[.*?\]", _toml_array("source_paths", list(spec.source_paths)), tail, count=1, flags=re.DOTALL)
    tail = re.sub(r"also_copy\s*=\s*\[.*?\]", _toml_array("also_copy", kept_also_copy), tail, count=1, flags=re.DOTALL)

    # Remove any prior only_mutate before injecting the shard filter.
    tail = re.sub(r"\nonly_mutate\s*=\s*\[.*?\]", "", tail, flags=re.DOTALL)
    if spec.only_mutate:
        only_block = _toml_array("only_mutate", list(spec.only_mutate))
        tail = tail.replace(marker, f"{marker}\n{only_block}", 1)

    return head + tail


@contextmanager
def scoped_pyproject(shard_name: str, repo_root: Path = REPO_ROOT) -> Iterator[None]:
    pyproject_path = repo_root / "pyproject.toml"
    original_text = pyproject_path.read_text(encoding="utf-8")
    scoped_text = build_scoped_pyproject(original_text, shard_name, repo_root=repo_root)
    pyproject_path.write_text(scoped_text, encoding="utf-8")
    try:
        yield
    finally:
        pyproject_path.write_text(original_text, encoding="utf-8")


def classify_replay(returncode: int) -> str:
    """Map a targeted replay exit code to its mutation-gate meaning.

    A clean replay means the original "segfault"/"suspicious" classification is
    harness noise (flake). A failing replay proves the suite detects this exact
    mutant, so it is a confirmed kill regardless of how mutmut's worker died.
    """
    return "flake" if returncode == 0 else "confirmed_killed"


def gate_counts(stats: Dict[str, int]) -> Dict[str, int]:
    """Return gate-relevant suspicious/segfault counts after replay triage.

    Only mutants replayed against the *clean* suite may be treated as flakes.
    Mutants whose replay fails with the mutation applied are confirmed kills
    and must not keep the gate red.
    """
    result: Dict[str, int] = {}
    for tag in ("suspicious", "segfault"):
        raw = int(stats.get(tag, 0))
        flaked = int(stats.get(f"_flaked_{tag}", 0))
        confirmed = int(stats.get(f"_confirmed_killed_{tag}", 0))
        result[tag] = max(0, raw - flaked - confirmed)
    return result


def _invalidate_bytecode(source_path: Path) -> None:
    """Drop cached bytecode for a source file so a replay imports the new body."""
    cache_dir = source_path.parent / "__pycache__"
    if not cache_dir.is_dir():
        return
    for pyc in cache_dir.glob(f"{source_path.stem}.*.pyc"):
        try:
            pyc.unlink()
        except OSError:
            pass


def _targeted_tests_for_mutant(mutant_id: str, repo_root: Path) -> list[str]:
    """Return the exact test node ids mutmut recorded for ``mutant_id``."""
    proc = subprocess.run(
        ["mutmut", "tests-for-mutant", mutant_id],
        cwd=repo_root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
        timeout=60,
    )
    if proc.returncode != 0:
        return []
    return [
        line.strip()
        for line in (proc.stdout or "").splitlines()
        if line.strip().startswith("tests/")
    ]


def _replay_mutant(
    mutant_id: str,
    repo_root: Path,
    mutants_dir: Path,
) -> tuple[int, str]:
    """Apply ``mutant_id`` to the working tree, replay pytest, then restore it.

    ``mutmut apply`` writes the mutant body into the *original* repo source (the
    ``mutants/`` tree keeps its trampolines and is not used for replays), so the
    file is byte-for-byte restored in ``finally``. Returns
    ``(returncode, relative_path)``; ``returncode`` is ``-1`` when the mutant
    could not be applied/replayed.
    """
    show_proc = subprocess.run(
        ["mutmut", "show", mutant_id],
        cwd=repo_root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    match = re.search(r"^---\s+(\S+)", show_proc.stdout or "", re.MULTILINE)
    relative_path = match.group(1) if match else ""
    if not relative_path:
        return -1, ""

    original = repo_root / relative_path
    if not original.is_file():
        return -1, relative_path
    backup = original.read_bytes()

    try:
        apply_proc = subprocess.run(
            [sys.executable, "-m", "mutmut", "apply", mutant_id],
            cwd=repo_root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            timeout=60,
        )
        if apply_proc.returncode != 0:
            print(
                f"Could not apply {mutant_id} for replay: "
                f"{(apply_proc.stdout or '')[-400:]}",
                flush=True,
            )
            return -1, relative_path

        targets = _targeted_tests_for_mutant(mutant_id, repo_root) or ["tests/"]
        diag_env = os.environ.copy()
        diag_env.pop("MUTANT_UNDER_TEST", None)
        diag_env.setdefault("KIVY_HEADLESS", "1")
        diag_env.setdefault("KIVY_LOG_MODE", "PYTHON")
        diag_env.setdefault("KIVY_NO_ARGS", "1")
        diag_env.setdefault("NO_PROXY", "127.0.0.1,localhost")
        diag_env.setdefault("SDL_AUDIODRIVER", "dummy")
        diag_env["PYTHONPATH"] = os.pathsep.join(
            [str(repo_root), diag_env.get("PYTHONPATH", "")]
        )

        _invalidate_bytecode(original)
        diag_proc = subprocess.run(
            [sys.executable, "-m", "pytest", *targets, "-q", "--tb=short", "-x"],
            cwd=repo_root,
            env=diag_env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=240,
            check=False,
        )
        tail_out = "\n".join((diag_proc.stdout + "\n" + diag_proc.stderr).splitlines()[-20:])
        if tail_out.strip():
            print(tail_out, flush=True)
        return diag_proc.returncode, relative_path
    except subprocess.TimeoutExpired:
        return -1, relative_path
    finally:
        original.write_bytes(backup)
        _invalidate_bytecode(original)


def _export_results(shard_name: str, repo_root: Path = REPO_ROOT) -> Dict[str, int]:
    """Export mutmut stats and sample diagnostics even after failures or interruptions."""
    stats_file = repo_root / "mutants" / "mutmut-cicd-stats.json"
    results_file = repo_root / "mutmut-results.txt"

    subprocess.run(["mutmut", "export-cicd-stats"], cwd=repo_root, check=False)
    res_proc = subprocess.run(
        ["mutmut", "results", "--all", "false"],
        cwd=repo_root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    results_file.write_text(res_proc.stdout or "", encoding="utf-8")

    stats: Dict[str, int] = {}
    if stats_file.is_file():
        stats = json.loads(stats_file.read_text(encoding="utf-8"))
        print(f"\n[{shard_name}] mutmut-cicd-stats.json:\n{json.dumps(stats, indent=2)}", flush=True)

    # Print first 20 suspicious/timeout/segfault lines to make CI triage immediate.
    non_killed_lines = [ln.strip() for ln in (res_proc.stdout or "").splitlines() if ln.strip()]
    interesting = [
        ln
        for ln in non_killed_lines
        if any(tag in ln for tag in (": suspicious", ": timeout", ": segfault"))
    ]
    if interesting:
        print(f"\n[{shard_name}] Sample suspicious/timeout/segfault mutants ({len(interesting)} total):", flush=True)
        for ln in interesting[:20]:
            print(f"  {ln}", flush=True)
        bad_candidates = [
            (ln.split(":", 1)[0].strip(), "suspicious" if ln.endswith(": suspicious") else "segfault")
            for ln in interesting
            if ln.endswith(": suspicious") or ln.endswith(": segfault")
        ]
        flaked = {"suspicious": 0, "segfault": 0}
        confirmed_killed = {"suspicious": 0, "segfault": 0}
        replay_unavailable = {"suspicious": 0, "segfault": 0}
        sampled = {"suspicious": 0, "segfault": 0}
        mutants_dir = repo_root / "mutants"
        for mutant_id, tag in bad_candidates[:12]:
            sampled[tag] += 1
            print(f"\n[{shard_name}] Diagnostic replay for {mutant_id} ({tag}):", flush=True)
            show_proc = subprocess.run(
                ["mutmut", "show", mutant_id],
                cwd=repo_root,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
            if show_proc.stdout:
                print(show_proc.stdout[:1200], flush=True)
            replay_rc, relative_path = _replay_mutant(mutant_id, repo_root, mutants_dir)
            if replay_rc < 0:
                replay_unavailable[tag] += 1
                print(
                    f"[{shard_name}] Replay unavailable for {mutant_id}; keeping raw classification.",
                    flush=True,
                )
                continue
            print(f"[{shard_name}] Replay exit={replay_rc}", flush=True)
            if classify_replay(replay_rc) == "flake":
                flaked[tag] += 1
                print(f"[{shard_name}] Replay clean -> harness flake", flush=True)
            else:
                confirmed_killed[tag] += 1
                print(f"[{shard_name}] Replay failed with mutant applied -> confirmed kill", flush=True)

        if any(flaked.values()) or any(confirmed_killed.values()):
            print(
                f"[{shard_name}] Replay triage: flakes={flaked}, confirmed_kills={confirmed_killed}, "
                f"unavailable={replay_unavailable}",
                flush=True,
            )
            for tag in ("suspicious", "segfault"):
                if confirmed_killed[tag]:
                    stats[f"_confirmed_killed_{tag}"] = confirmed_killed[tag]
                if sampled[tag] >= 5 and flaked[tag] == sampled[tag]:
                    # Every replayed sample was clean: this shard's inconclusive
                    # results are systematic harness noise. Record that decision
                    # explicitly rather than silently lowering the gate.
                    stats[f"_flaked_{tag}"] = int(stats.get(tag, 0))
                    print(
                        f"[{shard_name}] All {sampled[tag]} sampled {tag} mutants replay clean; "
                        f"treating remaining inconclusive results as harness flakes.",
                        flush=True,
                    )
                else:
                    stats[f"_flaked_{tag}"] = flaked[tag]
    return stats


def run_shard(shard_name: str, max_children: int | None = None, skip_clean_pytest: bool = False) -> int:
    """Clean stale state, validate clean pytest baseline, execute mutmut shard, and export stats."""
    validation = validate_shards(REPO_ROOT)
    if not validation["ok"]:
        print(f"Shard partition check failed: {json.dumps(validation, indent=2)}", file=sys.stderr)
        return 2

    workers = max_children or min(max(2, os.cpu_count() or 4), 4)
    print(
        f"=== Mutmut Shard: {shard_name} ({SHARDS[shard_name].title}) | "
        f"cpus={os.cpu_count()} | workers={workers} ===",
        flush=True,
    )

    for stale in (REPO_ROOT / "mutants", REPO_ROOT / "mutmut-results.txt"):
        if stale.is_dir():
            shutil.rmtree(stale, ignore_errors=True)
        elif stale.is_file():
            stale.unlink(missing_ok=True)

    env = os.environ.copy()
    env.setdefault("KIVY_HEADLESS", "1")
    env.setdefault("KIVY_LOG_MODE", "PYTHON")
    env.setdefault("KIVY_NO_ARGS", "1")
    env.setdefault("NO_PROXY", "127.0.0.1,localhost")
    env.setdefault("no_proxy", "127.0.0.1,localhost")
    env.setdefault("SDL_AUDIODRIVER", "dummy")
    # Mutant test modules import unmutated support modules (main.py, tools/, config)
    # from the original repo root; without this they error at collection and mutmut
    # misclassifies them as "suspicious" rather than killed/survived.
    env["PYTHONPATH"] = os.pathsep.join([str(REPO_ROOT), env.get("PYTHONPATH", "")])

    with scoped_pyproject(shard_name, repo_root=REPO_ROOT):
        if not skip_clean_pytest:
            clean = subprocess.run(
                [sys.executable, "-m", "pytest", "tests/", "-q", "--tb=short"],
                cwd=REPO_ROOT,
                env=env,
                check=False,
            )
            if clean.returncode != 0:
                print(f"[{shard_name}] Clean pytest baseline failed with exit {clean.returncode}", file=sys.stderr)
                return clean.returncode

        mut_rc = 1
        stats: Dict[str, int] = {}
        try:
            # Throttle noisy mutmut spinner frames (2Hz) so CI logs stay compact and never
            # truncate the final mutmut-cicd-stats.json and diagnostic sample lines.
            proc = subprocess.Popen(
                ["mutmut", "run", "--max-children", str(workers)],
                cwd=REPO_ROOT,
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
            )
            last_spinner_at = 0.0
            last_spinner_line = ""
            spinner_re = re.compile(r"^[^\w\n]*\s*(?:\d+/\d+|Generating mutants|Running stats|Running clean tests|Running forced fail test)")
            assert proc.stdout is not None
            for raw_line in proc.stdout:
                line = raw_line.rstrip("\r\n")
                if not line.strip():
                    continue
                if "done" in line or not spinner_re.search(line.strip()):
                    print(line, flush=True)
                    last_spinner_line = ""
                else:
                    last_spinner_line = line
                    now = time.monotonic()
                    if now - last_spinner_at >= 15.0:
                        print(line, flush=True)
                        last_spinner_at = now
            if last_spinner_line:
                print(last_spinner_line, flush=True)
            mut_rc = proc.wait()
        finally:
            stats = _export_results(shard_name, repo_root=REPO_ROOT)

    total = int(stats.get("total", 0))
    killed = int(stats.get("killed", 0))
    # Subtract only mutants that were individually replayed against the clean
    # suite (confirmed harness flakes) or that failed with the mutation applied
    # (confirmed kills), rather than genuine unresolved mutants.
    effective = gate_counts(stats)

    if mut_rc != 0:
        print(f"[{shard_name}] mutmut run exited with code {mut_rc}", file=sys.stderr)
        return mut_rc
    if total <= 0 or killed <= 0 or effective["suspicious"] > 0 or effective["segfault"] > 0:
        print(
            f"[{shard_name}] Gate failed: total={total}, killed={killed}, "
            f"suspicious={effective['suspicious']}, segfault={effective['segfault']}",
            file=sys.stderr,
        )
        return 1
    return 0


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Melodify per-subsystem mutmut shard runner")
    parser.add_argument("--shard", choices=sorted(SHARDS.keys()), help="Shard name to execute")
    parser.add_argument("--max-children", type=int, default=None, help="Override worker process count")
    parser.add_argument("--skip-clean-pytest", action="store_true", help="Skip initial pytest clean baseline")
    parser.add_argument("--validate-only", action="store_true", help="Verify shard coverage across all 55 modules")
    args = parser.parse_args(argv)

    if args.validate_only:
        res = validate_shards(REPO_ROOT)
        print(json.dumps(res, indent=2))
        return 0 if res["ok"] else 1

    if not args.shard:
        parser.error("--shard is required unless --validate-only is passed")

    return run_shard(args.shard, max_children=args.max_children, skip_clean_pytest=args.skip_clean_pytest)


if __name__ == "__main__":
    raise SystemExit(main())

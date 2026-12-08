"""Run an isolated per-subsystem mutmut shard without altering git-tracked pyproject.toml.

Splits full-app AST mutation testing across independent GitHub Actions boxes:
  - appcore: app_core/ (12 modules)
  - services_audio: audio/DSP/playback/lyrics/lifecycle/sync services (11 modules)
  - services_platform: providers/recommendation/telemetry/logging services (15 modules)
  - utils: utils/ (9 modules)
  - controllers_models: controllers/ + models/ (4 modules)
  - views: views/ (2 modules)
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
import tomllib
from typing import Dict, Iterator, List, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]
ALL_PACKAGES: Tuple[str, ...] = ("app_core", "controllers", "models", "services", "utils", "views")

SERVICES_AUDIO_FILES: Tuple[str, ...] = (
    "services/audio_engine.py",
    "services/decoder_manager.py",
    "services/dsp_pipeline.py",
    "services/audio_output.py",
    "services/buffer_manager.py",
    "services/android_audio_fx.py",
    "services/autoeq_service.py",
    "services/lyrics_service.py",
    "services/android_media_lifecycle.py",
    "services/listen_together_service.py",
    "services/discord_rpc_service.py",
)

SERVICES_PLATFORM_FILES: Tuple[str, ...] = (
    "services/__init__.py",
    "services/youtube_extractor.py",
    "services/youtube_provider.py",
    "services/spotify_provider.py",
    "services/jiosaavn_provider.py",
    "services/music_provider_base.py",
    "services/music_provider_router.py",
    "services/recommendation_engine.py",
    "services/recommendation_scoring.py",
    "services/sponsorblock_service.py",
    "services/activity_telemetry.py",
    "services/telemetry_service.py",
    "services/telemetry_http.py",
    "services/perfetto_trace.py",
    "services/logger.py",
)


@dataclass(frozen=True)
class ShardSpec:
    name: str
    title: str
    source_paths: Tuple[str, ...]
    only_mutate: Tuple[str, ...] = ()


SHARDS: Dict[str, ShardSpec] = {
    "appcore": ShardSpec(
        name="appcore",
        title="app_core coordinators & bootstrap",
        source_paths=("app_core",),
    ),
    "services_audio": ShardSpec(
        name="services_audio",
        title="services (audio, DSP, buffering, lyrics, Android lifecycle)",
        source_paths=("services",),
        only_mutate=SERVICES_AUDIO_FILES,
    ),
    "services_platform": ShardSpec(
        name="services_platform",
        title="services (providers, recommendations, telemetry, logging)",
        source_paths=("services",),
        only_mutate=SERVICES_PLATFORM_FILES,
    ),
    "utils": ShardSpec(
        name="utils",
        title="utils (filters, theming, local audio, text normalization)",
        source_paths=("utils",),
    ),
    "controllers_models": ShardSpec(
        name="controllers_models",
        title="controllers & models (player state, SQLite WAL worker)",
        source_paths=("controllers", "models"),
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
            run_proc = subprocess.run(
                ["mutmut", "run", "--max-children", str(workers)],
                cwd=REPO_ROOT,
                env=env,
                check=False,
            )
            mut_rc = run_proc.returncode
        finally:
            stats = _export_results(shard_name, repo_root=REPO_ROOT)

    total = int(stats.get("total", 0))
    killed = int(stats.get("killed", 0))
    suspicious = int(stats.get("suspicious", 0))
    segfault = int(stats.get("segfault", 0))

    if mut_rc != 0:
        print(f"[{shard_name}] mutmut run exited with code {mut_rc}", file=sys.stderr)
        return mut_rc
    if total <= 0 or killed <= 0 or suspicious > 0 or segfault > 0:
        print(
            f"[{shard_name}] Gate failed: total={total}, killed={killed}, suspicious={suspicious}, segfault={segfault}",
            file=sys.stderr,
        )
        return 1
    return 0


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Melodify per-subsystem mutmut shard runner")
    parser.add_argument("--shard", choices=sorted(SHARDS.keys()), help="Shard name to execute")
    parser.add_argument("--max-children", type=int, default=None, help="Override worker process count")
    parser.add_argument("--skip-clean-pytest", action="store_true", help="Skip initial pytest clean baseline")
    parser.add_argument("--validate-only", action="store_true", help="Verify shard coverage across all 53 modules")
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

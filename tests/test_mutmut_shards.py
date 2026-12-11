"""Unit tests verifying Melodify mutmut shard partitioning and config scoping."""

from __future__ import annotations

import os
from pathlib import Path
import sys
import tomllib
import unittest

os.environ.setdefault("KIVY_HEADLESS", "1")
os.environ.setdefault("KIVY_LOG_MODE", "PYTHON")
os.environ.setdefault("KIVY_NO_ARGS", "1")

REPO_ROOT = Path(__file__).resolve().parents[1]
# Under mutmut this test is copied into <repo>/mutants/tests where pyproject.toml
# and the workflow files do not exist; read config from the authoritative root.
_REPO_ROOT = REPO_ROOT if (REPO_ROOT / "pyproject.toml").is_file() else REPO_ROOT.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.run_mutmut_shard import (  # noqa: E402
    SHARDS,
    build_scoped_pyproject,
    classify_replay,
    gate_counts,
    validate_shards,
)


class MutmutShardTests(unittest.TestCase):
    def test_fine_shards_cover_all_53_modules_without_gaps_or_overlaps(self) -> None:
        res = validate_shards(REPO_ROOT)
        self.assertTrue(res["ok"], res)
        self.assertEqual(len(SHARDS), 26)
        self.assertEqual(res["total_expected"], res["total_covered"])
        self.assertGreaterEqual(res["total_covered"], 53)
        self.assertEqual(res["duplicates"], [])
        self.assertEqual(res["uncovered"], [])

    def test_every_shard_is_wired_into_github_mutation_workflows(self) -> None:
        wf_text = "\n".join(
            p.read_text(encoding="utf-8")
            for p in sorted((_REPO_ROOT / ".github" / "workflows").glob("mutation-*.yml"))
        )
        for shard_name in SHARDS:
            self.assertIn(shard_name, wf_text, f"Shard {shard_name!r} missing from .github/workflows/mutation-*.yml")

    def test_mutation_workflows_run_only_on_relevant_source_or_test_changes(self) -> None:
        workflows = sorted((_REPO_ROOT / ".github" / "workflows").glob("mutation-*.yml"))
        self.assertGreaterEqual(len(workflows), 6)
        for path in workflows:
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("paths-ignore:", text, f"{path.name} still runs on every push")
            self.assertIn("    paths:", text, f"{path.name} has no change filter")
            self.assertIn('- "tests/**"', text)
            self.assertIn('- "pyproject.toml"', text)
            self.assertIn('- "tools/run_mutmut_shard.py"', text)
            # Dependency-only and docs-only pushes must not launch mutation boxes.
            push_block = text.split("  workflow_dispatch:", 1)[0]
            self.assertNotIn('requirements.txt"', push_block)
            self.assertNotIn('docs/**"', push_block)

    def test_scoped_pyproject_builds_valid_toml_and_avoids_overwrite(self) -> None:
        raw = (_REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
        for shard_name, spec in SHARDS.items():
            scoped = build_scoped_pyproject(raw, shard_name, repo_root=REPO_ROOT)
            parsed = tomllib.loads(scoped)
            mut_cfg = parsed["tool"]["mutmut"]
            self.assertEqual(tuple(mut_cfg["source_paths"]), spec.source_paths)
            if spec.only_mutate:
                self.assertEqual(tuple(mut_cfg["only_mutate"]), spec.only_mutate)
            else:
                self.assertNotIn("only_mutate", mut_cfg)
            also_copy = set(mut_cfg["also_copy"])
            for sp in spec.source_paths:
                self.assertNotIn(sp, also_copy, f"{sp} must not collide in also_copy for {shard_name}")

    def test_replay_classification_maps_clean_runs_to_flakes_and_failures_to_kills(self) -> None:
        self.assertEqual(classify_replay(0), "flake")
        self.assertEqual(classify_replay(1), "confirmed_killed")
        self.assertEqual(classify_replay(-11), "confirmed_killed")

    def test_gate_counts_subtracts_flakes_and_confirmed_kills_but_never_drops_unreplayed(self) -> None:
        stats = {
            "suspicious": 2,
            "segfault": 3,
            "_flaked_segfault": 1,
            "_confirmed_killed_segfault": 2,
            "_confirmed_killed_suspicious": 1,
        }
        counts = gate_counts(stats)
        self.assertEqual(counts["suspicious"], 1)
        self.assertEqual(counts["segfault"], 0)
        # Unreplayed raw counts must still fail the gate.
        self.assertEqual(gate_counts({"segfault": 1})["segfault"], 1)
        # Never produce negative gate counts from over-subtraction.
        self.assertEqual(gate_counts({"segfault": 1, "_flaked_segfault": 2})["segfault"], 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)

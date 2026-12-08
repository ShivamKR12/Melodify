"""Unit and integration tests for Melodify Living Knowledge Base (tools/kb_sync.py)."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from tools.kb_sync import (  # noqa: E402
    AUTO_END,
    AUTO_START,
    check_rule_skill_parity,
    detect_subsystems,
    inspect_repo_architecture,
    record_pending_commit,
    replace_auto_block,
    sync_kb,
    verify_archive,
)


class LivingKnowledgeBaseTests(unittest.TestCase):
    def test_ast_architecture_scan_avoids_app_imports(self) -> None:
        arch = inspect_repo_architecture(_REPO_ROOT)
        self.assertGreaterEqual(arch["total_python_modules"], 40)
        self.assertIn("home.kv", arch["kv_screens"])
        if (_REPO_ROOT / ".agents" / "skills").is_dir():
            self.assertIn("kivy-ui-visual-audit", arch["skills"])
        self.assertNotIn("kivy.app", sys.modules)
        self.assertNotIn("scipy.signal", sys.modules)

    def test_archive_sha256_integrity_matches_index(self) -> None:
        res = verify_archive(_REPO_ROOT)
        self.assertTrue(res["ok"], res)
        self.assertGreaterEqual(res["verified"], 18)
        self.assertEqual(res["mismatches"], [])

    def test_rule_and_skill_parity_reports_shared_skills(self) -> None:
        res = check_rule_skill_parity(_REPO_ROOT)
        if (_REPO_ROOT / ".agents" / "skills").is_dir():
            self.assertGreaterEqual(res["shared_skills_count"], 8)
            self.assertIn("kivy-music-player-engineering", res["shared_skills"])
        # AGENTS.md must point to docs/kb/INDEX.md and ui-visual-audit.md
        for w in res["warnings"]:
            self.assertNotIn("Missing canonical AGENTS.md", w)
            self.assertNotIn("ui-visual-audit.md", w)

    def test_replace_auto_block_preserves_handwritten_prose_and_is_idempotent(self) -> None:
        original = (
            "# Title\n\nHandwritten intro.\n\n"
            f"{AUTO_START}\nold\n{AUTO_END}\n\nHandwritten footer.\n"
        )
        once = replace_auto_block(original, "new line")
        twice = replace_auto_block(once, "new line")
        self.assertEqual(once, twice)
        self.assertIn("Handwritten intro.", once)
        self.assertIn("Handwritten footer.", once)
        self.assertIn("new line", once)
        self.assertNotIn("\nold\n", once)

    def test_detect_subsystems_and_pending_commit_changelog_append_only(self) -> None:
        self.assertEqual(
            detect_subsystems(["services/audio_engine.py", "views/screens/player.kv"]),
            ["audio", "ui"],
        )
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            subprocess.run(["git", "init"], cwd=repo, check=True, capture_output=True)
            subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=repo, check=True)
            subprocess.run(["git", "config", "user.name", "Tester"], cwd=repo, check=True)
            (repo / "app_core").mkdir()
            (repo / "app_core" / "sample.py").write_text("'''Sample coordinator.'''\nclass Foo:\n    def bar(self):\n        pass\n", encoding="utf-8")
            (repo / "AGENTS.md").write_text("# AGENTS\nSee docs/kb/INDEX.md\n", encoding="utf-8")
            (repo / "GEMINI.md").write_text("# GEMINI\nMirrors AGENTS.md\n", encoding="utf-8")
            (repo / "docs" / "kb").mkdir(parents=True)
            (repo / "docs" / "kb" / "INDEX.md").write_text("# Index\n\nIntro prose.\n", encoding="utf-8")
            (repo / "docs" / "kb" / "ARCHITECTURE.md").write_text("# Arch\n\nKeep me.\n", encoding="utf-8")

            res1 = sync_kb(repo_root=repo, stage=False, seed_git=False)
            self.assertTrue(res1["ok"])
            self.assertIn("`Foo`(bar)", (repo / "docs" / "kb" / "ARCHITECTURE.md").read_text(encoding="utf-8"))
            self.assertIn("Intro prose.", (repo / "docs" / "kb" / "INDEX.md").read_text(encoding="utf-8"))

            subprocess.run(["git", "add", "app_core/sample.py"], cwd=repo, check=True)
            msg_file = repo / "COMMIT_MSG"
            msg_file.write_text("fix(core): prevent crash\n\nWhy: avoid null coordinator state\n", encoding="utf-8")
            rec = record_pending_commit(msg_file=msg_file, repo_root=repo, stage=True)
            self.assertEqual(rec["recorded"], "fix(core): prevent crash")
            # Re-recording same subject+files must stay idempotent (append-only, no dup)
            record_pending_commit(msg_file=msg_file, repo_root=repo, stage=True)
            rows = [json.loads(l) for l in (repo / "docs" / "kb" / "changelog.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["why"], "Why: avoid null coordinator state")
            self.assertIn("Why: avoid null coordinator state", (repo / "docs" / "kb" / "CHANGELOG.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()

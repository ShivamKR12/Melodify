"""Claim-protocol enforcement tests: pre-commit gate + unclaimed-dirty alerts.

Regression target: on 2026-12-12 a second agent edited `AGENTS.md`, `GEMINI.md`,
`docs/kb/CAPABILITIES.md`, `tools/check_capabilities.py` and
`.github/workflows/test.yml` without claiming anything. The commit gate and the
watchdog audit must make that impossible to miss again, so these tests assert the
exact incident files are protected and that an unclaimed dirty tree produces one
inbox alert (deduped, then reminded).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

_REPO_ROOT = Path(__file__).resolve().parents[3]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from tools.peer_bridge import claim_guard  # noqa: E402
from tools.peer_bridge.claim_guard import (  # noqa: E402
    _scope_overlap,
    audit_workspace,
    bridge_available,
    check_paths,
    classify,
    dirty_paths,
    is_alert_worthy,
    is_generated,
    is_protected,
    main,
    maybe_notify_unclaimed,
    staged_paths,
)
from tools.peer_bridge.config import atomic_write_json, read_inbox  # noqa: E402
from tools.peer_bridge.local_sync import _scopes_overlap  # noqa: E402


def _claim(client: str, files: list, mode: str = "exclusive") -> dict:
    now = time.time()
    return {
        "id": f"clm-{client}",
        "client": client,
        "mode": mode,
        "task": f"{client} work",
        "files": files,
        "worktree": "c:/users/shivam/desktop/melodify",
        "claimed_at": now,
        "expires_at": now + 3600,
        "expires_iso": "2099-01-01T00:00:00Z",
    }


def _write_claims(directory: Path, claims: list) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    atomic_write_json(directory / "sync_state.json", {"claims": claims, "updated_at": time.time()})


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        check=True,
        capture_output=True,
        text=True,
    )


class ScopeSemanticsTests(unittest.TestCase):
    def test_overlap_matches_bridge_implementation(self):
        samples = [
            ("AGENTS.md", "AGENTS.md"),
            ("docs/kb", "docs/kb/OPEN_ITEMS.md"),
            ("app_core/*", "app_core/state.py"),
            ("tools/peer_bridge/claim_guard.py", "tools/*"),
            ("views/home.kv", "services/audio_engine.py"),
            ("*", "anything/at/all.py"),
        ]
        for left, right in samples:
            with self.subTest(left=left, right=right):
                self.assertEqual(_scope_overlap(left, right), _scopes_overlap(left, right))

    def test_incident_files_are_protected(self):
        incident = [
            "AGENTS.md",
            "GEMINI.md",
            "docs/kb/CAPABILITIES.md",
            "tools/check_capabilities.py",
            ".github/workflows/test.yml",
            ".agents/rules/ponytail.md",
        ]
        for path in incident:
            with self.subTest(path=path):
                self.assertTrue(is_protected(path), f"{path} must require a claim")

    def test_generated_kb_files_are_exempt(self):
        for path in ("docs/kb/INDEX.md", "docs/kb/ARCHITECTURE.md", "docs/kb/CHANGELOG.md"):
            self.assertTrue(is_generated(path))
            self.assertFalse(is_alert_worthy(path))

    def test_evidence_artifacts_are_not_alert_worthy(self):
        self.assertFalse(is_alert_worthy("docs/performance/oi029_base_home.png"))
        self.assertTrue(is_alert_worthy("views/home.kv"))


class ClassifyAndCheckTests(unittest.TestCase):
    def test_exclusive_claim_by_other_blocks(self):
        claims = [_claim("antigravity", ["AGENTS.md"])]
        result = check_paths(["AGENTS.md"], claims, "opencode")
        self.assertFalse(result["ok"])
        self.assertIn("claimed exclusively by another agent", result["problems"][0])

    def test_shared_claim_by_other_is_advisory(self):
        claims = [_claim("antigravity", ["AGENTS.md"], mode="shared")]
        result = check_paths(["AGENTS.md"], claims, "opencode")
        self.assertTrue(result["ok"])
        self.assertEqual(result["blocked_by_other"], [])

    def test_own_claim_allows_protected_path(self):
        claims = [_claim("opencode", ["tools/*"])]
        result = check_paths(["tools/kb_sync.py"], claims, "opencode")
        self.assertTrue(result["ok"])

    def test_protected_unclaimed_blocks(self):
        result = check_paths(["AGENTS.md"], [], "opencode")
        self.assertFalse(result["ok"])
        self.assertIn("without an active claim", result["problems"][0])

    def test_unprotected_unclaimed_is_allowed(self):
        result = check_paths(["app_core/state.py"], [], "opencode")
        self.assertTrue(result["ok"])

    def test_require_claims_can_be_relaxed(self):
        result = check_paths(["AGENTS.md"], [], "opencode", require_claims=False)
        self.assertTrue(result["ok"])

    def test_generated_path_never_needs_claim(self):
        result = check_paths(["docs/kb/ARCHITECTURE.md"], [], "opencode")
        self.assertTrue(result["ok"])

    def test_classify_buckets(self):
        claims = [
            _claim("antigravity", ["GEMINI.md"]),
            _claim("opencode", ["tools/*"]),
        ]
        buckets = classify(["GEMINI.md", "tools/kb_sync.py", "views/home.kv"], claims, "opencode")
        self.assertEqual(sorted(buckets["blocked_by_other"]), ["GEMINI.md"])
        self.assertIn("tools/kb_sync.py", buckets["covered"])
        self.assertEqual(buckets["unclaimed"], ["views/home.kv"])


class CliTests(unittest.TestCase):
    def test_missing_bridge_state_skips_gate(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertFalse(bridge_available(Path(tmp)))
            rc = main(["--bridge-dir", tmp, "check", "--paths", "AGENTS.md", "--verbose"])
            self.assertEqual(rc, 0)

    def test_cli_blocks_cross_claim_and_allows_own_claim(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            _write_claims(directory, [_claim("antigravity", ["AGENTS.md"])])
            with mock.patch.dict(os.environ, {"MELODIFY_PEER_BRIDGE_CLIENT": "opencode"}):
                blocked = main(["--bridge-dir", tmp, "check", "--paths", "AGENTS.md"])
                self.assertEqual(blocked, 1)
            _write_claims(directory, [_claim("opencode", ["AGENTS.md"])])
            with mock.patch.dict(os.environ, {"MELODIFY_PEER_BRIDGE_CLIENT": "opencode"}):
                allowed = main(["--bridge-dir", tmp, "check", "--paths", "AGENTS.md"])
                self.assertEqual(allowed, 0)

    def test_cli_runs_as_a_standalone_script(self):
        """The pre-commit hook executes the file directly, not as a package module."""
        with tempfile.TemporaryDirectory() as tmp:
            proc = subprocess.run(
                [
                    sys.executable,
                    str(_REPO_ROOT / "tools" / "peer_bridge" / "claim_guard.py"),
                    "--bridge-dir",
                    tmp,
                    "check",
                    "--paths",
                    "app_core/state.py",
                ],
                cwd=str(_REPO_ROOT),
                capture_output=True,
                text=True,
                timeout=60,
            )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("claim gate skipped", proc.stdout + proc.stderr)

    def test_cli_bypass_env(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            _write_claims(directory, [_claim("antigravity", ["AGENTS.md"])])
            with mock.patch.dict(
                os.environ,
                {"MELODIFY_PEER_BRIDGE_CLIENT": "opencode", "MELODIFY_CLAIM_BYPASS": "1"},
            ):
                self.assertEqual(main(["--bridge-dir", tmp, "check", "--paths", "AGENTS.md"]), 0)

    def test_cli_fails_closed_on_corrupt_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            directory.mkdir(exist_ok=True)
            (directory / "sync_state.json").write_text("{not json", encoding="utf-8")
            with mock.patch.dict(os.environ, {"MELODIFY_PEER_BRIDGE_CLIENT": "opencode"}):
                self.assertEqual(main(["--bridge-dir", tmp, "check", "--paths", "AGENTS.md"]), 1)


class HiddenSpawnTests(unittest.TestCase):
    def test_git_probes_use_hidden_console_helper(self):
        """The watchdog is pythonw: a bare git spawn flashes a Terminal window."""
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(
                claim_guard, "run_hidden_process", return_value=(0, "a\0b\0", "")
            ) as runner:
                self.assertEqual(claim_guard.staged_paths(Path(tmp)), ["a", "b"])
        runner.assert_called_once()
        self.assertEqual(
            runner.call_args.args[0],
            ["git", "diff", "--cached", "--name-only", "-z", "--diff-filter=ACMRD"],
        )
        self.assertFalse(runner.call_args.kwargs.get("strip", True))


class GitDiscoveryTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self._tmp.name)
        _git(self.repo, "init", "-q")
        _git(self.repo, "config", "user.email", "test@example.com")
        _git(self.repo, "config", "user.name", "Test")

    def tearDown(self):
        self._tmp.cleanup()

    def test_staged_paths_detects_rulebook_file(self):
        (self.repo / "AGENTS.md").write_text("# rules\n", encoding="utf-8")
        _git(self.repo, "add", "AGENTS.md")
        self.assertEqual(staged_paths(self.repo), ["AGENTS.md"])

    def test_dirty_paths_includes_modified_and_untracked(self):
        (self.repo / "AGENTS.md").write_text("# rules\n", encoding="utf-8")
        _git(self.repo, "add", "AGENTS.md")
        _git(self.repo, "commit", "-q", "-m", "seed")
        (self.repo / "AGENTS.md").write_text("# rules v2\n", encoding="utf-8")
        (self.repo / "tools").mkdir()
        (self.repo / "tools" / "kb_sync.py").write_text("print('x')\n", encoding="utf-8")
        dirty = dirty_paths(self.repo)
        self.assertIn("AGENTS.md", dirty)
        self.assertTrue(any(p.rstrip("/") == "tools" for p in dirty), dirty)


class AuditAlertTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self._tmp.name) / "repo"
        self.repo.mkdir()
        _git(self.repo, "init", "-q")
        _git(self.repo, "config", "user.email", "test@example.com")
        _git(self.repo, "config", "user.name", "Test")
        (self.repo / "README.md").write_text("seed\n", encoding="utf-8")
        _git(self.repo, "add", "README.md")
        _git(self.repo, "commit", "-q", "-m", "seed")
        self.bridge = Path(self._tmp.name) / "bridge"
        self.bridge.mkdir()

    def tearDown(self):
        self._tmp.cleanup()

    def test_audit_flags_unclaimed_rulebook_but_skips_evidence(self):
        (self.repo / "AGENTS.md").write_text("# rules\n", encoding="utf-8")
        perf = self.repo / "docs" / "performance"
        perf.mkdir(parents=True)
        (perf / "shot.png").write_bytes(b"\x89PNG")
        with mock.patch.dict(os.environ, {"MELODIFY_PEER_BRIDGE_CLIENT": "opencode"}):
            audit = audit_workspace(str(self.repo), self.bridge)
        self.assertIn("AGENTS.md", audit["unclaimed"])
        self.assertNotIn("docs/performance/shot.png", audit["unclaimed"])

    def test_audit_expands_new_untracked_directories(self):
        newpkg = self.repo / "newpkg"
        newpkg.mkdir()
        (newpkg / "module.py").write_text("x = 1\n", encoding="utf-8")
        _write_claims(self.bridge, [])
        with mock.patch.dict(os.environ, {"MELODIFY_PEER_BRIDGE_CLIENT": "opencode"}):
            audit = audit_workspace(str(self.repo), self.bridge)
        self.assertIn("newpkg/module.py", audit["unclaimed"])

    def test_claimed_dirty_file_is_not_alerted(self):
        (self.repo / "AGENTS.md").write_text("# rules\n", encoding="utf-8")
        _write_claims(self.bridge, [_claim("opencode", ["AGENTS.md"])])
        with mock.patch.dict(os.environ, {"MELODIFY_PEER_BRIDGE_CLIENT": "opencode"}):
            audit = audit_workspace(str(self.repo), self.bridge)
            self.assertEqual(audit["unclaimed"], [])
            self.assertIsNone(maybe_notify_unclaimed(audit, self.bridge))

    def test_alert_posts_once_then_reminds(self):
        (self.repo / "AGENTS.md").write_text("# rules\n", encoding="utf-8")
        _write_claims(self.bridge, [])
        with mock.patch.dict(os.environ, {"MELODIFY_PEER_BRIDGE_CLIENT": "opencode"}):
            audit = audit_workspace(str(self.repo), self.bridge)
            first = maybe_notify_unclaimed(audit, self.bridge, now=1_000_000.0)
            self.assertIsNotNone(first)
            self.assertIsNone(maybe_notify_unclaimed(audit, self.bridge, now=1_000_060.0))
            reminded = maybe_notify_unclaimed(
                audit, self.bridge, now=1_000_000.0 + claim_guard.ALERT_REMINDER_SECONDS + 1
            )
            self.assertIsNotNone(reminded)
        inbox = read_inbox(unread_only=False, limit=10, bridge_dir=self.bridge)
        self.assertEqual(len(inbox), 2)
        self.assertEqual(inbox[0]["sender"], "claim-guard")
        self.assertIn("AGENTS.md", inbox[0]["body"])


if __name__ == "__main__":
    unittest.main(verbosity=2)

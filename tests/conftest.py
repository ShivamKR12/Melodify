"""Session-wide pytest isolation for Melodify (headless Kivy + temporary SQLite DB)."""
import os
import tempfile

os.environ.setdefault("KIVY_HEADLESS", "1")
os.environ.setdefault("KIVY_LOG_MODE", "PYTHON")
os.environ.setdefault("KIVY_NO_ARGS", "1")
os.environ.setdefault("NO_PROXY", "127.0.0.1,localhost")
os.environ.setdefault("no_proxy", "127.0.0.1,localhost")

# Tests that boot & tear down the global KivyMD MDApp singleton or assert clean
# process sys.modules/LF checksums run isolated via tests/run_all_tests.py.
collect_ignore = [
    "test_backend_integration.py",
    "test_battery_fixes.py",
    "test_hidden_touch_blockers_audit.py",
    "test_kb_sync.py",
    "test_loading_effects.py",
    "test_mini_player_startup_and_swipe_dismiss.py",
    "test_oi020_search_filters.py",
    "test_oi022_regressions.py",
    "test_screen_touch_fallback.py",
    "test_simpmusic_ui_ux_parity.py",
    "test_ui_interaction_regressions.py",
    "test_youtube_buffering_and_progressive_streaming.py",
    "test_youtube_extraction_resilience.py",
]

_SESSION_TMP = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
if not os.environ.get("MELODIFY_DB_PATH"):
    os.environ["MELODIFY_DB_PATH"] = os.path.join(_SESSION_TMP.name, "pytest_session.db")

import pytest  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def _melodify_session_db():
    """Initialize the isolated session SQLite DB inside pytest fixture execution, not conftest import."""
    from models.database import flush_db_writes, init_db

    init_db()
    flush_db_writes()
    yield
    flush_db_writes()

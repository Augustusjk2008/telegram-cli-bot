from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pytest

# A completed storage migration commits ~/.tcb/storage.json, which makes the
# locator authoritative for every process.  Test modules import bot while
# pytest collects them, so reading the developer's real home profile would
# either point the suite at production data or raise StoragePathError before
# any fixture can isolate it. Child processes resolve the same temporary home.
_SESSION_HOME = Path(tempfile.mkdtemp(prefix="orbit-safe-claw-pytest-home-"))
os.environ["USERPROFILE" if os.name == "nt" else "HOME"] = str(_SESSION_HOME)
os.environ["TCB_PORTABLE_ROOT"] = ""

# Agent sessions and terminals started by a supervised host inherit its update
# protocol variables.  A test that writes the handoff with them would overwrite
# the live host's report, so the next restart from the Web UI fails.
for _name in (
    "CLI_BRIDGE_SUPERVISOR",
    "CLI_BRIDGE_UPDATE_PROTOCOL",
    "CLI_BRIDGE_UPDATE_HANDOFF",
    "CLI_BRIDGE_UPDATE_HANDOFF_TOKEN",
    "CLI_BRIDGE_UPDATE_SUPERVISOR_PID",
    "CLI_BRIDGE_UPDATE_STATE_FILE",
    "CLI_BRIDGE_UPDATE_JOB_ID",
    "CLI_BRIDGE_UPDATE_RUNNER_PATH",
    "TCB_UPDATE_CONTROL_ROOT",
    "TCB_UPDATE_JOB_ID",
    "TCB_UPDATE_HEALTH_TOKEN",
):
    os.environ.pop(_name, None)

# Codex exec turns read the thread's rollout to price the turn; never let the suite
# open a developer's real Codex state.
os.environ.pop("CODEX_HOME", None)

os.environ["TCB_DATA_DIR"] = str(_SESSION_HOME / "runtime-data")

# A host started by a test falls back to the next free port (8766 while the
# developer's own host holds 8765) and would open a real desktop browser tab.
# On Linux that launch bypasses webbrowser.open, so disable it for the whole
# suite, including child processes.
os.environ["WEB_AUTO_OPEN_BROWSER"] = "false"

# A host started by a test must not reach the real plugin market.
os.environ["PLUGIN_MARKET_ENABLED"] = "false"

# Chat stores compact old history change rows in a background thread; tests call the
# compaction directly instead of racing that thread against temporary directories.
os.environ["TCB_CHAT_STORE_MAINTENANCE"] = "0"


@pytest.fixture
def temp_dir(tmp_path: Path) -> Path:
    return tmp_path


@pytest.fixture(autouse=True)
def clean_sessions(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    import bot.session_store as session_store
    import bot.app_settings as app_settings
    from bot.sessions import sessions, sessions_lock

    monkeypatch.setenv("TCB_DATA_DIR", str(tmp_path / "runtime-data"))
    isolated_store = tmp_path / ".session_store.json"
    monkeypatch.setattr(session_store, "STORE_FILE", isolated_store)
    monkeypatch.setattr(app_settings, "APP_SETTINGS_FILE", tmp_path / ".web_admin_settings.json")

    with sessions_lock:
        existing_sessions = list(sessions.values())
        sessions.clear()

    for session in existing_sessions:
        session.disable_persistence()
        try:
            session.terminate_process()
        except Exception:
            pass

    yield isolated_store

    with sessions_lock:
        remaining_sessions = list(sessions.values())
        sessions.clear()

    for session in remaining_sessions:
        session.disable_persistence()
        try:
            session.terminate_process()
        except Exception:
            pass


@pytest.fixture(autouse=True)
def isolated_cost_stats_service():
    """Never let the cost statistics singleton outlive a test or reach a real data root."""

    import bot.cost_stats as cost_stats

    cost_stats.close_cost_stats_service_sync()
    yield
    cost_stats.close_cost_stats_service_sync()


@pytest.fixture(autouse=True)
def release_chat_store_connections():
    """Chat stores keep one idle connection per database; release them so a test's
    temporary directory can be deleted (Windows refuses to delete open files)."""

    yield
    from bot.web.chat_store import close_chat_store_connections

    close_chat_store_connections()

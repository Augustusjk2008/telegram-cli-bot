from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from bot.codex_usage.claude_rate_limits import ClaudeAuthStatus
from bot.codex_usage.models import CodexRateLimitSample
from bot.codex_usage.service import CodexUsageService
from bot.codex_usage.store import SCHEMA_VERSION, CodexUsageStore
from bot.web.routes import codex_usage_routes


def _sample(*, limit_id: str = "shared", used_percent: float = 20) -> CodexRateLimitSample:
    sampled_at = datetime(2026, 11, 5, 9, 0, tzinfo=timezone.utc)
    return CodexRateLimitSample(
        sampled_at=sampled_at,
        used_percent=used_percent,
        window_minutes=7 * 24 * 60,
        resets_at=sampled_at + timedelta(days=7),
        plan_type="pro",
        limit_id=limit_id,
    )


class _SubscriptionAuthReader:
    status = ClaudeAuthStatus(
        logged_in=True,
        auth_method="claude.ai",
        api_provider="firstParty",
        subscription_type="max",
    )

    def read(self, **_kwargs):
        return self.status

    def cached(self):
        return self.status


def test_shared_store_separates_provider_samples_and_settings(tmp_path):
    store = CodexUsageStore(tmp_path / "usage.sqlite3")
    codex_sample = _sample(used_percent=20)
    claude_sample = _sample(used_percent=40)

    store.record_rate_limit_sample(codex_sample)
    store.record_rate_limit_sample(claude_sample, "claude")
    store.set_enabled(True)
    store.set_enabled(True, "claude")

    assert store.query("2026-11-05", "2026-11-05") == (codex_sample,)
    assert store.query("2026-11-05", "2026-11-05", "claude") == (claude_sample,)
    assert store.available_range() == (datetime(2026, 11, 5, tzinfo=timezone.utc).date(),) * 2
    assert store.available_range("claude") == (datetime(2026, 11, 5, tzinfo=timezone.utc).date(),) * 2
    assert store.get_enabled() is True
    assert store.get_enabled("claude") is True

    store.close()


def test_read_reopens_connection_after_disk_io_error(tmp_path):
    store = CodexUsageStore(tmp_path / "usage.sqlite3")
    sample = _sample()
    store.record_rate_limit_sample(sample)
    connection = store._connection
    assert connection is not None

    class _FlakyConnection:
        def __init__(self, inner):
            self.inner = inner
            self.failed = False

        def execute(self, *args, **kwargs):
            if not self.failed:
                self.failed = True
                raise sqlite3.OperationalError("disk I/O error")
            return self.inner.execute(*args, **kwargs)

        def close(self):
            self.inner.close()

    flaky = _FlakyConnection(connection)
    store._connection = flaky

    assert store.available_range() == (sample.sampled_at.date(),) * 2
    assert store._connection is not flaky
    store.close()


def test_schema_v7_migrates_existing_samples_to_codex_provider(tmp_path):
    path = tmp_path / "usage.sqlite3"
    connection = sqlite3.connect(path)
    connection.executescript(
        """
        CREATE TABLE settings (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL,
            updated_at TEXT NOT NULL
        ) WITHOUT ROWID;
        CREATE TABLE rate_limit_samples (
            sample_id INTEGER PRIMARY KEY,
            day INTEGER NOT NULL,
            limit_id TEXT NOT NULL,
            sampled_at_ms INTEGER NOT NULL,
            used_percent REAL NOT NULL,
            window_minutes INTEGER NOT NULL,
            resets_at INTEGER NOT NULL,
            plan_type TEXT,
            credits_balance TEXT
        );
        PRAGMA user_version=7;
        """
    )
    connection.execute(
        """
        INSERT INTO rate_limit_samples(
            day, limit_id, sampled_at_ms, used_percent, window_minutes,
            resets_at, plan_type, credits_balance
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (20261105, "codex", 1793869200000, 20, 10080, 1794474000, "pro", None),
    )
    connection.commit()
    connection.close()

    store = CodexUsageStore(path)
    assert store.query("2026-11-05", "2026-11-05")
    assert store.query("2026-11-05", "2026-11-05", "claude") == ()
    assert store.diagnostics()["schema_version"] == SCHEMA_VERSION
    store.close()


@pytest.mark.asyncio
async def test_claude_admin_routes_use_the_shared_service(tmp_path):
    service = CodexUsageService(
        db_path=tmp_path / "usage.sqlite3",
        claude_auth_status_reader=_SubscriptionAuthReader(),
    )
    server = SimpleNamespace(
        codex_usage_service=service,
        _with_capability=AsyncMock(),
    )
    app = web.Application()
    codex_usage_routes.register(app, server)

    async with TestClient(TestServer(app)) as client:
        config_response = await client.get("/api/admin/claude-usage/config")
        assert config_response.status == 200

        patch_response = await client.patch(
            "/api/admin/claude-usage/config",
            json={"enabled": True},
        )
        assert patch_response.status == 200
        assert (await patch_response.json())["data"]["enabled"] is True

        stats_response = await client.get(
            "/api/admin/claude-usage/stats",
            params={"start_date": "2026-11-01", "end_date": "2026-11-05"},
        )
        assert stats_response.status == 200
        stats = (await stats_response.json())["data"]
        assert stats["enabled"] is True
        assert stats["rate_limit_samples"] == []

    service.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("provider", ["claude", "codex"])
async def test_curve_leaves_out_late_readings_but_keeps_refills(tmp_path, provider):
    service = CodexUsageService(db_path=tmp_path / "usage.sqlite3")
    start = datetime(2026, 11, 5, 9, 0, tzinfo=timezone.utc)
    reset = start + timedelta(days=3)

    async def record(*readings):
        for seconds, used_percent, resets_at in readings:
            await service.record_rate_limit_sample(CodexRateLimitSample(
                sampled_at=start + timedelta(seconds=seconds),
                used_percent=used_percent,
                window_minutes=7 * 24 * 60,
                resets_at=resets_at,
                limit_id=provider,
            ), provider)

    await record(
        (0, 76, reset),
        # Codex reports the same reset a second apart.
        (55, 76, reset + timedelta(seconds=1)),
        (30, 77, reset),  # Read first, stored last.
        (70, 77, reset),
        (600, 76, reset),  # Still lower long afterwards: corrected by the service.
        (700, 10, reset),  # A refill inside the window.
        (760, 8, reset + timedelta(days=4)),  # A new window.
    )

    day = start.date()
    curve = await service.query(day, day, provider)
    assert [(int((s.sampled_at - start).total_seconds()), s.used_percent) for s in curve] == [
        (0, 76), (30, 77), (70, 77), (600, 76), (700, 10), (760, 8),
    ]
    # The reading itself stays stored and exportable.
    assert (await service.export_samples(start_date=day, end_date=day))["sample_count"] == 7
    service.close()

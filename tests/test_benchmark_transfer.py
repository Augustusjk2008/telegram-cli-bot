"""Runs in a file: out of one store and into another, which trusts nothing in it."""

from __future__ import annotations

import io
import json
import zipfile

import pytest

from bot.benchmarks import reports, transfer
from bot.benchmarks.artifacts import Artifact
from bot.benchmarks.contracts import Grade
from bot.benchmarks.errors import BenchmarkError
from bot.benchmarks.records import AttemptMetrics
from bot.benchmarks.store import BenchmarkStore
from tests.benchmark_support import OWNER, SUITE, completed, one, permissions

DAY = 86_400_000


@pytest.fixture
def stores(tmp_path):
    first, second = tmp_path / "first", tmp_path / "second"
    first.mkdir()
    second.mkdir()
    return (BenchmarkStore(permissions(first), path=first / "benchmark.sqlite3", clock=lambda: 10 * DAY),
            BenchmarkStore(permissions(second), path=second / "benchmark.sqlite3", clock=lambda: 50 * DAY))


def bring(store, data):
    return transfer.import_runs(store, OWNER, io.BytesIO(data))


def changed(data: bytes, change=None, files=None) -> bytes:
    """The same file with other records or other contents."""
    with zipfile.ZipFile(io.BytesIO(data)) as bundle:
        content = {name: bundle.read(name) for name in bundle.namelist()}
    records = json.loads(content["records.json"])
    if change:
        change(records)
    content.update({"records.json": json.dumps(records).encode(), **(files or {})})
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as bundle:
        for name, item in content.items():
            bundle.writestr(name, item)
    return buffer.getvalue()


def left_behind(store):
    with store.database.transaction() as db:
        rows = [db.execute(f"SELECT COUNT(*) FROM benchmark_{name}").fetchone()[0] for name in ("runs", "attempts", "artifacts", "unlinks")]
    return rows, list(store.database.files.root.rglob("*.blob"))


def test_a_run_arrives_as_it_was_and_only_once(stores):
    first, second = stores
    run, instance, artifact = completed(first)
    broken, unanswered = one(first, key="two")
    attempt = first.claim_attempt(OWNER, broken, unanswered)
    first.finish_attempt(attempt, Grade.unscored(first.bank.question(SUITE, "dials-0"), "provider_error", "cli_failed"), metrics=AttemptMetrics(error_code="cli_failed", error_summary="connection reset"),
                         artifacts=[Artifact("stderr.txt", b"connection reset")])
    first.set_pinned(OWNER, run, True)

    data = transfer.export_runs(first, OWNER)
    assert OWNER.encode() not in zipfile.ZipFile(io.BytesIO(data)).read("records.json")
    assert sorted(bring(second, data)["imported"]) == sorted([run, broken])
    for run_id, instance_id in ((run, instance), (broken, unanswered)):
        before, after = (reports.run_report(store, OWNER, run_id) for store in stores)
        assert after.pop("pinned") is False and before.pop("pinned") is (run_id == run)
        assert {**before, "revision": 0} == {**after, "revision": 0}
        assert reports.instance_report(first, OWNER, instance_id) == reports.instance_report(second, OWNER, instance_id)
    assert [item["logical_name"] for item in second.get_instance(OWNER, instance)["artifacts"]] == ["作品.svg"]

    assert bring(second, data) == {"imported": [], "existing": [row["id"] for row in reports.list_runs(first, OWNER)["runs"]]}
    # The answers stay as long as those of a new run: 30 days from the import.
    second._clock = lambda: 79 * DAY
    second.expire_artifacts()
    assert second.get_instance(OWNER, instance)["artifacts"]
    second._clock = lambda: 81 * DAY
    second.expire_artifacts()
    assert not second.get_instance(OWNER, instance)["artifacts"]
    # Without its answers a run can still be taken along.
    assert run in transfer.import_runs(stores[0], OWNER, io.BytesIO(transfer.export_runs(second, OWNER, [run])))["existing"]


def test_only_finished_runs_leave(stores):
    first, _ = stores
    with pytest.raises(BenchmarkError, match="不存在"):
        transfer.export_runs(first, OWNER)
    active, _ = one(first)
    for chosen in ((), ("run_x",)):
        with pytest.raises(BenchmarkError, match="不存在"):
            transfer.export_runs(first, OWNER, chosen)
    with pytest.raises(BenchmarkError, match="还没有结束"):
        transfer.export_runs(first, OWNER, [active])


def row(table, **values):
    return lambda records: records["runs"][0][table][0].update(values)


@pytest.mark.parametrize(("change", "code"), [
    (lambda records: records.update(format="other"), "invalid"),
    (lambda records: records.update(version=2), "newer"),
    (lambda records: records["runs"][0]["run"].update(suite_id="future@9.0"), "newer"),
    (lambda records: records["runs"][0]["run"].update(id="../../run"), "invalid"),
    (lambda records: records["runs"][0]["run"].update(status="running"), "invalid"),
    (lambda records: records["runs"][0]["run"].pop("settings"), "invalid"),
    (lambda records: records["runs"].append(records["runs"][0]), "invalid"),
    (lambda records: records.update(runs=[]), "invalid"),
    (row("targets", provider_identity="https://key@example.com"), "invalid"),
    (row("instances", status="queued"), "invalid"),
    (row("instances", target_id="target_" + "0" * 32), "invalid"),
    (row("attempts", instance_id="instance_" + "0" * 32), "invalid"),
    (row("attempts", output_tokens=-1), "invalid"),
    (row("grades", score=101), "invalid"),
    (row("artifacts", logical_name="../作品.svg"), "invalid"),
    (row("artifacts", sha256="0" * 64), "invalid"),
])
def test_a_changed_file_leaves_nothing_behind(stores, change, code):
    first, second = stores
    completed(first)
    with pytest.raises(BenchmarkError) as error:
        bring(second, changed(transfer.export_runs(first, OWNER), change))
    assert error.value.code.startswith("benchmark_") and (code == "newer") == (error.value.code == "benchmark_import_newer")
    assert left_behind(second) == ([0, 0, 0, 0], [])


def test_damaged_and_foreign_files_are_refused(stores):
    first, second = stores
    completed(first)
    data = transfer.export_runs(first, OWNER)
    (blob,) = [name for name in zipfile.ZipFile(io.BytesIO(data)).namelist() if name.startswith("files/")]
    for bad in (b"", b"no archive", data[:-40], changed(data, files={blob: b"<svg>other</svg>"}), changed(data, files={"records.json": b"[]"})):
        with pytest.raises(BenchmarkError, match="不是有效的评测记录文件"):
            bring(second, bad)
    assert left_behind(second) == ([0, 0, 0, 0], [])

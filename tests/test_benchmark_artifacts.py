import hashlib
import os
import sqlite3
from unittest.mock import Mock

import pytest

from bot.benchmarks.artifacts import Artifact
from bot.benchmarks.errors import BenchmarkError
from bot.benchmarks.records import RunSettings
from bot.benchmarks.store import BenchmarkStore
from tests.benchmark_support import OWNER, completed, one, permissions, result


@pytest.mark.parametrize("wrong", [False, True])
def test_success_and_failure_preserve_exact_bytes_with_opaque_keys(tmp_path, wrong):
    store = BenchmarkStore(permissions(tmp_path))
    run, instance, key = completed(store, wrong=wrong)
    meta, data = store.read_artifact(OWNER, key)
    assert meta["sha256"] == hashlib.sha256(data).hexdigest()
    assert data == b"<svg/>" and meta["logical_name"] == "作品.svg"
    assert "storage_key" not in meta
    assert store.get_instance(OWNER, instance)["grades"][0]["passed"] == (not wrong)
    path = store.database.files.root / run / f"{key}.blob"
    assert path.read_bytes() == data
    path.write_bytes(b"<div/>")
    with pytest.raises(BenchmarkError, match="校验失败"):
        store.read_artifact(OWNER, key)


def test_collect_rejects_unsafe_filenames_types_links_and_size_before_copy(tmp_path, monkeypatch):
    for unsafe in ("../x.svg", "dir/page.html", "C:\\bot.txt", "/etc/x.txt", "nul.py", "x.TXT:secret",
                   ".hidden", "app.exe", "a.txt.", "weird\x00.txt", "\\server\\share.html"):
        with pytest.raises(BenchmarkError):
            Artifact(unsafe, b"content")
    monkeypatch.setattr("bot.benchmarks.artifacts.MAX_ARTIFACT_BYTES", 6)
    path = tmp_path / "answer.txt"
    path.write_bytes(b"123456")
    assert Artifact.collect(tmp_path, path.name).data == path.read_bytes()
    path.write_bytes(b"1234567")
    with pytest.raises(BenchmarkError, match="大小"):
        Artifact.collect(tmp_path, path.name)
    if os.name != "nt":
        os.link(path, tmp_path / "hard.txt")
        (tmp_path / "link.txt").symlink_to(path)
        for name in ("hard.txt", "link.txt"):
            with pytest.raises(BenchmarkError, match="路径"):
                Artifact.collect(tmp_path, name)


@pytest.mark.skipif(os.name == "nt", reason="creating symlinks on Windows requires privileges")
def test_linked_run_directory_cannot_redirect_read_or_cleanup(tmp_path):
    store = BenchmarkStore(permissions(tmp_path))
    run, _, key = completed(store)
    directory = store.database.files.root / run
    outside = tmp_path / "elsewhere"
    directory.rename(outside)
    directory.symlink_to(outside, target_is_directory=True)
    with pytest.raises(BenchmarkError, match="路径"):
        store.read_artifact(OWNER, key)
    store.delete_run(OWNER, run)
    assert (outside / f"{key}.blob").read_bytes() == b"<svg/>"
    directory.unlink()
    outside.rename(directory)
    assert store.database.retry_unlinks() == 1
    assert not directory.exists()


def test_collection_failure_rolls_back_grade_and_files(tmp_path, monkeypatch):
    store = BenchmarkStore(permissions(tmp_path))
    run, instance = one(store)
    attempt = store.claim_attempt(OWNER, run, instance)
    first = Artifact("answer.txt", b"one")
    second = Artifact("second.txt", b"two")
    write = store.database.files.write

    def fail_second(db, row, artifact, *args):
        if artifact is second:
            raise OSError("disk full")
        write(db, row, artifact, *args)

    monkeypatch.setattr(store.database.files, "write", fail_second)
    with pytest.raises(OSError, match="disk full"):
        store.finish_attempt(OWNER, attempt, result(), artifacts=[first, second])
    detail = store.get_instance(OWNER, instance)
    assert detail["grades"] == detail["artifacts"] == []
    assert detail["status"] == "running"
    assert not list(store.database.files.root.rglob("*.blob"))
    store.finish_attempt(OWNER, attempt, result(), artifacts=[first])


def test_expiration_and_durable_unlinks_leave_summary_and_grades(tmp_path, monkeypatch):
    access = permissions(tmp_path)
    now = 1_800_000_000_000
    store = BenchmarkStore(access, clock=lambda: now)
    run, instance, key = completed(store)
    pinned, _, kept = completed(store, key="pinned")
    store.set_pinned(OWNER, pinned, True)
    completed(store, key="forever", settings=RunSettings(retention_days=None))
    now += 30 * 86_400_000 - 1
    assert store.expire_artifacts() == 0
    now += 1
    monkeypatch.setattr(store.database.files, "unlink", Mock(side_effect=OSError("busy")))
    assert store.expire_artifacts() == 0
    fresh = BenchmarkStore(access, clock=lambda: now)
    assert fresh.expire_artifacts() == 1
    assert fresh.expire_artifacts() == 0
    assert fresh.get_run(OWNER, run)["status"] == "completed"
    assert fresh.get_instance(OWNER, instance)["grades"][0]["passed"]
    with pytest.raises(BenchmarkError):
        fresh.read_artifact(OWNER, key)
    assert fresh.read_artifact(OWNER, kept)[1]
    with pytest.raises(BenchmarkError, match="解除"):
        fresh.delete_run(OWNER, pinned)
    fresh.set_pinned(OWNER, pinned, False)
    fresh.delete_run(OWNER, pinned)
    assert len(list(store.database.files.root.rglob("*.blob"))) == 1


def test_restart_reclaims_only_journaled_uncommitted_files(tmp_path):
    access = permissions(tmp_path)
    store = BenchmarkStore(access)
    run, _, key = completed(store)
    directory = store.database.files.root / run
    staged = "art_" + "f" * 32
    partial = directory / f"{staged}.blob"
    other = directory / "unrelated"
    with store.database.transaction(write=True) as db:
        db.execute("INSERT INTO benchmark_unlinks VALUES (?,?,1)", (staged, run))
    partial.write_bytes(b"incomplete")
    other.write_bytes(b"keep")
    assert store.database.retry_unlinks() == 0
    assert partial.exists()
    restarted = BenchmarkStore(access)
    restarted.interrupt_unfinished()
    assert restarted.expire_artifacts() == 1
    assert not partial.exists() and other.read_bytes() == b"keep"
    assert restarted.read_artifact(OWNER, key)[1] == b"<svg/>"


@pytest.mark.parametrize("protected", ["review", "baseline", "publication"])
def test_active_and_referenced_runs_are_protected(tmp_path, protected):
    store = BenchmarkStore(permissions(tmp_path))
    active, _ = one(store, key="busy")
    with pytest.raises(BenchmarkError, match="停止"):
        store.delete_run(OWNER, active)
    run, _, key = completed(store, settings=RunSettings(retention_days=0))
    meta, _ = store.read_artifact(OWNER, key)
    with store.database.transaction(write=True) as db:
        if protected == "review":
            db.execute("""INSERT INTO benchmark_reviews VALUES
                       ('r',?,?,?, ?,NULL,'1','{}',NULL,'','draft',1,0,0)""", (run,key,meta["sha256"],OWNER))
        elif protected == "baseline":
            db.execute("INSERT INTO benchmark_baselines VALUES ('b',?,'t','s',0)", (OWNER,))
            with pytest.raises(sqlite3.IntegrityError):
                db.execute("INSERT INTO benchmark_baseline_runs VALUES ('b',?,'wrong')", (run,))
            db.execute("INSERT INTO benchmark_baseline_runs VALUES ('b',?,?)", (run,OWNER))
        else:
            db.execute("""INSERT INTO benchmark_publications VALUES
                       ('p','edition',?,'s','1','1',NULL,NULL,'draft',0,NULL)""", (OWNER,))
            db.execute("INSERT INTO benchmark_publication_runs VALUES ('p',?)", (run,))
    assert store.expire_artifacts() == 0
    with pytest.raises(BenchmarkError, match="解除"):
        store.delete_run(OWNER, run)
    assert store.read_artifact(OWNER, key)[0] == meta

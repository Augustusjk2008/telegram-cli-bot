from __future__ import annotations

import hashlib
import json
import shutil
import stat
from dataclasses import FrozenInstanceError, replace
from zipfile import ZipFile

import pytest

from bot.benchmarks.bank import BankError, QuestionBank
from bot.benchmarks.bank.registry import ARCHIVES, LEGACY, OFFERED, ORBIT, ORBIT_PINS, PINS
from bot.benchmarks.contracts import QuestionInput


def test_manifest_identity_and_overlapping_anchors():
    bank = QuestionBank()
    q = bank.question("legacy-24@1.0", "dials-0")
    full = bank.question("legacy-96@1.0", "dials-0")
    assert q.suite_digest != full.suite_digest
    assert q.instance_digest == full.instance_digest
    assert q.original_grader.version == "1.0.0"
    assert q.grader.version == "2.0.0"
    assert q.original_grader.digest != q.grader.digest
    payload = json.loads(json.dumps(q.payload()))
    assert payload["suite_version"] == "1.0"
    assert payload["input_modalities"] == ["text", "image"]
    assert payload["requirements"] == ["native_image"]
    assert payload["instance_digest"] == q.instance_digest
    assert q.max_points == 100
    with pytest.raises(FrozenInstanceError):
        q.level = 1

    for change in (
        {"level": 2}, {"seed": 1}, {"generator_version": "3.0.0"}, {"reference_digest": "0" * 64},
        {"grader": q.original_grader}, {"prompt": replace(q.prompt, sha256="1" * 64)},
        {"attachments": ()}, {"tool_policy": "read_only"},
    ):
        other = replace(q, **change)
        assert other.instance_digest != q.instance_digest
        with pytest.raises(BankError):
            bank.inputs(other)


def test_quick_suite_shares_its_anchors_with_older_runs():
    bank = QuestionBank()
    anchors = [q for q in bank.suite("core@1.0") if q.original_grader]
    assert len(anchors) == 9
    for q in anchors:
        older = bank.question("legacy-96@1.0", q.question_id)
        assert q.instance_digest == older.instance_digest and q.suite_digest != older.suite_digest
        assert bank.grading(q) == replace(bank.grading(older), question=q)
    # A quick run is a part of the boards.
    quick, *boards, everything = ({q.question_id: q.instance_digest for q in bank.suite(name)} for name in OFFERED)
    assert [len(board) for board in boards] == [18, 17, 34, 14, 20, 9, 2, 5]
    # No question counts twice, and earlier results count on the boards as well.
    asked = {name: digest for board in boards for name, digest in board.items()}
    assert everything == asked and len(asked) == 119 and quick.items() <= asked.items()
    former = {q.question_id: q.instance_digest for name in ("full@1.1", "space-facts@1.0", "projects@1.0") for q in bank.suite(name)}
    # Only the long texts and the challenge are new since then.
    assert former == {q.question_id: q.instance_digest for q in bank.suite("all@1.0")}
    seven = {q.question_id: q.instance_digest for q in bank.suite("all@1.1")}
    assert set(seven) - set(former) == {f"tarn-{length}k-{program}" for length in (64, 200, 400) for program in range(3)}
    assert seven.items() <= asked.items() and set(asked) - set(seven) == {"kiln-1", "scales-1", "mosaic-0", "crossword-0", "news-0"}
    # Three questions became harder after a first trial. The other two are the same ones.
    first, second = ({q.question_id: q.instance_digest for q in bank.suite(name)} for name in ("summit@1.0", "summit@1.1"))
    assert first.items() & second.items() == {(name, first[name]) for name in ("mosaic-0", "news-0")}
    assert {q.question_id: q.instance_digest for q in bank.suite("all@1.2")} == seven | first
    # Only the projects need more than a model that reads images, and long texts one that they fit into.
    for suite_id in ORBIT_PINS:
        assert {r for q in bank.suite(suite_id) for r in q.requirements} - {"native_image"} == {
            *(["project_tools"] if suite_id in ("projects@1.0", "coding@1.0", "design@1.0", "all@1.0", "all@1.1", "all@1.2", "all@1.3") else []),
            *(["context_64k", "context_200k", "context_400k"] if suite_id in ("attention@1.0", "all@1.1", "all@1.2", "all@1.3") else [])}


def test_long_texts_have_the_same_questions_at_every_length_and_fit_into_a_message():
    bank = QuestionBank()
    for program in range(3):
        questions = [bank.question("attention@1.0", f"tarn-{length}k-{program}") for length in (64, 200, 400)]
        prompts = [bank.inputs(question).prompt for question in questions]
        assert [len(prompt) for prompt in prompts] == pytest.approx([178_000, 556_000, 1_040_000], rel=0.005)
        # Codex takes no longer one.
        assert len(prompts[-1]) <= 1_048_576 and all(map(str.isascii, prompts))
        assert len({bank.grading(question).reference for question in questions}) == 1
        assert len({prompt[prompt.index("QUESTIONS\n"):] for prompt in prompts}) == 1


def test_new_questions_leave_the_archives_of_older_ones_alone():
    """A host that has not restarted since an update would refuse an archive with files it does not know."""
    assert [len(ZipFile(ORBIT / f"{group}.zip").namelist()) for group in ("public", "grading")] == [105, 102]
    for folder in ARCHIVES.values():
        assert (ORBIT / folder / "public.zip").is_file() and (ORBIT / folder / "grading.zip").is_file()


def test_rejects_changed_orbit_data(tmp_path):
    root = tmp_path / "orbit"
    shutil.copytree(ORBIT, root)
    bank = QuestionBank(orbit=root)
    with ZipFile(ORBIT / "grading.zip") as original, ZipFile(root / "grading.zip", "w") as changed:
        for info in original.infolist():
            changed.writestr(info, original.read(info).replace(b"accept", b"ACCEPT", 1))
    with pytest.raises(BankError):
        bank.grading(bank.question("challenge@1.0", "machine-0"))
    bank.grading(bank.question("core@1.0", "registers-1"))
    (root / "core@1.0.json").write_bytes((ORBIT / "core@1.0.json").read_bytes() + b" ")
    with pytest.raises(BankError):
        QuestionBank(orbit=root)


def test_documents_and_permutations_are_distinct_from_instance_identity():
    bank = QuestionBank()
    questions = bank.suite("legacy-long@1.0")
    assert len({q.instance_digest for q in questions}) == 16
    assert len({q.problem_digest for q in questions}) == 15
    assert len({q.document_sha256 for q in questions}) == 2
    assert bank.inputs(questions[-1]).prompt.endswith("Do not run code or use any tool.")
    assert len(bank.inputs(questions[-1]).prompt.encode()) == 970137


def test_input_identity_includes_images_but_excludes_grading_wrappers():
    bank = QuestionBank()
    questions = [q for suite in PINS for q in bank.suite(suite)]
    assert len({q.input_digest for q in questions}) == 112
    assert len({q.problem_digest for q in questions}) == 111
    first, second = bank.question("legacy-24@1.0", "dials-0"), bank.question("legacy-24@1.0", "dials-1")
    assert first.prompt == second.prompt and first.input_digest != second.input_digest
    compact, full = (bank.question(suite, "exprlang-0") for suite in ("legacy-24@1.0", "legacy-96@1.0"))
    assert compact.input_digest == full.input_digest
    assert compact.instance_digest != full.instance_digest


def test_loader_is_portable_and_materializes_only_model_inputs(tmp_path, monkeypatch):
    root = tmp_path / "搬迁 题库"
    shutil.copytree(LEGACY, root)
    monkeypatch.chdir(tmp_path)
    bank = QuestionBank(root)
    for q in bank.suite("legacy-24@1.0"):
        output = tmp_path / q.question_id
        public = bank.inputs(q)
        public.write_to(output)
        assert public == QuestionBank().inputs(q)
        assets = (q.prompt, *q.attachments)
        assert {p.name for p in output.iterdir()} == {asset.name for asset in assets}
        for asset in assets:
            assert hashlib.sha256((output / asset.name).read_bytes()).hexdigest() == asset.sha256
        with pytest.raises(FileExistsError):
            public.write_to(output)
    assert "isolated_python" in bank.question("legacy-24@1.0", "exprlang-0").requirements
    assert set(bank.question("legacy-96@1.0", "ledger-0").requirements) == {"isolated_python", "isolated_workspace"}
    solid = bank.question("legacy-24@1.0", "solid_drawing-0")
    assert set(solid.requirements) == {"native_image", "isolated_workspace", "blender"}


def test_unknown_ids_and_unsafe_materialization_fail_closed(tmp_path):
    bank = QuestionBank()
    with pytest.raises(BankError):
        bank.suite("../legacy")
    with pytest.raises(BankError):
        bank.question("legacy-24@1.0", "ledger-0")
    with pytest.raises(BankError):
        bank.question("legacy-96@1.0", "../grading.zip")
    for name in ("../answer.txt", "C:\\answer", "cases.json"):
        with pytest.raises(ValueError):
            QuestionInput("test", ((name, b"data"),)).write_to(tmp_path / "inputs")
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("change", ["same_size", "symlink", "truncated", "duplicate"])
def test_rejects_changed_private_payloads_even_after_catalog_read(tmp_path, change):
    root = tmp_path / "bank"
    shutil.copytree(LEGACY, root)
    bank = QuestionBank(root)
    q = bank.question("legacy-24@1.0", "exprlang-0")
    path = root / "grading.zip"
    if change == "truncated":
        path.write_bytes(b"truncated")
    else:
        with ZipFile(LEGACY / path.name) as original, ZipFile(path, "w") as changed:
            for info in original.infolist():
                data = original.read(info)
                if info.filename == "exprlang-0/cases.json":
                    if change == "same_size":
                        data = data.replace(b"null", b"true", 1)
                    elif change == "symlink":
                        info.external_attr = stat.S_IFLNK << 16
                changed.writestr(info, data)
            if change == "duplicate":
                with pytest.warns(UserWarning, match="Duplicate"):
                    changed.writestr("exprlang-0/cases.json", b"[]")
    assert bank.inputs(q).attachments == ()
    with pytest.raises(BankError):
        bank.grading(q)

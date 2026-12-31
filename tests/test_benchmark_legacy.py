"""Legacy data is checked without the upstream project, font or model runners."""

from collections import Counter, defaultdict
import json
import shutil
from zipfile import ZipFile

import pytest

from scripts.benchmarks.freeze_legacy import FULL, SOURCES, freeze, sha
from scripts.benchmarks.verify_bank import LEGACY, verify


def questions(suite):
    return json.loads((LEGACY / f"legacy-{suite}@1.0.json").read_bytes())["questions"]


def test_frozen_suites_and_public_boundary():
    assert verify() == {
        "core@1.0": 12, "challenge@1.0": 27, "challenge@1.1": 41, "quick@1.0": 12, "full@1.0": 57,
        "quick@1.1": 12, "full@1.1": 60, "space-facts@1.0": 40, "projects@1.0": 5,
        "reasoning@1.0": 18, "coding@1.0": 17, "seeing@1.0": 34, "instructions@1.0": 14, "knowledge@1.0": 20, "design@1.0": 2,
        "attention@1.0": 9, "all@1.1": 114, "summit@1.0": 5, "all@1.2": 119, "summit@1.1": 5, "all@1.3": 119,
        "all@1.0": 105,
        "legacy-24@1.0": 24, "legacy-96@1.0": 96, "legacy-long@1.0": 16,
    }
    short = {q["question_id"]: q for q in questions(96)}
    assert len(short) == 96
    assert Counter(q["family"] for q in short.values()) == dict.fromkeys(
        "registers gridpaths schedule lines relevance exprlang ledger shapes tangle dials solid_text solid_drawing".split(), 8
    )
    compact = questions(24)
    assert {q["question_id"] for q in compact} == {
        f"{family}-{seed}" for family in "registers gridpaths lines exprlang shapes tangle dials solid_drawing".split()
        for seed in range(3)
    }
    for row in compact:
        full = short[row["question_id"]]
        for field in ("prompt", "attachments", "tool_policy"):
            assert row[field] == full[field]
        if row["family"] != "exprlang":
            assert row["reference"] == full["reference"]
    with ZipFile(LEGACY / "public.zip") as public:
        assert Counter(name.split("/")[1] for name in public.namelist()) == {
            "question.txt": 112, "image.png": 24, "drawing.png": 8,
        }


def test_authoring_vectors_and_unrounded_gauges():
    with ZipFile(LEGACY / "grading.zip") as grading:
        for q in questions(96):
            if "parameters" not in q:
                continue
            key = q["question_id"] + "/"
            params = json.loads(grading.read(key + q["parameters"]["name"]))
            if q["family"] == "dials":
                assert len(params) == 4
                assert "ANSWER: " + ", ".join(f"{val:.1f}" for val, _ in params) == grading.read(key + "standard_answer.txt").decode()
            elif q["family"] == "exprlang":
                assert len(params) == 78
                assert ["", None] in params
                if q["seed"] < 3:
                    ref = grading.read(key + "reference_solution.py")
                    assert b"```python\n\n" + ref + b"```" == grading.read(key + "standard_answer.txt")
            else:
                assert len(params) == 60
                for events, result in params:
                    assert len(events) == len(result["ok"])
                    assert all(type(x) is bool for x in result["ok"])


def test_longlog_replay_and_shared_documents():
    # Independent replay from frozen text. Resolve retroactive VOIDs before MERGEs.
    documents = defaultdict(set)
    queries = Counter()
    with ZipFile(LEGACY / "public.zip") as public, ZipFile(LEGACY / "grading.zip") as grading:
        for row in questions("long"):
            key = row["question_id"] + "/"
            _, log, query, _ = public.read(key + "question.txt").decode().split("\n\n")
            assert sha(log.encode()) == row["document_sha256"]
            documents[row["level"]].add(row["document_sha256"])
            assert ", ".join(row["bins"]) in query
            queries[row["level"], tuple(sorted(row["bins"]))] += 1
            entries = [line.split() for line in log.splitlines()]
            assert len(entries) == row["level"]
            void = {e[-1] for e in entries if e[1] == "VOID"}
            totals = Counter()
            for entry in entries:
                if entry[1] == "MOVE" and entry[-1] not in void:
                    totals[entry[3]] += int(entry[5])
                if entry[1] == "MERGE":
                    totals[entry[-1]] += totals.pop(entry[3], 0)
            expected = "ANSWER: " + ",".join(str(totals[b]) for b in row["bins"])
            assert grading.read(key + "standard_answer.txt").decode() == expected
    assert {level: len(ids) for level, ids in documents.items()} == {1500: 1, 24000: 1}
    assert {key for key, count in queries.items() if count > 1} == {(24000, ("D8", "Q4", "V9"))}


@pytest.mark.parametrize("change", ["manifest", "grader", "private_file", "prompt"])
def test_rejects_drift_on_a_relocated_copy(tmp_path, change):
    root = tmp_path / "题库 copy"
    shutil.copytree(LEGACY, root)
    if change == "manifest":
        (root / "legacy-24@1.0.json").write_bytes(b"{}")
    elif change == "grader":
        path = root / "graders.json"
        path.write_bytes(path.read_bytes().replace(b"0.0225", b"0.025"))
    elif change == "private_file":
        with ZipFile(root / "public.zip", "a") as bundle:
            bundle.writestr("results/private.jsonl", b"no")
    else:
        path = root / "public.zip"
        with ZipFile(path) as bundle:
            data = bundle.read("registers-0/question.txt")
        with ZipFile(path, "w") as bundle:
            bundle.writestr("registers-0/question.txt", b"x" + data[1:])
    with pytest.raises(ValueError):
        verify(root)


def test_unreviewed_source_cannot_be_imported(tmp_path):
    (tmp_path / SOURCES[FULL][0]).write_bytes(b"modified")
    with pytest.raises(ValueError, match="unrecognized"):
        freeze(tmp_path, tmp_path / "output")
    assert not (tmp_path / "output").exists()

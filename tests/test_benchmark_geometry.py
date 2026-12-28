from __future__ import annotations

import json
from zipfile import ZipFile

import pytest

from bot.benchmarks.bank import QuestionBank
from bot.benchmarks.bank.registry import LEGACY
from bot.benchmarks.graders import grade
from bot.benchmarks.graders.definitions import OBJ_LIMIT
from scripts.benchmarks.reference_mesh import reference_obj


@pytest.fixture(scope="module")
def part():
    bank = QuestionBank()
    return bank.grading(bank.question("legacy-24@1.0", "solid_drawing-0"))


def test_exported_mesh_fixtures_distinguish_missing_hole_even_at_high_iou():
    bank = QuestionBank()
    with ZipFile(LEGACY / "grading.zip") as bundle:
        for q in bank.suite("legacy-24@1.0"):
            if q.family != "solid_drawing":
                continue
            material = bank.grading(q)
            valid = grade(material, bundle.read(f"{q.question_id}/good.obj"))
            missing = grade(material, bundle.read(f"{q.question_id}/bad.obj"))
            assert valid.passed and valid.details["topology"]
            assert not missing.passed and missing.details["iou"] > 0.99
            assert missing.details["features"]["hole00"] < 0.93
            assert len(missing.details["features"]) == 8


def test_rejects_open_duplicate_inverted_and_disconnected_shells(part):
    good = reference_obj(json.loads(part.reference))
    head, last = good.rstrip().rsplit(b"\n", 1)
    flipped = b"f " + b" ".join(reversed(last.split()[1:]))
    extra = b"v 0 0 80\nv 1 0 80\nv 0 1 80\nv 0 0 81\n"
    tetrahedron = b"f -4 -2 -3\nf -4 -3 -1\nf -4 -1 -2\nf -3 -2 -1\n"
    for data, reason in (
        (head, "open_edge"),
        (good + last, "non_manifold_or_flipped_edge"),
        (head + b"\n" + flipped, "non_manifold_or_flipped_edge"),
        (good + extra + tetrahedron, "disconnected_shells"),
        (good + extra.replace(b"0 0 80", b"0 0 0") + tetrahedron, "non_manifold_vertex"),
    ):
        result = grade(part, data)
        assert result.details["reason"] == reason
        assert result.score == 0 and result.passed is False


def test_geometry_bounds_indices_and_never_reads_external_files(part):
    valid = reference_obj(json.loads(part.reference))
    header = b"mtllib ignored.mtl\no part\nvt 0 0\nvn 0 0 1\n"
    with_attributes = b"\n".join(
        b"f " + b" ".join(v + b"/1/1" for v in line.split()[1:]) if line.startswith(b"f ") else line
        for line in valid.splitlines()
    )
    assert grade(part, header + with_attributes).passed
    for invalid in (b"", b"v 0 0 0", b"\xff", b"z" * (OBJ_LIMIT + 1), b"v 0 1 1e9999\n" + valid,
                    valid + b"v 0 NaN 0", valid + b"f 0 1 2", valid + b"f -99999 2 3",
                    valid + b"f 1 2 3/1/1", valid + b"f 1 2", valid + b"f 1 2 2",
                    valid + b"f 1 2 3 999999", valid + b"l 1 2", valid + b"#" * 32769):
        assert grade(part, invalid).status == "format_error"


def test_circle_segment_instruction_applies_even_when_occupancy_matches(part):
    p = json.loads(part.reference)
    assert grade(part, reference_obj(p, hole_segments=64)).passed
    too_coarse = grade(part, reference_obj(p, hole_segments=60))
    assert too_coarse.details["rim_segments"]["hole00"] == 60
    assert too_coarse.details["features"]["hole00"] >= 0.93
    assert not too_coarse.passed


@pytest.mark.parametrize(("dimension", "amount", "feature"), [
    ("db", -1, "bore"), ("ph", -1, "pocket"), ("sd", -5, "slot"),
    ("sw", -2, "slot"), ("R", -1, "boss"), ("rh", -1, "hole11"),
])
def test_feature_dimensions_matter_independently_of_bounds(part, dimension, amount, feature):
    ref = json.loads(part.reference)
    wrong = reference_obj({**ref, dimension: ref[dimension] + amount})
    result = grade(part, wrong)
    assert result.status == "partial"
    assert result.details["bounds_error"] == 0
    assert result.details["features"][feature] < 0.93

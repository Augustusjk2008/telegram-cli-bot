"""Load only pinned Legacy manifests and individually verified ZIP members."""

from __future__ import annotations

import hashlib
import json
import stat
import zlib
from collections.abc import Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator
from zipfile import ZIP_DEFLATED, ZIP_STORED, BadZipFile, ZipFile

from ..contracts import Asset, Grader, GradingMaterial, Question, QuestionInput, digest
from ..graders.definitions import corrected_grader

LEGACY = Path(__file__).resolve().parents[2] / "data" / "benchmarks" / "legacy"
# A different freeze needs a new version, including for reference-only changes.
PINS = {
    "legacy-24@1.0": "697c1287c708a711e3165d5e1b7df009eb1241bc63f3986436ce564d2ce67fae",
    "legacy-96@1.0": "2f55b82bee979aabdd5617a709edcdb32b11bdf8ca9661c86cd520c8180b289d",
    "legacy-long@1.0": "80189cae19d3e886d9fd7d8498b1d4a284966720ae55a77dff13ed4edc725908",
}

_DIMENSIONS = {
    "registers": ("reasoning", "sequential"),
    "gridpaths": ("reasoning", "algorithms"),
    "schedule": ("reasoning", "optimization"),
    "lines": ("instructions", "writing"),
    "relevance": ("instructions", "data"),
    "exprlang": ("coding", "parsing"),
    "ledger": ("coding", "state"),
    "shapes": ("vision", "counting"),
    "tangle": ("vision", "tracing"),
    "dials": ("vision", "measurement"),
    "solid_text": ("spatial", "modeling"),
    "solid_drawing": ("spatial", "modeling", "vision"),
    "longlog": ("long_context", "state"),
}
_OUTPUTS = {
    "solid": "out.obj", "exprlang": "python_block", "ledger": "solution.py",
    "lines": "text", "relevance": "json",
}


class BankError(ValueError):
    """A requested question is unknown, or a packaged input failed verification."""


@dataclass(frozen=True)
class _Entry:
    definition: Question
    reference: Asset
    parameters: Asset | None


def _read_metadata(path: Path, pin: str | None = None) -> dict:
    try:
        with path.open("rb") as stream:
            data = stream.read(256 * 1024 + 1)
        if len(data) > 256 * 1024 or (pin and hashlib.sha256(data).hexdigest() != pin):
            raise BankError(f"changed immutable manifest: {path.name}")
        result = json.loads(data)
    except (OSError, json.JSONDecodeError, UnicodeError, RecursionError) as exc:
        raise BankError(f"invalid bank metadata: {path.name}") from exc
    if not isinstance(result, dict):
        raise BankError(f"invalid bank metadata: {path.name}")
    return result


def _definition(manifest: dict, row: dict, source: Grader) -> Question:
    family = row["family"]
    kind = "exprlang" if source.kind == "exprlang_windows" else source.kind
    requirements = []
    if row["attachments"]:
        requirements.append("native_image")
    if kind in ("exprlang", "ledger"):
        requirements.append("isolated_python")
    if row["tool_policy"] != "no_tools":
        requirements.append("isolated_workspace")
    if kind == "solid":
        requirements.append("blender")
    return Question(
        suite_id=manifest["suite_id"], suite_digest=PINS[manifest["suite_id"]],
        question_id=row["question_id"], family=family, generator_version=manifest["generator_version"],
        seed=row["seed"], level=row["level"], difficulty=None, dimensions=_DIMENSIONS[family],
        prompt=Asset(**row["prompt"]), attachments=tuple(Asset(**a) for a in row["attachments"]),
        output_type=_OUTPUTS.get(kind, "structured_text"), tool_policy=row["tool_policy"],
        requirements=tuple(requirements), grader=corrected_grader(kind), original_grader=source,
        reference_digest=digest([row["reference"]["sha256"], row.get("parameters", {}).get("sha256")]),
        document_sha256=row.get("document_sha256"), bins=tuple(row.get("bins", ())),
    )


class QuestionBank:
    """Load small metadata first. Check payload hashes when reading, or all at preflight."""

    def __init__(self, root: Path = LEGACY):
        self._root = root
        self._suites: dict[str, dict[str, _Entry]] = {}
        self._members: dict[str, dict[str, Asset]] = {"public": {}, "grading": {}}
        graders = _read_metadata(root / "graders.json")
        used = set()
        for suite_id, pin in PINS.items():
            manifest = _read_metadata(root / f"{suite_id}.json", pin)
            entries = self._suites[suite_id] = {}
            for row in manifest["questions"]:
                name, expected = row["grader"], row["grader_sha256"]
                try:
                    valid = digest(graders.get(name)) == expected
                except (ValueError, RecursionError):
                    valid = False
                if not valid:
                    raise BankError(f"changed grader: {name}")
                used.add(name)
                source = Grader(name, graders[name]["version"], expected)
                question = _definition(manifest, row, source)
                ref = Asset(**row["reference"])
                params = Asset(**row["parameters"]) if "parameters" in row else None
                entries[question.question_id] = _Entry(question, ref, params)
                for asset in (question.prompt, *question.attachments):
                    self._members["public"][f"{question.question_id}/{asset.name}"] = asset
                for asset in (ref, params, *(Asset(**f) for f in row.get("fixtures", ()))):
                    if asset:
                        self._members["grading"][f"{question.question_id}/{asset.name}"] = asset
        if used != set(graders):
            raise BankError("unreferenced grader")

    @property
    def suite_ids(self) -> tuple[str, ...]:
        return tuple(self._suites)

    def suite(self, suite_id: str) -> tuple[Question, ...]:
        if suite_id not in self._suites:
            raise BankError("unknown suite")
        return tuple(entry.definition for entry in self._suites[suite_id].values())

    def question(self, suite_id: str, question_id: str) -> Question:
        try:
            return self._suites[suite_id][question_id].definition
        except KeyError as exc:
            raise BankError("unknown suite or question") from exc

    def select(self, suite_id: str, question_ids: Sequence[str] | None = None) -> tuple[Question, ...]:
        """The questions of a run. Without IDs, the whole suite."""
        if question_ids is None:
            return self.suite(suite_id)
        questions = tuple(self.question(suite_id, name) for name in question_ids)
        if not questions or len(set(questions)) != len(questions):
            raise BankError("empty selection or repeated question")
        return questions

    def _entry(self, question: Question) -> _Entry:
        if self.question(question.suite_id, question.question_id) != question:
            raise BankError("question no longer matches the manifest")
        return self._suites[question.suite_id][question.question_id]

    @contextmanager
    def _open(self, group: str) -> Iterator[ZipFile]:
        path = self._root / f"{group}.zip"
        members = self._members[group]
        try:
            with path.open("rb") as stream:
                if stream.seek(0, 2) > 16 * 1024 * 1024:
                    raise BankError(f"oversized {group} bundle")
                with ZipFile(stream) as bundle:
                    if len(bundle.filelist) != len(members) or set(bundle.namelist()) != members.keys():
                        raise BankError(f"unexpected, missing or duplicate {group} member")
                    for info in bundle.infolist():
                        if (info.file_size != members[info.filename].size
                                or stat.S_IFMT(info.external_attr >> 16) not in (0, stat.S_IFREG)
                                or info.flag_bits & 1 or info.compress_type not in (ZIP_STORED, ZIP_DEFLATED)):
                            raise BankError(f"invalid {group} member")
                    yield bundle
        except (OSError, BadZipFile, zlib.error, UnicodeError, EOFError, NotImplementedError) as exc:
            raise BankError(f"unreadable {group} bundle") from exc

    def _read(self, bundle: ZipFile, group: str, key: str) -> bytes:
        asset = self._members[group][key]
        data = bundle.read(key)
        if len(data) != asset.size or hashlib.sha256(data).hexdigest() != asset.sha256:
            raise BankError(f"unexpected bytes for {key}")
        return data

    def verify(self) -> None:
        for group, members in self._members.items():
            with self._open(group) as bundle:
                for key in members:
                    self._read(bundle, group, key)

    def inputs(self, question: Question) -> QuestionInput:
        self._entry(question)
        with self._open("public") as bundle:
            def read(asset: Asset) -> bytes:
                return self._read(bundle, "public", f"{question.question_id}/{asset.name}")

            return QuestionInput(read(question.prompt).decode("utf-8"), tuple(
                (asset.name, read(asset)) for asset in question.attachments
            ))

    def grading(self, question: Question) -> GradingMaterial:
        entry = self._entry(question)
        prompt = self.inputs(question).prompt
        with self._open("grading") as bundle:
            def read(asset: Asset) -> bytes:
                return self._read(bundle, "grading", f"{question.question_id}/{asset.name}")

            return GradingMaterial(
                question, prompt, read(entry.reference), read(entry.parameters) if entry.parameters else None,
            )

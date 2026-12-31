"""Load only pinned manifests and individually verified ZIP members."""

from __future__ import annotations

import hashlib
import json
import stat
import zlib
from collections.abc import Sequence
from contextlib import contextmanager
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Iterator
from zipfile import ZIP_DEFLATED, ZIP_STORED, BadZipFile, ZipFile

from ..contracts import PROGRAM_ANSWER, Asset, Grader, GradingMaterial, Question, QuestionInput, digest
from ..graders.definitions import corrected_grader
from ..sandbox.project import FILE_TOOLS, PROJECT_TOOLS

_DATA = Path(__file__).resolve().parents[2] / "data" / "benchmarks"
LEGACY = _DATA / "legacy"
ORBIT = _DATA / "orbit"
# A different freeze needs a new version, including for reference-only changes.
ORBIT_PINS = {
    "core@1.0": "3b9c3ba8e86e805588b117c1c7484daa28740f954cd53f59330fe2b7d05af8bf",
    "challenge@1.0": "f544302c1111260b6166fea8f25922f7a84939027eadeaa6ec6129cd01e4f4ee",
    "challenge@1.1": "f1a6b6c1af7837c87c52d0ead947b095644c8df0f62fc693686714ac90aa67f3",
    "quick@1.0": "60696fb23d63e1db4ee4afde02abee7cb357b1aa800fb33535f965141aa8d665",
    "full@1.0": "9ec57c8a909237a74f61e4ef536db8c0c09ca97bebbc56c5edeb4453908ab712",
    "quick@1.1": "35ed2d2355e8d8634c99e8a2d4da4d85df83e1e65b1573c5ea6dbe6c15e41f26",
    "full@1.1": "883c580ebc4085cc86a99387ecb290cdee31e29e1a833ed99e3dcb47bac3e45f",
    "space-facts@1.0": "0a4cb0198353799ac0d6c4b62e757144599ffac1407075011a0d08adea8d4937",
    "projects@1.0": "28555d9088bc82ddd6ed0924af79efe53b33ec8ac9510807ac98491859fdcc71",
    "reasoning@1.0": "4682f811868e9c7ce3cf65123e43b43553cc6f4d2d0f61d4e62b8dd71c8d940b",
    "coding@1.0": "163403211298446d3758dfaafa5593d19b786e0c238419da3323b523a5cc73a5",
    "seeing@1.0": "b29e6c4d44d8230a64a43e026d6f1d8c788fc1bb435a549f05ac3d913277668a",
    "instructions@1.0": "c8151b2c1b5a7e935c06ff6250c3e5addb8977d67d44709bb63f8c8e1f8e81bd",
    "knowledge@1.0": "84b40781d0607ac01f3ee396ab0a4fa81e59fb7666a13c6c35eaf021fc643993",
    "attention@1.0": "b596bc663f6fa20fa63131cb91392dcbd1b3e84c1db278384fecfa43c9b136a8",
    "design@1.0": "7f2f2172a0e633cb35076f77cda1733524128d2e88210c2ef3156f971caf0c7f",
    "summit@1.0": "a497d5ce6e6037601d7791e7f1163d66cd947f563b8167c6914338f24ceee085",
    "summit@1.1": "e7245b606c1e4c267afd227ee16114a4f242c206c72e5e91dd8748128a075f3c",
    "all@1.0": "aef8c7382e9b1cf07526cad2884df9eb9f37768ffd21aca43914f0ae401d53fd",
    "all@1.1": "886425767c095501bb74f9341d36ce71582486d3eaca1f3053a7929c1857c37c",
    "all@1.2": "018fdb6911e64cb5f87d059ad16705e0c09f4f133a11080617019499df34188c",
    "all@1.3": "b4afdce4c1e169f767c13752ab0ea6517b019319ea1ffbbc8919fd170f6ff56f",
}
# A running host knows every file of an archive and refuses a changed one. New questions therefore come in archives of
# their own, in a folder below ORBIT, so that an update on disk disturbs no evaluation before the restart.
ARCHIVES = {"space-facts@1.0": "space-facts", "projects@1.0": "projects", "attention@1.0": "attention", "summit@1.0": "summit",
            "summit@1.1": "summit-1.1"}
# The very hard questions have longer than their manifests say, which are pinned and cannot change any more.
_SECONDS = {"summit@1.0": 3600, "summit@1.1": 3600}
# The boards of the ladder. Each has a suite of its own and is worth this much.
BOARDS = {
    "reasoning@1.0": 10_000, "coding@1.0": 10_000, "seeing@1.0": 10_000, "instructions@1.0": 10_000,
    "knowledge@1.0": 10_000, "attention@1.0": 10_000, "design@1.0": 5_000,
    "summit@1.1": 10_000,
}
# The page counts each very hard question in the area that it belongs to.
CHALLENGES = {
    "kiln": "reasoning", "scales": "coding", "mosaic": "seeing", "census": "instructions", "crossword": "instructions", "news": "knowledge",
}
# The questions of all boards together.
EVERYTHING = "all@1.3"
# What a new run can choose from. The others stay for older runs and as the source of questions.
OFFERED = ("quick@1.1", *BOARDS, EVERYTHING)
# The boards took their questions from these, or were fewer then. A run of them can still be resumed and enter the ladder.
_FORMER = ("full@1.1", "space-facts@1.0", "projects@1.0", "all@1.0", "all@1.1", "summit@1.0", "all@1.2")
RANKED = (*BOARDS, EVERYTHING, *_FORMER)
RESUMABLE = (*OFFERED, *_FORMER)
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
    "machine": ("reasoning", "induction"),
    "conflict": ("reasoning", "optimization"),
    "journal": ("reasoning", "state"),
    "folding": ("spatial", "vision"),
    "circuit": ("vision", "tracing", "state"),
    "wiring": ("reasoning", "state"),
    "revisions": ("instructions", "state"),
    "repair": ("coding", "debugging"),
    "evidence": ("reasoning", "evidence"),
    "exprvalue": ("coding", "parsing"),
    "views": ("spatial", "vision"),
    "threads": ("coding", "concurrency"),
    "mutants": ("coding", "testing"),
    "alias": ("coding", "state"),
    "policy": ("instructions", "rules"),
    "records": ("instructions", "data"),
    "rotor": ("reasoning", "algorithms"),
    "ricochet": ("reasoning", "optimization"),
    "towers": ("reasoning", "logic"),
    "matches": ("coding", "parsing"),
    "steps": ("coding", "algorithms"),
    "cipher": ("coding", "state"),
    "maze": ("vision", "tracing"),
    "gears": ("vision", "tracing", "state"),
    "differ": ("vision", "comparison"),
    "typeset": ("instructions", "writing"),
    "draft": ("reasoning", "optimization"),
    "twenty": ("reasoning", "logic"),
    "swaps": ("coding", "algorithms"),
    "vigil": ("instructions", "state"),
    "guests": ("reasoning", "optimization"),
    "flowshop": ("reasoning", "optimization"),
    "unlock": ("reasoning", "optimization"),
    "network": ("coding", "algorithms"),
    "strands": ("vision", "tracing"),
    "scribe": ("instructions", "state"),
    "part": ("spatial", "modeling", "vision"),
    "rebuild": ("spatial", "modeling", "vision"),
    "turn": ("spatial", "rotation", "vision"),
    "twins": ("spatial", "rotation", "vision"),
    "assembly": ("spatial", "construction"),
    "snake": ("spatial", "construction"),
    "shadow": ("spatial", "construction"),
    "links": ("spatial", "topology"),
    "slices": ("spatial", "topology"),
    "facts": ("knowledge", "recall"),
    "window": ("project", "debugging"),
    "wal": ("project", "concurrency"),
    "dunlin": ("project", "debugging"),
    "tarn": ("attention", "static_analysis"),
    "kiln": ("challenge", "optimization"),
    "scales": ("challenge", "algorithms"),
    "mosaic": ("challenge", "vision"),
    "census": ("challenge", "writing"),
    "crossword": ("challenge", "writing"),
    "news": ("challenge", "recall"),
    "landing": ("design", "web"),
    "pelican": ("design", "web"),
}
_OUTPUTS = {
    "solid": "out.obj", "exprlang": "python_block", "ledger": "solution.py",
    "lines": "text", "relevance": "json", "fields": "json_fields",
    **dict.fromkeys(("part", "cubes", "turn", "pieces", "chain", "outlines", "facts", "diagnostics", "kiln", "census", "crossword"), "json_answer"),
    "scales": PROGRAM_ANSWER, "project": "project", "page": "index.html",
}


class BankError(ValueError):
    """A requested question is unknown, or a packaged input failed verification."""


@dataclass(frozen=True)
class _Entry:
    definition: Question
    collection: str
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


def _definition(manifest: dict, row: dict, pin: str, source: Grader | None) -> Question:
    family = row["family"]
    kind = source.kind if source else row["grader"]
    kind = "exprlang" if kind == "exprlang_windows" else kind
    requirements = []
    if row["attachments"]:
        requirements.append("native_image")
    if kind in ("exprlang", "ledger"):
        requirements.append("isolated_python")
    if row["tool_policy"] in (PROJECT_TOOLS, FILE_TOOLS):
        requirements.append("project_tools")
    elif row["tool_policy"] != "no_tools":
        requirements.append("isolated_workspace")
    if kind == "solid":
        requirements.append("blender")
    if family == "tarn":
        requirements.append(f"context_{row['level']}k")
    return Question(
        suite_id=manifest["suite_id"], suite_digest=pin,
        question_id=row["question_id"], family=family, generator_version=manifest["generator_version"],
        seed=row["seed"], level=row["level"], difficulty=None, dimensions=_DIMENSIONS[family],
        prompt=Asset(**row["prompt"]), attachments=tuple(Asset(**a) for a in row["attachments"]),
        output_type=_OUTPUTS.get(kind, "structured_text"), tool_policy=row["tool_policy"],
        requirements=tuple(requirements), grader=corrected_grader(kind), original_grader=source,
        reference_digest=digest([row["reference"]["sha256"], row.get("parameters", {}).get("sha256")]),
        document_sha256=row.get("document_sha256"), bins=tuple(row.get("bins", ())),
        timeout_seconds=_SECONDS.get(manifest["suite_id"]) or row.get("timeout_seconds", 900), project=Asset(**row["project"]) if "project" in row else None,
        grading_mode="manual" if kind == "page" else "automatic",
    )


class QuestionBank:
    """Load small metadata first. Check payload hashes when reading, or all at preflight."""

    def __init__(self, root: Path = LEGACY, orbit: Path = ORBIT):
        self._roots = {"legacy": root, "orbit": orbit, **{name: orbit / name for name in ARCHIVES.values()}}
        # Shown in this order, although the Legacy questions are read first.
        self._suites: dict[str, dict[str, _Entry]] = {name: {} for name in (*ORBIT_PINS, *PINS)}
        # By suite, the older one that each question was taken from.
        self._sources: dict[str, dict[str, str]] = {name: {} for name in self._suites}
        self._members: dict[tuple[str, str], dict[str, Asset]] = {
            (collection, group): {} for collection in self._roots for group in ("public", "grading")
        }
        self._load_legacy(root)
        self._load_orbit(orbit)

    def _add(self, collection: str, suite_id: str, question: Question, row: dict) -> None:
        ref = Asset(**row["reference"])
        params = Asset(**row["parameters"]) if "parameters" in row else None
        self._suites[suite_id][question.question_id] = _Entry(question, collection, ref, params)
        for asset in (question.prompt, *question.attachments, question.project):
            if asset:
                self._members[collection, "public"][f"{question.question_id}/{asset.name}"] = asset
        for asset in (ref, params, *(Asset(**f) for f in row.get("fixtures", ()))):
            if asset:
                self._members[collection, "grading"][f"{question.question_id}/{asset.name}"] = asset

    def _load_orbit(self, root: Path) -> None:
        for suite_id, pin in ORBIT_PINS.items():
            manifest = _read_metadata(root / f"{suite_id}.json", pin)
            for row in manifest["questions"]:
                if "from" in row:
                    # An anchor of an older suite is the same question, so results stay comparable.
                    entry = self._suites[row["from"]][row["question_id"]]
                    self._sources[suite_id][row["question_id"]] = row["from"]
                    self._suites[suite_id][row["question_id"]] = replace(
                        entry, definition=replace(entry.definition, suite_id=suite_id, suite_digest=pin))
                else:
                    self._add(ARCHIVES.get(suite_id, "orbit"), suite_id, _definition(manifest, row, pin, None), row)

    def _load_legacy(self, root: Path) -> None:
        graders = _read_metadata(root / "graders.json")
        used = set()
        for suite_id, pin in PINS.items():
            manifest = _read_metadata(root / f"{suite_id}.json", pin)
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
                self._add("legacy", suite_id, _definition(manifest, row, pin, source), row)
        if used != set(graders):
            raise BankError("unreferenced grader")

    @property
    def suite_ids(self) -> tuple[str, ...]:
        return tuple(self._suites)

    def suite(self, suite_id: str) -> tuple[Question, ...]:
        if suite_id not in self._suites:
            raise BankError("unknown suite")
        return tuple(entry.definition for entry in self._suites[suite_id].values())

    def parts(self, suite_id: str) -> tuple[tuple[Question, ...], ...]:
        """The questions of a suite by the older one they came from, because those were asked together."""
        parts: dict[str, list[Question]] = {}
        for question in self.suite(suite_id):
            parts.setdefault(self._sources[suite_id].get(question.question_id, suite_id), []).append(question)
        return tuple(map(tuple, parts.values()))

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
    def _open(self, collection: str, group: str) -> Iterator[ZipFile]:
        path = self._roots[collection] / f"{group}.zip"
        members = self._members[collection, group]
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

    def _read(self, bundle: ZipFile, collection: str, group: str, key: str) -> bytes:
        asset = self._members[collection, group][key]
        data = bundle.read(key)
        if len(data) != asset.size or hashlib.sha256(data).hexdigest() != asset.sha256:
            raise BankError(f"unexpected bytes for {key}")
        return data

    def verify(self) -> None:
        for (collection, group), members in self._members.items():
            with self._open(collection, group) as bundle:
                for key in members:
                    self._read(bundle, collection, group, key)

    def inputs(self, question: Question) -> QuestionInput:
        collection = self._entry(question).collection
        with self._open(collection, "public") as bundle:
            def read(asset: Asset) -> bytes:
                return self._read(bundle, collection, "public", f"{question.question_id}/{asset.name}")

            return QuestionInput(read(question.prompt).decode("utf-8"), tuple(
                (asset.name, read(asset)) for asset in question.attachments
            ), read(question.project) if question.project else b"")

    def grading(self, question: Question) -> GradingMaterial:
        entry = self._entry(question)
        prompt = self.inputs(question).prompt
        with self._open(entry.collection, "grading") as bundle:
            def read(asset: Asset) -> bytes:
                return self._read(bundle, entry.collection, "grading", f"{question.question_id}/{asset.name}")

            return GradingMaterial(
                question, prompt, read(entry.reference), read(entry.parameters) if entry.parameters else None,
            )

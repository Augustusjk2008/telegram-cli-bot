"""Rebuild Legacy v1 from the two reviewed distributions, never from a results folder."""

from __future__ import annotations

import argparse
import ast
from contextlib import contextmanager
import hashlib
from importlib.util import module_from_spec, spec_from_file_location
import inspect
import io
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

# These are trust pins, not user-supplied hashes. Only the full archive's
# reviewed question authoring package is imported, never a runner or submission.
FULL = "codex-iq-check-2026-12-27"
COMPACT = "codex-iq-check-24-windows"
SOURCES = {
    FULL: ("codex-iq-check-2026-12-27.zip", "cdf4aea6af6c35d64436060d15792ee1f71f173cc5f2ef5aa927e802c06a3087"),
    COMPACT: ("codex-iq-check-24-windows-2026-12-28.zip", "83bf954df65e3e14026e55e729f75cff005b67ff23cdeb6aea26614cc2e376ab"),
}
COMPACT_FAMILIES = ("registers", "gridpaths", "lines", "exprlang", "shapes", "tangle", "dials", "solid_drawing")
SHORT = (*COMPACT_FAMILIES, "schedule", "relevance", "ledger", "solid_text")
IMAGES = {"shapes": "image.png", "tangle": "image.png", "dials": "image.png", "solid_drawing": "drawing.png"}
SOURCES_BY_GRADER = {
    "exact": ("last", "exact"),
    "lines": ("lines",),
    "relevance": ("_relevance",),
    "exprlang": ("exprlang", "run_hidden"),
    "ledger": ("ledger", "run_hidden"),
    "tangle": ("last", "tangle"),
    "dials": ("last", "dials"),
    "solid": ("part_fn", "slot", "part_grade"),
}


# These describe the historical rules, including their known shortcomings.
RULES = {
    "exact": "Last ANSWER line, case insensitive. Strip whitespace, stars, backticks and periods from response. All or nothing.",
    "lines": "Fraction of 13 mechanical checks. Ignore blank lines and tokenize with [A-Za-z']+. All required.",
    "relevance": "70% for the correct JSON data, 30% for the correct one-line object with ordered keys. Both required.",
    "exprlang": "Longest Python fenced block, evaluate(s). One minus zipped mismatches / case count. Pass on no mismatches.",
    "ledger": "solution.py, process(events). One minus zipped mismatches / case count. Pass on no mismatches.",
    "tangle": "Digit sequences in last ANSWER. Exact count, fraction of positions correct. All required.",
    "dials": "Four decimal readings in last ANSWER. Fraction within 0.0225 of full scale inclusive. All required.",
    "solid": "out.obj. 40% IoU, 40% fraction of seven features >= 0.93, 10% bounds error <= 0.01, 10% even edge counts. Pass requires IoU >= 0.96 and all other checks.",
}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode()


def pretty(value):
    return (json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + "\n").encode()


def open_source(directory, key):
    name, expected = SOURCES[key]
    with (directory / name).open("rb") as stream:
        data = stream.read(5 * 1024 * 1024)
    if sha(data) != expected:
        raise ValueError(f"{name}: unrecognized Legacy archive")
    return ZipFile(io.BytesIO(data))


@contextmanager
def authoring_package(full, compact):
    """Recover the non-exported test vectors and full precision gauge values."""
    from PIL import ImageFont

    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        for name in ("__init__.py", "tasks.py", "mesh.py"):
            (root / name).write_bytes(full.read(f"{FULL}/test-code/iqcheck/{name}"))
        # Keep the sibling import of .mesh local to this disposable package.
        module = "_orbit_legacy_v1"
        spec = spec_from_file_location(module, root / "__init__.py")
        package = module_from_spec(spec)
        sys.modules[module] = package
        try:
            spec = spec_from_file_location(f"{module}.tasks", root / "tasks.py")
            tasks = module_from_spec(spec)
            sys.modules[spec.name] = tasks
            spec.loader.exec_module(tasks)
            font = compact.read(f"{COMPACT}/test-code/iqcheck/DejaVuSans.ttf")
            tasks.font = lambda size: ImageFont.truetype(io.BytesIO(font), size)
            yield tasks
        finally:
            for name in (module, f"{module}.tasks", f"{module}.mesh"):
                sys.modules.pop(name, None)


def grader_definitions(archive, key):
    """Bind the exact source of the scoring closures and shared helpers."""
    base = f"{key}/test-code/iqcheck/"
    source = archive.read(base + "tasks.py")
    lines = source.splitlines(keepends=True)
    functions = {
        node.name: sha(b"".join(lines[node.lineno - 1:node.end_lineno]))
        for node in ast.parse(source).body if isinstance(node, ast.FunctionDef)
    }
    definitions = {}
    for name, helpers in SOURCES_BY_GRADER.items():
        sources = {f"tasks.py:{fn}": functions[fn] for fn in helpers}
        if name == "solid":
            sources["mesh.py"] = sha(archive.read(base + "mesh.py"))
        definitions[name] = {
            "version": "1.0.0", "sources": sources, "max_score": 1, "rule": RULES[name],
        }
    return definitions


def reference_name(family, compact):
    if family.startswith("solid_"):
        return "standard_answer.json"
    if family == "lines":
        return "example_valid_answer.txt"
    if family == "ledger":
        return "standard_solution.py"
    if family == "exprlang" and compact:
        return "reference_solution.py"
    return "standard_answer.txt"


def vectors(tasks, family, seed, prompt, reference):
    task = tasks.make(family, seed)
    ref = task.ref["solution.py"] if family == "ledger" else task.ref
    if task.prompt.encode() != prompt or ref.encode() != reference:
        raise ValueError(f"generator drift: {family}-{seed}")
    fields = inspect.getclosurevars(task.grade).nonlocals
    if family == "dials":
        return "readings.json", canonical(fields["vals"])
    return "cases.json", canonical(fields["cases"])


def freeze(directory: Path, output: Path):
    if output.exists():
        raise FileExistsError(f"Use a new destination: {output}")
    payloads = {"public": {}, "grading": {}}

    def store(group, qid, name, data):
        key = f"{qid}/{name}"
        if payloads[group].setdefault(key, data) != data:
            raise ValueError(f"mismatched archives: {key}")
        return {"name": name, "size": len(data), "sha256": sha(data)}

    def question(archive, key, family, level, seed):
        grader = "solid" if family.startswith("solid_") else family if family in RULES else "exact"
        qid = f"{family}-{level}-{seed}" if level else f"{family}-{seed}"
        prefix = f"{key}/questions/{qid}/"
        prompt = archive.read(prefix + "question.txt")
        ref_name = reference_name(family, key == COMPACT)
        ref = archive.read(prefix + ref_name)
        if key == COMPACT and family == "exprlang":
            grader = "exprlang_windows"
            # The full export wraps the same bytes in a Python Markdown fence.
            if b"```python\n\n" + ref + b"```" != payloads["grading"][f"{qid}/standard_answer.txt"]:
                raise ValueError(f"mismatched reference: {qid}")
        row = {
            "question_id": qid, "family": family, "level": level, "seed": seed,
            "tool_policy": {"solid": "professional_tools", "ledger": "isolated_workspace"}.get(grader, "no_tools"),
            "prompt": store("public", qid, "question.txt", prompt),
            "attachments": [], "reference": store("grading", qid, ref_name, ref),
            "grader": grader, "grader_sha256": sha(canonical(graders[grader])),
        }
        if name := IMAGES.get(family):
            row["attachments"].append(store("public", qid, name, archive.read(prefix + name)))
        if family in ("ledger", "exprlang", "dials"):
            if key == FULL:
                name, data = vectors(tasks, family, seed, prompt, ref)
            else:
                name = "readings.json" if family == "dials" else "cases.json"
                data = payloads["grading"][f"{qid}/{name}"]
            row["parameters"] = store("grading", qid, name, data)
        if level:
            _, document, query, _ = prompt.split(b"\n\n")
            row["document_sha256"] = sha(document)
            row["bins"] = query.split(b"bins ")[1].split(b"?")[0].decode().split(", ")
        if key == COMPACT and family == "solid_drawing":
            row["fixtures"] = [
                store("grading", qid, f"{kind}.obj", archive.read(f"{key}/test-code/reference/{qid}-{kind}.obj"))
                for kind in ("good", "bad")
            ]
        return row

    with (
        open_source(directory, FULL) as full,
        open_source(directory, COMPACT) as compact,
        authoring_package(full, compact) as tasks,
    ):
        graders = grader_definitions(full, FULL)
        win = grader_definitions(compact, COMPACT)
        # run_hidden differs on Windows. Keep both identities, never run either.
        for name in ("exact", "lines", "dials", "tangle", "solid"):
            if win[name] != graders[name]:
                raise ValueError(f"unexpected scoring change for {name}")
        graders["exprlang_windows"] = win["exprlang"]
        files = {"graders.json": pretty(graders)}
        suites = (
            ("legacy-96@1.0", FULL, SHORT, (None,), 8),
            ("legacy-long@1.0", FULL, ("longlog",), (1500, 24000), 8),
            ("legacy-24@1.0", COMPACT, COMPACT_FAMILIES, (None,), 3),
        )
        for suite, key, families, levels, count in suites:
            archive = compact if key == COMPACT else full
            name, digest = SOURCES[key]
            files[f"{suite}.json"] = pretty({
                "suite_id": suite, "generator_version": "1.0.0",
                "archive": name, "archive_sha256": digest,
                "questions": [
                    question(archive, key, family, level, seed)
                    for family in families for level in levels for seed in range(count)
                ],
            })

    output.mkdir(parents=True)
    for filename, content in files.items():
        (output / filename).write_bytes(content)
    for group, members in payloads.items():
        with ZipFile(output / f"{group}.zip", "x") as bundle:
            for key, data in sorted(members.items()):
                info = ZipInfo(key)  # fixed timestamp and OS independent attributes
                info.create_system = 3
                bundle.writestr(info, data, compress_type=ZIP_DEFLATED, compresslevel=9)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archives", type=Path, help="Directory containing the original distribution ZIPs")
    parser.add_argument("output", type=Path, help="New directory to create")
    args = parser.parse_args()
    freeze(args.archives, args.output)

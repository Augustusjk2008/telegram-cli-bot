"""Write bot/data/benchmarks/orbit from the generators.

    python -m scripts.benchmarks.orbit.build --output <new directory>
    python -m scripts.benchmarks.orbit.build --check      compare with the packaged data

A changed question needs a new suite version. The pins in bank/registry.py are the hashes printed here.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
from concurrent.futures import ProcessPoolExecutor
from importlib import import_module
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

GENERATOR = "1.0.0"
CHALLENGE = ("machine", "conflict", "journal", "folding", "circuit", "wiring", "revisions", "repair", "evidence")
# Anchors of the older 96 questions, chosen from the earlier runs: two that every model solved, the
# others at least once missed. Their results stay comparable with those runs.
ANCHORS = ("registers-1", "gridpaths-1", "lines-1", "lines-4", "shapes-2", "dials-0", "dials-1", "tangle-0", "tangle-2")
SUITES = {
    "core@1.0": [*ANCHORS, ("exprvalue", 0), ("exprvalue", 1), ("views", 0)],
    "challenge@1.0": [(family, seed) for family in CHALLENGE for seed in range(3)],
}


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def packed(value) -> bytes:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode()


def question(entry):
    family, seed = entry
    if family == "wiring":
        item = import_module("scripts.benchmarks.orbit.circuit").make_table(seed)
    else:
        item = import_module(f"scripts.benchmarks.orbit.{family}").make(seed)
    public = {"question.txt": item.prompt.encode()}
    grading = {"answer.json": packed({"fields": item.fields})}
    if item.image:
        public["image.png"] = item.image
    if item.source is not None:
        # What the picture shows, so that a check needs no eyes.
        grading["source.json"] = packed(item.source)
    return family, seed, public, grading


def build() -> dict[str, bytes]:
    payloads: dict[str, dict[str, bytes]] = {"public": {}, "grading": {}}
    rows = {}
    entries = [e for suite in SUITES.values() for e in suite if not isinstance(e, str)]
    with ProcessPoolExecutor(6) as pool:
        for family, seed, public, grading in pool.map(question, entries):
            name = f"{family}-{seed}"

            def store(group, files, key):
                data = files[key]
                payloads[group][f"{name}/{key}"] = data
                return {"name": key, "size": len(data), "sha256": sha(data)}

            rows[family, seed] = {
                "question_id": name, "family": family, "level": None, "seed": seed, "tool_policy": "no_tools",
                "prompt": store("public", public, "question.txt"),
                "attachments": [store("public", public, key) for key in public if key != "question.txt"],
                "reference": store("grading", grading, "answer.json"), "grader": "fields",
                **({"parameters": store("grading", grading, "source.json")} if "source.json" in grading else {}),
            }
    files = {}
    for group, members in payloads.items():
        out = io.BytesIO()
        with ZipFile(out, "w", ZIP_DEFLATED, compresslevel=9) as bundle:
            for key in sorted(members):
                info = ZipInfo(key, (1980, 1, 1, 0, 0, 0))
                info.compress_type, info.external_attr = ZIP_DEFLATED, 0o100644 << 16
                bundle.writestr(info, members[key])
        files[f"{group}.zip"] = out.getvalue()
    for suite_id, picked in SUITES.items():
        manifest = {"suite_id": suite_id, "generator_version": GENERATOR, "questions": [
            {"from": "legacy-96@1.0", "question_id": e} if isinstance(e, str) else rows[e] for e in picked]}
        files[f"{suite_id}.json"] = (json.dumps(manifest, indent=1) + "\n").encode()
    return files


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--output", type=Path)
    action.add_argument("--check", action="store_true")
    options = parser.parse_args()
    files = build()
    for name in SUITES:
        print(f'    "{name}": "{sha(files[f"{name}.json"])}",')
    if options.output:
        options.output.mkdir(parents=True)
        for name, data in files.items():
            (options.output / name).write_bytes(data)
        return
    from bot.benchmarks.bank.registry import ORBIT

    # The compressed bytes depend on zlib, the manifests on every single question.
    changed = [name for name in SUITES if (ORBIT / f"{name}.json").read_bytes() != files[f"{name}.json"]]
    if changed:
        raise SystemExit(f"differs from the packaged data: {', '.join(changed)}")


if __name__ == "__main__":
    main()

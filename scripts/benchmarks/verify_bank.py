"""Verify the frozen bank offline, optionally comparing to the reviewed ZIPs."""

from __future__ import annotations

import argparse
import json
from contextlib import ExitStack
from pathlib import Path

from bot.benchmarks.bank.registry import LEGACY, QuestionBank

from .freeze_legacy import COMPACT, FULL, SOURCES, grader_definitions, open_source, sha


def _compare_sources(root: Path, archives: Path, bank: QuestionBank) -> None:
    with ExitStack() as stack:
        originals = {key: stack.enter_context(open_source(archives, key)) for key in SOURCES}
        expected = grader_definitions(originals[FULL], FULL)
        expected["exprlang_windows"] = grader_definitions(originals[COMPACT], COMPACT)["exprlang"]
        if json.loads((root / "graders.json").read_bytes()) != expected:
            raise ValueError("original grader mismatch")
        for suite in bank.suite_ids:
            key = COMPACT if suite == "legacy-24@1.0" else FULL
            manifest = json.loads((root / f"{suite}.json").read_bytes())
            for row in manifest["questions"]:
                qid = row["question_id"]
                for record in (row["prompt"], *row["attachments"], row["reference"]):
                    path = f"{key}/questions/{qid}/{record['name']}"
                    if sha(originals[key].read(path)) != record["sha256"]:
                        raise ValueError(f"original mismatch: {path}")
                for record in row.get("fixtures", []):
                    path = f"{key}/test-code/reference/{qid}-{record['name']}"
                    if sha(originals[key].read(path)) != record["sha256"]:
                        raise ValueError(f"original mismatch: {path}")


def verify(root=LEGACY, archives=None):
    bank = QuestionBank(root)
    bank.verify()
    if archives is not None:
        _compare_sources(root, archives, bank)
    return {suite: len(bank.suite(suite)) for suite in bank.suite_ids}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archives", type=Path, help="Compare all original inputs and references")
    parser.add_argument("--root", type=Path, default=LEGACY)
    args = parser.parse_args()
    for suite_id, count in verify(args.root, args.archives).items():
        print(f"{suite_id}  {count} verified")

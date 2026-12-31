"""Write bot/data/benchmarks/orbit from the generators.

    python -m scripts.benchmarks.orbit.build --output <new directory>
    python -m scripts.benchmarks.orbit.build --check      compare with the packaged data

A changed question needs a new suite version. The pins in bank/registry.py are the hashes printed here.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from concurrent.futures import ProcessPoolExecutor
from importlib import import_module
from pathlib import Path
from random import Random

from bot.benchmarks.bank.registry import ARCHIVES, ORBIT

from .item import bundle
from .tarn import PROGRAMS, SIZES

GENERATOR = "1.0.0"
CHALLENGE = ("machine", "conflict", "journal", "folding", "circuit", "wiring", "revisions", "repair", "evidence")
# How many questions 1.1 adds to coding and to following instructions.
ADDED = {"threads": 3, "mutants": 2, "alias": 2, "policy": 4, "records": 3}
# The full suite by ability: families with their seeds. The first question of every older family stays for
# weaker models. Which model solved a question before must not decide about it: core@1.0 took questions that
# GPT had missed, which was unfair to GPT.
FULL = {
    "reasoning": {"registers": (0,), "gridpaths": (0,), "machine": (0, 3), "conflict": (0, 3), "journal": (0,),
                  "wiring": (0,), "evidence": (0,), "rotor": (0, 1), "ricochet": (0, 1), "towers": (0, 1)},
    "coding": {"exprvalue": (0,), "repair": (0,), "threads": (0, 3), "mutants": (0, 1), "alias": (0, 2),
               "matches": (0, 1), "steps": (0, 1), "cipher": (0,)},
    "seeing": {"shapes": (0,), "dials": (0,), "tangle": (0,), "views": (0,), "folding": (0,), "circuit": (0, 3),
               "maze": (0, 1), "gears": (0, 1), "differ": (0, 1)},
    "instructions": {"lines": (0, 1), "revisions": (0, 2, 3), "policy": (0, 3, 4), "records": (0, 3),
                     "typeset": (0, 1)},
}
# Questions that another model wrote, see guest.py. They are only in the full suite.
GUESTS = {"reasoning": ("draft", "twenty"), "coding": ("swaps",), "seeing": (), "instructions": ("vigil",)}

# 1.1 goes deeper, because one model had solved all but one of the harder questions. How large the new ones are
# was tried out with other seeds. Families with two harder questions keep only the larger one.
DEEPER = {
    "reasoning": (("ricochet", 2), ("guests", 0), ("flowshop", 0), ("unlock", 0)),
    "coding": (("network", 0), ("network", 1)),
    "seeing": (("maze", 2), ("differ", 2), ("strands", 0), ("strands", 1)),
    "instructions": (("scribe", 0), ("scribe", 1)),
}
DROPPED = {(family, 0) for family in ("rotor", "ricochet", "towers", "matches", "steps", "maze", "gears", "differ", "typeset")}

# The first advanced suite, from easy to hard inside every family: building and reading space, half of it without
# a picture, and facts from memory.
SPACE = {"part": 3, "rebuild": 2, "turn": 3, "twins": 2, "assembly": 3, "snake": 2, "shadow": 2, "links": 2, "slices": 1}
FACT_SHEETS = 20

# The second advanced suite: three projects to repair and two pages that are judged by eye. See projects/.
PROJECTS = ("window", "wal", "dunlin", "landing", "pelican")

# Long texts: the same programs at every length, all of the shortest one first.
ATTENTION = [("tarn", seed) for seed in range(PROGRAMS * len(SIZES))]


def taken(suite: str, *names: str) -> list[dict]:
    """Questions of an older suite. They stay the same questions, so results stay comparable."""
    return [{"from": suite, "question_id": name} for name in names]


def older(family: str, seed: int) -> str | None:
    """The older suite that has this question already."""
    if family in ("registers", "gridpaths", "lines", "shapes", "dials", "tangle"):
        return "legacy-96@1.0"
    if family in ("exprvalue", "views"):
        return "core@1.0"
    return "challenge@1.1" if seed < (3 if family in CHALLENGE else ADDED.get(family, 0)) else None


def entry(family: str, seed: int):
    suite = older(family, seed)
    return taken(suite, f"{family}-{seed}")[0] if suite else (family, seed)


def quick() -> list:
    """Three families of each ability, drawn by lot: one question that weaker models can solve, and two new ones."""
    lot = Random("orbit/quick/1.0")
    rows = []
    for families in FULL.values():
        new = lot.sample([f for f, seeds in families.items() if not older(f, seeds[-1])], 2)
        old = lot.choice([f for f, seeds in families.items() if older(f, seeds[0]) and f not in new])
        rows += [entry(f, lot.choice([seed for seed in seeds if (f == old) == bool(older(f, seed))]))
                 for f, seeds in families.items() if f == old or f in new]
    return rows


def kept(ability: str) -> list:
    """What 1.1 takes over from 1.0."""
    return [pair for pair in (*((family, seed) for family, seeds in FULL[ability].items() for seed in seeds),
                              *((name, 0) for name in GUESTS[ability])) if pair not in DROPPED]


def deeper_full() -> list:
    return [e for ability in FULL for e in (
        *taken("full@1.0", *(f"{family}-{seed}" for family, seed in kept(ability))), *DEEPER[ability])]


def deeper_quick() -> list:
    """By lot for each ability: an older question, a harder one and a deeper one."""
    lot = Random("orbit/quick/1.1")
    rows: list = []
    for ability in FULL:
        old = lot.choice([(family, seed) for family, seed in kept(ability) if older(family, seed)])
        hard = lot.choice([(family, seed) for family, seed in kept(ability) if not older(family, seed) and family != old[0]])
        rows += [*taken("full@1.0", *(f"{family}-{seed}" for family, seed in (old, hard))),
                 lot.choice([pair for pair in DEEPER[ability] if pair[0] != hard[0]])]
    return rows


def of_full(ability: str) -> list[dict]:
    return taken("full@1.1", *(f"{family}-{seed}" for family, seed in (*kept(ability), *DEEPER[ability])))


# One very hard question from each of five areas. Hardly any answer is perfect, so they count by their score. In the first
# version three of them were too easy.
SUMMIT = [(name, 0) for name in ("kiln", "scales", "mosaic", "census", "news")]


# One set for each board of the ladder. Except for attention and the challenge, every question is an older one, so earlier
# results count there as well.
BOARDS = {
    "reasoning@1.0": of_full("reasoning"),
    "coding@1.0": [*of_full("coding"), *taken("projects@1.0", "window-0", "wal-0", "dunlin-0")],
    "seeing@1.0": [*of_full("seeing"),
                   *taken("space-facts@1.0", *(f"{family}-{seed}" for family, count in SPACE.items() for seed in range(count)))],
    "instructions@1.0": of_full("instructions"),
    "knowledge@1.0": taken("space-facts@1.0", *(f"facts-{language}-{sheet}" for language in ("zh", "en") for sheet in range(FACT_SHEETS // 2))),
    "attention@1.0": ATTENTION,
    "design@1.0": taken("projects@1.0", "landing-0", "pelican-0"),
    "summit@1.1": [("kiln", 1), ("scales", 1), *taken("summit@1.0", "mosaic-0"), ("crossword", 0), *taken("summit@1.0", "news-0")],
}


def named(family: str, seed: int) -> str:
    if family == "facts":
        return f"facts-{('zh', 'en')[seed % 2]}-{seed // 2}"
    if family == "tarn":
        return f"tarn-{list(SIZES)[seed // PROGRAMS]}k-{seed % PROGRAMS}"
    return f"{family}-{seed}"


def together(*boards: str) -> list[dict]:
    """The questions of several boards, which a single run then puts a model on."""
    return [row for board in boards for row in taken(board, *(
        named(*entry) if isinstance(entry, tuple) else entry["question_id"] for entry in {**BOARDS, "summit@1.0": SUMMIT}[board]))]


SUITES = {
    "core@1.0": [
        *taken("legacy-96@1.0", "registers-1", "gridpaths-1", "lines-1", "lines-4", "shapes-2", "dials-0", "dials-1",
               "tangle-0", "tangle-2"),
        ("exprvalue", 0), ("exprvalue", 1), ("views", 0)],
    "challenge@1.0": [(family, seed) for family in CHALLENGE for seed in range(3)],
    "challenge@1.1": [*taken("challenge@1.0", *(f"{family}-{seed}" for family in CHALLENGE for seed in range(3))),
                      *((family, seed) for family, count in ADDED.items() for seed in range(count))],
    "quick@1.0": quick(),
    "full@1.0": [e for ability, families in FULL.items() for e in (
        *(entry(name, seed) for name, seeds in families.items() for seed in seeds),
        *((name, 0) for name in GUESTS[ability]))],
    "quick@1.1": deeper_quick(),
    "full@1.1": deeper_full(),
    "space-facts@1.0": [*((family, seed) for family, count in SPACE.items() for seed in range(count)),
                        # Every other sheet is Chinese, the rest are English.
                        *(("facts", seed) for first in (0, 1) for seed in range(first, FACT_SHEETS, 2))],
    "projects@1.0": [(name, 0) for name in PROJECTS],
    "summit@1.0": SUMMIT,
    **BOARDS,
    "all@1.0": together(*(board for board in list(BOARDS)[:7] if board != "attention@1.0")),
    "all@1.1": together(*list(BOARDS)[:7]),
    "all@1.2": together(*list(BOARDS)[:7], "summit@1.0"),
    "all@1.3": together(*BOARDS),
}


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def packed(value) -> bytes:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode()


def question(entry):
    family, seed = entry
    if family == "wiring":
        item = import_module("scripts.benchmarks.orbit.circuit").make_table(seed)
    elif any(family in names for names in GUESTS.values()):
        item = import_module("scripts.benchmarks.orbit.guest").make(family)
    elif family in PROJECTS:
        item = import_module("scripts.benchmarks.orbit.projects.questions").make(family)
    elif family == "scales":
        item = import_module("scripts.benchmarks.orbit.scales.question").make(seed)
    else:
        item = import_module(f"scripts.benchmarks.orbit.{family}").make(seed)
    public = {"question.txt": item.prompt.encode()}
    grading = {"answer.json": packed(item.reference or {"fields": item.fields})}
    if item.image:
        public["image.png"] = item.image
    if item.project:
        public["project.zip"] = item.project
    if item.checks:
        grading["checks.py"] = item.checks
    if item.source is not None:
        # What the picture shows, so that a check needs no eyes.
        grading["source.json"] = packed(item.source)
    return {"tool_policy": item.tool_policy, "grader": item.grader, "seconds": item.seconds, "level": item.level}, public, grading


def build() -> dict[str, bytes]:
    # By path of the archive.
    payloads: dict[str, dict[str, bytes]] = {}
    rows = {}
    entries = dict.fromkeys(e for suite in SUITES.values() for e in suite if isinstance(e, tuple))
    folders = {e: f"{ARCHIVES[suite]}/" for suite in ARCHIVES for e in SUITES[suite] if isinstance(e, tuple)}
    before = {e for name in ("core@1.0", "challenge@1.0", "challenge@1.1") for e in SUITES[name] if isinstance(e, tuple)}
    with ProcessPoolExecutor(6) as pool:
        for (family, seed), (task, public, grading) in zip(entries, pool.map(question, entries)):
            name = named(family, seed)

            def store(group, files, key):
                data = files[key]
                payloads.setdefault(f"{folders.get((family, seed), '')}{group}.zip", {})[f"{name}/{key}"] = data
                return {"name": key, "size": len(data), "sha256": sha(data)}

            # The harder questions need more time. The limit is not part of a question's identity.
            seconds = task["seconds"] or (None if (family, seed) in before or family == "facts" else 1800)
            rows[family, seed] = {
                "question_id": name, "family": family, "level": task["level"], "seed": seed, "tool_policy": task["tool_policy"],
                "prompt": store("public", public, "question.txt"),
                "attachments": [store("public", public, key) for key in public if key == "image.png"],
                "reference": store("grading", grading, "answer.json"), "grader": task["grader"],
                **({"timeout_seconds": seconds} if seconds else {}),
                **{"parameters": store("grading", grading, key) for key in grading if key != "answer.json"},
                **{"project": store("public", public, key) for key in public if key == "project.zip"},
            }
    files = {path: bundle(members, compress=True) for path, members in payloads.items()}
    for suite_id, picked in SUITES.items():
        manifest = {"suite_id": suite_id, "generator_version": GENERATOR, "questions": [
            rows[e] if isinstance(e, tuple) else e for e in picked]}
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
            (options.output / name).parent.mkdir(exist_ok=True)
            (options.output / name).write_bytes(data)
        return
    # The compressed bytes depend on zlib, the manifests on every single question.
    changed = [name for name in SUITES if (ORBIT / f"{name}.json").read_bytes() != files[f"{name}.json"]]
    if changed:
        raise SystemExit(f"differs from the packaged data: {', '.join(changed)}")


if __name__ == "__main__":
    main()

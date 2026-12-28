"""Reproduce historical grader defects on synthetic answers, without starting subprocesses."""

from __future__ import annotations

import argparse
import inspect
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from .freeze_legacy import COMPACT, FULL, authoring_package, open_source


def check(label, observed, expected):
    if observed != expected:
        raise ValueError(f"{label}: expected {expected!r}, observed {observed!r}")
    print(f"{label} -> {observed}")


def audit(archives):
    with (
        open_source(archives, FULL) as full,
        open_source(archives, COMPACT) as compact,
        authoring_package(full, compact) as tasks,
    ):
        # Replace the generator module's reference, leaving Python's subprocess module alone.
        fake = Mock()
        tasks.subprocess = SimpleNamespace(run=fake)
        for output in ("[]", "[1]", "[true, 2]", "[1.0, 2, 3]"):
            fake.return_value = SimpleNamespace(stdout="\n@@" + output)
            result = tasks.run_hidden("", "evaluate", [("a", 1), ("b", 2)])
            check(f"hidden cases expected [1, 2], received {output}", result[:2], (1.0, True))

        check("exact 12 with decimal 1.2", tasks.exact(12)("ANSWER: 1.2", None)[:2], (1.0, True))
        lines = tasks.make("lines", 0)
        check("lines with hyphens replacing spaces", lines.grade(lines.ref.replace(" ", "-"), None)[:2], (1.0, True))
        check("empty lines response", lines.grade("", None)[:2], (1 / 13, False))
        tangle = tasks.make("tangle", 0)
        check("tangle with negative labels", tangle.grade(tangle.ref.replace(",", ",-"), None)[:2], (1.0, True))
        dials = tasks.make("dials", 0)
        values = inspect.getclosurevars(dials.grade).nonlocals["vals"]
        for offset, passed in ((0.022, True), (0.024, False)):
            reply = "ANSWER: " + ", ".join(str(v + scale * offset) for v, scale in values)
            check(f"all readings offset by {offset * 40:.2f} ticks", dials.grade(reply, None)[1], passed)

        faces = tasks.np.array([(0, 1, 2), (0, 3, 1), (0, 2, 3), (1, 3, 2)])
        for label, extra in (("duplicate", faces), ("disconnected", faces + 4)):
            check(f"watertight accepts {label} tetrahedra",
                  tasks.mesh.watertight(tasks.np.concatenate([faces, extra])), True)
        faces[0] = faces[0, ::-1]
        check("watertight accepts flipped face", tasks.mesh.watertight(faces), True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archives", type=Path)
    audit(parser.parse_args().archives)

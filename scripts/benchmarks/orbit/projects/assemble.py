"""A project as the model gets it, and the key to its checks.

Each folder holds the correct program in ``project/``, what is wrong with the given one in ``faults.py``, the hidden
checks in ``checks.py`` and what they have to observe in ``expected.py``. These programs are our own, so they may run
on the host. What a model makes of them never does.
"""

from __future__ import annotations

import json
import tempfile
from collections.abc import Iterable, Mapping
from functools import lru_cache
from importlib import import_module
from pathlib import Path
from typing import Any

from bot.benchmarks.sandbox.runner import run

FOLDER = Path(__file__).parent
# Marks a file as benchmark data for those who collect training data. It would tell a model where it is.
_CANARY = "canary GUID"


def _module(name: str, part: str):
    return import_module(f"{__package__}.{name}.{part}")


@lru_cache(maxsize=None)
def _source(name: str) -> dict[str, str]:
    root = FOLDER / name / "project"
    files = {}
    for path in sorted(root.rglob("*")):
        if path.is_file() and "__pycache__" not in path.parts:
            lines = path.read_text("utf-8").splitlines(keepends=True)
            files[path.relative_to(root).as_posix()] = "".join(line for line in lines if _CANARY not in line)
    return files


def correct(name: str) -> dict[str, str]:
    return dict(_source(name))


def faulty(name: str, only: Iterable[str] | None = None) -> dict[str, str]:
    """The project with its faults, or with some of them."""
    files, faults = correct(name), _module(name, "faults").FAULTS
    for fault in faults if only is None else only:
        for path, right, wrong in faults[fault]:
            if files[path].count(right) != 1:
                raise ValueError(f"{name}: fault {fault} does not fit {path}")
            files[path] = files[path].replace(right, wrong)
    return files


def checks_source(name: str) -> str:
    return (FOLDER / name / "checks.py").read_text("utf-8")


def observe(name: str, files: Mapping[str, str], only: Iterable[str] | None = None) -> dict[str, dict]:
    """Run the checks on the host, for our own programs only."""
    wanted = None if only is None else set(only)
    plan = [{"id": check, "seconds": seconds} for check, _, seconds, _ in _module(name, "expected").CHECKS
            if wanted is None or check in wanted]
    with tempfile.TemporaryDirectory(prefix="orbit-project-") as folder:
        root = Path(folder, "project")
        for path, text in files.items():
            (root / path).parent.mkdir(parents=True, exist_ok=True)
            (root / path).write_text(text, "utf-8")
        source = Path(folder, "checks.py")
        source.write_text(checks_source(name), "utf-8")
        return run(source, root, plan)


@lru_cache(maxsize=None)
def expected(name: str) -> dict[str, Any]:
    """By check. JSON knows no tuples, and neither does an observation."""
    values = {check: value() if callable(value) else value for check, _, _, value in _module(name, "expected").CHECKS}
    return json.loads(json.dumps(values))


def failing(name: str, files: Mapping[str, str], only: Iterable[str] | None = None) -> dict[str, Any]:
    """The checks that do not observe what they should, with what they observe instead."""
    right = expected(name)
    return {check: outcome.get("value", outcome.get("error")) for check, outcome in observe(name, files, only).items()
            if "value" not in outcome or json.dumps(outcome["value"], sort_keys=True) != json.dumps(right[check], sort_keys=True)}


def key(name: str) -> dict[str, Any]:
    """The reference of the question. The correct program has to pass every check, and the given one must not."""
    if wrong := failing(name, correct(name)):
        raise ValueError(f"{name}: the correct program fails {wrong}")
    broken = failing(name, faulty(name))
    module, values = _module(name, "expected"), expected(name)
    checks = [{"id": check, "title": title, "seconds": seconds, "broken": check in broken, "expected": values[check]}
              for check, title, seconds, _ in module.CHECKS]
    if len({check["title"] for check in checks}) != len(checks) or not set(module.PROTECTED) <= set(correct(name)):
        raise ValueError(f"{name}: repeated title or unknown file")
    return {"checks": checks, "protected": list(module.PROTECTED)}

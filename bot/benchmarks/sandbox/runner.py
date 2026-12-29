"""Runs the hidden checks of a project, each in a process of its own, and hands out its files.

This file runs by itself on the standard library, inside a container that the model has never seen. A check returns
what it observed. The expected values stay with the host, so nothing in here can tell a right answer from a wrong one.
"""

from __future__ import annotations

import argparse
import io
import json
import os
import signal
import subprocess
import sys
import tarfile
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

_PARALLEL = 2
_MAX_VALUE = 4_000
_MAX_MEMORY = 1024 * 1024 * 1024
_MAX_FILE = 4 * 1024 * 1024
_MAX_EXPORT = 24 * 1024 * 1024
_SKIPPED = {"__pycache__", ".git", ".pytest_cache", ".mypy_cache"}


def observe(source: Path, project: Path, name: str) -> None:
    """The process of one check. Only the outcome reaches the real output, whatever the project prints."""
    result = os.dup(1)
    nowhere = os.open(os.devnull, os.O_RDWR)
    for stream in (0, 1, 2):
        os.dup2(nowhere, stream)
    try:
        import resource

        resource.setrlimit(resource.RLIMIT_AS, (_MAX_MEMORY, _MAX_MEMORY))
    except (ImportError, OSError, ValueError):
        pass
    sys.path.insert(0, str(project))
    space = {"__name__": "checks", "PROJECT": str(project)}
    try:
        exec(compile(source.read_text("utf-8"), "checks.py", "exec"), space)
        text = json.dumps({"value": space[name]()}, allow_nan=False)
        if len(text) > _MAX_VALUE:
            raise ValueError("the check returned too much")
    except BaseException as exc:  # Also what the project raises to end the program.
        text = json.dumps({"error": f"{type(exc).__name__}: {exc}"[:400]})
    data = text.encode("ascii")
    while data:
        data = data[os.write(result, data):]
    os._exit(0)  # Whatever threads the project has left behind.


def _check(source: Path, project: Path, user: int | None, name: str, seconds: float) -> dict:
    person = {} if user is None else {"user": user, "group": user, "extra_groups": []}
    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="check-", ignore_cleanup_errors=True) as folder:
        if user is not None:
            os.chmod(folder, 0o777)
        process = subprocess.Popen(
            [sys.executable, "-I", "-B", str(Path(__file__).resolve()), "observe", str(source), str(project), name],
            cwd=folder, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            env={**os.environ, "TMPDIR": folder, "HOME": folder}, start_new_session=True, **person,
        )
        try:
            output, _ = process.communicate(timeout=seconds)
        except subprocess.TimeoutExpired:
            output = b'{"error": "took too long"}'
        finally:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except (OSError, AttributeError):
                pass
            process.kill()
            process.wait()
    try:
        outcome = json.loads(output)
    except ValueError:
        outcome = {"error": f"ended without a result, exit code {process.returncode}"}
    return {**outcome, "seconds": round(time.monotonic() - started, 3)}


def run(source: Path, project: Path, plan: list[dict], user: int | None = None) -> dict[str, dict]:
    with ThreadPoolExecutor(_PARALLEL) as pool:
        outcomes = pool.map(lambda item: _check(source, project, user, item["id"], item["seconds"]), plan)
        return {item["id"]: outcome for item, outcome in zip(plan, outcomes)}


def export(project: Path, stream) -> None:
    """The files of the project as a tar. What is too large to be source code stays behind."""
    files = []
    for folder, names, found in os.walk(project):
        names[:] = [name for name in names if name not in _SKIPPED]
        for name in found:
            path = Path(folder, name)
            if path.is_file() and not path.is_symlink() and (size := path.stat().st_size) <= _MAX_FILE:
                files.append((size, path.relative_to(project).as_posix(), path))
    left = _MAX_EXPORT
    with tarfile.open(fileobj=stream, mode="w|", format=tarfile.PAX_FORMAT) as archive:
        for size, name, path in sorted(files):
            left -= size + 1024
            if left < 0:
                break
            try:
                data = path.read_bytes()
            except OSError:
                continue
            info = tarfile.TarInfo(name)
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))


def main() -> None:
    parser = argparse.ArgumentParser()
    modes = parser.add_subparsers(dest="mode", required=True)
    checks = modes.add_parser("run")
    checks.add_argument("source", type=Path)
    checks.add_argument("project", type=Path)
    checks.add_argument("--user", type=int)
    single = modes.add_parser("observe")
    single.add_argument("source", type=Path)
    single.add_argument("project", type=Path)
    single.add_argument("name")
    modes.add_parser("export").add_argument("project", type=Path)
    args = parser.parse_args()
    if args.mode == "observe":
        observe(args.source, args.project, args.name)
    elif args.mode == "export":
        export(args.project, sys.stdout.buffer)
    else:
        print(json.dumps(run(args.source, args.project, json.load(sys.stdin), args.user)))


if __name__ == "__main__":
    main()

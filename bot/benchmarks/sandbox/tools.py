"""The tools that a model gets for a project: an MCP server over stdin and stdout.

This file runs by itself on the standard library. In the container of a project the container is the boundary, and
what the model does runs as another user, so that it cannot end this server by accident.
On the host it offers no commands, and no path can leave the folder of the work.
"""

from __future__ import annotations

import argparse
import json
import os
import signal
import subprocess
import sys
import threading
import time
from collections import deque
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

_VERSIONS = ("2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25")
_MAX_SECONDS = 600
# What is shown of a long output, in bytes. The middle is the least useful part of it.
_HEAD, _TAIL = 8_000, 16_000
_MAX_CONTENT = 2_000_000
_MAX_READ = 40_000
_MAX_LISTED = 400
_SKIPPED = {"__pycache__", ".git"}

_PATH = {"type": "string", "description": "Path relative to the project folder"}
_FILE_TOOLS = (
    ("read_file", "Read a text file, or a range of its lines.", ["path"], {
        "path": _PATH,
        "start_line": {"type": "integer", "minimum": 1, "description": "First line, counted from 1 (default 1)"},
        "line_count": {"type": "integer", "minimum": 1, "maximum": 5000, "description": "Default 1000"},
    }),
    ("write_file", "Create a text file or replace its whole content. Missing folders are created.", ["path", "content"], {
        "path": _PATH, "content": {"type": "string"},
    }),
    ("edit_file", "Replace old_text by new_text in a file. old_text must match exactly and occur once, "
                  "unless replace_all is true.", ["path", "old_text", "new_text"], {
        "path": _PATH, "old_text": {"type": "string", "minLength": 1}, "new_text": {"type": "string"},
        "replace_all": {"type": "boolean"},
    }),
    ("list_files", "List the files below a folder with their sizes.", [], {"path": _PATH}),
)
_COMMAND_TOOL = (
    "run_command",
    "Run a command with bash in the project folder and return its output and exit code. "
    f"It ends after timeout_seconds (default 120, at most {_MAX_SECONDS}), together with everything it started. "
    "Long output is shortened in the middle.",
    ["command"], {
        "command": {"type": "string", "minLength": 1},
        "timeout_seconds": {"type": "integer", "minimum": 1, "maximum": _MAX_SECONDS},
    },
)
TOOL_NAMES = tuple(name for name, *_ in (_COMMAND_TOOL, *_FILE_TOOLS))


class ToolError(Exception):
    """What the model reads when a call cannot be done."""


class Tools:
    def __init__(self, root: Path, *, deadline: float, end: float | None = None, commands: bool = False,
                 user: int | None = None):
        self.root = root.resolve()
        # By the monotonic clock, which every process of a computer shares.
        self.deadline = deadline
        # When the call ends. Work after the deadline costs points.
        self.end = deadline if end is None else end
        self.commands = commands
        self.user = user
        self.definitions = ((_COMMAND_TOOL,) if commands else ()) + _FILE_TOOLS

    @contextmanager
    def _acting(self) -> Iterator[None]:
        """Read and write files as the user that runs the commands."""
        if self.user is None:
            yield
            return
        os.setegid(self.user)
        os.seteuid(self.user)
        try:
            yield
        finally:
            os.seteuid(0)
            os.setegid(0)

    def listing(self) -> list[dict]:
        return [{"name": name, "description": text, "inputSchema": {
            "type": "object", "properties": properties, "required": required, "additionalProperties": False,
        }} for name, text, required, properties in self.definitions]

    def call(self, name: object, arguments: object) -> str:
        definition = next((item for item in self.definitions if item[0] == name), None)
        if definition is None:
            raise ToolError(f"There is no tool {name!r}.")
        _, _, required, properties = definition
        arguments = {} if arguments is None else arguments
        if not isinstance(arguments, dict):
            raise ToolError("The arguments must be an object.")
        # Some models send every optional argument, as null when they do not need it.
        arguments = {key: value for key, value in arguments.items() if value is not None}
        if unknown := sorted(set(arguments) - set(properties)):
            raise ToolError(f"Unknown argument: {', '.join(unknown)}.")
        if missing := [key for key in required if key not in arguments]:
            raise ToolError(f"Missing argument: {', '.join(missing)}.")
        for key, value in arguments.items():
            _check(key, value, properties[key])
        if name == "run_command":
            return self.run_command(**arguments)
        with self._acting():
            return getattr(self, name)(**arguments)

    def _path(self, path: str) -> Path:
        target = Path(os.path.normpath(self.root / path))
        if not self.commands and not target.resolve().is_relative_to(self.root):
            raise ToolError("The path is outside the project folder.")
        return target

    def _text(self, path: str) -> str:
        target = self._path(path)
        if not target.is_file():
            raise ToolError(f"There is no file {path}.")
        return target.read_bytes().decode("utf-8", "replace")

    def _store(self, path: str, content: str) -> None:
        if len(content) > _MAX_CONTENT:
            raise ToolError(f"A file can have at most {_MAX_CONTENT:,} characters.")
        target = self._path(path)
        if target.is_dir():
            raise ToolError(f"{path} is a folder.")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content.encode("utf-8", "replace"))

    def read_file(self, path: str, start_line: int = 1, line_count: int = 1000) -> str:
        lines = self._text(path).splitlines(keepends=True)
        shown, size = [], 0
        for line in lines[start_line - 1:start_line - 1 + line_count]:
            size += len(line)
            if size > _MAX_READ and shown:
                break
            shown.append(line[:_MAX_READ])
        last = start_line - 1 + len(shown)
        text = "".join(shown)
        if start_line == 1 and last == len(lines):
            return text or "[the file is empty]"
        return f"{text}{'' if text.endswith(chr(10)) or not text else chr(10)}[lines {start_line}-{last} of {len(lines)}]"

    def write_file(self, path: str, content: str) -> str:
        self._store(path, content)
        return f"Wrote {path}: {len(content.splitlines())} lines, {len(content.encode('utf-8', 'replace'))} bytes."

    def edit_file(self, path: str, old_text: str, new_text: str, replace_all: bool = False) -> str:
        text = self._text(path)
        found = text.count(old_text)
        if not found:
            raise ToolError(f"old_text does not occur in {path}. It has to match exactly, including spaces and line breaks.")
        if found > 1 and not replace_all:
            raise ToolError(f"old_text occurs {found} times in {path}. Add more of its surroundings, or set replace_all.")
        self._store(path, text.replace(old_text, new_text))
        return f"Replaced {found} occurrence{'s' if found > 1 else ''} in {path}."

    def list_files(self, path: str = ".") -> str:
        top = self._path(path)
        if not top.is_dir():
            raise ToolError(f"There is no folder {path}.")
        shown, count = [], 0
        for folder, names, files in os.walk(top):
            names[:] = sorted(name for name in names if name not in _SKIPPED)
            for name in sorted(files):
                count += 1
                if count <= _MAX_LISTED:
                    file = Path(folder, name)
                    size = file.lstat().st_size
                    shown.append(f"{size:>9,}  {file.relative_to(top).as_posix()}")
        if count > _MAX_LISTED:
            shown.append(f"[{count - _MAX_LISTED} more files]")
        return "\n".join(shown) or "[the folder is empty]"

    def run_command(self, command: str, timeout_seconds: int = 120) -> str:
        started = time.monotonic()
        seconds = max(1.0, min(timeout_seconds, self.end - started))
        person = {} if self.user is None else {"user": self.user, "group": self.user, "extra_groups": []}
        try:
            process = subprocess.Popen(
                ["bash", "-c", command], cwd=self.root, stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True, **person,
            )
        except (OSError, ValueError) as exc:
            raise ToolError(f"The command could not be started: {exc}.") from exc
        output = _Output()
        reader = threading.Thread(target=output.read, args=(process.stdout,), daemon=True)
        reader.start()
        try:
            process.wait(seconds)
            # What it left in the background may still hold the output open.
            reader.join(0.5)
            end = f"exit code {process.returncode}"
        except subprocess.TimeoutExpired:
            end = f"stopped after {seconds:.0f} s"
        finally:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except (OSError, AttributeError):
                pass
            process.wait()
            reader.join(2)
        now = time.monotonic()
        left = (self.deadline - now) / 60
        time_left = (f"{max(0.0, left):.0f} min left for the project" if left >= 0 or self.end == self.deadline
                     else f"{-left:.0f} min over time, which costs points")
        notes = [end, f"{now - started:.1f} s", time_left]
        text = output.text()
        return f"{text}{'' if text.endswith(chr(10)) or not text else chr(10)}[{', '.join(notes)}]"


class _Output:
    """Only the beginning and the end of what a command prints, however much that is."""

    def __init__(self) -> None:
        self._head = b""
        self._tail: deque[bytes] = deque()
        self._kept = self._size = 0
        self._lock = threading.Lock()

    def read(self, stream) -> None:
        while chunk := stream.read1(65_536):
            with self._lock:
                self._size += len(chunk)
                room = _HEAD - len(self._head)
                self._head, chunk = self._head + chunk[:room], chunk[room:]
                if chunk:
                    self._tail.append(chunk)
                    self._kept += len(chunk)
                while self._tail and self._kept - len(self._tail[0]) >= _TAIL:
                    self._kept -= len(self._tail.popleft())

    def text(self) -> str:
        with self._lock:
            tail = b"".join(self._tail)[-_TAIL:]
            left = self._size - len(self._head) - len(tail)
            middle = f"\n[... {left:,} bytes left out ...]\n" if left else ""
            return self._head.decode("utf-8", "replace") + middle + tail.decode("utf-8", "replace")


def _check(key: str, value: object, rule: dict) -> None:
    kind = {"string": str, "integer": int, "boolean": bool}[rule["type"]]
    if type(value) is not kind:
        raise ToolError(f"{key} must be a value of type {rule['type']}.")
    if kind is int and not rule.get("minimum", value) <= value <= rule.get("maximum", value):
        raise ToolError(f"{key} must be between {rule['minimum']} and {rule.get('maximum', 'any number')}.")
    if kind is str and len(value) < rule.get("minLength", 0):
        raise ToolError(f"{key} must not be empty.")


def respond(tools: Tools, request: object) -> dict | None:
    if not isinstance(request, dict) or "id" not in request:
        return None  # A notification.
    answer: dict = {"jsonrpc": "2.0", "id": request["id"]}
    method = request.get("method")
    params = request.get("params") if isinstance(request.get("params"), dict) else {}
    if method == "initialize":
        wanted = params.get("protocolVersion")
        answer["result"] = {
            "protocolVersion": wanted if wanted in _VERSIONS else _VERSIONS[-1],
            "capabilities": {"tools": {}}, "serverInfo": {"name": "project", "version": "1"},
        }
    elif method == "ping":
        answer["result"] = {}
    elif method == "tools/list":
        answer["result"] = {"tools": tools.listing()}
    elif method == "tools/call":
        try:
            text, failed = tools.call(params.get("name"), params.get("arguments")), False
        except ToolError as exc:
            text, failed = str(exc), True
        except (OSError, ValueError, MemoryError, RecursionError) as exc:
            text, failed = f"{type(exc).__name__}: {exc}"[:500], True
        answer["result"] = {"content": [{"type": "text", "text": text}], "isError": failed}
    else:
        answer["error"] = {"code": -32601, "message": "Unknown method"}
    return answer


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("--seconds", type=float, required=True, help="time for the project")
    parser.add_argument("--longest", type=float, help="when the call ends, if later than that")
    parser.add_argument("--ready", type=Path, required=True, help="written once a CLI has asked for the tools")
    parser.add_argument("--commands", action="store_true", help="offer run_command, inside a container only")
    parser.add_argument("--user", type=int, help="who runs the commands and owns the files")
    args = parser.parse_args()
    sys.stdin.reconfigure(encoding="utf-8", errors="replace")
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    # A CLI that starts the server again gets no more time.
    known = args.ready.read_text("ascii") if args.ready.is_file() else ""
    deadline = float(known) if known else time.monotonic() + args.seconds
    end = deadline + max(0.0, (args.longest or 0.0) - args.seconds)
    tools = Tools(args.root, deadline=deadline, end=end, commands=args.commands, user=args.user)
    for line in sys.stdin:
        if not line.strip():
            continue
        try:
            request = json.loads(line)
            answer = respond(tools, request)
            if request.get("method") == "tools/list":
                args.ready.write_text(str(deadline), "ascii")
        except (ValueError, RecursionError, AttributeError):
            answer = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Invalid JSON"}}
        if answer is not None:
            # Plain ASCII, so that no terminal or locale between here and the CLI can change it.
            print(json.dumps(answer), flush=True)


if __name__ == "__main__":
    main()

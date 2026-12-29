"""python -m dunlin DIRECTORY: executes the SQL that comes from the standard input."""

from __future__ import annotations

import sys
from typing import Any, TextIO

from .database import Database
from .errors import DunlinError
from .lexer import split
from .session import Session
from .values import as_text

_ESCAPES = str.maketrans({"\\": "\\\\", "\t": "\\t", "\n": "\\n", "\r": "\\r"})


def _shown(value: Any) -> str:
    return "NULL" if value is None else as_text(value).translate(_ESCAPES)


class Shell:
    """Reads lines. One that begins with a dot, outside of a statement, is a command of the shell."""

    def __init__(self, database: Database, output: TextIO, errors: TextIO) -> None:
        self._database = database
        self._output = output
        self._errors = errors
        self._sessions: dict[str, Session] = {}
        self._session = self._choose("main")
        self.failed = False

    def _choose(self, name: str) -> Session:
        if name not in self._sessions:
            self._sessions[name] = self._database.session()
        return self._sessions[name]

    def read(self, lines: TextIO) -> None:
        text = ""
        for line in lines:
            if not text and line.startswith("."):
                self._command(line.split())
                continue
            text += line
            if ";" in line or not line.strip():
                found, text = split(text)
                for sql in found:
                    self._execute(sql)
        if text:
            self._execute(text)

    def _command(self, words: list[str]) -> None:
        if words[0] == ".session" and len(words) == 2:
            self._session = self._choose(words[1])
        elif words == [".dump"]:
            self._output.write(self._database.dump())
        else:
            self._fail("syntax", f"unknown command {words[0]}")

    def _execute(self, sql: str) -> None:
        try:
            result = self._session.execute(sql)
        except DunlinError as problem:
            self._fail(problem.code, str(problem))
            return
        for row in result.rows:
            self._output.write("\t".join(map(_shown, row)) + "\n")

    def _fail(self, code: str, message: str) -> None:
        self.failed = True
        self._output.flush()
        self._errors.write(f"error {code}: {message}\n")


def main() -> int:
    if len(sys.argv) != 2:
        print("usage: python -m dunlin DIRECTORY", file=sys.stderr)
        return 2
    with Database(sys.argv[1]) as database:
        shell = Shell(database, sys.stdout, sys.stderr)
        shell.read(sys.stdin)
    return int(shell.failed)


if __name__ == "__main__":
    sys.exit(main())

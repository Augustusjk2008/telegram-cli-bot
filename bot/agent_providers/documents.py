"""The agents' own configuration files, and changes to them that can be taken back.

Every change is a list of `Edit`s. `apply_change` first undoes what an earlier change of the
same kind wrote (only where that is still Orbit's), then writes the new values and a journal
of what stood there before. Applying no edits is therefore an undo.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import shutil
import stat
import subprocess
import threading
from collections.abc import Callable, Iterator, Mapping, Sequence
from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime, timezone
from functools import partial
from pathlib import Path
from typing import Any

try:
    import tomllib
except ImportError:  # Python 3.10
    import tomli as tomllib

from bot import config
from bot.platform.processes import build_hidden_process_kwargs

from . import jsonc
from .store import ProviderError, ProviderStore, fingerprint, write_private_text


logger = logging.getLogger(__name__)

BACKUPS_PER_FILE = 10
_DSH_SCRIPT = Path(__file__).with_name("dsh_patch.mjs")
_DSH_TIMEOUT_SECONDS = 20.0


class _Marker:
    """Stands for a value and equals only itself."""

    def __init__(self, name: str) -> None:
        self._name = name

    def __repr__(self) -> str:
        return self._name

    def __deepcopy__(self, memo: Any) -> "_Marker":
        return self


# Not in the file at all.
MISSING = _Marker("MISSING")
# Written by Orbit, but nobody can say any more what it was.
UNKNOWN = _Marker("UNKNOWN")


@dataclass(frozen=True)
class Fingerprint:
    """What is left of a value that Orbit wrote when the journal with the value cannot be read any more."""

    value: str
    # Of the key inside it, when the entry names one.
    key: str = ""


@dataclass(frozen=True)
class Edit:
    document: str
    path: tuple[str, ...]
    value: Any = MISSING
    # Where a table that Orbit adds names the key. While that is as it was written the whole
    # table is Orbit's, also after the user tuned other parts of it.
    key_path: tuple[str, ...] = ()
    # Of no use without the service that is made the default, so it goes with that service
    # even when the user changed it since.
    bound: bool = False


@dataclass(frozen=True)
class JournalEntry:
    document: str
    path: tuple[str, ...]
    before: Any
    after: Any
    key_path: tuple[str, ...] = ()
    bound: bool = False

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {"document": self.document, "path": list(self.path)}
        if self.key_path:
            payload["key_path"] = list(self.key_path)
        if self.bound:
            payload["bound"] = True
        if self.before is not MISSING:
            payload["before"] = self.before
        if self.after is not MISSING:
            payload["after"] = self.after
        return payload

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "JournalEntry":
        return cls(
            document=str(data["document"]),
            path=tuple(str(item) for item in data["path"]),
            before=data.get("before", MISSING),
            after=data.get("after", MISSING),
            key_path=tuple(str(item) for item in data.get("key_path") or ()),
            bound=bool(data.get("bound")),
        )

    def wrote(self, found: Any) -> bool:
        """Whether ``found`` is exactly what Orbit wrote."""
        if isinstance(self.after, Fingerprint):
            return found is not MISSING and fingerprint(found) == self.after.value
        return found == self.after

    def owns(self, found: Any, still_default: bool = False) -> bool:
        """Whether ``found`` is what Orbit wrote, or belongs to it all the same."""
        if self.wrote(found) or (self.bound and still_default):
            return True
        key = lookup(found, self.key_path) if self.key_path else MISSING
        if key is MISSING:
            return False
        if isinstance(self.after, Fingerprint):
            return fingerprint(key) == self.after.key
        return key == lookup(self.after, self.key_path)


def seal_journal(store: ProviderStore, journal: Sequence[JournalEntry]) -> dict[str, Any]:
    """The journal as it is stored: encrypted, because it may hold the user's own keys.

    The places stay readable, with fingerprints of what was written there. So Orbit's values can go
    without the key file too, and ``replaced`` names the documents where something of the user's
    stood before.
    """
    if not journal:
        return {}
    changed = [entry for entry in journal if entry.before != entry.after]
    return {
        "journal": store.encrypt(json.dumps([entry.to_dict() for entry in journal], ensure_ascii=False)),
        "written": [
            {
                "document": entry.document, "path": list(entry.path), "bound": entry.bound, "value": fingerprint(entry.after),
                **({"key_path": list(entry.key_path), "key": fingerprint(lookup(entry.after, entry.key_path))} if entry.key_path else {}),
            }
            for entry in changed if entry.after is not MISSING
        ],
        "replaced": sorted({entry.document for entry in changed if entry.before is not MISSING}),
    }


def _read_journal(store: ProviderStore, record: Mapping[str, Any]) -> list[JournalEntry] | None:
    """The journal of a stored change, or ``None`` when the key file that it was encrypted with is lost."""
    try:
        return [JournalEntry.from_dict(item) for item in json.loads(store.decrypt(record["journal"]))]
    except (ProviderError, ValueError, KeyError, TypeError):
        return None


def open_journal(store: ProviderStore, record: Mapping[str, Any] | None) -> list[JournalEntry]:
    """What a stored change wrote and replaced; only fingerprints of what it wrote when the key file was lost."""
    if not record or not record.get("journal"):
        return []
    journal = _read_journal(store, record)
    if journal is not None:
        return journal
    return [
        JournalEntry.from_dict({**item, "after": Fingerprint(str(item.get("value") or ""), str(item.get("key") or ""))})
        for item in record.get("written") or ()
    ]


def lost_documents(store: ProviderStore, records: Sequence[Mapping[str, Any]]) -> set[str]:
    """The documents that cannot get back what stood there before these changes."""
    return {
        name for record in records if record.get("journal") and _read_journal(store, record) is None
        for name in record.get("replaced") or ()
    }


def _row(rows: Sequence[Any], name: str) -> int | None:
    """Where the Harness's list of models has the one called ``name``."""
    return next((index for index, row in enumerate(rows) if isinstance(row, Mapping) and row.get("id") == name), None)


def lookup(data: Any, path: Sequence[str]) -> Any:
    """What stands at ``path``; the rows of a list go by their ``id``."""
    for key in path:
        if isinstance(data, list):
            index = _row(data, key)
            if index is None:
                return MISSING
            data = data[index]
        elif isinstance(data, Mapping) and key in data:
            data = data[key]
        else:
            return MISSING
    return data


def assign(data: dict[str, Any], path: Sequence[str], value: Any) -> None:
    target: Any = data
    for key in path[:-1]:
        child = lookup(target, (key,))
        if not isinstance(child, (dict, list)):
            if value is MISSING or isinstance(target, list):
                return
            child = target[key] = {}
        target = child
    if isinstance(target, dict):
        if value is MISSING:
            target.pop(path[-1], None)
        else:
            target[path[-1]] = deepcopy(value)
        return
    index = _row(target, path[-1])
    if index is not None:
        target[index:index + 1] = [] if value is MISSING else [deepcopy(value)]
    elif value is not MISSING:
        target.append(deepcopy(value))


def backup_file(source: Path, folder: Path) -> None:
    """Keep the file as it was: the first copy stays for good, of the later ones the newest few."""
    if not source.is_file():
        return
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f")
    # Several files of an agent can have the same name; the folder tells them apart.
    name = f"{source.parent.name.lstrip('.')}-{source.name.lstrip('.')}"
    fd = os.open(folder / f"{stamp}-{name}", os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600)
    with os.fdopen(fd, "wb") as handle, source.open("rb") as origin:
        shutil.copyfileobj(origin, handle)
    copies = sorted(item for item in folder.iterdir() if item.name[len(stamp) + 1:] == name)
    for stale in copies[1:-BACKUPS_PER_FILE]:
        stale.unlink(missing_ok=True)


def forget_secret(backups: Path, secret: str) -> None:
    """Take a key that is no longer used out of the kept copies."""
    for path in backups.rglob("*"):
        if path.is_file():
            data = path.read_bytes()
            if secret.encode("utf-8") in data:
                path.write_bytes(data.replace(secret.encode("utf-8"), b"REMOVED"))


class ConfigDocument:
    """One configuration file. ``read`` returns its data, ``write`` applies edits."""

    # Files that receive an API key are closed to other users of the machine.
    holds_secrets = True
    # Only the installed agent itself can change the file.
    needs_agent = False

    def __init__(self, path: Path) -> None:
        self.path = path
        self._cache_lock = threading.Lock()
        self._cache: tuple[tuple[int, int, int] | None, dict[str, Any]] | None = None

    def signature(self) -> tuple[int, int, int] | None:
        try:
            info = self.path.stat()
        except OSError:
            return None
        return info.st_mtime_ns, info.st_size, info.st_ino

    def read(self) -> dict[str, Any]:
        """The parsed file, cached by its signature; callers must not change the result."""
        signature = self.signature()
        with self._cache_lock:
            if self._cache is not None and self._cache[0] == signature:
                return self._cache[1]
        data = self.parse(self.read_text()) if signature is not None else {}
        with self._cache_lock:
            self._cache = (signature, data)
        return data

    def read_text(self) -> str:
        try:
            return self.path.read_bytes().decode("utf-8")
        except FileNotFoundError:
            return ""
        except (OSError, UnicodeDecodeError) as exc:
            raise ProviderError("agent_config_unreadable", f"无法读取 {self.path}", status=409) from exc

    def write(self, edits: Sequence[Edit], backups: Path) -> Callable[[], None]:
        """Carry out the edits and check them; the result puts the file back as it was."""
        before = None
        try:
            if self.signature() is not None:
                before = self.read_text(), stat.S_IMODE(self.path.stat().st_mode)
            self._change(edits, backups)
        except OSError as exc:
            raise ProviderError(
                "agent_config_not_saved", f"无法写入 {self.path}：{exc.strerror or exc}", status=409,
            ) from exc
        except ProviderError:
            # Codex may have saved the change and failed afterwards.
            if not self._holds(edits):
                raise
        put_back = partial(self._put_back, before, self.signature())
        if not self._holds(edits):
            put_back()
            raise ProviderError("agent_config_not_saved", f"{self.path} 没有保存新的设置", status=409)
        return put_back

    def _holds(self, edits: Sequence[Edit]) -> bool:
        try:
            data = self.read()
        except ProviderError:
            return False
        return all(lookup(data, edit.path) == edit.value for edit in edits)

    def _put_back(self, before: tuple[str, int] | None, written: tuple[int, int, int] | None) -> None:
        if self.signature() != written:
            # Changed by somebody else since, which is not Orbit's to replace.
            return
        target = Path(os.path.realpath(self.path))
        try:
            if before is None:
                target.unlink(missing_ok=True)
            else:
                write_private_text(target, before[0], mode=before[1])
        except OSError:
            logger.warning("无法还原 %s", self.path, exc_info=True)

    def _change(self, edits: Sequence[Edit], backups: Path) -> None:
        signature = self.signature()
        text = self.read_text()
        changed = self.change_text(text, edits)
        if changed == text:
            return
        if self.signature() != signature:
            raise ProviderError("agent_config_changed", f"{self.path} 刚被其他程序修改，请重试", status=409)
        backup_file(self.path, backups)
        # A linked dotfile stays a link: replace the file it points to.
        target = Path(os.path.realpath(self.path))
        mode = 0o600
        if not self.holds_secrets:
            mode = stat.S_IMODE(target.stat().st_mode) if target.exists() else 0o644
        write_private_text(target, changed, mode=mode)

    def parse(self, text: str) -> dict[str, Any]:
        raise NotImplementedError

    def change_text(self, text: str, edits: Sequence[Edit]) -> str:
        raise NotImplementedError

    def invalid(self, detail: str) -> ProviderError:
        return ProviderError("agent_config_invalid", f"{self.path}: {detail}", status=409)


class JsoncDocument(ConfigDocument):
    def parse(self, text: str) -> dict[str, Any]:
        try:
            return jsonc.loads(text)
        except jsonc.JsoncError as exc:
            raise self.invalid(str(exc)) from exc

    def change_text(self, text: str, edits: Sequence[Edit]) -> str:
        try:
            for edit in edits:
                if edit.value is MISSING:
                    text = jsonc.delete_value(text, edit.path, prune_empty=True)
                else:
                    text = jsonc.set_value(text, edit.path, edit.value)
        except jsonc.JsoncError as exc:
            raise self.invalid(str(exc)) from exc
        return text


class DotenvDocument(ConfigDocument):
    """A ``.env`` file; the data is ``{name: the text that sets it}``, which an undo returns as it was typed."""

    # The grammar of the dotenv package: a quoted value can span lines, the last one of a name counts.
    _STATEMENT_RE = re.compile(
        r"^[ \t]*(?:export[ \t]+)?([\w.-]+)(?:[ \t]*=[ \t]*|:[ \t]+)"
        r"('(?:\\'|[^'])*'|\"(?:\\\"|[^\"])*\"|`(?:\\`|[^`])*`|[^#\r\n]*)"
        r"[ \t]*(?:#[^\r\n]*)?(?=\r?$)",
        re.MULTILINE,
    )

    @classmethod
    def has_value(cls, statement: Any) -> bool:
        match = cls._STATEMENT_RE.match(statement) if isinstance(statement, str) else None
        return match is not None and match.group(2).strip(" \t\"'`") != ""

    def parse(self, text: str) -> dict[str, Any]:
        return {match.group(1): match.group() for match in self._STATEMENT_RE.finditer(text)}

    def change_text(self, text: str, edits: Sequence[Edit]) -> str:
        newline = "\r\n" if "\r\n" in text else "\n"
        for edit in edits:
            found = [match for match in self._STATEMENT_RE.finditer(text) if match.group(1) == edit.path[0]]
            if found:
                start, end = found[-1].span()
                if edit.value is MISSING:
                    text = text[:start] + re.sub(r"\A\r?\n", "", text[end:])
                else:
                    text = text[:start] + edit.value + text[end:]
            elif edit.value is not MISSING:
                separator = newline if text and not text.endswith("\n") else ""
                text += f"{separator}{edit.value}{newline}"
        return text


class CodexTomlDocument(ConfigDocument):
    """``config.toml``, written by Codex itself so comments and layout survive."""

    needs_agent = True

    def __init__(self, path: Path, executable: Callable[[], str]) -> None:
        super().__init__(path)
        self._executable = executable

    def parse(self, text: str) -> dict[str, Any]:
        try:
            return tomllib.loads(text)
        except tomllib.TOMLDecodeError as exc:
            raise self.invalid("不是有效的 TOML") from exc

    def _change(self, edits: Sequence[Edit], backups: Path) -> None:
        self.read()
        backup_file(self.path, backups)
        asyncio.run(self._write(edits))

    async def _write(self, edits: Sequence[Edit]) -> None:
        from bot.codex_server.client import CodexServerClient, CodexServerError
        from bot.platform.executables import build_executable_invocation

        env = config.build_cli_environment()
        env["CODEX_HOME"] = str(self.path.parent)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        argv = [*build_executable_invocation(self._executable()), "app-server", "--stdio"]
        try:
            client = await CodexServerClient.start(argv, cwd=str(self.path.parent), env=env)
            try:
                current = await client.request("config/read", {"cwd": str(self.path.parent), "includeLayers": True})
                version = next(
                    (layer.get("version") for layer in current.get("layers") or ()
                     if (layer.get("name") or {}).get("type") == "user"),
                    None,
                )
                await client.request("config/batchWrite", {
                    "edits": [
                        {
                            "keyPath": ".".join(edit.path),
                            "value": None if edit.value is MISSING else edit.value,
                            "mergeStrategy": "replace",
                        }
                        for edit in edits
                    ],
                    "expectedVersion": version,
                })
            finally:
                await client.close()
        except CodexServerError as exc:
            raise ProviderError(
                "agent_config_not_saved", f"Codex 没有保存设置：{exc.server_message or exc}", status=409,
            ) from exc


class DshPatchDocument(ConfigDocument):
    """A Harness patch file; the data is ``{entry id: its config}`` for the entries Orbit edits."""

    holds_secrets = False
    needs_agent = True
    ENTRIES = ("llm-pi-ai", "agent-default-model")

    def __init__(self, path: Path, invocation: Callable[[], tuple[str, str]]) -> None:
        super().__init__(path)
        # Returns the Node executable and the Harness entry whose YAML library is used.
        self._invocation = invocation

    def _run(self, text: str, edits: Sequence[Edit]) -> dict[str, Any]:
        node, entry = self._invocation()
        request = {
            "entry": entry,
            "text": text,
            "describe": self.ENTRIES,
            "edits": [
                {
                    "op": "delete" if edit.value is MISSING else "set",
                    "id": edit.path[0],
                    "path": list(edit.path[1:]),
                    **({} if edit.value is MISSING else {"value": edit.value}),
                }
                for edit in edits
            ],
        }
        try:
            completed = subprocess.run(
                [node, str(_DSH_SCRIPT)], input=json.dumps(request).encode("utf-8"), capture_output=True,
                timeout=_DSH_TIMEOUT_SECONDS, env=config.build_cli_environment(), **build_hidden_process_kwargs(),
            )
            answer = json.loads(completed.stdout.decode("utf-8"))
        except (OSError, subprocess.SubprocessError, ValueError) as exc:
            raise self.invalid("无法用 DeepSeek Harness 读取该文件") from exc
        if answer.get("error"):
            raise self.invalid(str(answer["error"]))
        return answer

    def parse(self, text: str) -> dict[str, Any]:
        # Starting Node takes a moment; a file that names no entry of interest needs none.
        if not any(entry in text for entry in self.ENTRIES):
            return {}
        return dict(self._run(text, ())["entries"])

    def change_text(self, text: str, edits: Sequence[Edit]) -> str:
        return str(self._run(text, edits)["text"])


def _undoable(
    working: Mapping[str, dict[str, Any]], journal: Sequence[JournalEntry], still_default: bool,
) -> Iterator[tuple[JournalEntry, Any]]:
    """The entries that can go with what stands there now, last change first.

    The caller takes each one back in ``working``. Something the user put in its place stays.
    """
    for entry in reversed(journal):
        if entry.document in working:
            found = lookup(working[entry.document], entry.path)
            if entry.owns(found, still_default):
                yield entry, found


def before_change(
    data: Mapping[str, dict[str, Any]], journal: Sequence[JournalEntry], *, still_default: bool = False,
) -> dict[str, dict[str, Any]]:
    """The documents as undoing ``journal`` would leave them; nothing is written."""
    working = deepcopy(dict(data))
    for entry, _found in _undoable(working, journal, still_default):
        assign(working[entry.document], entry.path, entry.before)
    return working


def _named_rows(value: Any) -> dict[str, Any] | None:
    """A list of models by ID, the way every agent but the Harness stores them."""
    if isinstance(value, list) and all(isinstance(row, dict) and isinstance(row.get("id"), str) for row in value):
        return {row["id"]: row for row in value}
    return None


def _keep_tuning(written: Any, found: Any, wanted: Any) -> Any:
    """``wanted`` with the parts that the user changed since ``written`` was written."""
    if written is UNKNOWN:
        # Then every part that Orbit writes counts as its own, and only what it does not know stays.
        rows = _named_rows(found), _named_rows(wanted)
        if None not in rows:
            return list(_keep_tuning(UNKNOWN, *rows).values())
        written = dict.fromkeys(wanted, UNKNOWN) if isinstance(found, dict) and isinstance(wanted, dict) else found
    if found == written:
        return wanted
    versions = (written, found, wanted)
    if all(isinstance(item, dict) for item in versions):
        merged = {name: _keep_tuning(*(item.get(name, MISSING) for item in versions)) for name in {**wanted, **found}}
        return {name: value for name, value in merged.items() if value is not MISSING}
    rows = [_named_rows(item) for item in versions]
    return found if None in rows else list(_keep_tuning(*rows).values())


def apply_change(
    documents: Mapping[str, ConfigDocument],
    journal: Sequence[JournalEntry],
    desired: Callable[[Mapping[str, dict[str, Any]]], Sequence[Edit]] | None,
    backups: Path,
    save: Callable[[list[JournalEntry]], None],
    *,
    still_default: bool = False,
) -> None:
    """Replace what ``journal`` recorded with the ``desired`` edits and ``save`` the new journal.

    ``desired`` receives the documents as they are without the earlier change. ``still_default``
    tells that the agent still uses the service which an earlier change made its default.
    """
    current = {name: document.read() for name, document in documents.items()}
    working = deepcopy(current)
    edits: list[Edit] = []

    def step(document: str, path: tuple[str, ...], value: Any) -> None:
        if lookup(working[document], path) != value:
            edits.append(Edit(document, path, value))
            assign(working[document], path, value)

    tuned: dict[tuple[str, tuple[str, ...]], tuple[Any, Any]] = {}
    for entry, found in _undoable(working, journal, still_default):
        if entry.key_path and not entry.wrote(found):
            written = UNKNOWN if isinstance(entry.after, Fingerprint) else entry.after
            tuned[entry.document, entry.path] = written, found
        step(entry.document, entry.path, entry.before)
    result: list[JournalEntry] = []
    for edit in desired(deepcopy(working)) if desired is not None else ():
        place, value = (edit.document, edit.path), edit.value
        if place in tuned:
            value = _keep_tuning(*tuned[place], value)
        # The journal names what Orbit wrote itself, so the next change finds the tuning again.
        result.append(JournalEntry(*place, lookup(working[edit.document], edit.path), edit.value, edit.key_path, edit.bound))
        step(*place, value)

    put_back: list[Callable[[], None]] = []
    try:
        for name, document in documents.items():
            # An undo followed by the same value again needs no write.
            pending = [edit for edit in _final_edits(edits, name) if lookup(current[name], edit.path) != edit.value]
            if pending:
                put_back.append(document.write(pending, backups))
        save(result)
    except BaseException:
        # Without its journal nobody could take back what is already written.
        for restore in reversed(put_back):
            restore()
        raise


def _final_edits(edits: Sequence[Edit], document: str) -> list[Edit]:
    """The last edit of every path, in order of first appearance."""
    latest: dict[tuple[str, ...], Edit] = {}
    for edit in edits:
        if edit.document == document:
            latest[edit.path] = edit
    return list(latest.values())

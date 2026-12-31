"""How Antigravity answers without tools of its own, and what one of its calls leaves in the user's home.

Its CLI has no switch for its tools. A custom agent has only those that it names, so every call gets
a definition of one in its own folder.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sqlite3
from collections.abc import Iterable
from contextlib import closing, suppress
from pathlib import Path
from typing import TYPE_CHECKING, Any

from bot.cli_params import antigravity_model_effort
from bot.platform.executables import build_executable_invocation

from ..errors import BenchmarkError
from ..sandbox.project import SERVER, TOOL_SECONDS, ToolServer
from ..sandbox.tools import TOOL_NAMES

if TYPE_CHECKING:
    from ..targets import Target

AGENT = "orbit-benchmark"
# Every agent has them. They see only the background tasks and servers of the agent itself, and here are none.
IDLE_TOOLS = frozenset({"manage_task", "list_resources"})
_PROMPT = "Answer the user's request."
# The message that goes with a long text, which stands in the instructions of the agent.
LONG_MESSAGE = "Answer the question in your instructions."
# An agent that names no server gets those of the user. This one is never started.
_NO_SERVER = {"name": "none", "command": "none", "disabled": True}
# How a turn ends whose model reached its own output limit, after four tries.
OUTPUT_LIMIT = "exceeded the output token limit"
_CONVERSATION = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")


def agent_home() -> Path:
    return Path.home() / ".gemini"


def _read_table(path: Path) -> dict[str, Any]:
    try:
        table = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, RecursionError):
        return {}
    return table if isinstance(table, dict) else {}


def hook_names() -> tuple[str, ...]:
    """The user's own hooks, which could add messages to a question."""
    folder = agent_home() / "config"
    files = (folder / "hooks.json", *sorted(folder.glob("plugins/*/hooks.json")))
    return tuple(sorted({name for path in files for name in _read_table(path)}))


def split_model(slug: str) -> tuple[str, str | None]:
    """``gemini-4-neon-high`` is the model ``gemini-4-neon`` at the depth ``high``."""
    effort = antigravity_model_effort(slug)
    return (slug[:-len(effort) - 1], effort) if effort else (slug, None)


def catalog(slugs: Iterable[str]) -> dict[str, Any]:
    """The models that an account can use with their depths, and what the CLI uses when nothing is chosen."""
    slugs = list(slugs)
    models: dict[str, list[str]] = {}
    for name, effort in map(split_model, slugs):
        models.setdefault(name, []).extend([effort] if effort else [])
    # The settings hold the name for people, such as "Gemini 4 Neon (High)".
    chosen = _plain(str(_read_table(agent_home() / "antigravity-cli" / "settings.json").get("model") or ""))
    usual = next((slug for slug in slugs if _plain(slug) == chosen), slugs[0] if slugs else "")
    return {"models": models, "default": split_model(usual)}


def _plain(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def choose(model: str | None, effort: str | None, listed: dict[str, Any]) -> tuple[str | None, str | None]:
    """The model and depth of a launch. What was left open follows the CLI."""
    usual_model, usual_effort = listed.get("default") or ("", None)
    name, depth = split_model(model) if model else (usual_model, None)
    efforts = listed.get("models", {}).get(name) or ()
    # Its two protocols would each choose another depth, so there always is one if the model has any.
    depth = depth or effort or (usual_effort if name == usual_model else None) or next(iter(efforts), None)
    return name or None, depth


def define_agent(target: Target, root: Path, server: ToolServer | None = None, text: str = "") -> list[str]:
    """Write the agent into the folder of the call. Returns the arguments that select it.

    Antigravity cuts every message after 192,000 bytes and tells only the model. Instructions go whole, so a long
    ``text`` has its place there.
    """
    folder = root / "work" / ".agents"
    (folder / "agents").mkdir(parents=True, exist_ok=True)
    standardized = target.profile == "standardized"
    servers = _NO_SERVER if server is None else {
        "name": SERVER, "command": server.command, "args": list(server.arguments), "timeoutSeconds": TOOL_SECONDS,
        # Otherwise the model would have to look up each tool first.
        "tools": {name: {"eager": True} for name in TOOL_NAMES},
    }
    # JSON values are valid YAML.
    head = "".join(f"{key}: {json.dumps(value, ensure_ascii=False)}\n" for key, value in {
        "name": AGENT, "description": _PROMPT, "mainAgent": True, "subagent": False, "tools": [],
        "mcpServers": [servers], "excludeDefaultComponents": standardized,
    }.items())
    (folder / "agents" / f"{AGENT}.md").write_text(f"---\n{head}---\n{_PROMPT}\n" + (f"\n{text}\n" if text else ""), encoding="utf-8")
    if standardized and target.disabled_rows:
        hooks = {name: {"enabled": False} for name in target.disabled_rows}
        (folder / "hooks.json").write_text(json.dumps(hooks), encoding="utf-8")
    return ["--agent", AGENT, "--log-file", str(root / "agy.log")]


def headless_command(target: Target, root: Path, server: ToolServer | None = None, text: str = "", session: str = "") -> list[str]:
    """Ends before any model is called when the agent, the model or the depth does not exist."""
    argv = [
        *build_executable_invocation(target.executable), "--input-format", "stream-json", "--output-format", "stream-json",
        "--no-server", "--disable-slash-commands", *define_agent(target, root, server, text),
    ]
    for flag, value in (("--model", target.snapshot.effective_model), ("--effort", target.snapshot.effective_effort)):
        if value:
            argv += [flag, value]
    if session:
        argv += ["--conversation", session]
    if server:
        settings = root / "agy-settings.json"
        settings.write_text(json.dumps({"permissions": {"allow": [f"mcp({SERVER}/*)"]}}), encoding="utf-8")
        argv += ["--settings", str(settings)]
    return argv


def check_start(output: str) -> None:
    """Whether a headless launch that was asked nothing has started, and with the agent that has no tools."""
    for line in output.splitlines():
        try:
            event = json.loads(line)
            if event["event"] == "init" and event["init"].get("agent") == AGENT:
                return
            if event["event"] == "result" and "invalid model selection" in event["result"]["error"]:
                raise BenchmarkError("benchmark_model_unavailable", "Antigravity 没有所选的模型或思考深度")
        except (ValueError, KeyError, TypeError, AttributeError):
            continue
    raise BenchmarkError("benchmark_policy_unavailable", "无法确认 Antigravity 在没有自带工具时启动，请更新后重试")


def failure_notice(message: str) -> str:
    """Why a turn over ACP failed. The CLI says so in a message of its own and then ends the turn like any other."""
    return message.strip().removeprefix("⚠ ") if message.startswith("\n⚠ ") and message.endswith("\n") else ""


def _open_index(mode: str) -> sqlite3.Connection:
    path = agent_home() / "antigravity-cli" / "conversation_summaries.db"
    return sqlite3.connect(f"{path.resolve().as_uri()}?mode={mode}", uri=True, timeout=2)


def find_conversations(folder: str, before: float | None = None) -> list[str]:
    """The conversations held in a folder whose path has ``folder`` in it, the old ones alone with ``before``."""
    try:
        with closing(_open_index("ro")) as index:
            rows = index.execute(
                "SELECT conversation_id FROM conversation_summaries WHERE instr(workspace_uris, ?)", (folder,),
            ).fetchall()
    except sqlite3.Error:
        return []
    return [identity for identity, in rows if before is None or _changed(str(identity)) < before]


def _changed(identity: str) -> float:
    try:
        return (agent_home() / "antigravity-cli" / "conversations" / f"{identity}.db").stat().st_mtime
    except OSError:
        return 0


def forget_call(root: Path, identity: str = "") -> None:
    """Delete what a call kept. A call that was stopped may not have named its conversation yet, or not listed it."""
    forget_conversations([identity, *find_conversations(root.name)])


def forget_conversations(identities: Iterable[str]) -> None:
    """Delete conversations of evaluations. A failure must not cost an answer.

    ``agy conversations clean`` would leave the transcripts and pictures. It also refuses a conversation without
    files, and another process of the CLI can list one again that has just been deleted.
    """
    identities = {identity for identity in identities if _CONVERSATION.fullmatch(identity)}
    if not identities:
        return
    with suppress(sqlite3.Error), closing(_open_index("rw")) as index, index:
        index.executemany("DELETE FROM conversation_summaries WHERE conversation_id = ?", [(name,) for name in identities])
    data = agent_home() / "antigravity-cli"
    for identity in identities:
        shutil.rmtree(data / "brain" / identity, ignore_errors=True)
        for path in (data / "annotations" / f"{identity}.pbtxt", data / "presence" / f"{identity}.lock", *(
            data / "conversations" / f"{identity}.db{suffix}" for suffix in ("", "-wal", "-shm")
        )):
            with suppress(OSError):
                path.unlink(missing_ok=True)


def forget_folders(name: str) -> None:
    """The CLI remembers the last conversation of every folder, also of those that are gone."""
    path = agent_home() / "antigravity-cli" / "cache" / "last_conversations.json"
    last = _read_table(path)
    kept = {folder: identity for folder, identity in last.items() if name not in folder or Path(folder).exists()}
    if len(kept) == len(last):
        return
    draft = path.with_name(f"{path.name}.orbit")
    with suppress(OSError):
        draft.write_text(json.dumps(kept, indent=2, ensure_ascii=False), encoding="utf-8")
        shutil.copymode(path, draft)
        os.replace(draft, path)
    with suppress(OSError):
        draft.unlink(missing_ok=True)

"""How OpenCode answers without tools of its own, and what one of its calls leaves in the user's home.

Every call gets its settings through the environment: an agent that may use nothing, or only the tools of the
question. The user's services and logins stay in use.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import sqlite3
import subprocess
from collections.abc import Iterable, Mapping
from contextlib import closing
from pathlib import Path
from typing import TYPE_CHECKING, Any

from bot.agent_providers import launch
from bot.agent_providers.agents import OPENCODE_OUTPUT_TOKENS, opencode_config_dir
from bot.agent_providers.catalog import is_own_model, most_output
from bot.agent_providers.failures import KIND_AUTH, KIND_BUSY, KIND_MODEL, KIND_USAGE_LIMIT
from bot.agent_providers.store import ProviderError
from bot.opencode_cli import format_opencode_model_spec, normalize_opencode_selection, opencode_name, opencode_reads_images
from bot.platform.executables import build_executable_invocation
from bot.platform.processes import build_hidden_process_kwargs

from ..context import WINDOW, is_assumed
from ..contracts import digest
from ..errors import BenchmarkError
from ..sandbox.project import SERVER, TOOL_SECONDS, ToolServer

if TYPE_CHECKING:
    from ..targets import Target

logger = logging.getLogger(__name__)

AGENT = "orbit-benchmark"
_PROMPT = "Answer the user's request."
# With names of their own, sessions of evaluations can be found whatever became of their call.
_SESSION = "ses_orbitbenchmark"
# OpenCode always states a limit for an answer, and never a higher one. A service refuses what is too much for its model.
_MOST_OUTPUT = 256_000
# It tries again on its own: for minutes, or for a day while the network is gone. The model cannot help that.
WAIT_SECONDS = 180
_START_MS = 60_000
# What its error events say about the service when the message alone does not tell.
FAILURES = {
    "provider.auth": KIND_AUTH, "provider.go-access": KIND_AUTH, "provider.no-route": KIND_MODEL,
    "provider.rate-limit": KIND_BUSY, **dict.fromkeys((
        "provider.quota", "provider.free-limit", "provider.go-limit", "provider.budget-limit",
        "provider.model-budget-limit", "provider.chatgpt-limit", "provider.chatgpt-workspace-limit",
    ), KIND_USAGE_LIMIT),
}


def _services() -> dict[str, Any]:
    """The user's services, without anything else that they have set up."""
    adapter = launch.get_adapter("opencode")
    return adapter.portable_services(adapter.read())


def revision(standardized: bool) -> list[str | None]:
    """Digests of what a launch reads from the user's configuration."""
    if standardized:
        return [digest(_services())]
    folder = opencode_config_dir()
    return [hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None
            for path in (folder / name for name in ("opencode.json", "opencode.jsonc", "AGENTS.md"))]


def choose(provider: str | None, model: str | None, effort: str | None,
           listed: Mapping[str, Any]) -> tuple[str, str, str | None]:
    """The service, model and depth of a launch. What was left open follows the user's configuration.

    OpenCode knows a model only at its service, so there always is one of each.
    """
    provider, model, effort = normalize_opencode_selection(provider, model, effort).values()
    if not model:
        adapter = launch.get_adapter("opencode")
        usual = adapter.workspace_default("", ())
        if usual and provider in (None, usual["provider"]):
            provider, model, effort = usual["provider"], usual["model"], effort or usual["reasoning_effort"]
        else:
            first = next((item for item in listed.get("providers", ()) if item["id"] == provider), {})
            model = first.get("default_model")
    if not provider or not model:
        raise BenchmarkError("benchmark_model_required", "请为 OpenCode 选择供应商和模型")
    return provider, model, effort


def _own_entry(services: Mapping[str, Any], provider: str, model: str) -> tuple[str, dict[str, Any]] | None:
    """How the user's configuration describes a model of a service that OpenCode does not know itself."""
    service = services.get("providers", {}).get(provider) or {}
    if not (service.get("settings") or {}).get("baseURL"):
        return None
    return next(((name, entry or {}) for name, entry in (service.get("models") or {}).items()
                 if opencode_name(provider, name) == model), None)


def images_known(provider: str, model: str) -> bool:
    """Whether it is known if a model reads pictures. OpenCode assumes so for one that nothing is said about."""
    if any(is_own_model(vendor, model) for vendor in ("claude", "codex")):
        return True
    own = _own_entry(_services(), provider, model)
    return "capabilities" in own[1] if own else opencode_reads_images(provider, model) is not None


def session_of(root: Path) -> str:
    return _SESSION + digest(root.name)[:16]


def launch_environment(target: Target, root: Path, server: ToolServer | None = None, *, long: bool = False) -> dict[str, str]:
    """The settings of one launch. They win over those of the user."""
    services = _services()
    settings: dict[str, Any] = {
        "agents": {AGENT: {"mode": "primary", "system": _PROMPT}},
        # The last rule that fits decides. A tool that may never run is not even offered.
        "permissions": [{"action": "*", "resource": "*", "effect": "deny"}],
        "snapshots": False, "share": "disabled",
    }
    if server:
        settings["mcp"] = {"servers": {SERVER: {
            "type": "local", "command": [server.command, *server.arguments], "codemode": False, "protocol": "legacy",
            "timeout": {"startup": _START_MS, "catalog": _START_MS, "execution": TOOL_SECONDS * 1000},
        }}}
        settings["permissions"].append({"action": f"{SERVER}_*", "resource": "*", "effect": "allow"})
    if long:
        settings["compaction"] = {"auto": False}
    provider, model = target.route
    if own := _own_entry(services, provider, model):
        name, entry = own
        limit = {}
        if (entry.get("limit") or {}).get("output") in (None, OPENCODE_OUTPUT_TOKENS):
            limit["output"] = most_output(name) or _MOST_OUTPUT
        # An assumed size would leave less for the answer. OpenCode makes room once the service calls a session too long.
        if is_assumed("opencode", provider, model):
            limit["context"] = WINDOW
        if limit:
            settings["providers"] = {provider: {"models": {name: {"limit": limit}}}}
    env = {"OPENCODE_CONFIG_CONTENT": json.dumps(settings, ensure_ascii=False), "OPENCODE_DISABLE_PROJECT_CONFIG": "1"}
    if target.profile == "standardized":
        # Another folder leaves out the user's instructions, plugins, agents and servers.
        folder = root / "settings"
        folder.mkdir(mode=0o700, exist_ok=True)
        (folder / "opencode.json").write_text(json.dumps(services, ensure_ascii=False), encoding="utf-8")
        env.update(OPENCODE_CONFIG_DIR=str(folder), OPENCODE_DISABLE_CLAUDE_CODE="1")
    return env


def list_command(target: Target) -> list[str]:
    return [*build_executable_invocation(target.executable), "models", "--standalone"]


def check_names(target: Target, listed: str) -> None:
    """OpenCode refuses a model or depth that it does not list, so no question could be asked."""
    provider, model = target.route
    known = format_opencode_model_spec({"provider": provider, "model": model}) in map(str.strip, listed.splitlines())
    effort = target.snapshot.effective_effort
    if known and effort and not target.catalog.get("names_only"):
        models = target.catalog.get("model_options_by_provider", {}).get(provider, ())
        known = all(effort in item["reasoning_efforts"] for item in models if item["id"] == model)
    if not known:
        raise BenchmarkError("benchmark_model_unavailable", "OpenCode 没有所选的模型或思考深度")


def _database() -> Path:
    data = os.environ.get("XDG_DATA_HOME", "").strip()
    folder = (Path(data) if data else Path.home() / ".local" / "share") / "opencode"
    return folder / (os.environ.get("OPENCODE_DB", "").strip() or "opencode.db")


def find_sessions(before: float) -> list[str]:
    """Sessions of evaluations that are older than ``before``."""
    try:
        with closing(sqlite3.connect(f"{_database().resolve().as_uri()}?mode=ro", uri=True, timeout=2)) as index:
            return [identity for identity, in index.execute(
                "SELECT id FROM session_v2 WHERE substr(id, 1, ?) = ? AND time_created < ?",
                (len(_SESSION), _SESSION, int(before * 1000)),
            )]
    except sqlite3.Error:
        return []


def forget_sessions(identities: Iterable[str], folder: Path, executable: str = "") -> None:
    """Delete sessions of evaluations by OpenCode's own command. A failure must not cost an answer."""
    for identity in identities:
        try:
            command = build_executable_invocation(executable or launch.agent_executable("opencode"))
            subprocess.run([*command, "session", "delete", identity, "--standalone"], cwd=folder, timeout=20,
                           stdin=subprocess.DEVNULL, capture_output=True, **build_hidden_process_kwargs())
        except (OSError, ProviderError, subprocess.SubprocessError) as exc:
            logger.warning("未能删除模型评测的 OpenCode 会话: %s", type(exc).__name__)
            return

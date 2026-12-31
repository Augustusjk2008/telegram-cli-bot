"""Input transports and tool restrictions layered on Orbit's normal command builder."""

from __future__ import annotations

import base64
import json
from dataclasses import dataclass, field, replace
from pathlib import Path

from bot.agent_providers import launch
from bot.cli import build_cli_command
from bot.cli_params import CliParamsConfig, deepseek_permission_mode
from bot.deepseek_cli import build_deepseek_mcp_patch
from bot.platform.executables import build_executable_invocation

from ..context import WINDOW, is_assumed, least_tokens
from ..contracts import QuestionInput
from ..errors import BenchmarkError
from ..sandbox.project import SERVER, TOOL_SECONDS, ToolServer
from ..targets import Target
from ..workspace import shared_folder
from . import opencode
from .antigravity import LONG_MESSAGE, define_agent, headless_command
from .process import environment

_START_SECONDS = 60
# What a model hears in a session that broke off. An answer can have been cut anywhere, and only a whole one can be graded.
CONTINUE = "Continue."
CONTINUE_ANSWER = "Continue. End with the complete final answer, in the form that the question asks for."


@dataclass(frozen=True)
class Command:
    argv: list[str] = field(repr=False)
    env: dict[str, str] = field(repr=False)
    payload: str = field(repr=False)
    # Native content blocks for ACP, which is used for images only.
    prompt_blocks: list[dict] | None = field(default=None, repr=False)
    # The model works with tools, for up to hours. Its last words may be empty, because the result lies elsewhere.
    works: bool = False
    # Where to start instead of in the folder of the call.
    folder: Path | None = None
    # Fewer input tokens mean that a part of a long text got lost.
    least_input: int = 0


def _quoted(value: object) -> str:
    """JSON strings, numbers and lists mean the same in TOML."""
    return json.dumps(value, ensure_ascii=False)


def _codex(target: Target, inputs: QuestionInput, root: Path, server: ToolServer | None, long: bool) -> list[str]:
    args = ["--sandbox", "read-only"]
    overrides = [
        'approval_policy="never"', "agents.enabled=false", "features.multi_agent=false",
        "features.multi_agent_v2=false", "features.shell_tool=false", 'web_search="disabled"',
    ]
    if target.profile == "standardized":
        args.append("--ignore-rules")
        # Third-party routes need the service definition in config.toml.
        if target.official:
            args.append("--ignore-user-config")
        overrides.extend(["project_doc_max_bytes=0", "features.memories=false"])
    if "--ignore-user-config" not in args:
        if server and SERVER in target.disabled_rows:
            raise BenchmarkError("benchmark_policy_unavailable", f"Codex 配置中已有名为 {SERVER} 的 MCP 服务，请先改名")
        overrides.extend(f"mcp_servers.{name}.enabled=false" for name in target.disabled_rows)
    if server:
        overrides.extend(f"mcp_servers.{SERVER}.{key}={_quoted(value)}" for key, value in {
            "command": server.command, "args": server.arguments, "default_tools_approval_mode": "approve",
            "required": True, "startup_timeout_sec": _START_SECONDS, "tool_timeout_sec": TOOL_SECONDS,
        }.items())
        overrides.append("skills.include_instructions=false")
    if long:
        # Codex uses a third of what its models take. It lowers a window that is too large for the model.
        overrides += [f"model_context_window={WINDOW}", f"model_auto_compact_token_limit={WINDOW}"]
    for option in overrides:
        args.extend(["-c", option])
    for name, _ in inputs.attachments:
        args.extend(["--image", str(root / "input" / name)])
    return args


def _claude(target: Target, inputs: QuestionInput, root: Path, server: ToolServer | None) -> tuple[list[str], str]:
    args = [
        "--input-format", "stream-json", "--strict-mcp-config",
        "--tools", "", "--permission-mode", "dontAsk", "--disable-slash-commands",
    ]
    if server:
        config = root / "tools.json"
        config.write_text(json.dumps({"mcpServers": {SERVER: {
            "type": "stdio", "command": server.command, "args": server.arguments,
        }}}), encoding="utf-8")
        args += ["--mcp-config", str(config), "--allowedTools", f"mcp__{SERVER}"]
    if target.profile == "standardized":
        # Safe mode leaves out every tool server. The restricted mode has the same effect on what the user has set up.
        args += ["--restricted" if server else "--safe-mode", "--setting-sources", "" if target.official else "user"]
    content = [{"type": "text", "text": inputs.prompt}]
    for _, data in inputs.attachments:
        content.append({"type": "image", "source": {
            "type": "base64", "media_type": "image/png", "data": base64.b64encode(data).decode("ascii"),
        }})
    message = {"type": "user", "message": {"role": "user", "content": content}, "parent_tool_use_id": None}
    return args, json.dumps(message, ensure_ascii=False) + "\n"


def _patch(target: Target, root: Path, *rows: dict) -> str:
    path = root / "no-tools.json"
    path.write_text(json.dumps([*rows, *({"id": name, "disabled": True} for name in target.disabled_rows)]),
                    encoding="utf-8")
    return str(path)


def acp_command(target: Target, root: Path, blocks: list[dict]) -> Command:
    if target.kind == "antigravity":
        argv = [*build_executable_invocation(target.executable), "acp", *define_agent(target, root)]
        return Command(argv, environment(root), "", prompt_blocks=blocks)
    config = {}
    if target.route:
        config["provider"], config["model"] = target.route
    if target.snapshot.effective_effort:
        config["reasoningEffort"] = target.snapshot.effective_effort
    env = environment(root)
    env["DSH_PERMISSION_MODE"] = deepseek_permission_mode({})
    return Command([
        *build_executable_invocation(target.executable), "--profile", "acp",
        "--patch", _patch(target, root, {"id": "acp", "config": config}),
    ], env, "", prompt_blocks=blocks)


def _harness_tools(server: ToolServer) -> dict:
    row, = build_deepseek_mcp_patch("orbit-project", {
        "serverName": SERVER, "transport": "stdio", "command": server.command, "args": server.arguments,
        "startupTimeoutMs": _START_SECONDS * 1000, "toolCallTimeoutMs": TOOL_SECONDS * 1000, "failOnStartupError": True,
    })
    return row


def _uncompacted_harness(target: Target) -> list[dict]:
    """Would otherwise leave no room for the answer, or put a summary in the place of the text."""
    rows = [{"id": "compaction-basic", "config": {"auto": False}}]
    if _size_assumed(target) and (row := launch.get_adapter("deepseek").resized(*target.route, WINDOW)):
        rows.append(row)
    return rows


def _size_assumed(target: Target) -> bool:
    return is_assumed(target.kind, target.snapshot.provider_identity, target.snapshot.effective_model)


def _enlarge_claude(argv: list[str], root: Path) -> None:
    """Claude Code refuses a text that is too long for the size in the settings of its service."""
    place = argv.index("--settings") + 1
    settings = json.loads(Path(argv[place]).read_text(encoding="utf-8"))
    settings["env"].update(CLAUDE_CODE_MAX_CONTEXT_TOKENS=str(WINDOW), CLAUDE_CODE_AUTO_COMPACT_WINDOW=str(WINDOW))
    path = root / "settings.json"
    path.touch(mode=0o600)
    path.write_text(json.dumps(settings), encoding="utf-8")
    argv[place] = str(path)


def build_command(target: Target, inputs: QuestionInput, root: Path, server: ToolServer | None = None,
                  session: str = "") -> Command:
    """Only the verified input and a host-created policy reach the fresh working directory.

    With ``server``, its tools are the only ones that the model has. Without, there are none. With ``session``, the
    question is already in it, and in ``root`` as well.
    """
    if inputs.attachments and "native_image" not in target.snapshot.capabilities:
        raise BenchmarkError("benchmark_image_unsupported", "该工具的当前协议不支持原生图片")
    # A long text has to reach the model as it is, however small a CLI takes the model to be.
    text, long = inputs.prompt, least_tokens(inputs.prompt) > 0
    if session:
        inputs = replace(inputs, prompt=CONTINUE if server else CONTINUE_ANSWER, attachments=())
    else:
        inputs.write_to(root / "input")
    config = CliParamsConfig.from_dict(target.params.to_dict())
    env = environment(root)
    payload, folder, known = inputs.prompt, None, session or None
    if target.kind == "codex":
        args = _codex(target, inputs, root, server, long)
    elif target.kind == "claude":
        args, payload = _claude(target, inputs, root, server)
        if server:
            env.update(MCP_TIMEOUT=str(_START_SECONDS * 1000), MCP_TOOL_TIMEOUT=str(TOOL_SECONDS * 1000))
        if long:
            env["DISABLE_COMPACT"] = "1"
    elif target.kind in ("deepseek", "antigravity") and inputs.attachments:
        return acp_command(target, root, [{"type": "text", "text": inputs.prompt}, *(
            {"type": "image", "data": base64.b64encode(data).decode("ascii"), "mimeType": "image/png"}
            for _, data in inputs.attachments
        )])
    elif target.kind == "deepseek":
        # Only the headless events report usage, the model used and how the turn ended.
        args = ["--patch", _patch(target, root, *([_harness_tools(server)] if server else ()),
                                    *(_uncompacted_harness(target) if long else ()))]
    elif target.kind == "antigravity":
        # A chat turn has its prompt among the arguments, where Windows allows only 32,767 characters.
        message = {"event": "user", "message": {"content": LONG_MESSAGE if long and not session else inputs.prompt}}
        return Command(headless_command(target, root, server, text if long else "", session), env, json.dumps(message, ensure_ascii=False) + "\n",
                       works=server is not None, least_input=least_tokens(text))
    elif target.kind == "opencode":
        folder, known = shared_folder("opencode"), opencode.session_of(root)
        # Without a title of its own, a session would cost another model call.
        args = ["--archived", "--agent", opencode.AGENT, "--title", opencode.AGENT]
        for name, _ in inputs.attachments:
            args += ["--file", str(root / "input" / name)]
    else:
        raise BenchmarkError("benchmark_cli_unsupported", "此工具尚不支持评测")
    config.set_param(target.kind, "extra_args", args)
    argv, use_stdin = build_cli_command(
        target.kind, target.executable, inputs.prompt, env, config, json_output=True,
        session_id=known, resume_session=bool(session), working_dir=str(folder or root / "work"),
    )
    if not use_stdin:
        raise BenchmarkError("benchmark_invalid_command", "评测仅允许标准输入")
    if target.kind == "claude" and argv[-2:] == ["--", "-"]:
        # Structured stdin carries the entire message without a positional prompt.
        argv = argv[:-2]
    if target.kind == "claude" and long and _size_assumed(target):
        _enlarge_claude(argv, root)
    if target.kind == "opencode":
        if target.profile == "standardized":
            env.pop("OPENCODE_CONFIG", None)
        # Instead of the rules of a chat, which leave some tools.
        env.update(opencode.launch_environment(target, root, server, long=long), PWD=str(folder))
    return Command(argv, env, payload, works=server is not None, folder=folder, least_input=least_tokens(text))

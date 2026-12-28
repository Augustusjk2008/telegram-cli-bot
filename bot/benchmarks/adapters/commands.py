"""Input transports and tool restrictions layered on Orbit's normal command builder."""

from __future__ import annotations

import base64
import json
from dataclasses import dataclass, field
from pathlib import Path

from bot.cli import build_cli_command
from bot.cli_params import CliParamsConfig, deepseek_permission_mode
from bot.platform.executables import build_executable_invocation

from ..contracts import QuestionInput
from ..errors import BenchmarkError
from ..targets import Target
from .process import environment


@dataclass(frozen=True)
class Command:
    argv: list[str] = field(repr=False)
    env: dict[str, str] = field(repr=False)
    payload: str = field(repr=False)
    # Native content blocks for the Harness ACP transport, which is used for images only.
    prompt_blocks: list[dict] | None = field(default=None, repr=False)


def _codex(target: Target, inputs: QuestionInput, root: Path) -> list[str]:
    args = ["--ephemeral", "--sandbox", "read-only"]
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
        overrides.extend(f"mcp_servers.{name}.enabled=false" for name in target.disabled_rows)
    for option in overrides:
        args.extend(["-c", option])
    for name, _ in inputs.attachments:
        args.extend(["--image", str(root / "input" / name)])
    return args


def _claude(target: Target, inputs: QuestionInput) -> tuple[list[str], str]:
    args = [
        "--no-session-persistence", "--input-format", "stream-json", "--strict-mcp-config",
        "--tools", "", "--permission-mode", "dontAsk", "--disable-slash-commands",
    ]
    if target.profile == "standardized":
        args += ["--safe-mode", "--setting-sources", "" if target.official else "user"]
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


def build_command(target: Target, inputs: QuestionInput, root: Path) -> Command:
    """Only the verified input and a host-created policy reach the fresh working directory."""
    if inputs.attachments and "native_image" not in target.snapshot.capabilities:
        raise BenchmarkError("benchmark_image_unsupported", "该工具的当前协议不支持原生图片")
    inputs.write_to(root / "input")
    config = CliParamsConfig.from_dict(target.params.to_dict())
    env = environment(root)
    payload = inputs.prompt
    if target.kind == "codex":
        args = _codex(target, inputs, root)
    elif target.kind == "claude":
        args, payload = _claude(target, inputs)
    elif target.kind == "deepseek" and inputs.attachments:
        return acp_command(target, root, [{"type": "text", "text": inputs.prompt}, *(
            {"type": "image", "data": base64.b64encode(data).decode("ascii"), "mimeType": "image/png"}
            for _, data in inputs.attachments
        )])
    elif target.kind == "deepseek":
        # Only the headless events report usage, the model used and how the turn ended.
        args = ["--patch", _patch(target, root)]
    else:
        raise BenchmarkError("benchmark_cli_unsupported", "此工具尚不支持评测")
    config.set_param(target.kind, "extra_args", args)
    argv, use_stdin = build_cli_command(
        target.kind, target.executable, inputs.prompt, env, config, json_output=True,
        session_id=None, resume_session=False, working_dir=str(root / "work"),
    )
    if not use_stdin:
        raise BenchmarkError("benchmark_invalid_command", "评测仅允许标准输入")
    if target.kind == "claude" and argv[-2:] == ["--", "-"]:
        # Structured stdin carries the entire message without a positional prompt.
        argv = argv[:-2]
    return Command(argv, env, payload)

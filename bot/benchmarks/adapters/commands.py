"""Input transports and tool restrictions layered on Orbit's normal command builder."""

from __future__ import annotations

import base64
import json
from dataclasses import dataclass, field
from pathlib import Path

from bot.cli import build_cli_command
from bot.cli_params import CliParamsConfig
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
    structured_prompt: list[dict] | None = field(default=None, repr=False)
    allow_tools: bool = False


def _codex(target: Target, inputs: QuestionInput, root: Path) -> list[str]:
    args = ["--ephemeral", "--sandbox", "read-only"]
    overrides = [
        'approval_policy="never"', "agents.enabled=false", "features.multi_agent=false",
        "features.multi_agent_v2=false", "features.shell_tool=false", 'web_search="disabled"',
    ]
    if target.profile == "standardized":
        args.append("--ignore-rules")
        # Third-party routes need the service definition in config.toml.
        if target.snapshot.provider_identity == "official":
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
        args += ["--safe-mode", "--setting-sources", "" if target.priced else "user"]
    content = [{"type": "text", "text": inputs.prompt}]
    for _, data in inputs.attachments:
        content.append({"type": "image", "source": {
            "type": "base64", "media_type": "image/png", "data": base64.b64encode(data).decode("ascii"),
        }})
    message = {"type": "user", "message": {"role": "user", "content": content}, "parent_tool_use_id": None}
    return args, json.dumps(message, ensure_ascii=False) + "\n"


def acp_patch(target: Target, root: Path) -> Path:
    path = root / "no-tools.json"
    config = {}
    if target.snapshot.provider_identity and target.snapshot.provider_identity != "default":
        config["provider"] = target.snapshot.provider_identity
    if target.snapshot.effective_model:
        config["model"] = target.snapshot.effective_model
    if target.snapshot.effective_effort:
        config["reasoningEffort"] = target.snapshot.effective_effort
    rows = [{"id": "acp", "config": config}]
    rows.extend({"id": name, "disabled": True} for name in target.disabled_rows)
    path.write_text(json.dumps(rows), encoding="utf-8")
    return path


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
    elif target.kind == "deepseek":
        patch = acp_patch(target, root)
        content = [{"type": "text", "text": inputs.prompt}]
        for name, data in inputs.attachments:
            content.append({
                "type": "image", "data": base64.b64encode(data).decode("ascii"), "mimeType": "image/png",
            })
        acp_env = dict(env)
        acp_env["ORBIT_DSH_PROVIDER"] = target.snapshot.provider_identity
        acp_env["ORBIT_DSH_MODEL"] = target.snapshot.effective_model or ""
        acp_env["ORBIT_DSH_EFFORT"] = target.snapshot.effective_effort or ""
        return Command(
            [*build_executable_invocation(target.executable), "--profile", "acp", "--patch", str(patch)],
            acp_env, inputs.prompt, structured_prompt=content,
            allow_tools=target.profile == "existing",
        )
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

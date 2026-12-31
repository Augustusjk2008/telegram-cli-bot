"""Check a planned run against the question bank and the installed CLIs. Never sends a prompt."""

from __future__ import annotations

import asyncio
import shutil
import tempfile
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

from bot.agent_providers import accounts, choices
from bot.agent_providers.catalog import CLAUDE_ROLES, is_own_model
from bot.agent_providers.failures import KIND_AUTH, KIND_BALANCE, KIND_MODEL, KIND_USAGE_LIMIT
from bot.agent_providers.health import STATE_ERROR, get_provider_health
from bot.agent_providers.launch import FOLLOW, effort_key, official_models
from bot.agent_providers.turns import find_turn_service
from bot.cli_params import get_params_schema
from bot.codex_server.client import CodexServerClient, CodexServerError
from bot.platform.executables import build_executable_invocation
from bot.runtime_paths import get_benchmark_root

from .adapters import opencode
from .adapters.antigravity import check_start, forget_call
from .adapters.commands import build_command
from .adapters.process import environment, inspect_cli
from .bank import QuestionBank
from .bank.registry import BankError
from .context import ROOM
from .contracts import PROGRAM_ANSWER, Question, QuestionInput
from .errors import BenchmarkError
from .records import RunSettings
from .sandbox import docker
from .sandbox.project import FILE_TOOLS, PROJECT_TOOLS, ToolServer
from .targets import CliProbe, Target, TargetChoice, probe_cli, resolve_target, without_images
from .workspace import workspace

# With the bounds of RunSettings, no plan can exceed the size of a run.
MAX_TARGETS = 8
MIN_FREE_BYTES = 512 * 1024 * 1024
_ACCOUNT_SECONDS = 15

_NAMES = {"codex": "Codex", "claude": "Claude Code", "deepseek": "DeepSeek Harness",
          "antigravity": "Antigravity", "opencode": "OpenCode"}
# These print their help whatever else they are given, so only its list can tell which options they take.
_HELP = {"claude": ("--help",), "opencode": ("run", "--help")}
REQUIREMENTS = {
    "native_image": "所选模型不能读取图片，或未能确认",
    "isolated_python": "评分需要运行模型编写的程序，隔离执行环境尚未提供",
    "isolated_workspace": "题目需要可写的隔离工作区，尚未提供",
    "project_tools": "所选工具不能用于项目题",
    "blender": "题目需要 Blender 建模环境，尚未提供",
    **{name: f"所选模型的上下文窗口放不下 {name.removeprefix('context_').upper()} 长文" for name in ROOM},
}
_DOCKER = {
    "missing": "所选题目需要 Docker，本机尚未安装",
    "stopped": "所选题目需要 Docker，它没有运行，或当前账号无权使用",
    "no_linux": "所选题目需要 Docker 切换到 Linux 容器",
    "no_image": "尚未下载所选题目的运行环境",
}
_LAST_FAILURES = {
    KIND_USAGE_LIMIT: "上次使用时额度已用完", KIND_BALANCE: "上次使用时余额不足",
    KIND_AUTH: "上次使用时登录或密钥无效", KIND_MODEL: "上次使用时模型不可用", STATE_ERROR: "上次测试未通过",
}


@dataclass(frozen=True)
class Issue:
    code: str
    message: str


@dataclass
class TargetReport:
    choice: TargetChoice
    target: Target | None = None
    calls: int = 0
    # Problems keep the run from starting. Warnings say what could not be confirmed.
    problems: list[Issue] = field(default_factory=list)
    warnings: list[Issue] = field(default_factory=list)
    unsupported: dict[str, list[str]] = field(default_factory=dict)

    @property
    def status(self) -> str:
        return "blocked" if self.problems else "limited" if self.unsupported else "ready"

    def payload(self) -> dict:
        snapshot = self.target.snapshot if self.target else None
        return {
            "requested": asdict(self.choice), "status": self.status, "calls": self.calls,
            "resolved": snapshot and {
                "cli_type": snapshot.cli_type, "cli_version": snapshot.cli_version,
                "provider": snapshot.provider_identity, "model": snapshot.effective_model,
                "effort": snapshot.effective_effort, "capabilities": list(snapshot.capabilities),
            },
            "problems": [asdict(item) for item in self.problems],
            "warnings": [asdict(item) for item in self.warnings],
            "unsupported": [
                {"requirement": name, "message": REQUIREMENTS.get(name, name), "question_ids": ids}
                for name, ids in self.unsupported.items()
            ],
        }


@dataclass(frozen=True)
class Plan:
    suite_id: str
    questions: tuple[Question, ...]
    settings: RunSettings
    reports: tuple[TargetReport, ...]
    problems: tuple[Issue, ...]
    calls: int

    @property
    def ready(self) -> bool:
        return not self.problems and not any(report.problems for report in self.reports)

    @property
    def targets(self) -> tuple[Target, ...]:
        return tuple(report.target for report in self.reports if report.target)

    def payload(self) -> dict:
        return {
            "suite_id": self.suite_id, "question_count": len(self.questions), "settings": asdict(self.settings),
            "calls": self.calls, "ready": self.ready, "problems": [asdict(item) for item in self.problems],
            "targets": [report.payload() for report in self.reports],
        }


@dataclass(frozen=True)
class _Account:
    """The vendor's own service, as this account sees it."""

    state: str = accounts.UNKNOWN
    # By model: whether it reads images, and its efforts. Only Codex tells.
    models: dict[str, tuple[bool, tuple[str, ...]]] = field(default_factory=dict)


async def check(bank: QuestionBank, suite_id: str, question_ids: Sequence[str] | None,
                chosen: Sequence[TargetChoice], settings: RunSettings) -> Plan:
    """One report for each choice, in order. A choice that cannot run blocks the plan and is never left out."""
    chosen = tuple(chosen)
    if not 1 <= len(chosen) <= MAX_TARGETS or len(set(chosen)) != len(chosen):
        raise BenchmarkError("benchmark_invalid_selection", f"请选择 1 到 {MAX_TARGETS} 个不同的评测对象", status=400)
    try:
        questions = bank.select(suite_id, question_ids)
    except BankError as exc:
        raise BenchmarkError("benchmark_invalid_selection", "所选题集或题目无效", status=400) from exc
    reports = [TargetReport(choice) for choice in chosen]
    by_cli: dict[str, list[TargetReport]] = {}
    for report in reports:
        by_cli.setdefault(report.choice.cli_type, []).append(report)
    policies = {question.tool_policy for question in questions}
    problems, *_ = await asyncio.gather(
        asyncio.to_thread(_host_problems, bank, PROJECT_TOOLS in policies or any(
            question.output_type == PROGRAM_ANSWER for question in questions)),
        *(_check_cli(kind, group, settings.execution_profile, policies) for kind, group in by_cli.items()),
    )
    known: set[str] = set()
    for report in reports:
        _count(report, questions, settings.repetitions)
        if report.target:
            fingerprint = report.target.snapshot.fingerprint
            if fingerprint in known:
                report.warnings.append(Issue("duplicate_target", "与前面的评测对象实际相同，会重复消耗额度"))
            known.add(fingerprint)
    calls = sum(report.calls for report in reports)
    if settings.max_invocations is not None and calls > settings.max_invocations:
        problems.append(Issue("budget_exceeded", f"需要 {calls} 次调用，超过上限 {settings.max_invocations} 次"))
    return Plan(suite_id, questions, settings, tuple(reports), tuple(problems), calls)


def _host_problems(bank: QuestionBank, needs_docker: bool) -> list[Issue]:
    problems = []
    try:
        bank.verify()
    except BankError:
        problems.append(Issue("bank_invalid", "题库文件校验失败，请重新安装 Orbit"))
    root = get_benchmark_root()
    data = next(folder for folder in (root, *root.parents) if folder.exists())
    try:
        free = min(shutil.disk_usage(folder).free for folder in (data, Path(tempfile.gettempdir())))
    except OSError:
        free = 0
    if free < MIN_FREE_BYTES:
        problems.append(Issue("disk_space_low", f"磁盘可用空间不足 {MIN_FREE_BYTES // 1024 // 1024} MB"))
    if needs_docker and (state := docker.inspect().state) in _DOCKER:
        problems.append(Issue(f"docker_{state}", _DOCKER[state]))
    return problems


def _count(report: TargetReport, questions: Sequence[Question], repetitions: int) -> None:
    """What would be asked. The same rule leaves a question out when the run is created."""
    if report.target is None:
        return
    for question in questions:
        lacking = question.missing(report.target.snapshot.capabilities)
        if lacking:
            report.unsupported.setdefault(lacking, []).append(question.question_id)
        else:
            report.calls += repetitions
            issues = []
            if question.attachments and _images_unknown(report.target):
                issues.append(Issue("image_unverified", "无法确认该模型能否读取图片，图片题的结果可能不反映模型能力"))
            if report.target.window is None and not ROOM.keys().isdisjoint(question.requirements):
                issues.append(Issue("context_unverified", "无法确认该模型的上下文窗口，长文题可能超出"))
            report.warnings += [issue for issue in issues if issue not in report.warnings]
    if not report.calls:
        report.problems.append(Issue("benchmark_unsupported", "所选工具无法完成所选的任何题目"))


def _images_unknown(target: Target) -> bool:
    """Only the vendor's own models are known to read images. The Harness and OpenCode answer for theirs themselves."""
    model = target.snapshot.effective_model
    if target.kind == "opencode":
        return not opencode.images_known(*target.route)
    return target.kind != "deepseek" and not target.official and not (model and is_own_model(target.kind, model))


async def _check_cli(kind: str, reports: list[TargetReport], profile: str, policies: set[str]) -> None:
    """Start each program once for all of its targets, and never two of the same at a time."""
    try:
        probe = await probe_cli(kind, profile)
    except BenchmarkError as exc:
        for report in reports:
            report.problems.append(Issue(exc.code, exc.message))
        return
    account = options = None
    for report in reports:
        try:
            report.target = await resolve_target(report.choice, profile, probe)
            if report.target.official and kind != "deepseek":
                account = account or await _read_account(report.target)
                _check_account(report, account)
            if kind != "antigravity":
                options = await _check_options(report, options, policies)
            elif not report.problems:  # It starts for nobody who is signed out.
                await _check_launch(report.target, policies)
            if kind == "opencode":
                await _check_names(report.target)
            await asyncio.to_thread(_check_service, report, account, probe)
        except BenchmarkError as exc:
            report.problems.append(Issue(exc.code, exc.message))


def _servers(policies: set[str]) -> set[ToolServer | None]:
    """Questions with tools are launched with other options than the rest."""
    return {ToolServer("orbit", ()) if policy in (PROJECT_TOOLS, FILE_TOOLS) else None for policy in policies}


async def _check_launch(target: Target, policies: set[str]) -> None:
    """Start as for a question, but ask nothing. Antigravity then says which agent and model it would use."""
    for server in _servers(policies):
        with workspace() as root:
            argv = build_command(target, QuestionInput("", ()), root, server).argv
            try:
                check_start(await inspect_cli(argv, target.kind, root, may_fail=True))
            finally:
                await asyncio.to_thread(forget_call, root)


async def _check_names(target: Target) -> None:
    """Whether OpenCode still has the model with the settings of a question."""
    with workspace() as root:
        command = build_command(target, QuestionInput("", ()), root)
        opencode.check_names(target, await inspect_cli(
            opencode.list_command(target), target.kind, root, env=command.env, folder=command.folder))


async def _check_options(report: TargetReport, listed: str | None, policies: set[str]) -> str | None:
    """Whether this version takes the options that restrict it. Asks for its help, so nothing runs."""
    target, name = report.target, _NAMES[report.target.kind]
    if target.kind == "deepseek":
        return None  # Its two profiles have already shown the tools that a launch disables.
    options: set[str] = set()
    for server in _servers(policies):
        with workspace() as root:
            argv = build_command(target, QuestionInput("", ()), root, server).argv
            options.update(item for item in argv if item.startswith("--"))
            if target.kind in _HELP:
                listed = listed or await inspect_cli(
                    [*build_executable_invocation(target.executable), *_HELP[target.kind]], target.kind, root)
                continue
            try:
                await inspect_cli([*argv, "--help"], target.kind, root)
            except BenchmarkError:
                report.problems.append(Issue("cli_options_rejected", f"无法确认 {name} 接受评测所需的选项，请更新后重试"))
                return None
    if target.kind == "codex":
        return None
    unlisted = sorted(item for item in options if item not in listed)
    if "--restricted" in unlisted:
        report.problems.append(Issue("cli_too_old", f"{name} 的版本过旧，不能用于项目题，请更新后重试"))
    elif unlisted:
        report.warnings.append(Issue("cli_options_unlisted", f"{name} 的帮助中没有列出 {'、'.join(unlisted)}，可能需要更新"))
    return listed


async def _read_account(target: Target) -> _Account:
    if target.kind != "codex":
        return _Account((await accounts.read_account(target.kind)).state)
    argv = [*build_executable_invocation(target.executable), "app-server", "--stdio", "-c", 'model_provider="openai"']
    try:
        with workspace() as root:
            env = environment(root)
            client = await CodexServerClient.start(
                argv, cwd=str(root / "work"), env=env, timeout=_ACCOUNT_SECONDS,
                agent_label="benchmark.check.codex",
            )
            try:
                state = accounts.codex_account(await client.request("account/read", {"refreshToken": False})).state
                listed = await client.request("model/list", {"includeHidden": True, "limit": 200})
            finally:
                await client.close()
        if state == accounts.SIGNED_OUT and env.get("CODEX_API_KEY"):
            state = accounts.API_KEY  # Only ``codex exec`` reads this one.
        return _Account(state, {
            item["model"]: ("image" in item.get("inputModalities", ("image",)),
                            tuple(effort["reasoningEffort"] for effort in item.get("supportedReasoningEfforts", ())))
            for item in listed["data"]
        })
    except (OSError, KeyError, TypeError, ValueError, AttributeError, CodexServerError):
        return _Account()


def _check_account(report: TargetReport, account: _Account) -> None:
    name = _NAMES[report.target.kind]
    if account.state == accounts.SIGNED_OUT:
        report.problems.append(Issue("account_signed_out", f"{name} 尚未登录官方账号"))
    elif account.state == accounts.UNKNOWN:
        report.warnings.append(Issue("account_unknown", f"无法确认 {name} 的登录状态"))
    model = account.models.get(report.target.snapshot.effective_model or "")
    if model and not model[0]:
        report.target = without_images(report.target)


def _check_service(report: TargetReport, account: _Account | None, probe: CliProbe) -> None:
    """Names that a service does not list are allowed, as in a chat, but may not work."""
    target, snapshot = report.target, report.target.snapshot
    model, effort = snapshot.effective_model, snapshot.effective_effort
    if not model:
        report.warnings.append(Issue("model_unknown", "未指定模型，将使用 CLI 自己的默认模型"))
    else:
        offered = _offered(target, account, probe)
        if offered and model not in offered:
            report.warnings.append(Issue("model_unlisted", f"供应商没有列出模型 {model}，可能无法使用"))
        elif effort and offered.get(model) and effort not in offered[model]:
            report.warnings.append(Issue("effort_unlisted", f"{model} 没有列出推理强度 {effort}，可能无法使用"))
    try:
        service = find_turn_service(target.kind, target.params.get_params(target.kind))
    except ValueError:
        return
    last = get_provider_health().get(service.agent_id, service.provider_id) or {}
    if last.get("state") in _LAST_FAILURES:
        message = _LAST_FAILURES[last["state"]]
        if last.get("resets_at"):
            message += f"，预计 {datetime.fromisoformat(last['resets_at']).astimezone():%m-%d %H:%M} 恢复"
        report.warnings.append(Issue("service_failed", message))


def _offered(target: Target, account: _Account | None, probe: CliProbe) -> dict[str, Sequence[str]]:
    """The models a service lists, each with its efforts. Empty while neither is known."""
    kind, service = target.kind, target.snapshot.provider_identity
    if kind == "deepseek":
        provider = next((item for item in probe.catalog.get("providers", ()) if item["id"] == service), {})
        options = probe.catalog.get("modelOptionsByProvider", {}).get(service) or provider.get("modelOptions", ())
        return {item["id"]: item.get("reasoningEfforts", ()) for item in options}
    if kind == "antigravity":
        return probe.catalog["models"]
    if kind == "opencode":
        return {}  # It has just been asked, and what it does not list cannot be chosen.
    if target.official and kind == "codex":
        return {name: efforts for name, (_, efforts) in account.models.items()} if account else {}
    if target.official:
        efforts = get_params_schema(kind)[effort_key(kind)]["enum"]
        names = {*official_models(kind), *CLAUDE_ROLES}
        return {f"{name}{suffix}": efforts for name in names for suffix in ("", "[1m]")}
    if service == FOLLOW:
        return {}
    catalog = choices.provider_catalog(kind, {"provider": service}) or {}
    efforts = catalog.get("_model_efforts_by_provider", {}).get(service, {})
    return {name: efforts.get(name, ()) for name in catalog.get("model_options_by_provider", {}).get(service, ())}

"""Whether an agent is signed in with its vendor, and signing it in from any browser.

Orbit never handles a vendor's credentials: each agent reports its own state and signs in
through its own command. Only the subscription's name is passed on, never the address.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import subprocess
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any

from bot import config
from bot.codex_server.client import CodexServerClient, CodexServerError
from bot.platform.executables import build_executable_invocation
from bot.platform.processes import build_hidden_process_kwargs
from bot.platform.terminal import PtyWrapper, TerminalLaunchError, create_command_process

from .codex_models import query_codex_server_models, read_codex_models_cache
from .launch import agent_executable, official_claude_args
from .store import ProviderError, get_provider_store

if TYPE_CHECKING:
    from bot.web.terminal_manager import TerminalSessionManager


logger = logging.getLogger(__name__)

SIGNED_IN = "signed_in"
SIGNED_OUT = "signed_out"
# Signed in with a key of the vendor instead of a subscription.
API_KEY = "api_key"
UNKNOWN = "unknown"

_COMMAND_TIMEOUT_SECONDS = 20.0
_SIGN_IN_TIMEOUT = timedelta(minutes=15)
_SIGN_IN_TIMED_OUT = "登录已超时，请重试"
# What a person types to sign in; the agent asks for the rest itself.
_SIGN_IN_COMMANDS = {"claude": ("auth", "login"), "antigravity": ("login",)}
TERMINAL_SIGN_IN_AGENTS = tuple(_SIGN_IN_COMMANDS)


@dataclass(frozen=True)
class AccountStatus:
    state: str
    plan: str = ""

    def to_payload(self) -> dict[str, str]:
        return {"state": self.state, **({"plan": self.plan} if self.plan else {})}


async def _open_codex() -> CodexServerClient:
    argv = [
        *build_executable_invocation(agent_executable("codex")), "app-server", "--stdio",
        # The account belongs to OpenAI, whichever service is the default.
        "-c", 'model_provider="openai"',
    ]
    return await CodexServerClient.start(argv, cwd=str(Path.home()), env=config.build_cli_environment())


async def _read_codex() -> AccountStatus:
    client = await _open_codex()
    try:
        status = codex_account(await client.request("account/read", {"refreshToken": False}))
        if not read_codex_models_cache():
            with contextlib.suppress(CodexServerError, OSError, ValueError, KeyError, TypeError):
                await query_codex_server_models(client)
        return status
    finally:
        await client.close()


def codex_account(answer: dict[str, Any]) -> AccountStatus:
    """What the app-server's ``account/read`` says."""
    account = answer.get("account")
    if not isinstance(account, dict):
        return AccountStatus(SIGNED_OUT)
    if account.get("type") == "chatgpt":
        plan = str(account.get("planType") or "")
        return AccountStatus(SIGNED_IN, "" if plan == "unknown" else plan)
    return AccountStatus(API_KEY)


def _run_command(agent_id: str, *arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [*build_executable_invocation(agent_executable(agent_id)), *arguments],
        stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", errors="replace",
        env=config.build_cli_environment(), cwd=str(Path.home()), timeout=_COMMAND_TIMEOUT_SECONDS,
        **build_hidden_process_kwargs(),
    )


def _read_claude() -> AccountStatus:
    store = get_provider_store()
    arguments = official_claude_args(store, store.snapshot())
    # A signed-out Claude Code exits with an error and still prints its state.
    answer = json.loads(_run_command("claude", *arguments, "auth", "status", "--json").stdout)
    if not answer.get("loggedIn"):
        return AccountStatus(SIGNED_OUT)
    if answer.get("authMethod") == "claude.ai":
        return AccountStatus(SIGNED_IN, str(answer.get("subscriptionType") or ""))
    return AccountStatus(API_KEY)


def _read_antigravity() -> AccountStatus:
    completed = _run_command("antigravity", "login", "--status")
    return AccountStatus(SIGNED_IN if completed.returncode == 0 else SIGNED_OUT)


def opencode_own_keys() -> dict[str, str] | None:
    """The services that OpenCode has a key for without Orbit, each with what takes that key away.

    It prefers such a key to the one in the settings of a service. ``None`` when it does not say.
    """
    try:
        listed = json.loads(_run_command("opencode", "auth", "list", "--format", "json", "--standalone").stdout)
        return {
            service["id"]: " 并".join(dict.fromkeys(
                f"移除环境变量 {key['name']}" if key["type"] == "env" else f"运行 opencode auth logout {service['id']}"
                for key in service["connections"]
            ))
            for service in listed
        }
    except (KeyError, OSError, TypeError, ValueError, subprocess.SubprocessError):
        return None


async def read_account(agent_id: str) -> AccountStatus:
    try:
        if agent_id == "codex":
            return await _read_codex()
        if agent_id == "claude":
            return await asyncio.to_thread(_read_claude)
        return await asyncio.to_thread(_read_antigravity)
    except (OSError, ValueError, AttributeError, subprocess.SubprocessError, CodexServerError) as exc:
        logger.info("无法读取 %s 的登录状态: %s", agent_id, exc)
        return AccountStatus(UNKNOWN)


class AccountStatuses:
    """Remembers what the agents reported, since asking one starts its CLI."""

    def __init__(self) -> None:
        self._known: dict[str, tuple[float, AccountStatus]] = {}
        self._reading: dict[str, asyncio.Task[None]] = {}

    def get(self, agent_id: str, *, max_age: float) -> tuple[AccountStatus | None, bool]:
        """The last known status, and whether a newer one is on its way."""
        known = self._known.get(agent_id)
        if known is None or time.monotonic() - known[0] > max_age:
            if agent_id not in self._reading:
                self._reading[agent_id] = asyncio.create_task(self._read(agent_id), name=f"agent-account-{agent_id}")
        return known[1] if known is not None else None, agent_id in self._reading

    async def first(self, agent_id: str) -> AccountStatus | None:
        """The last known status, waiting for the agent's answer when there is none yet."""
        self.get(agent_id, max_age=float("inf"))
        reading = self._reading.get(agent_id)
        if agent_id not in self._known and reading is not None:
            await asyncio.wait({reading}, timeout=_COMMAND_TIMEOUT_SECONDS)
        return self.known(agent_id)

    def known(self, agent_id: str) -> AccountStatus | None:
        """The last known status, without asking again."""
        known = self._known.get(agent_id)
        return known[1] if known is not None else None

    async def _read(self, agent_id: str) -> None:
        try:
            self._known[agent_id] = (time.monotonic(), await read_account(agent_id))
        finally:
            self._reading.pop(agent_id, None)

    def forget(self, agent_id: str) -> None:
        self._known.pop(agent_id, None)

    async def aclose(self) -> None:
        for task in list(self._reading.values()):
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task


class CodexSignIn:
    """One ChatGPT sign-in at a time: a link and a code that work in any browser.

    Codex does the whole exchange itself and stores the result; Orbit only shows the code.
    """

    def __init__(self, on_success: Callable[[], None]) -> None:
        self._on_success = on_success
        self._client: CodexServerClient | None = None
        self._task: asyncio.Task[None] | None = None
        self._payload: dict[str, Any] | None = None
        self._lock = asyncio.Lock()

    def payload(self) -> dict[str, Any] | None:
        return dict(self._payload) if self._payload is not None else None

    async def start(self, _terminal: SignInTerminal | None = None) -> None:
        async with self._lock:
            if self._payload is not None and self._payload["state"] == "waiting":
                return
            await self._stop()
            try:
                client = await _open_codex()
            except CodexServerError as exc:
                raise ProviderError("agent_sign_in_failed", f"无法启动 Codex 登录：{exc}", status=409) from exc
            try:
                answer = await client.request("account/login/start", {"type": "chatgptDeviceCode"})
                login_id, url, code = (str(answer.get(name) or "") for name in ("loginId", "verificationUrl", "userCode"))
                if not (login_id and url.startswith("https://") and code):
                    raise CodexServerError("当前 Codex 版本不支持设备码登录")
            except BaseException as exc:
                await client.close()
                if isinstance(exc, CodexServerError):
                    raise ProviderError(
                        "agent_sign_in_failed", f"Codex 登录失败：{exc.server_message or exc}", status=409,
                    ) from exc
                raise
            expires_at = datetime.now(timezone.utc) + _SIGN_IN_TIMEOUT
            self._payload = {"state": "waiting", "url": url, "code": code, "expires_at": expires_at.isoformat()}
            self._client = client
            self._task = asyncio.create_task(self._wait(client, login_id), name="codex-sign-in")

    @staticmethod
    async def _outcome(client: CodexServerClient, login_id: str) -> dict[str, Any]:
        async for packet in client.events():
            params = packet.get("params") or {}
            if packet.get("method") == "account/login/completed" and params.get("loginId") == login_id:
                if params.get("success"):
                    return {"state": "done"}
                return {"state": "failed", "message": str(params.get("error") or "Codex 没有完成登录")[:300]}
        raise CodexServerError("Codex 没有完成登录")

    async def _wait(self, client: CodexServerClient, login_id: str) -> None:
        try:
            outcome = await asyncio.wait_for(self._outcome(client, login_id), _SIGN_IN_TIMEOUT.total_seconds())
        except asyncio.TimeoutError:
            outcome = {"state": "failed", "message": _SIGN_IN_TIMED_OUT}
        except CodexServerError as exc:
            outcome = {"state": "failed", "message": str(exc)[:300]}
        self._payload = outcome
        if outcome["state"] == "done":
            self._on_success()
        await client.close()

    async def cancel(self) -> None:
        async with self._lock:
            await self._stop()

    async def _stop(self) -> None:
        task, client = self._task, self._client
        self._task = self._client = self._payload = None
        if task is not None and not task.done():
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
        if client is not None:
            await client.close()


@dataclass(frozen=True)
class SignInTerminal:
    """The person's own terminal in which a sign-in command runs."""

    manager: TerminalSessionManager
    user_id: int
    owner_id: str

    async def open(self, process_factory: Callable[[], PtyWrapper]) -> None:
        await self.manager.create(
            self.user_id, self.owner_id, cwd=str(Path.home()), shell_type="", cols=None, rows=None,
            process_factory=process_factory,
        )

    async def close(self) -> None:
        await self.manager.close(self.user_id, self.owner_id)


class TerminalSignIn:
    """An agent's own sign-in command. The person answers it; Orbit only learns how it ended."""

    def __init__(self, agent_id: str, on_success: Callable[[], None]) -> None:
        self._agent_id = agent_id
        self._on_success = on_success
        self._terminal: SignInTerminal | None = None
        self._task: asyncio.Task[None] | None = None
        self._payload: dict[str, Any] | None = None
        self._lock = asyncio.Lock()

    def payload(self) -> dict[str, Any] | None:
        return dict(self._payload) if self._payload is not None else None

    async def start(self, terminal: SignInTerminal | None = None) -> None:
        if terminal is None:
            raise ProviderError("agent_sign_in_failed", "该智能体需要在终端里登录")
        argv = [*build_executable_invocation(agent_executable(self._agent_id)), *_SIGN_IN_COMMANDS[self._agent_id]]
        started: list[PtyWrapper] = []

        def launch() -> PtyWrapper:
            started.append(create_command_process(argv, str(Path.home()), config.build_cli_environment()))
            return started[0]

        async with self._lock:
            await self._stop()
            try:
                await terminal.open(launch)
            except TerminalLaunchError as exc:
                raise ProviderError("agent_sign_in_failed", str(exc), status=409) from exc
            self._terminal, self._payload = terminal, {"state": "waiting"}
            self._task = asyncio.create_task(self._wait(terminal, started[0]), name=f"{self._agent_id}-sign-in")

    async def _wait(self, terminal: SignInTerminal, process: PtyWrapper) -> None:
        deadline = time.monotonic() + _SIGN_IN_TIMEOUT.total_seconds()
        while (code := process.exit_code()) is None:
            if time.monotonic() > deadline:
                await terminal.close()
                self._payload = {"state": "failed", "message": _SIGN_IN_TIMED_OUT}
                return
            await asyncio.sleep(0.3)
        self._payload = {"state": "done" if code == 0 else "failed"}
        if code == 0:
            self._on_success()

    async def cancel(self) -> None:
        async with self._lock:
            await self._stop()

    async def _stop(self) -> None:
        task, terminal = self._task, self._terminal
        self._task = self._terminal = self._payload = None
        if task is not None and not task.done():
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
        if terminal is not None:
            await terminal.close()

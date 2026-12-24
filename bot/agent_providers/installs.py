"""Installing an agent that this computer does not have.

Every agent goes where its vendor's own installer puts it, so terminals and later updates find
it as well. An install either leaves an agent that starts, or none.
"""

from __future__ import annotations

import asyncio
import contextlib
import errno
import hashlib
import logging
import os
import re
import shutil
import subprocess
import tarfile
import tempfile
import time
import zipfile
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, TypeVar
from urllib.request import getproxies

from aiohttp import ClientError, ClientResponseError, ClientSession, ClientTimeout

from bot import config
from bot.deepseek_cli import build_deepseek_invocation
from bot.opencode_cli import probe_opencode_major_version
from bot.platform import executables
from bot.platform.processes import (
    build_hidden_process_kwargs, build_subprocess_group_kwargs, terminate_async_process_tree,
)
from bot.runtime_paths import TCB_PORTABLE_ROOT_ENV

from .catalog import AGENTS
from .launch import agent_executable, is_installed
from .releases import (
    FILE_HEADERS, GITHUB, NPM_PACKAGES, SOURCES, Download, Release, Source, download_size, find_release, is_one_program, measure,
)
from .store import ProviderError


logger = logging.getLogger(__name__)

WAITING = "waiting"
RUNNING = "running"
FAILED = "failed"

# Without an answer until then, nobody would want to download an agent there.
_CHECK_SECONDS = 20.0
_NETWORK_TIMEOUT = ClientTimeout(total=None, sock_connect=15, sock_read=30)
# A download that stands still is taken up again, each time after a longer pause.
_ATTEMPTS = 4
_RETRY_SECONDS = 1.0
_CHUNK_BYTES = 1024 * 1024
_START_SECONDS = 60.0
_NPM_CACHE = "cache"
_NPM_POLL_SECONDS = 1.0
# npm unpacks and builds without a sign of life.
_NPM_QUIET_SECONDS = 600.0
_NPM_ERROR_RE = re.compile(r"^npm (?:error|ERR!) ?(.*)$", re.MULTILINE)
_UNREACHABLE_CODES = {
    "ECONNREFUSED", "ECONNRESET", "EAI_AGAIN", "ENETUNREACH", "ENOTFOUND", "ERR_SOCKET_TIMEOUT", "ETIMEDOUT",
}
_MAX_MESSAGE = 300

_Result = TypeVar("_Result")


@dataclass
class _Install:
    source: Source
    state: str = WAITING
    done: int = 0
    total: int | None = None
    # How many packages npm has looked up, which can take minutes before it downloads the first.
    found: int = 0
    message: str = ""
    cancelled: bool = False
    task: asyncio.Task[None] = field(init=False)

    def payload(self) -> dict[str, Any]:
        done = self.done if self.total is None else min(self.done, self.total)
        return {
            "source": self.source.id, "state": self.state, "done": done, "total": self.total,
            **({"found": self.found} if self.found else {}), **({"message": self.message} if self.message else {}),
        }


def _failed(message: str) -> ProviderError:
    return ProviderError("agent_install_failed", message[:_MAX_MESSAGE], status=409)


def _explain(exc: BaseException, source: Source) -> str:
    if isinstance(exc, ProviderError):
        return exc.message
    if isinstance(exc, ClientResponseError):
        if source.id == GITHUB and exc.status in (403, 429):
            # So many questions an hour, counted for everybody behind the same address.
            return "GitHub 暂时限制了访问次数，请稍后再试"
        return f"{source.host} 返回 HTTP {exc.status}"
    if isinstance(exc, asyncio.TimeoutError):
        return f"连接 {source.host} 超时"
    if isinstance(exc, ClientError):
        return f"无法连接 {source.host}"
    if isinstance(exc, OSError):
        if exc.errno == errno.ENOSPC:
            return "磁盘空间不足"
        if exc.errno in (errno.EACCES, errno.EPERM):
            return f"没有权限写入 {exc.filename}"
        return str(exc)
    # The vendor or the mirror changed what it hands out.
    return f"{source.host} 返回了无法识别的内容"


async def _to_the_end(work: Awaitable[_Result]) -> _Result:
    """Wait for a step that must not stop halfway: an install ends only after it, however often it is cancelled."""
    step = asyncio.ensure_future(work)
    cancelled: asyncio.CancelledError | None = None
    while not step.done():
        try:
            await asyncio.wait({step})
        except asyncio.CancelledError as exc:
            cancelled = exc
    if cancelled is not None:
        step.exception()
        raise cancelled
    return step.result()


def _of_any_length(path: Path) -> str:
    """The form of a path that Windows also opens when it is longer than 260 characters, as those in npm's cache are."""
    # A path that begins with two backslashes has that form already, or leads to another computer.
    return str(path) if os.name != "nt" or str(path).startswith("\\\\") else f"\\\\?\\{path}"


def _remove(folder: Path) -> None:
    shutil.rmtree(_of_any_length(folder), ignore_errors=True)


def _run(command: list[str], environment: Mapping[str, str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command, stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", errors="replace",
        env=environment, cwd=str(Path.home()), timeout=_START_SECONDS, **build_hidden_process_kwargs(),
    )


def _start_problem(agent_id: str, program: str) -> str:
    """Why an agent does not start the way chats start it; empty when it does."""
    try:
        if agent_id == "deepseek":
            # Its own command does nothing, and reports success, on Node.js before 22.18.
            command = build_deepseek_invocation(program, {})
        else:
            command = executables.build_executable_invocation(program)
        completed = _run([*command, "--version"], config.build_cli_environment())
    except subprocess.TimeoutExpired:
        return "没有响应"
    except OSError as exc:
        return exc.strerror or str(exc)
    except ValueError as exc:
        return str(exc)
    if completed.returncode == 0:
        return ""
    lines = [line.strip() for line in f"{completed.stdout}\n{completed.stderr}".splitlines() if line.strip()]
    return next((line for line in lines if "error" in line.lower()), lines[-1] if lines else f"退出码 {completed.returncode}")


# ---- agents that are one program -------------------------------------------------------------


def _place(agent_id: str, version: str) -> tuple[Path, Path | None]:
    """Where the vendor's installer puts the program, and a name for it where terminals look."""
    home = Path.home()
    commands = home / ".local" / "bin"
    if agent_id == "claude":
        return home / ".local" / "share" / "claude" / "versions" / version, commands / "claude"
    if agent_id == "opencode":
        return home / ".opencode" / "bin" / "opencode", commands / "opencode"
    if os.name == "nt":
        return Path(os.environ.get("LOCALAPPDATA") or home / "AppData" / "Local") / "agy" / "bin" / "agy.exe", None
    return commands / "agy", None


def _unpack(file: Path, download: Download, program: Path) -> None:
    """Take the program out of a download; nothing else of an archive is written."""
    if not download.member:
        shutil.copyfile(file, program)
        return
    if download.url.endswith(".zip"):
        with zipfile.ZipFile(file) as archive, archive.open(download.member) as packed, program.open("wb") as target:
            shutil.copyfileobj(packed, target, _CHUNK_BYTES)
        return
    with tarfile.open(file, "r|gz") as archive:
        for member in archive:
            if member.name == download.member and member.isfile():
                with archive.extractfile(member) as packed, program.open("wb") as target:
                    shutil.copyfileobj(packed, target, _CHUNK_BYTES)
                return
    raise KeyError(download.member)


def _put_in_place(agent_id: str, release: Release, file: Path, install: _Install) -> None:
    program, link = _place(agent_id, release.version)
    program.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".orbit-", dir=program.parent, ignore_cleanup_errors=True) as folder:
        fresh = Path(folder) / f"{agent_id}{program.suffix if os.name == 'nt' else ''}"
        _unpack(file, release.downloads[0], fresh)
        fresh.chmod(0o755)
        problem = _start_problem(agent_id, str(fresh))
        if problem:
            raise _failed(f"无法在本机启动：{problem}")
        if install.cancelled:
            return
        os.replace(fresh, program)
    if link is not None and not link.exists():
        link.parent.mkdir(parents=True, exist_ok=True)
        # What it led to is gone.
        link.unlink(missing_ok=True)
        link.symlink_to(program)
    if os.name == "nt":
        with contextlib.suppress(OSError, subprocess.SubprocessError):
            # The vendor's own step, which adds the folder to the user's PATH.
            _run([str(program), "install"], config.build_cli_environment())


def _replaced_version(agent_id: str) -> str:
    """The older OpenCode where the new one goes. Orbit cannot use it, so it counts as missing."""
    if agent_id != "opencode" or not is_one_program(agent_id):
        return ""
    program, _link = _place(agent_id, "")
    return probe_opencode_major_version(str(program))[1] if program.is_file() else ""


# ---- agents from npm -------------------------------------------------------------------------


def _find_npm() -> list[str]:
    npm = executables.resolve_cli_executable("npm")
    if not npm:
        raise _failed("需要 Node.js，本机没有找到 npm")
    return executables.build_executable_invocation(npm)


def _is_writable(folder: Path) -> bool:
    while not os.path.exists(folder):
        folder = folder.parent
    try:
        with tempfile.TemporaryFile(dir=folder):
            return True
    except OSError:
        return False


def _npm_prefix(npm: list[str], environment: Mapping[str, str]) -> Path:
    """npm's folder for global programs, or the user's own where npm may not write or Orbit does not look."""
    windows = os.name == "nt"
    own = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming") / "npm" if windows else Path.home() / ".local"
    try:
        lines = _run([*npm, "prefix", "--global"], environment).stdout.split("\n")
    except (OSError, subprocess.SubprocessError):
        return own
    prefix = Path(next((line.strip() for line in reversed(lines) if line.strip()), own))
    programs, packages = (prefix, prefix / "node_modules") if windows else (prefix / "bin", prefix / "lib" / "node_modules")
    portable = os.environ.get(TCB_PORTABLE_ROOT_ENV, "").strip()
    if portable and prefix.is_relative_to(portable):
        # It belongs to Orbit's package and would not survive the next one.
        return own
    usable = executables.is_searched_for_executables(str(programs)) and _is_writable(programs) and _is_writable(packages)
    return prefix if usable else own


def _npm_progress(cache: Path) -> tuple[int, int]:
    """How many packages npm has looked up, and the size of those it has downloaded. Its cache holds both."""
    found = done = 0
    for folder, _folders, names in os.walk(_of_any_length(cache)):
        for name in names:
            with contextlib.suppress(OSError), open(os.path.join(folder, name), "rb") as file:
                start = file.read(2)
                if start == b"\x1f\x8b":
                    done += os.fstat(file.fileno()).st_size
                elif start.startswith(b"{"):
                    found += 1
    return found, done


def _npm_problem(output: str, source: Source) -> str:
    lines = [line.strip() for line in _NPM_ERROR_RE.findall(output) if line.strip()]
    facts = {name: value.strip() for name, _, value in (line.partition(" ") for line in reversed(lines))}
    code, path = facts.get("code", ""), facts.get("path", "")
    if code in _UNREACHABLE_CODES:
        return f"无法连接 {source.host}"
    if code == "ENOSPC":
        return "磁盘空间不足"
    if code in ("EACCES", "EPERM") and path:
        return f"没有权限写入 {path}"
    if code == "EEXIST" and path:
        return f"{path} 已存在，请先移除它"
    told = [line for line in lines if not line.startswith(("code ", "errno ", "syscall ", "A complete log"))]
    return " ".join(told) or "npm 没有完成安装"


def _node_mismatch(release: Release) -> str:
    """What the vendor wants of Node.js and what chats would start the agent with."""
    if not release.node:
        return ""
    environment = config.build_cli_environment()
    node = shutil.which("node", path=environment.get("PATH"))
    try:
        found = _run([node, "--version"], environment).stdout.strip() if node else "没有找到 node"
    except (OSError, subprocess.SubprocessError):
        return ""
    return f"（需要 Node.js {release.node}，本机{'' if node is None else '是 '}{found}）"


class AgentInstalls:
    """Installs one agent at a time and remembers how far each one is."""

    def __init__(self, folder: Path, on_installed: Callable[[str], None]) -> None:
        self._folder = folder
        self._on_installed = on_installed
        self._installs: dict[str, _Install] = {}
        self._lock = asyncio.Lock()

    def clear_leftovers(self) -> None:
        """Remove what a host that was stopped during an install left behind."""
        _remove(self._folder)

    def is_busy(self, agent_id: str = "") -> bool:
        installs = [self._installs.get(agent_id)] if agent_id else self._installs.values()
        return any(install is not None and install.state != FAILED for install in installs)

    def payload(self, agent_id: str) -> dict[str, Any]:
        """What the page shows about a missing agent."""
        install = self._installs.get(agent_id)
        payload: dict[str, Any] = {
            "sources": [{"id": source.id, "name": source.name, "host": source.host} for source in SOURCES[agent_id]],
            "install": install.payload() if install is not None else None,
        }
        if is_one_program(agent_id):
            if replaced := _replaced_version(agent_id):
                payload["replaces"] = replaced
        else:
            try:
                _find_npm()
            except ProviderError as exc:
                payload["problem"] = exc.message
        return payload

    async def _source(self, agent_id: str, source_id: Any) -> Source:
        """One of the places where an agent that is missing can come from."""
        if agent_id not in SOURCES:
            raise ProviderError("agent_not_found", "未知的智能体", status=404)
        source = next((item for item in SOURCES[agent_id] if item.id == source_id), None)
        if source is None:
            raise ProviderError("agent_source_unknown", "未知的安装来源")
        if not self.is_busy(agent_id) and await asyncio.to_thread(is_installed, agent_id):
            raise ProviderError("agent_installed", f"{AGENTS[agent_id].name} 已经安装", status=409)
        return source

    @staticmethod
    def _session() -> ClientSession:
        return ClientSession(timeout=_NETWORK_TIMEOUT, trust_env=True, read_bufsize=_CHUNK_BYTES)

    async def check(self, agent_id: str, source_id: Any) -> dict[str, Any]:
        """Ask a source what it has for this computer and how fast it is from here."""
        source = await self._source(agent_id, source_id)
        try:
            async with self._session() as session:
                return await asyncio.wait_for(measure(session, agent_id, source), _CHECK_SECONDS)
        except Exception as exc:
            logger.info("无法从 %s 读取 %s 的版本: %r", source.host, AGENTS[agent_id].name, exc)
            raise ProviderError("agent_source_unavailable", _explain(exc, source), status=409) from exc

    async def start(self, agent_id: str, source_id: Any) -> None:
        if (install := self._installs.get(agent_id)) is not None and install.cancelled:
            # Wanted again before the last of the cancelled one is gone.
            await self.cancel(agent_id)
        source = await self._source(agent_id, source_id)
        if self.is_busy(agent_id):
            return
        install = self._installs[agent_id] = _Install(source)
        install.task = asyncio.create_task(self._carry_out(agent_id, install), name=f"agent-install-{agent_id}")

    async def cancel(self, agent_id: str) -> None:
        """Stop an install and wait until nothing of it is left, or forget one that failed."""
        install = self._installs.get(agent_id)
        if install is None:
            return
        install.cancelled = True
        if not install.task.done():
            install.task.cancel()
            await asyncio.wait({install.task})
        if self._installs.get(agent_id) is install:
            del self._installs[agent_id]

    async def aclose(self) -> None:
        await asyncio.gather(*map(self.cancel, list(self._installs)))

    async def _carry_out(self, agent_id: str, install: _Install) -> None:
        name, source = AGENTS[agent_id].name, install.source
        try:
            async with self._lock:
                install.state = RUNNING
                logger.info("开始安装 %s（来源 %s）", name, source.host)
                self._folder.mkdir(parents=True, exist_ok=True)
                folder = Path(tempfile.mkdtemp(dir=self._folder))
                try:
                    async with self._session() as session:
                        release = await find_release(session, agent_id, source)
                        work = self._install_program if is_one_program(agent_id) else self._install_from_npm
                        await work(session, agent_id, release, install, folder)
                finally:
                    await _to_the_end(asyncio.to_thread(_remove, folder))
        except Exception as exc:
            logger.warning("安装 %s 失败: %r", name, exc)
            install.state, install.message = FAILED, _explain(exc, source)[:_MAX_MESSAGE]
            return
        logger.info("已安装 %s %s", name, release.version)
        if self._installs.get(agent_id) is install:
            del self._installs[agent_id]
        self._on_installed(agent_id)

    async def _install_program(
        self, session: ClientSession, agent_id: str, release: Release, install: _Install, folder: Path,
    ) -> None:
        file = folder / "download"
        await self._download(session, release.downloads[0], file, install)
        await _to_the_end(asyncio.to_thread(_put_in_place, agent_id, release, file, install))

    @staticmethod
    async def _download(session: ClientSession, download: Download, file: Path, install: _Install) -> None:
        """Fetch a file, taking it up again where the connection broke, and check that it is the right one."""
        digest, failures = hashlib.new(download.algorithm), 0
        with file.open("wb") as output:

            def keep(data: bytes) -> None:
                output.write(data)
                digest.update(data)

            while install.total is None or install.done < install.total:
                headers = {**FILE_HEADERS, **({"Range": f"bytes={install.done}-"} if install.done else {})}
                try:
                    async with session.get(download.url, headers=headers) as response:
                        response.raise_for_status()
                        if install.done and response.status != 206:
                            # This server only starts again from the beginning.
                            output.seek(0)
                            output.truncate()
                            digest, install.done = hashlib.new(download.algorithm), 0
                        if response.content_length is not None:
                            install.total = install.done + response.content_length
                        async for data in response.content.iter_chunked(_CHUNK_BYTES):
                            await _to_the_end(asyncio.to_thread(keep, data))
                            install.done += len(data)
                            failures = 0
                    break
                except (ClientError, asyncio.TimeoutError) as exc:
                    failures += 1
                    # Who refuses will refuse again; a server in trouble may be back in a moment.
                    refused = isinstance(exc, ClientResponseError) and exc.status < 500
                    if refused or failures == _ATTEMPTS:
                        raise
                    await asyncio.sleep(failures * _RETRY_SECONDS)
        if digest.hexdigest() != download.digest.lower():
            raise _failed("下载的文件与发布的不一致")

    async def _install_from_npm(
        self, session: ClientSession, agent_id: str, release: Release, install: _Install, folder: Path,
    ) -> None:
        package, npm = NPM_PACKAGES[agent_id], await asyncio.to_thread(_find_npm)
        install.total = await download_size(session, release)
        environment = config.build_cli_environment()
        # npm itself is a script that Node.js runs, and stands next to it.
        environment["PATH"] = os.pathsep.join((os.path.dirname(npm[-1]), environment.get("PATH", "")))
        for scheme in ("http", "https"):
            # Orbit also uses the proxy that Windows or macOS is set to, which npm does not know.
            if proxy := getproxies().get(scheme):
                environment[f"{scheme}_proxy"] = proxy
        prefix = await asyncio.to_thread(_npm_prefix, npm, environment)

        async def run(*arguments: str) -> None:
            await self._run_npm([
                *npm, *arguments, "--global", f"--prefix={prefix}", f"--cache={folder / _NPM_CACHE}",
                "--no-audit", "--no-fund", "--no-update-notifier", "--loglevel=warn",
            ], environment, install, folder)

        def problem() -> str:
            try:
                reason = _start_problem(agent_id, agent_executable(agent_id))
            except ProviderError as exc:
                reason = exc.message
            return f"无法在本机启动：{reason}{_node_mismatch(release)}" if reason else ""

        try:
            await run(
                "install", f"{package.name}@{release.version}", f"--registry={install.source.url}", "--include=optional",
                "--ignore-scripts=false", *([f"--allow-scripts={','.join(package.scripts)}"] if package.scripts else []),
            )
            if reason := await _to_the_end(asyncio.to_thread(problem)):
                raise _failed(reason)
        except BaseException:
            # npm takes back what fails, but neither what is interrupted nor what does not start.
            with contextlib.suppress(Exception):
                await _to_the_end(run("uninstall", package.name))
            raise

    @staticmethod
    async def _run_npm(command: list[str], environment: Mapping[str, str], install: _Install, folder: Path) -> None:
        log = folder / "npm.log"
        with log.open("wb") as output:
            process = await asyncio.create_subprocess_exec(
                *command, cwd=str(folder), env=environment, stdin=asyncio.subprocess.DEVNULL, stdout=output,
                stderr=asyncio.subprocess.STDOUT, **build_subprocess_group_kwargs(), **build_hidden_process_kwargs(),
            )
        moved = time.monotonic()
        try:
            while process.returncode is None:
                with contextlib.suppress(asyncio.TimeoutError):
                    await asyncio.wait_for(process.wait(), _NPM_POLL_SECONDS)
                progress = await _to_the_end(asyncio.to_thread(_npm_progress, folder / _NPM_CACHE))
                if progress != (install.found, install.done):
                    (install.found, install.done), moved = progress, time.monotonic()
                elif time.monotonic() - moved > _NPM_QUIET_SECONDS:
                    raise _failed("npm 长时间没有进展")
        finally:
            await _to_the_end(terminate_async_process_tree(process))
        if process.returncode:
            text = await asyncio.to_thread(log.read_text, encoding="utf-8", errors="replace")
            logger.warning("npm 失败（退出码 %s）: %s", process.returncode, text[-4000:])
            raise _failed(_npm_problem(text, install.source))

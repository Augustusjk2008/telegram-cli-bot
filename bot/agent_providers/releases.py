"""Where a missing agent can be downloaded from, and which build of it fits this computer."""

from __future__ import annotations

import asyncio
import base64
import json
import os
import platform
import re
import subprocess
import sys
import time
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Any
from urllib.parse import urlsplit

from aiohttp import ClientSession, ClientTimeout

from .catalog import OFFICIAL
from .store import ProviderError


GITHUB = "github"
_ANTIGRAVITY_MANIFESTS = "https://antigravity-cli-auto-updater-974169037036.us-central1.run.app/manifests"
_ANTIGRAVITY_RELEASES = "https://api.github.com/repos/google-antigravity/antigravity-cli/releases/latest"

_ANSWER_TIMEOUT = ClientTimeout(total=30)
# A connection over a long distance needs up to three seconds to get up to speed.
_SAMPLE_SECONDS = 3.0
_SAMPLE_BYTES = 16 * 1024 * 1024
_WINDOW_SECONDS = 0.5
# A digest is about the file as the vendor stored it.
FILE_HEADERS = {"Accept-Encoding": "identity"}
# It becomes part of a path and of a command.
_VERSION_RE = re.compile(r"\d+\.\d+\.\d+[0-9A-Za-z.+-]*")


@dataclass(frozen=True)
class Source:
    id: str
    name: str
    url: str

    @property
    def host(self) -> str:
        return urlsplit(self.url).netloc


_NPM_SOURCES = (
    Source(OFFICIAL, "官方", "https://registry.npmjs.org"),
    Source("npmmirror", "国内镜像", "https://registry.npmmirror.com"),
)
SOURCES: Mapping[str, tuple[Source, ...]] = MappingProxyType({
    "claude": _NPM_SOURCES,
    "codex": _NPM_SOURCES,
    "opencode": _NPM_SOURCES,
    "deepseek": _NPM_SOURCES,
    # Not on npm, and without a mirror in China.
    "antigravity": (
        Source(OFFICIAL, "官方", "https://storage.googleapis.com"), Source(GITHUB, "GitHub", "https://github.com"),
    ),
})


@dataclass(frozen=True)
class NpmPackage:
    name: str
    # How the packages with its builds begin; empty when one package runs everywhere.
    builds: str = ""
    windows: str = "win32"
    # The whole agent, when it is one file of such a build.
    program: str = ""
    # There are builds of their own for processors without AVX2.
    baseline: bool = False
    # Packages that finish their installation themselves. npm 12 lets only the named ones do it.
    scripts: tuple[str, ...] = ()


NPM_PACKAGES: Mapping[str, NpmPackage] = MappingProxyType({
    "claude": NpmPackage(
        "@anthropic-ai/claude-code", "@anthropic-ai/claude-code", program="package/claude", scripts=("@anthropic-ai/claude-code",),
    ),
    "codex": NpmPackage("@openai/codex", "@openai/codex"),
    "opencode": NpmPackage(
        "@opencode/cli", "@opencode/cli", windows="windows", program="package/bin/opencode", baseline=True, scripts=("@opencode/cli",),
    ),
    "deepseek": NpmPackage(
        "@deepseek-ai/dsh", scripts=("@deepseek-ai/dsh-subprocess-local", "koffi", "node-pty", "protobufjs"),
    ),
})


@dataclass(frozen=True)
class Download:
    url: str
    algorithm: str
    digest: str
    # The program inside the archive; empty when the download is the program.
    member: str = ""


@dataclass(frozen=True)
class Release:
    version: str
    downloads: tuple[Download, ...]
    # The versions of Node.js that the vendor wants.
    node: str = ""
    # Whether the downloads are, but for a little, everything that is needed.
    whole: bool = True


def is_one_program(agent_id: str) -> bool:
    """Whether the agent is a single file that Orbit can put in place without npm.

    On Windows only npm's folder is sure to be on ``PATH``.
    """
    return agent_id == "antigravity" or (os.name != "nt" and bool(NPM_PACKAGES[agent_id].program))


# ---- this computer ---------------------------------------------------------------------------


def _sysctl(name: str) -> str:
    try:
        return subprocess.run(["sysctl", "-n", name], capture_output=True, text=True, timeout=5).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def this_machine() -> tuple[str, str]:
    """The system and the processor, by the names that npm uses."""
    system = sys.platform
    processor = {"x86_64": "x64", "amd64": "x64", "aarch64": "arm64", "arm64": "arm64"}.get(platform.machine().lower(), "")
    if system == "darwin" and processor == "x64" and _sysctl("sysctl.proc_translated") == "1":
        # An Apple processor that runs a Python for Intel.
        processor = "arm64"
    if system not in ("linux", "darwin", "win32") or not processor:
        raise ProviderError(
            "agent_install_unsupported", f"没有适合这台电脑的版本（{platform.system()} {platform.machine()}）", status=409,
        )
    return system, processor


def _has_avx2(system: str) -> bool:
    if system == "darwin":
        return _sysctl("hw.optional.avx2_0") == "1"
    try:
        return "avx2" in Path("/proc/cpuinfo").read_text(encoding="utf-8", errors="replace").split()
    except OSError:
        return False


def _build_name(package: NpmPackage, exact: bool) -> str:
    """The build for this computer; npm finds the exact one by itself."""
    system, processor = this_machine()
    name = f"{package.builds}-{package.windows if system == 'win32' else system}-{processor}"
    if exact:
        if package.baseline and processor == "x64" and not _has_avx2(system):
            name += "-baseline"
        if system == "linux" and platform.libc_ver()[0] != "glibc":
            name += "-musl"
    return name


# ---- what a source offers --------------------------------------------------------------------


async def _read_json(session: ClientSession, url: str) -> Any:
    async with session.get(url, timeout=_ANSWER_TIMEOUT) as response:
        response.raise_for_status()
        return json.loads(await response.read())


def _checked(version: Any) -> str:
    if not _VERSION_RE.fullmatch(str(version)):
        raise ValueError(f"unexpected version: {version!r}")
    return str(version)


def _npm_download(document: Mapping[str, Any], member: str) -> Download:
    """npm writes a digest as ``sha512-<base64>``."""
    digests = dict(item.partition("-")[::2] for item in document["dist"]["integrity"].split())
    return Download(document["dist"]["tarball"], "sha512", base64.b64decode(digests["sha512"]).hex(), member)


async def _npm_release(session: ClientSession, agent_id: str, registry: str) -> Release:
    package = NPM_PACKAGES[agent_id]
    newest = await _read_json(session, f"{registry}/{package.name}/latest")
    version, node = _checked(newest["version"]), str((newest.get("engines") or {}).get("node") or "")
    if not package.builds:
        # npm finds out by itself what else it takes.
        return Release(version, (_npm_download(newest, ""),), node, whole=False)
    exact = is_one_program(agent_id)
    name = await asyncio.to_thread(_build_name, package, exact)
    # npm gets every build that might fit.
    builds = {
        build: spec for build, spec in newest["optionalDependencies"].items()
        if build == name or (not exact and build.startswith(f"{name}-"))
    }
    if not builds:
        raise ProviderError("agent_install_unsupported", f"没有适合这台电脑的版本（{name}）", status=409)

    async def read(build: str, spec: str) -> Download:
        if spec.startswith("npm:"):
            build, _, spec = spec[len("npm:"):].rpartition("@")
        return _npm_download(await _read_json(session, f"{registry}/{build}/{spec}"), package.program)

    return Release(version, tuple(await asyncio.gather(*(read(*item) for item in builds.items()))), node)


async def _antigravity_release(session: ClientSession, source_id: str) -> Release:
    system, processor = await asyncio.to_thread(this_machine)
    system = "windows" if system == "win32" else system
    member = "antigravity.exe" if system == "windows" else "antigravity"
    if source_id == GITHUB:
        answer = await _read_json(session, _ANTIGRAVITY_RELEASES)
        wanted = f"agy_cli_{'mac' if system == 'darwin' else system}_{processor}."
        asset = next((item for item in answer["assets"] if item["name"].startswith(wanted)), None)
        if asset is None:
            raise ProviderError("agent_install_unsupported", f"没有适合这台电脑的版本（{system} {processor}）", status=409)
        algorithm, _, digest = asset["digest"].partition(":")
        download = Download(asset["browser_download_url"], algorithm, digest, member)
        return Release(_checked(answer["tag_name"].removeprefix("v")), (download,))
    manifest = await _read_json(session, f"{_ANTIGRAVITY_MANIFESTS}/{system}_{'amd64' if processor == 'x64' else processor}.json")
    # Google hands out the bare program on Windows.
    download = Download(manifest["url"], "sha512", manifest["sha512"], "" if manifest["url"].endswith(".exe") else member)
    return Release(_checked(manifest["version"]), (download,))


async def find_release(session: ClientSession, agent_id: str, source: Source) -> Release:
    """The newest version at a source, and what has to be downloaded for this computer."""
    if agent_id == "antigravity":
        return await _antigravity_release(session, source.id)
    return await _npm_release(session, agent_id, source.url)


async def _size(session: ClientSession, url: str) -> int | None:
    async with session.get(url, headers=FILE_HEADERS) as response:
        response.raise_for_status()
        return response.content_length


async def download_size(session: ClientSession, release: Release) -> int | None:
    """How much there is to download; ``None`` when only npm finds out."""
    if not release.whole:
        return None
    sizes = await asyncio.gather(*(_size(session, item.url) for item in release.downloads))
    return None if None in sizes else sum(sizes)


async def _speed(session: ClientSession, url: str) -> int:
    """The bytes per second that a download gets to: the fastest half second of its beginning."""
    received: Counter[int] = Counter()
    async with session.get(url, headers=FILE_HEADERS) as response:
        response.raise_for_status()
        started = time.monotonic()
        while received.total() < _SAMPLE_BYTES and (left := started + _SAMPLE_SECONDS - time.monotonic()) > 0:
            try:
                data = await asyncio.wait_for(response.content.readany(), left)
            except asyncio.TimeoutError:
                break
            if not data:
                break
            received[int((time.monotonic() - started) / _WINDOW_SECONDS)] += len(data)
        elapsed = time.monotonic() - started
    if elapsed < _WINDOW_SECONDS:
        return round(received.total() / max(elapsed, 0.001))
    return round(max(received[window] for window in range(int(elapsed / _WINDOW_SECONDS))) / _WINDOW_SECONDS)


async def measure(session: ClientSession, agent_id: str, source: Source) -> dict[str, Any]:
    """What a source has for this computer, and how fast it is from here."""
    release = await find_release(session, agent_id, source)
    size, speed = await asyncio.gather(download_size(session, release), _speed(session, release.downloads[0].url))
    return {"version": release.version, "size": size, "speed": speed}

"""Installing a missing agent: the right build, from where the user chose, and all of it or nothing."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import io
import os
import platform
import sys
import tarfile
from pathlib import Path
from types import SimpleNamespace

import pytest
import pytest_asyncio
from aiohttp import ClientSession, web
from aiohttp.test_utils import TestServer

from bot.agent_providers import installs, launch, releases
from bot.agent_providers.installs import AgentInstalls
from bot.agent_providers.releases import Source, find_release
from bot.agent_providers.store import ProviderError


posix = pytest.mark.skipif(os.name == "nt", reason="uses shell scripts as programs")

STARTS = "#!/bin/sh\necho 2.1.0\n"
FAILS = "#!/bin/sh\necho 'node: missing GLIBC_9' >&2\nexit 3\n"
VERSION = "2.1.0"
BUILDS = {
    "@anthropic-ai/claude-code": [
        f"@anthropic-ai/claude-code-{build}"
        for build in ("linux-x64", "linux-arm64", "linux-x64-musl", "darwin-arm64", "darwin-x64", "win32-x64")
    ],
    "@opencode/cli": [
        f"@opencode/cli-{build}"
        for build in ("linux-x64", "linux-x64-baseline", "linux-x64-baseline-musl", "windows-x64", "windows-x64-baseline")
    ],
    "@openai/codex": ["@openai/codex-linux-x64", "@openai/codex-linux-arm64", "@openai/codex-win32-x64"],
    "@deepseek-ai/dsh": [],
}


def archive(member: str, content: str) -> bytes:
    packed = io.BytesIO()
    # Hard to pack, so that the download has a middle.
    filler = b"".join(hashlib.sha512(bytes([number % 256, number // 256])).digest() for number in range(8000))
    with tarfile.open(fileobj=packed, mode="w:gz") as target:
        for name, data in (("package/README.md", filler), (member, content.encode())):
            info = tarfile.TarInfo(name)
            info.size = len(data)
            target.addfile(info, io.BytesIO(data))
    return packed.getvalue()


@pytest_asyncio.fixture
async def registry(monkeypatch):
    """An npm registry; ``breaks`` is how many downloads end halfway, ``trouble`` what it answers to the next one."""
    state = SimpleNamespace(
        file=archive("package/claude", STARTS), breaks=0, trouble=0, resumes=True, ranges=[], digest="", hold=None,
    )

    def document(package: str, version: str) -> dict:
        digest = state.digest or base64.b64encode(hashlib.sha512(state.file).digest()).decode()
        aliased = package == "@openai/codex"
        return {
            "version": version, "engines": {"node": ">=18"},
            "dist": {"integrity": f"sha512-{digest}", "tarball": str(server.make_url(f"/files/{package}/{version}.tgz"))},
            "optionalDependencies": {
                build: f"npm:{package}@{version}-{build.removeprefix(f'{package}-')}" if aliased else version
                for build in BUILDS.get(package, ())
            },
        }

    async def describe(request: web.Request) -> web.Response:
        version = request.match_info["version"]
        return web.json_response(document(request.match_info["package"], VERSION if version == "latest" else version))

    async def hand_out(request: web.Request) -> web.StreamResponse:
        wanted = request.headers.get("Range", "")
        state.ranges.append(wanted)
        if wanted and state.trouble:
            status, state.trouble = state.trouble, 0
            return web.Response(status=status)
        start = int(wanted.removeprefix("bytes=").removesuffix("-") or 0) if state.resumes else 0
        rest = state.file[start:]
        response = web.StreamResponse(status=206 if start else 200, headers={"Content-Length": str(len(rest))})
        await response.prepare(request)
        if state.hold is not None:
            await response.write(rest[:1000])
            await state.hold.wait()
        if state.breaks:
            state.breaks -= 1
            await response.write(rest[:len(rest) // 2])
            request.transport.close()
            return response
        await response.write(rest)
        return response

    app = web.Application()
    app.router.add_get("/files/{path:.+}", hand_out)
    app.router.add_get("/{package:@[^/]+/[^/]+}/{version}", describe)
    server = TestServer(app)
    await server.start_server()
    state.source = Source("mirror", "国内镜像", str(server.make_url("")).rstrip("/"))
    monkeypatch.setattr(releases, "SOURCES", {agent_id: (state.source,) for agent_id in releases.SOURCES})
    monkeypatch.setattr(installs, "SOURCES", releases.SOURCES)
    yield state
    if state.hold is not None:
        state.hold.set()
    await server.close()


@pytest_asyncio.fixture
async def host(tmp_path, monkeypatch):
    """A home without agents."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    monkeypatch.delenv("SUDO_USER", raising=False)
    for name in [name for name in os.environ if name.lower().endswith("_proxy")]:
        monkeypatch.delenv(name)
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(platform, "machine", lambda: "x86_64")
    monkeypatch.setattr(platform, "libc_ver", lambda: ("glibc", "2.39"))
    monkeypatch.setattr(releases, "_has_avx2", lambda _system: True)
    launch.set_executable_resolver(None)
    installed = []
    state = SimpleNamespace(home=home, work=tmp_path / "work", installed=installed)
    state.installs = AgentInstalls(state.work, installed.append)
    yield state
    await state.installs.aclose()


def files_in(folder: Path) -> list[str]:
    return sorted(str(path.relative_to(folder)) for path in folder.rglob("*") if not path.is_dir())


async def outcome(host, agent_id: str) -> dict | None:
    for _ in range(1000):
        if not host.installs.is_busy(agent_id):
            return host.installs.payload(agent_id)["install"]
        await asyncio.sleep(0.01)
    raise AssertionError("still installing")


@pytest.mark.asyncio
@pytest.mark.parametrize(("agent_id", "system", "machine", "avx2", "libc", "wanted"), [
    ("claude", "linux", "x86_64", True, "glibc", {"@anthropic-ai/claude-code-linux-x64"}),
    ("claude", "linux", "x86_64", False, "", {"@anthropic-ai/claude-code-linux-x64-musl"}),
    ("claude", "darwin", "arm64", True, "", {"@anthropic-ai/claude-code-darwin-arm64"}),
    ("opencode", "linux", "x86_64", True, "glibc", {"@opencode/cli-linux-x64"}),
    ("opencode", "linux", "x86_64", False, "", {"@opencode/cli-linux-x64-baseline-musl"}),
    # npm fetches whatever might fit.
    ("opencode", "win32", "AMD64", True, "", {"@opencode/cli-windows-x64", "@opencode/cli-windows-x64-baseline"}),
    ("codex", "linux", "aarch64", True, "glibc", {"@openai/codex"}),
    ("deepseek", "linux", "x86_64", True, "glibc", {"@deepseek-ai/dsh"}),
    ("claude", "linux", "armv7l", True, "glibc", None),
    ("codex", "darwin", "arm64", True, "", None),
])
async def test_the_build_for_this_computer_is_chosen(host, registry, monkeypatch, agent_id, system, machine, avx2, libc, wanted):
    monkeypatch.setattr(sys, "platform", system)
    monkeypatch.setattr(platform, "machine", lambda: machine)
    monkeypatch.setattr(platform, "libc_ver", lambda: (libc, ""))
    monkeypatch.setattr(releases, "_has_avx2", lambda _system: avx2)
    monkeypatch.setattr(releases, "_sysctl", lambda _name: "")
    if system == "win32":
        monkeypatch.setattr(releases, "is_one_program", lambda _agent_id: False)
    async with ClientSession() as session:
        if wanted is None:
            with pytest.raises(ProviderError) as refused:
                await find_release(session, agent_id, registry.source)
            assert refused.value.code == "agent_install_unsupported"
            return
        release = await find_release(session, agent_id, registry.source)
    assert {item.url.split("/files/")[1].rsplit("/", 1)[0] for item in release.downloads} == wanted
    assert release.version == VERSION


@posix
@pytest.mark.asyncio
async def test_a_program_arrives_whole_although_the_connection_breaks(host, registry, monkeypatch):
    monkeypatch.setattr(installs, "_RETRY_SECONDS", 0)
    commands = host.home / ".local" / "bin"
    commands.mkdir(parents=True)
    # What an agent that was removed by hand leaves behind.
    (commands / "claude").symlink_to(host.home / "gone")
    registry.breaks = 2
    await host.installs.start("claude", "mirror")
    assert await outcome(host, "claude") is None
    assert host.installed == ["claude"]
    assert launch.agent_executable("claude") == str(commands / "claude")
    assert (commands / "claude").resolve() == host.home / f".local/share/claude/versions/{VERSION}"
    assert (commands / "claude").read_text() == STARTS
    assert registry.ranges[0] == "" and all(wanted for wanted in registry.ranges[1:]) and len(registry.ranges) == 3
    assert files_in(host.home) == [".local/bin/claude", f".local/share/claude/versions/{VERSION}"] and not files_in(host.work)
    with pytest.raises(ProviderError) as refused:
        await host.installs.start("claude", "mirror")
    assert refused.value.code == "agent_installed"


@posix
@pytest.mark.asyncio
@pytest.mark.parametrize(("trouble", "resumes", "message"), [
    (503, True, ""), (0, False, ""), (404, True, "{host} 返回 HTTP 404"),
])
async def test_a_download_is_taken_up_again_unless_the_source_refuses(host, registry, monkeypatch, trouble, resumes, message):
    monkeypatch.setattr(installs, "_RETRY_SECONDS", 0)
    registry.breaks, registry.trouble, registry.resumes = 1, trouble, resumes
    await host.installs.start("claude", "mirror")
    failed = await outcome(host, "claude")
    assert (failed["message"] if failed else "") == message.format(host=registry.source.host)
    assert bool(host.installed) == (not message)


@posix
@pytest.mark.asyncio
@pytest.mark.parametrize(("content", "digest", "message"), [
    (STARTS, base64.b64encode(b"x" * 64).decode(), "下载的文件与发布的不一致"),
    (FAILS, "", "无法在本机启动：node: missing GLIBC_9"),
])
async def test_an_agent_that_cannot_be_used_leaves_nothing_behind(host, registry, content, digest, message):
    registry.file, registry.digest = archive("package/claude", content), digest
    await host.installs.start("claude", "mirror")
    failed = await outcome(host, "claude")
    assert (failed["state"], failed["message"]) == ("failed", message)
    assert not files_in(host.home) and not files_in(host.work) and not host.installed


@posix
@pytest.mark.asyncio
async def test_a_cancelled_install_makes_room_for_the_next_one(host, registry):
    registry.hold = asyncio.Event()
    await host.installs.start("claude", "mirror")
    await host.installs.start("opencode", "mirror")
    while not registry.ranges:
        await asyncio.sleep(0.01)
    assert host.installs.payload("claude")["install"]["state"] == "running"
    assert host.installs.payload("opencode")["install"]["state"] == "waiting"
    await asyncio.wait_for(host.installs.cancel("claude"), 5)
    assert host.installs.payload("claude")["install"] is None and not files_in(host.home)
    registry.file = archive("package/bin/opencode", STARTS)
    registry.hold.set()
    registry.hold = None
    assert await outcome(host, "opencode") is None
    assert files_in(host.home) == [".local/bin/opencode", ".opencode/bin/opencode"] and not files_in(host.work)


@posix
@pytest.mark.asyncio
async def test_the_last_word_counts_even_while_the_program_is_being_tried(host, registry):
    trying, go_on = host.home / "trying", host.home / "go-on"
    registry.file = archive("package/claude", f"#!/bin/sh\ntouch {trying}\nuntil [ -e {go_on} ]; do sleep 0.01; done\n")
    await host.installs.start("claude", "mirror")
    while not trying.exists():
        await asyncio.sleep(0.01)
    cancel = asyncio.create_task(host.installs.cancel("claude"))
    await asyncio.sleep(0)
    again = asyncio.create_task(host.installs.start("claude", "mirror"))
    await asyncio.sleep(0)
    go_on.touch()
    await cancel
    assert files_in(host.home) == ["go-on", "trying"]
    await again
    assert await outcome(host, "claude") is None and host.installed == ["claude"]


NPM = """#!/bin/sh
echo "$*" >> "$HOME/npm.log"
for argument in "$@"; do
  case "$argument" in --prefix=*) prefix="${argument#--prefix=}";; --cache=*) cache="${argument#--cache=}";; esac
done
case "$1" in
  prefix) echo "$NPM_PREFIX";;
  install) [ -z "$NPM_PRINTS" ] || { echo "$NPM_PRINTS" >&2; exit 1; }
    harness="$prefix/lib/node_modules/@deepseek-ai/dsh" && mkdir -p "$prefix/bin" "$harness/lib" "$cache"
    printf '%b' "$PROGRAM" > "$prefix/bin/codex" && chmod +x "$prefix/bin/codex"
    echo '{"name": "@deepseek-ai/dsh"}' > "$harness/package.json" && echo "$https_proxy" > "$HOME/npm.proxy"
    cp "$prefix/bin/codex" "$harness/lib/bin.js" && ln -s "$harness/lib/bin.js" "$prefix/bin/dsh"
    echo '{"name": "koffi"}' > "$cache/description" && printf '\\037\\213packed' > "$cache/package"
    [ -z "$NPM_HOLDS" ] || { echo $$ > "$HOME/npm.pid"; sleep 30; };;
  uninstall) sleep 0.2; rm "$prefix/bin/codex" "$prefix/bin/dsh";;
esac
"""
# Orbit's launcher for the Harness gets its script as the first argument.
NODE = """#!/bin/sh
[ "$1" != --version ] || { echo v22.17.1; exit; }
[ -z "$NODE_PRINTS" ] || { echo "$NODE_PRINTS" >&2; exit 1; }
exec "$2" --version
"""


@pytest.fixture
def npm(host, monkeypatch, tmp_path):
    folder = tmp_path / "node" / "bin"
    folder.mkdir(parents=True)
    for name, script in (("npm", NPM), ("node", NODE)):
        (folder / name).write_text(script)
        (folder / name).chmod(0o755)
    monkeypatch.setenv("PATH", f"{folder}:/usr/bin:/bin")
    monkeypatch.setenv("NPM_PREFIX", str(folder.parent))
    monkeypatch.setenv("PROGRAM", STARTS)
    monkeypatch.setattr(installs, "_NPM_POLL_SECONDS", 0.05)

    def calls() -> list[list[str]]:
        return [line.split() for line in (host.home / "npm.log").read_text().splitlines()]

    return SimpleNamespace(folder=folder, calls=calls)


@posix
@pytest.mark.asyncio
@pytest.mark.parametrize("reason", ["", "not writable", "not searched", "part of Orbit"])
async def test_npm_installs_where_the_user_may_write_and_orbit_looks(host, registry, npm, monkeypatch, tmp_path, reason):
    own, prefix = host.home / ".local", npm.folder.parent
    if reason == "not writable":
        monkeypatch.setattr(installs, "_is_writable", lambda _folder: False)
    elif reason == "not searched":
        monkeypatch.setenv("NPM_PREFIX", str(tmp_path / "elsewhere"))
    elif reason == "part of Orbit":
        monkeypatch.setenv("TCB_PORTABLE_ROOT", str(tmp_path))
    expected = own if reason else prefix
    await host.installs.start("codex", "mirror")
    assert await outcome(host, "codex") is None
    assert launch.agent_executable("codex") == str(expected / "bin" / "codex")
    _ask, call = npm.calls()
    assert call[:2] == ["install", f"@openai/codex@{VERSION}"]
    assert {"--global", f"--prefix={expected}", f"--registry={registry.source.url}"} <= set(call)
    assert not files_in(host.work)


@posix
@pytest.mark.asyncio
async def test_npm_goes_the_way_that_the_sources_were_measured_on(host, registry, npm, monkeypatch):
    """Windows and macOS have a setting for the proxy that npm does not know."""
    monkeypatch.setattr(installs, "getproxies", lambda: {"https": "http://127.0.0.1:7890"})
    await host.installs.start("codex", "mirror")
    assert await outcome(host, "codex") is None
    assert (host.home / "npm.proxy").read_text().strip() == "http://127.0.0.1:7890"


@pytest.mark.skipif(os.name != "nt", reason="only Windows limits the length of a path")
def test_the_long_names_in_the_cache_of_npm_are_counted_and_removed(tmp_path):
    folder = tmp_path / ("folder" * 20)
    cache = folder / "cache" / ("0" * 124)
    os.makedirs(installs._of_any_length(cache))
    with open(installs._of_any_length(cache / "package"), "wb") as file:
        file.write(b"\x1f\x8bpacked")
    assert installs._npm_progress(cache) == (0, 8)
    installs._remove(folder)
    assert not folder.exists()


@posix
@pytest.mark.asyncio
@pytest.mark.parametrize(("prints", "program", "message"), [
    ("npm error code ENOTFOUND\nnpm error syscall getaddrinfo\nnpm error network request failed", STARTS, "无法连接 {host}"),
    ("npm ERR! code EACCES\nnpm ERR! syscall mkdir\nnpm ERR! path /usr/lib/node_modules", STARTS, "没有权限写入 /usr/lib/node_modules"),
    ("npm error code EEXIST\nnpm error path /home/me/my bin/codex", STARTS, "/home/me/my bin/codex 已存在，请先移除它"),
    ("npm error code ETARGET\nnpm error notarget No matching version\nnpm error A complete log of this", STARTS, "notarget No matching version"),
    ("", FAILS, "无法在本机启动：node: missing GLIBC_9（需要 Node.js >=18，本机没有找到 node）"),
])
async def test_a_failure_of_npm_is_told_in_a_sentence(host, registry, npm, monkeypatch, prints, program, message):
    monkeypatch.setenv("NPM_PRINTS", prints)
    monkeypatch.setenv("PROGRAM", program)
    monkeypatch.setattr(installs.shutil, "which", _without_node(installs.shutil.which))
    await host.installs.start("codex", "mirror")
    failed = await outcome(host, "codex")
    assert (failed["state"], failed["message"]) == ("failed", message.format(host=registry.source.host))
    assert not (npm.folder / "codex").exists()


@posix
@pytest.mark.asyncio
async def test_the_harness_has_to_start_the_way_chats_start_it(host, registry, npm, monkeypatch):
    """On an old Node.js its own command does nothing and reports success."""
    monkeypatch.setenv("NODE_PRINTS", "SyntaxError: Unexpected token")
    await host.installs.start("deepseek", "mirror")
    failed = await outcome(host, "deepseek")
    assert failed["message"] == "无法在本机启动：SyntaxError: Unexpected token（需要 Node.js >=18，本机是 v22.17.1）"
    assert not (npm.folder / "dsh").exists()


@posix
@pytest.mark.asyncio
async def test_npm_may_run_the_scripts_that_a_package_needs_and_no_others(host, registry, npm):
    """npm 12 runs none that is not named, and says nothing about it."""
    await host.installs.start("deepseek", "mirror")
    assert await outcome(host, "deepseek") is None
    call = npm.calls()[-1]
    assert "--ignore-scripts=false" in call
    assert [item for item in call if item.startswith("--allow-scripts")] == [
        "--allow-scripts=@deepseek-ai/dsh-subprocess-local,koffi,node-pty,protobufjs",
    ]


@posix
@pytest.mark.asyncio
async def test_npm_tells_how_far_it_is_and_leaves_nothing_behind_when_it_is_interrupted(host, registry, npm, monkeypatch):
    monkeypatch.setenv("NPM_HOLDS", "1")
    await host.installs.start("deepseek", "mirror")
    while not (progress := host.installs.payload("deepseek")["install"])["done"] or not (host.home / "npm.pid").exists():
        await asyncio.sleep(0.01)
    assert progress == {"source": "mirror", "state": "running", "done": 8, "total": None, "found": 1}
    assert (npm.folder / "dsh").exists()
    cancelled = asyncio.create_task(host.installs.cancel("deepseek"))
    while npm.calls()[-1][0] != "uninstall":
        await asyncio.sleep(0.01)
    assert host.installs.is_busy("deepseek")
    # A second click does not interrupt the cleaning.
    await asyncio.wait_for(host.installs.cancel("deepseek"), 10)
    await cancelled
    assert host.installs.payload("deepseek")["install"] is None
    assert not (npm.folder / "dsh").exists() and not files_in(host.work)
    with pytest.raises(ProcessLookupError):
        os.kill(int((host.home / "npm.pid").read_text()), 0)


def _without_node(which):
    return lambda command, *args, **kwargs: None if command == "node" else which(command, *args, **kwargs)


@posix
@pytest.mark.asyncio
async def test_a_source_tells_what_it_has_or_why_not(host, registry, monkeypatch):
    offer = await host.installs.check("claude", "mirror")
    assert (offer["version"], offer["size"]) == (VERSION, len(registry.file)) and offer["speed"] > 0
    monkeypatch.setattr(installs, "SOURCES", {"claude": (Source("mirror", "国内镜像", "http://127.0.0.1:9"),)})
    with pytest.raises(ProviderError) as refused:
        await host.installs.check("claude", "mirror")
    assert (refused.value.code, refused.value.message) == ("agent_source_unavailable", "无法连接 127.0.0.1:9")


@posix
def test_what_stands_in_the_way_is_known_beforehand(host):
    old = host.home / ".opencode/bin/opencode"
    old.parent.mkdir(parents=True)
    old.write_text("#!/bin/sh\necho 1.19.6\n")
    old.chmod(0o755)
    assert host.installs.payload("opencode")["replaces"] == "1.19.6"
    host_without_npm = not os.path.exists("/usr/bin/npm")
    assert ("problem" in host.installs.payload("codex")) == host_without_npm

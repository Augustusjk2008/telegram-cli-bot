from __future__ import annotations

import asyncio
import io
import json
import os
import subprocess
import sys
import urllib.error
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest
import pytest_asyncio
from aiohttp.test_utils import TestClient, TestServer

from bot.plugins.catalog import sync_bundled_plugin_manifests
from bot.plugins.manifest import PLUGIN_VIEW_RENDERERS
from bot.plugins.market.package import MarketPackageError, build_package, extract_package
from bot.plugins.market.protocol import (
    INSTALL_RECORD_NAME,
    HostEnvironment,
    MarketProtocolError,
    MarketRequirements,
    compatibility_problem,
    market_index_url,
    parse_market_index,
    version_satisfies,
)
from bot.plugins.market.publish import build_market_tree
from bot.plugins.market.service import MarketSettings, PluginMarketError, PluginMarketService
from bot.plugins.runtime import PLUGIN_PYTHON_BOOTSTRAP
from bot.plugins.service import PluginService
from bot.web.api_common import AuthContext, WebApiError
from bot.web.auth_store import CAP_ADMIN_OPS, CAP_RUN_PLUGINS, CAP_VIEW_PLUGINS
from bot.web.plugin_market_api_service import (
    get_plugin_market,
    start_plugin_market_operation,
    upload_plugin_market_package,
)

MARKET_URL = "https://market.test/v1/"
SHA = "a" * 64


def _host(**overrides) -> HostEnvironment:
    values = {
        "app_version": "3.2.4",
        "python_version": "3.12.3",
        "platform": "linux-x64",
        "renderers": frozenset(PLUGIN_VIEW_RENDERERS),
    }
    values.update(overrides)
    return HostEnvironment(**values)


def _write_plugin(root: Path, plugin_id: str, version: str, *, requirements: str = "", greeting: str = "hi") -> Path:
    plugin_dir = root / f"{plugin_id}-{version}"
    (plugin_dir / "backend").mkdir(parents=True)
    (plugin_dir / "plugin.json").write_text(json.dumps({
        "schemaVersion": 2,
        "id": plugin_id,
        "name": plugin_id.replace("-", " ").title(),
        "version": version,
        "description": f"{plugin_id} summary",
        "enabled": True,
        "config": {"greeting": greeting, "limit": 10},
        "runtime": {
            "type": "python",
            "entry": "backend/main.py",
            "protocol": "jsonrpc-stdio",
            "permissions": {"workspaceRead": True},
        },
        "views": [{"id": "main", "title": "Main", "renderer": "table"}],
        "fileHandlers": [{"id": "demo", "label": "Demo", "extensions": [".demo"], "viewId": "main"}],
        "icon": "icon.svg",
    }), encoding="utf-8")
    (plugin_dir / "backend" / "main.py").write_text(f"VERSION = {version!r}\n", encoding="utf-8")
    (plugin_dir / "icon.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 8 8"/>', encoding="utf-8")
    if requirements:
        (plugin_dir / "requirements.txt").write_text(requirements, encoding="utf-8")
    return plugin_dir


class _Response(io.BytesIO):
    def __init__(self, data: bytes, url: str, headers: dict[str, str]):
        super().__init__(data)
        self.headers = headers
        self._url = url

    def geturl(self) -> str:
        return self._url


class FakeMarket:
    """Serves a market tree from disk under MARKET_URL, like the static website would."""

    def __init__(self, root: Path):
        self.root = root
        self.requests: list[str] = []
        self.overrides: dict[str, bytes] = {}
        self.etag = ""
        self.not_modified = 0

    def open(self, request, timeout=None):
        url = request.full_url
        self.requests.append(url)
        relative = url[len(MARKET_URL):]
        if url in self.overrides:
            data = self.overrides[url]
        else:
            path = self.root / relative
            if not url.startswith(MARKET_URL) or not path.is_file():
                raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
            data = path.read_bytes()
        headers = {"Content-Length": str(len(data))}
        if relative == "index.json" and self.etag:
            if request.get_header("If-none-match") == self.etag:
                self.not_modified += 1
                raise urllib.error.HTTPError(url, 304, "Not Modified", {}, None)
            headers["ETag"] = self.etag
        return _Response(data, url, headers)


class _Env:
    def __init__(self, tmp_path: Path):
        self.tmp_path = tmp_path
        self.sources = tmp_path / "sources"
        self.packages = tmp_path / "packages"
        self.site = tmp_path / "site"
        self.plugins_root = tmp_path / "home" / "plugins"
        self.bundled = tmp_path / "bundled"
        self.bundled.mkdir()
        self.opener = FakeMarket(self.site)
        self.enabled = True
        self.installs: list[tuple[Path, Path]] = []
        self.plugins = PluginService(tmp_path, plugins_root=self.plugins_root, source_plugins_root=self.bundled)
        self.market = PluginMarketService(
            self.plugins,
            settings=lambda: MarketSettings(enabled=self.enabled, url=MARKET_URL),
            opener=self.opener,
            host=_host,
            dependency_installer=self._install_dependencies,
        )

    async def _install_dependencies(self, requirements: Path, target: Path, *, index_url: str = "", log=None) -> None:
        self.installs.append((requirements, target))
        target.mkdir(parents=True)
        (target / "depmod.py").write_text("VALUE = 'deps'\n", encoding="utf-8")
        if log is not None:
            log("Successfully installed depmod")

    def publish(self, plugin_id: str, version: str, **kwargs) -> Path:
        package, _metadata = build_package(_write_plugin(self.sources, plugin_id, version, **kwargs), self.packages)
        build_market_tree([package], self.site, name="Test Market")
        return package

    async def run(self, items: list[dict]) -> dict:
        operation = self.market.start_install(items, actor="admin")
        return await self.wait(operation["operationId"])

    async def wait(self, operation_id: str) -> dict:
        for _ in range(500):
            operation = self.market.get_operation(operation_id)
            if operation["status"] != "running":
                return operation
            await asyncio.sleep(0.01)
        raise AssertionError("operation did not finish")

    async def catalog(self, *, refresh: bool = False) -> dict:
        return await self.market.catalog(refresh=refresh, can_install=True, can_upload=True)

    async def close(self) -> None:
        await self.market.shutdown()
        await self.plugins.shutdown()


@pytest_asyncio.fixture
async def env(tmp_path: Path):
    current = _Env(tmp_path)
    try:
        yield current
    finally:
        await current.close()


def _index(plugins: list) -> dict:
    return {"type": "orbit.plugin-index", "spec": 1, "name": "Test", "plugins": plugins}


def test_index_parsing_skips_invalid_entries_and_resolves_urls() -> None:
    package = {"platform": "any", "url": "packages/a-1.0.0.ocp", "sha256": SHA, "size": 10}
    index = parse_market_index(_index([
        {"id": "good", "name": "Good", "fileExtensions": ["CSV"], "versions": [
            {"version": "1.0.0", "packages": [package]},
            {"version": "1.2.0", "channel": "beta", "packages": [package]},
            {"version": "not-a-version", "packages": [package]},
            {"version": "1.1.0", "packages": [{**package, "url": "http://evil.example/a.ocp"}]},
        ]},
        {"id": "Bad_Id", "versions": []},
        {"id": "good", "versions": []},
    ]), MARKET_URL + "index.json")

    assert [plugin.id for plugin in index.plugins] == ["good"]
    good = index.plugins[0]
    assert [version.version for version in good.versions] == ["1.2.0", "1.0.0"]
    assert good.versions[1].packages[0].url == "https://market.test/v1/packages/a-1.0.0.ocp"
    assert good.file_extensions == (".csv",)
    assert len(index.warnings) == 4

    with pytest.raises(MarketProtocolError) as raised:
        parse_market_index({**_index([]), "spec": 2}, MARKET_URL)
    assert raised.value.code == "plugin_market_unsupported_spec"


def test_market_urls_require_https_except_loopback() -> None:
    assert market_index_url("https://www.rnncode.cn/plugin-market/v1") == "https://www.rnncode.cn/plugin-market/v1/index.json"
    assert market_index_url("https://example.test/custom.json") == "https://example.test/custom.json"
    assert market_index_url("http://127.0.0.1:8000/") == "http://127.0.0.1:8000/index.json"
    with pytest.raises(MarketProtocolError):
        market_index_url("http://www.rnncode.cn/plugin-market/v1/")


def test_version_ranges_and_host_compatibility() -> None:
    assert version_satisfies("3.2.4", ">=3.2.0 <4")
    assert not version_satisfies("4.0.0", ">=3.2.0 <4")
    assert version_satisfies("4.1.0", "<3 || >=4.1")
    assert version_satisfies("3.12.3", ">=3.10")
    assert not version_satisfies("3.3.0-beta.1", ">=3.3.0")
    for invalid in (">=2 ||", "3.11", "=3.11", "~=3.11", ">= banana"):
        with pytest.raises(MarketProtocolError):
            version_satisfies("3.11.5", invalid)

    host = _host()
    assert compatibility_problem(MarketRequirements(orbit=">=3.2.0", renderers=("table",)), host) == ""
    assert "Orbit" in compatibility_problem(MarketRequirements(orbit=">=9.0.0"), host)
    assert "Python" in compatibility_problem(MarketRequirements(python=">=3.13"), host)
    assert "timeline" in compatibility_problem(MarketRequirements(renderers=("timeline",)), host)
    assert "Host API" in compatibility_problem(MarketRequirements(host_api=2), host)


def test_package_round_trip_and_tamper_detection(tmp_path: Path) -> None:
    source = _write_plugin(tmp_path / "src", "demo", "1.0.0")
    tool = source / "backend" / "tool.sh"
    tool.write_text("#!/bin/sh\n", encoding="utf-8")
    tool.chmod(0o755)
    (source / "backend" / "__pycache__").mkdir()
    (source / "backend" / "__pycache__" / "main.cpython-312.pyc").write_bytes(b"\0")
    package, metadata = build_package(source, tmp_path / "out")

    assert package.name == "demo-1.0.0-any.ocp"
    assert metadata.requires.renderers == ("table",)
    assert "backend/__pycache__/main.cpython-312.pyc" not in {item.path for item in metadata.files}
    extracted = extract_package(package, tmp_path / "staged")
    assert extracted.manifest.plugin_id == "demo"
    assert not (tmp_path / "staged" / "META-INF").exists()
    if os.name != "nt":
        assert os.access(tmp_path / "staged" / "backend" / "tool.sh", os.X_OK)

    def rewrite(name: str, mutate) -> Path:
        target = tmp_path / name
        with zipfile.ZipFile(package) as source_zip, zipfile.ZipFile(target, "w") as output:
            for info in source_zip.infolist():
                output.writestr(info, mutate(info.filename, source_zip.read(info)))
            for extra_name, data in getattr(mutate, "extra", {}).items():
                output.writestr(extra_name, data)
        return target

    def tamper(filename: str, data: bytes | None) -> bytes | None:
        return b"VERSION = 'evil'\n" if filename == "backend/main.py" else data

    with pytest.raises(MarketPackageError) as raised:
        extract_package(rewrite("tampered.ocp", tamper), tmp_path / "tampered")
    assert raised.value.code == "plugin_market_package_digest_mismatch"

    corrupt = tmp_path / "corrupt.ocp"
    raw = bytearray(package.read_bytes())
    with zipfile.ZipFile(package) as archive:
        info = archive.getinfo("backend/main.py")
    data_offset = info.header_offset + 30 + len(info.orig_filename.encode()) + len(info.extra)
    raw[data_offset + info.compress_size // 2] ^= 0xFF
    corrupt.write_bytes(bytes(raw))
    with pytest.raises(MarketPackageError) as raised:
        extract_package(corrupt, tmp_path / "corrupt")
    assert raised.value.code in {"plugin_market_package_invalid", "plugin_market_package_digest_mismatch"}

    for name, extra in (
        ("extra.ocp", {"backend/added.py": b""}),
        ("reserved.ocp", {".deps/x.py": b""}),
        ("reserved-dir.ocp", {".deps/": b""}),
        ("meta.ocp", {"META-INF/other.json": b"{}"}),
        ("escape.ocp", {"../escape.py": b""}),
    ):
        def keep(filename: str, data: bytes | None) -> bytes | None:
            return data
        keep.extra = extra
        with pytest.raises(MarketPackageError):
            extract_package(rewrite(name, keep), tmp_path / name.replace(".ocp", ""))


@pytest.mark.asyncio
async def test_install_and_update_keep_user_state_and_mark_market_source(env: _Env) -> None:
    env.publish("demo", "1.0.0")
    catalog = await env.catalog()
    [plugin] = catalog["plugins"]
    assert plugin["latestVersion"] == "1.0.0"
    assert plugin["installed"] is None
    assert plugin["iconUrl"].startswith("data:image/svg+xml;base64,")
    assert plugin["fileExtensions"] == [".demo"]

    operation = await env.run([{"pluginId": "demo"}])
    assert operation["status"] == "succeeded", operation
    assert operation["items"][0]["installOutcome"] == "installed"
    installed_dir = env.plugins_root / "demo"
    record = json.loads((installed_dir / INSTALL_RECORD_NAME).read_text(encoding="utf-8"))
    assert record["version"] == "1.0.0" and record["source"] == "market" and record["installedBy"] == "admin"
    await env.plugins.update_plugin("demo", enabled=False, config={"greeting": "custom"})

    env.publish("demo", "1.1.0", greeting="new default")
    catalog = await env.catalog(refresh=True)
    assert catalog["updatesAvailable"] == 1
    assert catalog["plugins"][0]["installed"] == {
        "version": "1.0.0", "source": "market", "enabled": False, "dependenciesStale": False,
    }
    operation = await env.run([{"pluginId": "demo"}])
    assert operation["items"][0]["installOutcome"] == "upgraded"
    assert operation["items"][0]["previousVersion"] == "1.0.0"
    manifest = json.loads((installed_dir / "plugin.json").read_text(encoding="utf-8"))
    assert manifest["version"] == "1.1.0"
    assert manifest["enabled"] is False
    assert manifest["config"] == {"greeting": "custom", "limit": 10}
    assert (installed_dir / "backend" / "main.py").read_text(encoding="utf-8") == "VERSION = '1.1.0'\n"

    downgrade = await env.run([{"pluginId": "demo", "version": "1.0.0"}])
    assert downgrade["items"][0]["installOutcome"] == "downgraded"
    assert (await env.catalog())["plugins"][0]["updateAvailable"] is True


@pytest.mark.asyncio
async def test_failed_download_leaves_installed_plugin_untouched(env: _Env) -> None:
    env.publish("demo", "1.0.0")
    await env.catalog()
    assert (await env.run([{"pluginId": "demo"}]))["status"] == "succeeded"
    package = env.publish("demo", "1.1.0")
    await env.catalog(refresh=True)
    env.opener.overrides[MARKET_URL + f"packages/demo/{package.name}"] = b"x" * package.stat().st_size

    operation = await env.run([{"pluginId": "demo"}])
    assert operation["status"] == "failed"
    assert operation["error"]["code"] == "plugin_market_package_digest_mismatch"
    manifest = json.loads((env.plugins_root / "demo" / "plugin.json").read_text(encoding="utf-8"))
    assert manifest["version"] == "1.0.0"
    assert not (env.market.state_root / "staging").exists() or not any((env.market.state_root / "staging").iterdir())


@pytest.mark.asyncio
async def test_start_rejects_unknown_incompatible_and_concurrent_requests(env: _Env) -> None:
    env.publish("demo", "1.0.0")
    with pytest.raises(PluginMarketError) as raised:
        env.market.start_install([{"pluginId": "demo"}])
    assert raised.value.code == "plugin_market_index_unavailable"

    index_path = env.site / "index.json"
    index = json.loads(index_path.read_text(encoding="utf-8"))
    index["plugins"][0]["versions"][0]["requires"]["orbit"] = ">=9.0.0"
    index_path.write_text(json.dumps(index), encoding="utf-8")
    catalog = await env.catalog()
    assert catalog["plugins"][0]["latestVersion"] is None
    assert "Orbit" in catalog["plugins"][0]["versions"][0]["incompatibleReason"]
    for items, code in (
        ([{"pluginId": "missing"}], "plugin_market_plugin_not_found"),
        ([{"pluginId": "demo"}], "plugin_market_incompatible"),
        ([{"pluginId": "demo", "version": "2.0.0"}], "plugin_market_version_not_found"),
        ([], "invalid_plugin_market_request"),
    ):
        with pytest.raises(PluginMarketError) as raised:
            env.market.start_install(items)
        assert raised.value.code == code

    env.publish("other", "1.0.0")
    await env.catalog(refresh=True)
    first = env.market.start_install([{"pluginId": "other"}])
    with pytest.raises(PluginMarketError) as raised:
        env.market.start_install([{"pluginId": "other"}])
    assert raised.value.code == "plugin_market_operation_running"
    assert raised.value.data["operation"]["operationId"] == first["operationId"]
    assert (await env.wait(first["operationId"]))["status"] == "succeeded"

    env.enabled = False
    disabled = await env.catalog()
    assert disabled["enabled"] is False and disabled["plugins"] == []
    with pytest.raises(PluginMarketError) as raised:
        env.market.start_install([{"pluginId": "other"}])
    assert raised.value.code == "plugin_market_disabled"


@pytest.mark.asyncio
async def test_not_modified_index_and_unreachable_market_keep_the_cache(env: _Env) -> None:
    env.publish("demo", "1.0.0")
    env.opener.etag = '"v1"'
    assert len((await env.catalog())["plugins"]) == 1
    env.opener.requests.clear()
    catalog = await env.catalog(refresh=True)
    assert env.opener.requests == [MARKET_URL + "index.json"]
    assert env.opener.not_modified == 1
    assert len(catalog["plugins"]) == 1 and catalog["lastError"] is None

    env.opener.root = env.tmp_path / "missing-site"
    env.opener.etag = ""
    catalog = await env.catalog(refresh=True)
    assert catalog["lastError"]["code"] == "plugin_market_unavailable"
    assert [plugin["id"] for plugin in catalog["plugins"]] == ["demo"]


@pytest.mark.asyncio
async def test_dependencies_install_into_plugin_deps_and_are_reused(env: _Env) -> None:
    env.publish("deps-demo", "1.0.0", requirements="depmod==1.0\n")
    await env.catalog()
    operation = await env.run([{"pluginId": "deps-demo"}])
    assert operation["status"] == "succeeded", operation
    assert "Successfully installed depmod" in operation["log"]
    installed = env.plugins_root / "deps-demo"
    assert (installed / ".deps" / "depmod.py").is_file()
    record = json.loads((installed / INSTALL_RECORD_NAME).read_text(encoding="utf-8"))
    assert record["dependencies"]["python"] == f"cp{sys.version_info.major}{sys.version_info.minor}"

    repaired = await env.run([{"pluginId": "deps-demo"}])
    assert repaired["items"][0]["installOutcome"] == "reinstalled"
    assert len(env.installs) == 1
    assert (installed / ".deps" / "depmod.py").is_file()


@pytest.mark.asyncio
async def test_bundled_sync_leaves_market_installed_copy_alone(env: _Env) -> None:
    env.publish("demo", "1.1.0")
    await env.catalog()
    assert (await env.run([{"pluginId": "demo"}]))["status"] == "succeeded"
    bundled = env.bundled / "demo"
    bundled.mkdir()
    (bundled / "plugin.json").write_text(json.dumps({
        "schemaVersion": 2, "id": "demo", "name": "Bundled", "version": "1.0.0",
        "runtime": {"type": "python", "entry": "backend/main.py", "protocol": "jsonrpc-stdio"},
    }), encoding="utf-8")

    sync_bundled_plugin_manifests(env.bundled, env.plugins_root)
    assert json.loads((env.plugins_root / "demo" / "plugin.json").read_text(encoding="utf-8"))["version"] == "1.1.0"


@pytest.mark.asyncio
async def test_uploaded_package_installs_without_index(env: _Env) -> None:
    package, _metadata = build_package(_write_plugin(env.sources, "offline", "2.0.0"), env.packages)
    data = package.read_bytes()

    async def chunks():
        yield data[:100]
        yield data[100:]

    operation = await env.market.start_upload(package.name, chunks(), expected_bytes=len(data), actor="admin")
    assert operation["kind"] == "upload" and operation["items"][0]["pluginId"] == "offline"
    finished = await env.wait(operation["operationId"])
    assert finished["status"] == "succeeded", finished
    record = json.loads((env.plugins_root / "offline" / INSTALL_RECORD_NAME).read_text(encoding="utf-8"))
    assert record["source"] == "upload" and record["market"] == ""

    async def junk():
        yield b"not a zip"

    with pytest.raises(PluginMarketError) as raised:
        await env.market.start_upload("junk.ocp", junk())
    assert raised.value.code == "plugin_market_package_invalid"
    assert not any((env.market.state_root / "uploads").iterdir())


def test_bootstrap_puts_plugin_deps_ahead_of_host_packages(tmp_path: Path) -> None:
    root = tmp_path / "plugin"
    deps = root / ".deps"
    (deps / "aiohttp").mkdir(parents=True)
    (deps / "aiohttp" / "__init__.py").write_text("MARKER = 'deps'\n", encoding="utf-8")
    (deps / "extra").mkdir()
    (deps / "extra" / "pthmod.py").write_text("VALUE = 'pth'\n", encoding="utf-8")
    (deps / "extra.pth").write_text("extra\n", encoding="utf-8")
    (deps / "json").mkdir()
    (deps / "json" / "__init__.py").write_text("MARKER = 'deps'\n", encoding="utf-8")
    entry = root / "backend" / "main.py"
    entry.parent.mkdir(parents=True)
    entry.write_text(
        "import json, sys, aiohttp, pthmod\n"
        "print(json.dumps({'aiohttp': getattr(aiohttp, 'MARKER', 'host'), 'json': getattr(json, 'MARKER', 'stdlib'),\n"
        "                  'pth': pthmod.VALUE, 'path': sys.path[:2]}))\n",
        encoding="utf-8",
    )
    result = subprocess.run(
        [sys.executable, "-c", PLUGIN_PYTHON_BOOTSTRAP, str(entry), str(entry.parent), str(root)],
        cwd=root, capture_output=True, text=True, timeout=60,
    )
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == {
        "aiohttp": "deps", "json": "stdlib", "pth": "pth", "path": [str(root), str(entry.parent)],
    }


@pytest.mark.asyncio
async def test_failed_activation_restores_the_previous_copy(env: _Env, monkeypatch: pytest.MonkeyPatch) -> None:
    import bot.plugins.service as service_module

    env.publish("demo", "1.0.0", requirements="depmod==1.0\n")
    await env.catalog()
    assert (await env.run([{"pluginId": "demo"}]))["status"] == "succeeded"
    await env.plugins.update_plugin("demo", enabled=False, config={"greeting": "custom"})
    env.publish("demo", "1.1.0", requirements="depmod==2.0\n")
    await env.catalog(refresh=True)

    real_rename = service_module._rename_with_retry

    def failing_rename(source: Path, target: Path, **kwargs) -> None:
        if "staging" in source.parts:
            raise OSError("simulated rename failure")
        real_rename(source, target, **kwargs)

    monkeypatch.setattr(service_module, "_rename_with_retry", failing_rename)
    operation = await env.run([{"pluginId": "demo"}])
    assert operation["status"] == "failed"
    assert "simulated rename failure" in operation["error"]["message"]
    installed = env.plugins_root / "demo"
    manifest = json.loads((installed / "plugin.json").read_text(encoding="utf-8"))
    assert (manifest["version"], manifest["enabled"], manifest["config"]["greeting"]) == ("1.0.0", False, "custom")
    assert (installed / ".deps" / "depmod.py").is_file()
    assert json.loads((installed / INSTALL_RECORD_NAME).read_text(encoding="utf-8"))["version"] == "1.0.0"
    backups = env.plugins_root.parent / ".plugin-backups"
    assert not backups.exists() or not any(backups.iterdir())


@pytest.mark.asyncio
async def test_install_refuses_a_directory_held_by_another_plugin(env: _Env) -> None:
    occupied = env.plugins_root / "demo"
    occupied.mkdir(parents=True)
    (occupied / "plugin.json").write_text(json.dumps({
        "schemaVersion": 2, "id": "my-fork", "name": "My fork", "version": "9.0.0",
        "runtime": {"type": "python", "entry": "main.py", "protocol": "jsonrpc-stdio"},
    }), encoding="utf-8")
    env.plugins.registry.discover()
    env.publish("demo", "1.0.0")
    await env.catalog()

    with pytest.raises(PluginMarketError) as raised:
        env.market.start_install([{"pluginId": "demo"}])
    assert raised.value.code == "plugin_market_target_conflict"
    assert json.loads((occupied / "plugin.json").read_text(encoding="utf-8"))["id"] == "my-fork"


@pytest.mark.asyncio
async def test_update_keeps_runtime_downloaded_into_the_plugin(env: _Env) -> None:
    env.publish("mermaid-visio", "1.0.0")
    await env.catalog()
    assert (await env.run([{"pluginId": "mermaid-visio"}]))["status"] == "succeeded"
    dot = env.plugins_root / "mermaid-visio" / "vendor" / "graphviz" / "win-x64" / "bin" / "dot.exe"
    dot.parent.mkdir(parents=True)
    dot.write_bytes(b"MZ")

    env.publish("mermaid-visio", "1.1.0")
    await env.catalog(refresh=True)
    assert (await env.run([{"pluginId": "mermaid-visio"}]))["status"] == "succeeded"
    assert dot.read_bytes() == b"MZ"


def test_interrupted_swap_is_restored_on_start(tmp_path: Path) -> None:
    plugins_root = tmp_path / "home" / "plugins"
    backup = tmp_path / "home" / ".plugin-backups" / "demo.backup"
    backup.mkdir(parents=True)
    (backup / "plugin.json").write_text(json.dumps({
        "schemaVersion": 2, "id": "demo", "name": "Demo", "version": "1.0.0",
        "runtime": {"type": "python", "entry": "main.py", "protocol": "jsonrpc-stdio"},
    }), encoding="utf-8")
    journal = backup.parent / "demo.swap.json"
    journal.write_text(json.dumps({"backups": [[str(plugins_root / "demo"), str(backup)]]}), encoding="utf-8")

    service = PluginService(tmp_path, plugins_root=plugins_root, source_plugins_root=tmp_path / "bundled")
    assert service.registry.get_manifest("demo").version == "1.0.0"
    assert not journal.exists() and not backup.exists()


def _auth(*capabilities: str) -> AuthContext:
    return AuthContext(user_id=1, token_used=True, account_id="acct", capabilities=set(capabilities))


@pytest.mark.asyncio
async def test_market_api_permissions(env: _Env) -> None:
    env.publish("demo", "1.0.0")
    with pytest.raises(WebApiError) as raised:
        await get_plugin_market(env.market, _auth())
    assert raised.value.status == 403
    viewer = await get_plugin_market(env.market, _auth(CAP_VIEW_PLUGINS))
    assert (viewer["canInstall"], viewer["canUpload"]) == (False, False)
    member = await get_plugin_market(env.market, _auth(CAP_VIEW_PLUGINS, CAP_RUN_PLUGINS))
    assert (member["canInstall"], member["canUpload"]) == (True, False)

    with pytest.raises(WebApiError) as raised:
        start_plugin_market_operation(env.market, _auth(CAP_VIEW_PLUGINS), {"pluginId": "demo"})
    assert raised.value.status == 403

    async def chunks():
        yield b""

    with pytest.raises(WebApiError) as raised:
        await upload_plugin_market_package(env.market, _auth(CAP_RUN_PLUGINS), "x.ocp", chunks(), expected_bytes=None)
    assert raised.value.status == 403

    operation = start_plugin_market_operation(env.market, _auth(CAP_RUN_PLUGINS), {"pluginId": "demo"})
    assert (await env.wait(operation["operationId"]))["status"] == "succeeded"


@pytest.mark.asyncio
async def test_market_routes_serve_catalog_and_operations(env: _Env, monkeypatch: pytest.MonkeyPatch) -> None:
    from bot.web.server import WebApiServer

    env.publish("demo", "1.0.0")
    manager = SimpleNamespace(main_profile=SimpleNamespace(alias="main"), managed_profiles={}, plugin_service=env.plugins)
    server = WebApiServer(manager)
    server._plugin_market_service = env.market
    monkeypatch.setattr(server, "_auth_context", lambda request: _auth(CAP_VIEW_PLUGINS, CAP_RUN_PLUGINS))
    async with TestClient(TestServer(server._build_app())) as client:
        response = await client.get("/api/plugin-market")
        assert response.status == 200, await response.text()
        assert [plugin["id"] for plugin in (await response.json())["data"]["plugins"]] == ["demo"]

        response = await client.post("/api/plugin-market/operations", json={"items": [{"pluginId": "demo"}]})
        assert response.status == 202, await response.text()
        operation_id = (await response.json())["data"]["operationId"]
        await env.wait(operation_id)
        detail = await (await client.get(f"/api/plugin-market/operations/{operation_id}")).json()
        assert detail["data"]["status"] == "succeeded"
        active = await (await client.get("/api/plugin-market/operations/active")).json()
        assert active["data"]["operationId"] == operation_id

        response = await client.post("/api/plugin-market/packages", data={"file": io.BytesIO(b"x")})
        assert response.status == 403

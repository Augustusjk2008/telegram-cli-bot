"""Host side of the plugin market: cached index, catalog payloads and install operations.

Installs run as server tasks: the page starts an operation, receives its ID at
once and polls it, so leaving the page neither cancels the install nor loses
its result. One operation runs at a time per host.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import logging
import shutil
import threading
import time
import uuid
from collections import OrderedDict
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from bot.atomic_files import write_json_atomic
from bot.plugins.archive_safety import remove_path, sha256_file
from bot.plugins.catalog import classify_plugin_install, iter_source_plugin_dirs, read_manifest_json
from bot.plugins.runtime_installers import RUNTIME_INSTALL_ALLOWLIST
from bot.plugins.service import PluginTargetConflictError

from .deps import DependencyInstallError, dependencies_stale, dependency_fingerprint, install_requirements
from .fetch import MarketFetchError, download_file, fetch_bytes
from .package import MarketPackageError, extract_package, inspect_package
from .protocol import (
    DEPS_DIR_NAME,
    INSTALL_RECORD_NAME,
    INSTALL_RECORD_TYPE,
    MARKET_SPEC,
    MAX_ICON_BYTES,
    MAX_INDEX_BYTES,
    MAX_PACKAGE_BYTES,
    PACKAGE_SUFFIX,
    REQUIREMENTS_NAME,
    HostEnvironment,
    MarketIndex,
    MarketPackageRef,
    MarketPlugin,
    MarketProtocolError,
    MarketVersion,
    compare_semver,
    compatibility_problem,
    current_host_environment,
    icon_media_type,
    latest_installable,
    market_index_url,
    normalize_semver,
    parse_market_index,
    select_package,
    version_problem,
)

logger = logging.getLogger(__name__)

DEFAULT_MARKET_URL = "https://www.rnncode.cn/plugin-market/v1/"
AUTO_REFRESH_INTERVAL_SECONDS = 6 * 3600
AUTO_REFRESH_INITIAL_DELAY_SECONDS = 15.0
FAILED_FETCH_RETRY_SECONDS = 60.0
ICON_TIMEOUT_SECONDS = 5.0
ICON_BUDGET_SECONDS = 15.0
CANCEL_WAIT_SECONDS = 30.0
MAX_OPERATION_ITEMS = 50
_MAX_LOG_LINES = 200
_MAX_KEPT_OPERATIONS = 8
_UPLOAD_CHUNK_LIMIT = 1024 * 1024

DependencyInstaller = Callable[..., Awaitable[None]]


class PluginMarketError(Exception):
    """A market request the host refuses; ``status`` is the HTTP status to report."""

    def __init__(self, status: int, code: str, message: str, data: dict[str, Any] | None = None):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.data = data or {}


@dataclass(frozen=True)
class MarketSettings:
    enabled: bool
    url: str
    pip_index_url: str = ""


def settings_from_config() -> MarketSettings:
    from bot import config

    return MarketSettings(
        enabled=bool(getattr(config, "PLUGIN_MARKET_ENABLED", True)),
        url=str(getattr(config, "PLUGIN_MARKET_URL", "") or DEFAULT_MARKET_URL).strip(),
        pip_index_url=str(getattr(config, "PLUGIN_MARKET_PIP_INDEX_URL", "") or "").strip(),
    )


@dataclass(frozen=True)
class _ResolvedItem:
    plugin_id: str
    name: str
    version: str
    channel: str
    package: MarketPackageRef | None = None
    upload_path: Path | None = None


def read_install_record(plugin_root: Path) -> dict[str, Any] | None:
    raw = read_manifest_json(plugin_root / INSTALL_RECORD_NAME)
    return raw if raw is not None and raw.get("type") == INSTALL_RECORD_TYPE else None


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _error_payload(exc: BaseException) -> dict[str, str]:
    if isinstance(exc, PluginTargetConflictError):
        return {"code": "plugin_market_target_conflict", "message": str(exc)}
    if isinstance(exc, PluginMarketError):
        return {"code": exc.code, "message": exc.message}
    if isinstance(exc, (MarketFetchError, MarketProtocolError, DependencyInstallError)):
        return {"code": exc.code, "message": str(exc)}
    return {"code": "plugin_market_install_failed", "message": str(exc) or exc.__class__.__name__}


class PluginMarketService:
    def __init__(
        self,
        plugin_service: Any,
        *,
        state_root: Path | str | None = None,
        settings: Callable[[], MarketSettings] = settings_from_config,
        opener: Any | None = None,
        host: Callable[[], HostEnvironment] = current_host_environment,
        dependency_installer: DependencyInstaller = install_requirements,
    ) -> None:
        self.plugin_service = plugin_service
        self.state_root = (
            Path(state_root) if state_root is not None else Path(plugin_service.plugins_root).parent / ".plugin-market"
        )
        self._settings = settings
        self._opener = opener
        self._host = host
        self._install_dependencies = dependency_installer
        self._index: MarketIndex | None = None
        self._index_url = ""
        self._cache_loaded_for: str | None = None
        self._etag = ""
        self._fetched_at: float | None = None
        self._last_attempt_at = 0.0
        self._last_error: dict[str, str] | None = None
        self._refresh_lock = asyncio.Lock()
        self._icons_lock = asyncio.Lock()
        self._operations: OrderedDict[str, dict[str, Any]] = OrderedDict()
        # Set to stop the worker threads (download, extraction) of an operation being cancelled.
        self._cancel_events: dict[str, threading.Event] = {}
        self._tasks: dict[str, asyncio.Task[None]] = {}
        self._auto_task: asyncio.Task[None] | None = None

    # ------------------------------------------------------------ paths

    @property
    def _cache_dir(self) -> Path:
        return self.state_root / "cache"

    @property
    def _index_cache_path(self) -> Path:
        return self._cache_dir / "index.json"

    @property
    def _index_meta_path(self) -> Path:
        return self._cache_dir / "index.meta.json"

    @property
    def _icons_dir(self) -> Path:
        return self._cache_dir / "icons"

    @property
    def _packages_dir(self) -> Path:
        return self._cache_dir / "packages"

    @property
    def _staging_dir(self) -> Path:
        return self.state_root / "staging"

    @property
    def _uploads_dir(self) -> Path:
        return self.state_root / "uploads"

    # ------------------------------------------------------------ index

    def _resolve_index_url(self, settings: MarketSettings) -> str:
        try:
            return market_index_url(settings.url)
        except MarketProtocolError as exc:
            raise PluginMarketError(409, "plugin_market_invalid_url", str(exc)) from exc

    def _load_cached_index(self, index_url: str) -> None:
        if self._cache_loaded_for == index_url:
            return
        self._cache_loaded_for = index_url
        self._index = None
        self._index_url = index_url
        self._etag = ""
        self._fetched_at = None
        self._last_error = None
        self._last_attempt_at = 0.0
        meta = read_manifest_json(self._index_meta_path)
        if meta is None or meta.get("url") != index_url:
            return
        try:
            raw = json.loads(self._index_cache_path.read_text(encoding="utf-8"))
            self._index = parse_market_index(raw, str(meta.get("finalUrl") or index_url))
        except (OSError, ValueError) as exc:
            logger.warning("插件市场缓存无效，将重新获取: %s", exc)
            return
        self._etag = str(meta.get("etag") or "")
        fetched_at = meta.get("fetchedAt")
        self._fetched_at = float(fetched_at) if isinstance(fetched_at, (int, float)) else None

    def _fetch_index(self, index_url: str) -> None:
        result = fetch_bytes(
            index_url,
            max_bytes=MAX_INDEX_BYTES,
            etag=self._etag if self._index is not None else "",
            opener=self._opener,
        )
        now = time.time()
        final_url = result.url
        if result.not_modified and self._index is not None:
            meta = read_manifest_json(self._index_meta_path) or {}
            final_url = str(meta.get("finalUrl") or index_url)
        else:
            try:
                raw = json.loads((result.body or b"").decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise MarketProtocolError(f"插件市场索引不是有效 JSON: {exc}") from exc
            index = parse_market_index(raw, final_url)
            for warning in index.warnings:
                logger.info("插件市场索引条目已跳过: %s", warning)
            self._cache_dir.mkdir(parents=True, exist_ok=True)
            write_json_atomic(self._index_cache_path, raw)
            self._index = index
            self._etag = result.etag
        self._fetched_at = now
        write_json_atomic(
            self._index_meta_path,
            {"url": index_url, "finalUrl": final_url, "etag": self._etag, "fetchedAt": now},
        )

    def _fetch_icons(self, index: MarketIndex) -> None:
        wanted: set[str] = set()
        deadline = time.monotonic() + ICON_BUDGET_SECONDS
        for plugin in index.plugins:
            icon = plugin.icon
            if icon is None:
                continue
            wanted.add(icon.sha256)
            path = self._icons_dir / icon.sha256
            if path.is_file() or time.monotonic() > deadline:
                continue
            try:
                result = fetch_bytes(
                    icon.url, max_bytes=MAX_ICON_BYTES, opener=self._opener, accept="image/*", timeout=ICON_TIMEOUT_SECONDS,
                )
            except MarketFetchError as exc:
                logger.debug("插件图标获取失败 %s: %s", plugin.id, exc)
                continue
            body = result.body or b""
            if len(body) != icon.size or hashlib.sha256(body).hexdigest() != icon.sha256:
                logger.debug("插件图标校验失败: %s", plugin.id)
                continue
            self._icons_dir.mkdir(parents=True, exist_ok=True)
            path.write_bytes(body)
        if self._icons_dir.is_dir():
            for path in self._icons_dir.iterdir():
                if path.is_file() and path.name not in wanted:
                    path.unlink(missing_ok=True)

    async def refresh(self, *, force: bool = False) -> None:
        """Load the cached index and fetch the remote one when forced or nothing is cached."""
        settings = self._settings()
        if not settings.enabled:
            return
        try:
            index_url = self._resolve_index_url(settings)
        except PluginMarketError as exc:
            self._index = None
            self._cache_loaded_for = None
            self._last_error = {"code": exc.code, "message": exc.message}
            return
        if not force and self._cache_loaded_for == index_url and self._index is not None:
            # Reading the cached catalog never waits for a refresh that is fetching meanwhile.
            return
        async with self._refresh_lock:
            await asyncio.to_thread(self._load_cached_index, index_url)
            if not force and (self._index is not None or time.monotonic() - self._last_attempt_at < FAILED_FETCH_RETRY_SECONDS):
                return
            self._last_attempt_at = time.monotonic()
            try:
                await asyncio.to_thread(self._fetch_index, index_url)
            except (MarketFetchError, MarketProtocolError, OSError) as exc:
                self._last_error = _error_payload(exc) if not isinstance(exc, OSError) else {
                    "code": "plugin_market_cache_failed",
                    "message": f"插件市场缓存写入失败: {exc}",
                }
                logger.warning("插件市场索引获取失败: %s", exc)
            else:
                self._last_error = None
            index = self._index
        if index is not None and not self._icons_lock.locked():
            async with self._icons_lock:
                await asyncio.to_thread(self._fetch_icons, index)

    # ------------------------------------------------------------ catalog

    async def catalog(self, *, refresh: bool = False, can_install: bool = False, can_upload: bool = False) -> dict[str, Any]:
        settings = self._settings()
        if settings.enabled:
            await self.refresh(force=refresh)
        payload = await asyncio.to_thread(self._catalog_payload, settings, can_install, can_upload)
        # Operations change on the event loop, so they are read here rather than in the worker thread.
        payload["activeOperation"] = self.active_operation()
        return payload

    def _installed_plugins(self) -> dict[str, dict[str, Any]]:
        try:
            manifests = self.plugin_service.registry.list_manifests()
        except Exception as exc:
            logger.warning("读取已安装插件失败: %s", exc)
            return {}
        bundled: dict[str, str] = {}
        for source_dir in iter_source_plugin_dirs(Path(self.plugin_service.source_plugins_root)):
            raw = read_manifest_json(source_dir / "plugin.json") or {}
            bundled[str(raw.get("id") or source_dir.name).strip()] = source_dir.name
        installed: dict[str, dict[str, Any]] = {}
        for manifest in manifests:
            record = read_install_record(manifest.root)
            if record is not None:
                source = "market"
            elif bundled.get(manifest.plugin_id) == manifest.root.name:
                source = "bundled"
            else:
                source = "local"
            installed[manifest.plugin_id] = {
                "version": manifest.version,
                "source": source,
                "enabled": bool(manifest.enabled),
                "dependenciesStale": bool(record) and dependencies_stale(record.get("dependencies")),
            }
        return installed

    def _icon_url(self, plugin: MarketPlugin) -> str:
        icon = plugin.icon
        if icon is None:
            return ""
        media_type = icon_media_type(icon.url)
        path = self._icons_dir / icon.sha256
        try:
            data = path.read_bytes()
        except OSError:
            return ""
        if not media_type or len(data) > MAX_ICON_BYTES:
            return ""
        return f"data:{media_type};base64,{base64.b64encode(data).decode('ascii')}"

    @staticmethod
    def _version_payload(version: MarketVersion, host: HostEnvironment) -> dict[str, Any]:
        problem = version_problem(version, host)
        package = select_package(version, host.platform)
        return {
            "version": version.version,
            "channel": version.channel,
            "publishedAt": version.published_at,
            "changelog": version.changelog,
            "yanked": version.yanked,
            "compatible": not problem,
            "incompatibleReason": problem,
            "permissions": dict(version.permissions),
            "packageSize": package.size if package is not None else None,
        }

    @staticmethod
    def _is_newer(candidate: str, installed: str) -> bool:
        try:
            return compare_semver(candidate, installed) > 0
        except MarketProtocolError:
            return candidate != installed

    def _catalog_payload(self, settings: MarketSettings, can_install: bool, can_upload: bool) -> dict[str, Any]:
        host = self._host()
        index = self._index if settings.enabled else None
        installed = self._installed_plugins() if index is not None else {}
        plugins: list[dict[str, Any]] = []
        updates = 0
        for plugin in index.plugins if index is not None else ():
            latest = latest_installable(plugin, host)
            current = installed.get(plugin.id)
            update_available = bool(current and latest and self._is_newer(latest.version, current["version"]))
            updates += int(update_available)
            plugins.append({
                "id": plugin.id,
                "name": plugin.name,
                "summary": plugin.summary,
                "description": plugin.description,
                "publisher": plugin.publisher,
                "homepage": plugin.homepage,
                "license": plugin.license,
                "categories": list(plugin.categories),
                "fileExtensions": list(plugin.file_extensions),
                "iconUrl": self._icon_url(plugin),
                "latestVersion": latest.version if latest is not None else None,
                "installed": current,
                "updateAvailable": update_available,
                "versions": [self._version_payload(version, host) for version in plugin.versions],
            })
        return {
            "enabled": settings.enabled,
            "url": settings.url,
            "name": index.name if index is not None else "",
            "generatedAt": index.generated_at if index is not None else "",
            "fetchedAt": self._fetched_at if settings.enabled else None,
            "lastError": dict(self._last_error) if settings.enabled and self._last_error else None,
            "host": host.payload(),
            "canInstall": bool(can_install),
            "canUpload": bool(can_upload),
            "updatesAvailable": updates,
            "plugins": plugins,
            "activeOperation": None,
        }

    # ------------------------------------------------------------ operations

    @staticmethod
    def _snapshot(operation: dict[str, Any]) -> dict[str, Any]:
        return {
            "operationId": operation["operationId"],
            "kind": operation["kind"],
            "status": operation["status"],
            "stage": operation["stage"],
            "startedAt": operation["startedAt"],
            "finishedAt": operation["finishedAt"],
            "progress": dict(operation["progress"]) if operation["progress"] else None,
            "items": [
                {**item, "error": dict(item["error"]) if item["error"] else None}
                for item in operation["items"]
            ],
            "log": list(operation["log"]),
            "error": dict(operation["error"]) if operation["error"] else None,
        }

    def active_operation(self) -> dict[str, Any] | None:
        if not self._operations:
            return None
        return self._snapshot(next(reversed(self._operations.values())))

    def get_operation(self, operation_id: str) -> dict[str, Any]:
        operation = self._operations.get(str(operation_id or ""))
        if operation is None:
            raise PluginMarketError(404, "plugin_market_operation_not_found", "未找到插件市场操作")
        return self._snapshot(operation)

    def is_busy(self) -> bool:
        return any(operation["status"] == "running" for operation in self._operations.values())

    def _ensure_idle(self) -> None:
        running = next((item for item in self._operations.values() if item["status"] == "running"), None)
        if running is not None:
            raise PluginMarketError(
                409,
                "plugin_market_operation_running",
                "已有插件市场操作正在进行",
                {"operation": self._snapshot(running)},
            )

    def _require_enabled(self) -> MarketSettings:
        settings = self._settings()
        if not settings.enabled:
            raise PluginMarketError(409, "plugin_market_disabled", "插件市场未启用")
        return settings

    @staticmethod
    def _parse_items(items: Any) -> list[tuple[str, str]]:
        if not isinstance(items, list) or not items:
            raise PluginMarketError(400, "invalid_plugin_market_request", "items 必须是非空数组")
        if len(items) > MAX_OPERATION_ITEMS:
            raise PluginMarketError(400, "invalid_plugin_market_request", f"一次最多安装 {MAX_OPERATION_ITEMS} 个插件")
        parsed: list[tuple[str, str]] = []
        for item in items:
            if not isinstance(item, dict) or not isinstance(item.get("pluginId"), str) or not item["pluginId"].strip():
                raise PluginMarketError(400, "invalid_plugin_market_request", "每一项都需要 pluginId")
            version = item.get("version")
            if version is not None and not isinstance(version, str):
                raise PluginMarketError(400, "invalid_plugin_market_request", "version 必须是字符串")
            plugin_id = item["pluginId"].strip()
            if any(existing == plugin_id for existing, _version in parsed):
                raise PluginMarketError(400, "invalid_plugin_market_request", f"重复的插件: {plugin_id}")
            parsed.append((plugin_id, (version or "").strip()))
        return parsed

    def _resolve(self, plugin_id: str, version_text: str, host: HostEnvironment) -> _ResolvedItem:
        assert self._index is not None
        plugin = self._index.plugin(plugin_id)
        if plugin is None:
            raise PluginMarketError(404, "plugin_market_plugin_not_found", f"插件市场中没有插件: {plugin_id}")
        if version_text:
            try:
                normalized = normalize_semver(version_text)
            except MarketProtocolError as exc:
                raise PluginMarketError(400, "invalid_plugin_market_request", str(exc)) from exc
            version = plugin.version(normalized)
            if version is None:
                raise PluginMarketError(404, "plugin_market_version_not_found", f"{plugin.name} 没有版本 {version_text}")
            if version.yanked:
                raise PluginMarketError(409, "plugin_market_incompatible", f"{plugin.name} {version.version} 已撤回")
        else:
            version = latest_installable(plugin, host)
            if version is None:
                reason = version_problem(plugin.versions[0], host) if plugin.versions else "没有可安装的版本"
                raise PluginMarketError(409, "plugin_market_incompatible", f"{plugin.name} 无法安装: {reason or '没有可安装的稳定版本'}")
        problem = version_problem(version, host)
        if problem:
            raise PluginMarketError(409, "plugin_market_incompatible", f"{plugin.name} {version.version} 无法安装: {problem}")
        target = Path(self.plugin_service.plugins_root) / plugin.id
        installed_root = self._installed_root(plugin.id)
        if target.exists() and (installed_root is None or installed_root.resolve() != target.resolve()):
            raise PluginMarketError(
                409,
                "plugin_market_target_conflict",
                f"插件目录 {plugin.id} 已被其他内容占用，请先移走或卸载它再安装 {plugin.name}",
            )
        return _ResolvedItem(
            plugin_id=plugin.id,
            name=plugin.name,
            version=version.version,
            channel=version.channel,
            package=select_package(version, host.platform),
        )

    def start_install(self, items: Any, *, actor: str = "") -> dict[str, Any]:
        """Validate ``items`` against the cached index and start installing them in order."""
        self._require_enabled()
        self._ensure_idle()
        parsed = self._parse_items(items)
        if self._index is None:
            raise PluginMarketError(409, "plugin_market_index_unavailable", "插件市场索引尚未加载，请先刷新插件市场")
        host = self._host()
        resolved = [self._resolve(plugin_id, version_text, host) for plugin_id, version_text in parsed]
        return self._start("install", resolved, actor=actor, market_url=self._index_url)

    async def start_upload(
        self,
        filename: str,
        chunks: AsyncIterator[bytes],
        *,
        expected_bytes: int | None = None,
        actor: str = "",
    ) -> dict[str, Any]:
        """Store an uploaded ``.ocp`` package and start installing it."""
        self._ensure_idle()
        if not str(filename or "").lower().endswith(PACKAGE_SUFFIX):
            raise PluginMarketError(400, "plugin_market_upload_invalid", f"请上传 {PACKAGE_SUFFIX} 插件包")
        if expected_bytes is not None and expected_bytes > MAX_PACKAGE_BYTES:
            raise PluginMarketError(413, "plugin_market_upload_too_large", "插件包超过大小限制")
        operation_id = f"pmo_{uuid.uuid4().hex}"
        upload_path = self._uploads_dir / f"{operation_id}{PACKAGE_SUFFIX}"
        upload_path.parent.mkdir(parents=True, exist_ok=True)
        keep = False
        try:
            total = 0
            with upload_path.open("wb") as output:
                async for chunk in chunks:
                    total += len(chunk)
                    if total > MAX_PACKAGE_BYTES:
                        raise PluginMarketError(413, "plugin_market_upload_too_large", "插件包超过大小限制")
                    await asyncio.to_thread(output.write, chunk)
            if total == 0:
                raise PluginMarketError(400, "plugin_market_upload_invalid", "插件包为空")
            try:
                metadata, manifest_raw = await asyncio.to_thread(inspect_package, upload_path)
            except MarketProtocolError as exc:
                raise PluginMarketError(400, exc.code, str(exc)) from exc
            host = self._host()
            problem = compatibility_problem(metadata.requires, host)
            if not problem and metadata.platform not in {"any", host.platform}:
                problem = f"插件包适用于 {metadata.platform}，当前为 {host.platform}"
            if problem:
                raise PluginMarketError(409, "plugin_market_incompatible", f"{metadata.plugin_id} {metadata.version} 无法安装: {problem}")
            self._ensure_idle()
            item = _ResolvedItem(
                plugin_id=metadata.plugin_id,
                name=str(manifest_raw.get("name") or metadata.plugin_id).strip() or metadata.plugin_id,
                version=metadata.version,
                channel="",
                upload_path=upload_path,
            )
            snapshot = self._start("upload", [item], actor=actor, market_url="", operation_id=operation_id)
            keep = True
            return snapshot
        finally:
            if not keep:
                upload_path.unlink(missing_ok=True)

    def _start(
        self,
        kind: str,
        resolved: list[_ResolvedItem],
        *,
        actor: str,
        market_url: str,
        operation_id: str | None = None,
    ) -> dict[str, Any]:
        operation: dict[str, Any] = {
            "operationId": operation_id or f"pmo_{uuid.uuid4().hex}",
            "kind": kind,
            "status": "running",
            "stage": "queued",
            "startedAt": time.time(),
            "finishedAt": None,
            "progress": None,
            "items": [
                {
                    "pluginId": item.plugin_id,
                    "name": item.name,
                    "version": item.version,
                    "status": "pending",
                    "installOutcome": None,
                    "previousVersion": None,
                    "error": None,
                }
                for item in resolved
            ],
            "log": [],
            "error": None,
        }
        self._operations[operation["operationId"]] = operation
        self._cancel_events[operation["operationId"]] = threading.Event()
        while len(self._operations) > _MAX_KEPT_OPERATIONS:
            oldest_id, oldest = next(iter(self._operations.items()))
            if oldest["status"] == "running":
                break
            self._operations.pop(oldest_id)
        # The task belongs to the server, not to the request that started it.
        self._tasks[operation["operationId"]] = asyncio.create_task(
            self._run(operation, resolved, actor=actor, market_url=market_url),
            name=f"plugin-market-{operation['operationId']}",
        )
        return self._snapshot(operation)

    @staticmethod
    def _log(operation: dict[str, Any], line: str) -> None:
        log = operation["log"]
        log.append(line)
        if len(log) > _MAX_LOG_LINES:
            del log[: len(log) - _MAX_LOG_LINES]

    async def _run(self, operation: dict[str, Any], resolved: list[_ResolvedItem], *, actor: str, market_url: str) -> None:
        try:
            for payload, item in zip(operation["items"], resolved):
                payload["status"] = "running"
                try:
                    outcome, previous = await self._install_item(operation, item, actor=actor, market_url=market_url)
                except asyncio.CancelledError:
                    payload.update(status="failed", error={"code": "plugin_market_interrupted", "message": "安装已中断"})
                    raise
                except Exception as exc:
                    error = _error_payload(exc)
                    if not isinstance(exc, (PluginMarketError, MarketProtocolError, MarketFetchError, DependencyInstallError)):
                        logger.exception("插件市场安装失败 %s: %s", item.plugin_id, exc)
                    payload.update(status="failed", error=error)
                    if operation["error"] is None:
                        operation["error"] = dict(error)
                    self._log(operation, f"{item.name} {item.version}: {error['message']}")
                else:
                    payload.update(status="succeeded", installOutcome=outcome, previousVersion=previous)
        except asyncio.CancelledError:
            if operation["error"] is None:
                operation["error"] = {"code": "plugin_market_interrupted", "message": "插件市场操作已中断，请刷新后确认结果"}
            raise
        finally:
            operation["status"] = "failed" if operation["error"] is not None else "succeeded"
            operation["stage"] = "done"
            operation["progress"] = None
            operation["finishedAt"] = time.time()
            self._tasks.pop(operation["operationId"], None)
            self._cancel_events.pop(operation["operationId"], None)
            await asyncio.to_thread(self._cleanup_after_operation, operation["operationId"])

    def _staging_root(self, operation_id: str) -> Path:
        # Kept short: Windows limits paths to 260 characters and pip --target nests deeply.
        return self._staging_dir / operation_id.removeprefix("pmo_")[:12]

    @staticmethod
    def _preserved_paths(plugin_id: str) -> tuple[str, ...]:
        """Runtimes the host downloads into a plugin directory survive its updates."""
        return tuple(spec.target_relative_path for spec in RUNTIME_INSTALL_ALLOWLIST.values() if spec.plugin_id == plugin_id)

    async def _blocking(self, operation: dict[str, Any], func: Callable[..., Any], *args: Any) -> Any:
        """Run ``func`` in a worker thread; on cancellation stop it and wait for it before unwinding."""
        future = asyncio.get_running_loop().run_in_executor(None, lambda: func(*args))
        try:
            return await asyncio.shield(future)
        except asyncio.CancelledError:
            event = self._cancel_events.get(operation["operationId"])
            if event is not None:
                event.set()
            try:
                await asyncio.wait_for(asyncio.shield(future), timeout=CANCEL_WAIT_SECONDS)
            except BaseException:
                pass
            raise

    def _checkpoint(self, operation: dict[str, Any]) -> Callable[[], None]:
        event = self._cancel_events.get(operation["operationId"])

        def check() -> None:
            if event is not None and event.is_set():
                raise MarketPackageError("插件安装已中断", code="plugin_market_interrupted")

        return check

    async def _install_item(
        self,
        operation: dict[str, Any],
        item: _ResolvedItem,
        *,
        actor: str,
        market_url: str,
    ) -> tuple[str, str | None]:
        staged = self._staging_root(operation["operationId"]) / item.plugin_id
        try:
            if item.package is not None:
                operation["stage"] = "downloading"
                package_path = await self._blocking(operation, self._cached_package, item.package, operation)
                package_sha256 = item.package.sha256
            else:
                assert item.upload_path is not None
                package_path = item.upload_path
                package_sha256 = await self._blocking(operation, sha256_file, package_path)
            operation["stage"] = "verifying"
            operation["progress"] = None
            extracted = await self._blocking(
                operation, lambda: extract_package(package_path, staged, checkpoint=self._checkpoint(operation))
            )
            metadata = extracted.metadata
            if metadata.plugin_id != item.plugin_id or metadata.version != item.version:
                raise MarketPackageError(
                    f"插件包内容为 {metadata.plugin_id} {metadata.version}，应为 {item.plugin_id} {item.version}"
                )
            if item.package is not None and metadata.platform != item.package.platform:
                raise MarketPackageError(f"插件包平台为 {metadata.platform}，索引声明为 {item.package.platform}")
            operation["stage"] = "dependencies"
            dependencies = await self._prepare_dependencies(operation, staged, item)
            operation["stage"] = "activating"
            record = {
                "type": INSTALL_RECORD_TYPE,
                "spec": MARKET_SPEC,
                "pluginId": metadata.plugin_id,
                "version": metadata.version,
                "platform": metadata.platform,
                "channel": item.channel,
                "source": "market" if item.package is not None else "upload",
                "market": market_url,
                "packageSha256": package_sha256,
                "dependencies": dependencies,
                "installedAt": _utc_now(),
                "installedBy": actor,
            }
            payload, previous = await self.plugin_service.install_staged_plugin(
                staged,
                install_record=record,
                preserve_paths=self._preserved_paths(metadata.plugin_id),
            )
            if item.upload_path is not None:
                await asyncio.to_thread(self._keep_uploaded_package, item.upload_path, package_sha256)
            self._log(operation, f"已安装 {item.name} {metadata.version}")
            return classify_plugin_install(previous, str(payload.get("version") or metadata.version)), previous
        finally:
            await asyncio.to_thread(remove_path, staged)

    def _cached_package(self, package: MarketPackageRef, operation: dict[str, Any]) -> Path:
        path = self._packages_dir / f"{package.sha256}{PACKAGE_SUFFIX}"
        if path.is_file():
            if path.stat().st_size == package.size and sha256_file(path) == package.sha256:
                return path
            path.unlink(missing_ok=True)
        operation["progress"] = {"downloadedBytes": 0, "totalBytes": package.size}

        def report(done: int, total: int) -> None:
            operation["progress"] = {"downloadedBytes": done, "totalBytes": total}

        download_file(
            package.url,
            path,
            sha256=package.sha256,
            size=package.size,
            opener=self._opener,
            progress=report,
            cancel=self._cancel_events.get(operation["operationId"]),
        )
        return path

    def _keep_uploaded_package(self, upload_path: Path, sha256: str) -> None:
        self._packages_dir.mkdir(parents=True, exist_ok=True)
        target = self._packages_dir / f"{sha256}{PACKAGE_SUFFIX}"
        if target.exists():
            upload_path.unlink(missing_ok=True)
        else:
            upload_path.replace(target)

    def _installed_root(self, plugin_id: str) -> Path | None:
        try:
            return self.plugin_service.registry.get_manifest(plugin_id).root
        except (KeyError, ValueError):
            return None

    async def _prepare_dependencies(self, operation: dict[str, Any], staged: Path, item: _ResolvedItem) -> dict[str, str] | None:
        requirements = staged / REQUIREMENTS_NAME
        if not requirements.is_file():
            return None
        fingerprint = await asyncio.to_thread(dependency_fingerprint, requirements)
        target = staged / DEPS_DIR_NAME
        installed_root = self._installed_root(item.plugin_id)
        if installed_root is not None:
            record = read_install_record(installed_root)
            installed_deps = installed_root / DEPS_DIR_NAME
            if record is not None and record.get("dependencies") == fingerprint and installed_deps.is_dir():
                self._log(operation, f"{item.name}: 依赖未变化，复用已安装的依赖")
                await self._blocking(operation, lambda: shutil.copytree(installed_deps, target, symlinks=True))
                return fingerprint
        self._log(operation, f"{item.name}: 正在安装 Python 依赖")
        await self._install_dependencies(
            requirements,
            target,
            index_url=self._settings().pip_index_url,
            log=lambda line: self._log(operation, line),
        )
        return fingerprint

    def _cleanup_after_operation(self, operation_id: str) -> None:
        remove_path(self._staging_root(operation_id))
        (self._uploads_dir / f"{operation_id}{PACKAGE_SUFFIX}").unlink(missing_ok=True)
        self._prune_package_cache()

    def _prune_package_cache(self) -> None:
        """Keep only the packages of installed market plugins, which repairs reuse."""
        if not self._packages_dir.is_dir():
            return
        try:
            manifests = self.plugin_service.registry.list_manifests()
        except Exception:
            return
        keep = set()
        for manifest in manifests:
            record = read_install_record(manifest.root)
            if record is not None and isinstance(record.get("packageSha256"), str):
                keep.add(f"{record['packageSha256']}{PACKAGE_SUFFIX}")
        for path in self._packages_dir.iterdir():
            if path.is_file() and path.name not in keep:
                path.unlink(missing_ok=True)

    # ------------------------------------------------------------ lifecycle

    def start_background(self) -> None:
        if self._auto_task is None or self._auto_task.done():
            self._auto_task = asyncio.create_task(self._auto_refresh_loop(), name="plugin-market-refresh")

    async def _auto_refresh_loop(self) -> None:
        """Clear leftovers of an interrupted install, then refresh the index periodically (never installs)."""
        await asyncio.to_thread(remove_path, self._staging_dir)
        await asyncio.to_thread(remove_path, self._uploads_dir)
        await asyncio.sleep(AUTO_REFRESH_INITIAL_DELAY_SECONDS)
        while True:
            try:
                await self.refresh(force=True)
            except Exception as exc:
                logger.warning("插件市场后台刷新失败: %s", exc)
            await asyncio.sleep(AUTO_REFRESH_INTERVAL_SECONDS)

    async def shutdown(self) -> None:
        tasks = [task for task in (self._auto_task, *self._tasks.values()) if task is not None and not task.done()]
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        self._auto_task = None

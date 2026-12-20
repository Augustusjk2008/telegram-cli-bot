"""Orbit plugin market protocol v1: index, package metadata and compatibility.

The market is a set of static files: ``index.json`` lists every plugin and its
versions, and each version points to ``.ocp`` packages by URL, size and SHA-256.
See ``PROTOCOL.md`` next to this module for the full contract.
"""

from __future__ import annotations

import ipaddress
import platform
import re
import sys
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urljoin, urlsplit

MARKET_SPEC = 1
INDEX_TYPE = "orbit.plugin-index"
PACKAGE_TYPE = "orbit.plugin-package"
INSTALL_RECORD_TYPE = "orbit.plugin-install"

INDEX_FILENAME = "index.json"
PACKAGE_SUFFIX = ".ocp"
PACKAGE_METADATA_PATH = "META-INF/package.json"
INSTALL_RECORD_NAME = ".orbit-market.json"
DEPS_DIR_NAME = ".deps"
REQUIREMENTS_NAME = "requirements.txt"

HOST_API_VERSIONS = frozenset({1})
MANIFEST_SCHEMA_VERSIONS = frozenset({2})
PLATFORMS = ("any", "windows-x64", "windows-arm64", "linux-x64", "linux-arm64", "macos-x64", "macos-arm64")
CHANNELS = ("stable", "beta")
PERMISSION_KEYS = ("workspaceRead", "workspaceList", "workspaceWrite", "tempArtifacts")

MAX_INDEX_BYTES = 8 * 1024 * 1024
MAX_ICON_BYTES = 128 * 1024
MAX_PACKAGE_BYTES = 256 * 1024 * 1024
MAX_EXTRACTED_BYTES = 1024 * 1024 * 1024
MAX_PACKAGE_FILES = 20_000
MAX_VERSIONS_PER_PLUGIN = 50

PLUGIN_ID_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,62}[a-z0-9])$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_PARTIAL_VERSION_RE = re.compile(r"^v?(\d+)(?:\.(\d+))?(?:\.(\d+))?(-[0-9A-Za-z.-]+)?(\+[0-9A-Za-z.-]+)?$")
_COMPARATOR_RE = re.compile(r"^(>=|<=|>|<|==|=)?\s*(\S+)$")
_TEXT_LIMITS = {"short": 256, "summary": 1024, "long": 64 * 1024}
_ICON_MEDIA_TYPES = {".svg": "image/svg+xml", ".png": "image/png", ".webp": "image/webp"}


class MarketProtocolError(ValueError):
    """A market document or package violates the protocol."""

    def __init__(self, message: str, *, code: str = "plugin_market_invalid_index"):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class MarketRequirements:
    orbit: str = ""
    manifest_schema: int = 2
    host_api: int = 1
    python: str = ""
    renderers: tuple[str, ...] = ()

    def payload(self) -> dict[str, Any]:
        return {
            "orbit": self.orbit,
            "manifestSchema": self.manifest_schema,
            "hostApi": self.host_api,
            "python": self.python,
            "renderers": list(self.renderers),
        }


@dataclass(frozen=True)
class MarketAsset:
    url: str
    sha256: str
    size: int


@dataclass(frozen=True)
class MarketPackageRef:
    platform: str
    url: str
    sha256: str
    size: int


@dataclass(frozen=True)
class MarketVersion:
    version: str
    channel: str = "stable"
    published_at: str = ""
    changelog: str = ""
    yanked: bool = False
    requires: MarketRequirements = field(default_factory=MarketRequirements)
    permissions: dict[str, bool] = field(default_factory=dict)
    packages: tuple[MarketPackageRef, ...] = ()


@dataclass(frozen=True)
class MarketPlugin:
    id: str
    name: str
    summary: str = ""
    description: str = ""
    publisher: str = ""
    homepage: str = ""
    license: str = ""
    categories: tuple[str, ...] = ()
    file_extensions: tuple[str, ...] = ()
    icon: MarketAsset | None = None
    versions: tuple[MarketVersion, ...] = ()

    def version(self, value: str) -> MarketVersion | None:
        return next((item for item in self.versions if item.version == value), None)


@dataclass(frozen=True)
class MarketIndex:
    name: str = ""
    generated_at: str = ""
    plugins: tuple[MarketPlugin, ...] = ()
    warnings: tuple[str, ...] = ()

    def plugin(self, plugin_id: str) -> MarketPlugin | None:
        return next((item for item in self.plugins if item.id == plugin_id), None)


@dataclass(frozen=True)
class PackageFile:
    path: str
    sha256: str
    size: int
    executable: bool = False


@dataclass(frozen=True)
class PackageMetadata:
    plugin_id: str
    version: str
    platform: str
    requires: MarketRequirements
    files: tuple[PackageFile, ...]

    def payload(self) -> dict[str, Any]:
        return {
            "type": PACKAGE_TYPE,
            "spec": MARKET_SPEC,
            "pluginId": self.plugin_id,
            "version": self.version,
            "platform": self.platform,
            "requires": self.requires.payload(),
            "files": [
                {"path": item.path, "sha256": item.sha256, "size": item.size, **({"executable": True} if item.executable else {})}
                for item in self.files
            ],
        }


@dataclass(frozen=True)
class HostEnvironment:
    app_version: str
    python_version: str
    platform: str
    renderers: frozenset[str]
    host_api_versions: frozenset[int] = HOST_API_VERSIONS
    manifest_schema_versions: frozenset[int] = MANIFEST_SCHEMA_VERSIONS

    def payload(self) -> dict[str, str]:
        return {"version": self.app_version, "platform": self.platform, "python": self.python_version}


# ---------------------------------------------------------------- versions


def _compare_versions(left: str, right: str) -> int:
    from scripts.update_package import compare_versions

    return compare_versions(left, right)


def normalize_semver(value: Any, *, partial: bool = False) -> str:
    """Return ``value`` as SemVer; ``partial`` pads ``3.10`` to ``3.10.0`` for ranges."""
    text = str(value or "").strip()
    if partial:
        match = _PARTIAL_VERSION_RE.fullmatch(text)
        if not match:
            raise MarketProtocolError(f"版本格式无效: {value}")
        major, minor, patch, pre, build = match.groups()
        text = f"{int(major)}.{int(minor or 0)}.{int(patch or 0)}{pre or ''}{build or ''}"
    from scripts.update_package import normalize_version

    try:
        return normalize_version(text)
    except ValueError as exc:
        raise MarketProtocolError(f"版本格式无效: {value}") from exc


def compare_semver(left: str, right: str) -> int:
    return _compare_versions(normalize_semver(left, partial=True), normalize_semver(right, partial=True))


def _parse_range(spec: str) -> list[list[tuple[str, str]]]:
    alternatives: list[list[tuple[str, str]]] = []
    for alternative in str(spec or "").split("||"):
        comparators: list[tuple[str, str]] = []
        tokens = alternative.replace(",", " ").split()
        if not tokens:
            raise MarketProtocolError(f"版本范围包含空的备选项: {spec}")
        index = 0
        while index < len(tokens):
            token = tokens[index]
            if token in {">=", "<=", ">", "<", "==", "="} and index + 1 < len(tokens):
                token = token + tokens[index + 1]
                index += 1
            index += 1
            if token == "*":
                continue
            match = _COMPARATOR_RE.fullmatch(token)
            if not match:
                raise MarketProtocolError(f"版本范围无效: {spec}")
            operator = "=" if (match.group(1) or "=") == "==" else (match.group(1) or "=")
            # An exact match names a full X.Y.Z, so "3.11" cannot silently mean only 3.11.0.
            bound = normalize_semver(match.group(2), partial=operator != "=")
            comparators.append((operator, bound))
        alternatives.append(comparators)
    return alternatives


def validate_range(spec: str) -> str:
    text = str(spec or "").strip()
    if text:
        _parse_range(text)
    return text


def version_satisfies(version: str, spec: str) -> bool:
    text = str(spec or "").strip()
    if not text:
        return True
    current = normalize_semver(version, partial=True)
    for comparators in _parse_range(text):
        if all(_comparator_matches(current, operator, bound) for operator, bound in comparators):
            return True
    return False


def _comparator_matches(current: str, operator: str, bound: str) -> bool:
    order = _compare_versions(current, bound)
    return {
        ">=": order >= 0,
        "<=": order <= 0,
        ">": order > 0,
        "<": order < 0,
        "=": order == 0,
    }[operator]


# ---------------------------------------------------------------- host


def host_platform() -> str:
    if sys.platform.startswith("win"):
        os_name = "windows"
    elif sys.platform == "darwin":
        os_name = "macos"
    elif sys.platform.startswith("linux"):
        os_name = "linux"
    else:
        os_name = sys.platform
    machine = platform.machine().lower()
    arch = {"amd64": "x64", "x86_64": "x64", "x64": "x64", "arm64": "arm64", "aarch64": "arm64"}.get(machine, machine)
    return f"{os_name}-{arch}"


def current_host_environment() -> HostEnvironment:
    from bot.plugins.manifest import PLUGIN_VIEW_RENDERERS
    from bot.version import APP_VERSION

    return HostEnvironment(
        app_version=APP_VERSION,
        python_version=".".join(str(part) for part in sys.version_info[:3]),
        platform=host_platform(),
        renderers=frozenset(PLUGIN_VIEW_RENDERERS),
    )


def compatibility_problem(requires: MarketRequirements, host: HostEnvironment) -> str:
    """Return why ``host`` cannot run a package with ``requires``, or ``""``."""
    if requires.manifest_schema not in host.manifest_schema_versions:
        return f"需要插件清单 schemaVersion {requires.manifest_schema}"
    if requires.host_api not in host.host_api_versions:
        return f"需要插件 Host API {requires.host_api}"
    try:
        if requires.orbit and not version_satisfies(host.app_version, requires.orbit):
            return f"需要 Orbit {requires.orbit}（当前 {host.app_version}）"
    except MarketProtocolError:
        return f"无法比较 Orbit 版本要求: {requires.orbit}"
    try:
        if requires.python and not version_satisfies(host.python_version, requires.python):
            return f"需要 Python {requires.python}（当前 {host.python_version}）"
    except MarketProtocolError:
        return f"无法比较 Python 版本要求: {requires.python}"
    missing = [renderer for renderer in requires.renderers if renderer not in host.renderers]
    if missing:
        return f"需要更新的宿主视图: {', '.join(missing)}"
    return ""


def select_package(version: MarketVersion, platform_name: str) -> MarketPackageRef | None:
    exact = next((item for item in version.packages if item.platform == platform_name), None)
    return exact or next((item for item in version.packages if item.platform == "any"), None)


def version_problem(version: MarketVersion, host: HostEnvironment) -> str:
    problem = compatibility_problem(version.requires, host)
    if problem:
        return problem
    if select_package(version, host.platform) is None:
        return f"没有适用于 {host.platform} 的安装包"
    return ""


def latest_installable(plugin: MarketPlugin, host: HostEnvironment) -> MarketVersion | None:
    for version in plugin.versions:
        if version.channel == "stable" and not version.yanked and not version_problem(version, host):
            return version
    return None


# ---------------------------------------------------------------- URLs


def _is_loopback_host(hostname: str) -> bool:
    host = hostname.strip("[]").lower()
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def check_market_url(url: str, *, label: str = "插件市场地址") -> str:
    """Require HTTPS, or plain HTTP on a loopback host (a market served for local testing)."""
    text = str(url or "").strip()
    try:
        parsed = urlsplit(text)
        parsed.port  # Validate an explicit port.
    except ValueError as exc:
        raise MarketProtocolError(f"{label}无效: {text}") from exc
    hostname = parsed.hostname or ""
    if not hostname or any(char.isspace() for char in text):
        raise MarketProtocolError(f"{label}无效: {text}")
    scheme = parsed.scheme.lower()
    if scheme == "https" or (scheme == "http" and _is_loopback_host(hostname)):
        return text
    raise MarketProtocolError(f"{label}必须使用 HTTPS: {text}")


def market_index_url(configured: str) -> str:
    """Resolve ``PLUGIN_MARKET_URL``: a market base directory or a direct ``.json`` index URL."""
    text = check_market_url(configured)
    path = urlsplit(text).path
    if path.lower().endswith(".json"):
        return text
    return urljoin(text if text.endswith("/") else f"{text}/", INDEX_FILENAME)


def resolve_market_url(index_url: str, value: Any, *, label: str) -> str:
    text = str(value or "").strip()
    if not text:
        raise MarketProtocolError(f"{label}缺少 url")
    return check_market_url(urljoin(index_url, text), label=label)


# ---------------------------------------------------------------- parsing helpers


def _mapping(value: Any, label: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise MarketProtocolError(f"{label} 必须是对象")
    return value


def _text(value: Any, limit: str = "short") -> str:
    if value is None:
        return ""
    if not isinstance(value, (str, int, float)) or isinstance(value, bool):
        return ""
    return str(value).strip()[: _TEXT_LIMITS[limit]]


def _string_list(value: Any, *, limit: int = 32) -> tuple[str, ...]:
    if not isinstance(value, list):
        return ()
    items: list[str] = []
    for item in value:
        text = _text(item)
        if text and text not in items:
            items.append(text)
        if len(items) >= limit:
            break
    return tuple(items)


def _sha256(value: Any, label: str) -> str:
    text = str(value or "").strip().lower()
    if not _SHA256_RE.fullmatch(text):
        raise MarketProtocolError(f"{label} sha256 无效")
    return text


def _size(value: Any, label: str, cap: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise MarketProtocolError(f"{label} size 必须是正整数")
    if value > cap:
        raise MarketProtocolError(f"{label} 超过大小限制")
    return value


def check_spec(raw: dict[str, Any], expected_type: str, label: str) -> None:
    if raw.get("type") != expected_type:
        raise MarketProtocolError(f"{label} type 必须是 {expected_type}")
    spec = raw.get("spec")
    if isinstance(spec, bool) or not isinstance(spec, int) or spec < 1:
        raise MarketProtocolError(f"{label} spec 无效")
    if spec > MARKET_SPEC:
        raise MarketProtocolError(
            f"{label}使用协议版本 {spec}，当前程序只支持 {MARKET_SPEC}，请先更新 Orbit",
            code="plugin_market_unsupported_spec",
        )


def check_plugin_id(value: Any) -> str:
    """An id is also the install directory name, so it must be usable as one on Windows."""
    from bot.plugins.archive_safety import WINDOWS_RESERVED_NAMES

    text = str(value or "").strip()
    if not PLUGIN_ID_RE.fullmatch(text) or text.casefold() in WINDOWS_RESERVED_NAMES:
        raise MarketProtocolError(f"插件 id 无效: {value}")
    return text


def parse_requirements(value: Any) -> MarketRequirements:
    if value is None:
        return MarketRequirements()
    current = _mapping(value, "requires")

    def _int(key: str, default: int) -> int:
        raw = current.get(key, default)
        if isinstance(raw, bool) or not isinstance(raw, int):
            raise MarketProtocolError(f"requires.{key} 必须是整数")
        return raw

    renderers = current.get("renderers") or []
    if not isinstance(renderers, list) or not all(isinstance(item, str) and item.strip() for item in renderers):
        raise MarketProtocolError("requires.renderers 必须是字符串数组")
    return MarketRequirements(
        orbit=validate_range(_text(current.get("orbit"))),
        manifest_schema=_int("manifestSchema", 2),
        host_api=_int("hostApi", 1),
        python=validate_range(_text(current.get("python"))),
        renderers=tuple(dict.fromkeys(item.strip() for item in renderers)),
    )


def parse_permissions(value: Any) -> dict[str, bool]:
    current = value if isinstance(value, dict) else {}
    return {key: bool(current.get(key, False)) for key in PERMISSION_KEYS}


def _parse_package_ref(value: Any, index_url: str, label: str) -> MarketPackageRef:
    current = _mapping(value, label)
    platform_name = str(current.get("platform") or "any").strip()
    if platform_name not in PLATFORMS:
        raise MarketProtocolError(f"{label} platform 不受支持: {platform_name}")
    return MarketPackageRef(
        platform=platform_name,
        url=resolve_market_url(index_url, current.get("url"), label=label),
        sha256=_sha256(current.get("sha256"), label),
        size=_size(current.get("size"), label, MAX_PACKAGE_BYTES),
    )


def _parse_version(value: Any, index_url: str, label: str) -> MarketVersion:
    current = _mapping(value, label)
    version = normalize_semver(current.get("version"))
    channel = str(current.get("channel") or "stable").strip()
    if channel not in CHANNELS:
        raise MarketProtocolError(f"{label} channel 不受支持: {channel}")
    packages_raw = current.get("packages")
    if not isinstance(packages_raw, list) or not packages_raw:
        raise MarketProtocolError(f"{label} packages 不能为空")
    packages: list[MarketPackageRef] = []
    for position, item in enumerate(packages_raw):
        package = _parse_package_ref(item, index_url, f"{label}.packages[{position}]")
        if any(existing.platform == package.platform for existing in packages):
            raise MarketProtocolError(f"{label} 重复的 platform: {package.platform}")
        packages.append(package)
    return MarketVersion(
        version=version,
        channel=channel,
        published_at=_text(current.get("publishedAt")),
        changelog=_text(current.get("changelog"), "long"),
        yanked=bool(current.get("yanked", False)),
        requires=parse_requirements(current.get("requires")),
        permissions=parse_permissions(current.get("permissions")),
        packages=tuple(packages),
    )


def _parse_icon(value: Any, index_url: str) -> MarketAsset | None:
    if value is None:
        return None
    current = _mapping(value, "icon")
    url = resolve_market_url(index_url, current.get("url"), label="icon")
    if urlsplit(url).path.lower().rsplit(".", 1)[-1] not in {"svg", "png", "webp"}:
        raise MarketProtocolError("icon 仅支持 .svg/.png/.webp")
    return MarketAsset(
        url=url,
        sha256=_sha256(current.get("sha256"), "icon"),
        size=_size(current.get("size"), "icon", MAX_ICON_BYTES),
    )


def icon_media_type(url: str) -> str:
    suffix = "." + urlsplit(url).path.lower().rsplit(".", 1)[-1]
    return _ICON_MEDIA_TYPES.get(suffix, "")


def _parse_plugin(value: Any, index_url: str, warnings: list[str]) -> MarketPlugin:
    current = _mapping(value, "plugin")
    plugin_id = check_plugin_id(current.get("id"))
    versions_raw = current.get("versions")
    if not isinstance(versions_raw, list):
        raise MarketProtocolError(f"{plugin_id}: versions 必须是数组")
    versions: list[MarketVersion] = []
    for position, item in enumerate(versions_raw):
        try:
            version = _parse_version(item, index_url, f"{plugin_id}.versions[{position}]")
        except MarketProtocolError as exc:
            warnings.append(str(exc))
            continue
        if any(existing.version == version.version for existing in versions):
            warnings.append(f"{plugin_id}: 重复的版本 {version.version}")
            continue
        versions.append(version)
    ordered = _sorted_versions(versions)[:MAX_VERSIONS_PER_PLUGIN]
    icon: MarketAsset | None = None
    try:
        icon = _parse_icon(current.get("icon"), index_url)
    except MarketProtocolError as exc:
        warnings.append(f"{plugin_id}: {exc}")
    extensions = tuple(
        item.lower() if item.startswith(".") else f".{item.lower()}"
        for item in _string_list(current.get("fileExtensions"), limit=64)
    )
    return MarketPlugin(
        id=plugin_id,
        name=_text(current.get("name")) or plugin_id,
        summary=_text(current.get("summary"), "summary"),
        description=_text(current.get("description"), "long"),
        publisher=_text(current.get("publisher")),
        homepage=_homepage(current.get("homepage")),
        license=_text(current.get("license")),
        categories=_string_list(current.get("categories")),
        file_extensions=extensions,
        icon=icon,
        versions=tuple(ordered),
    )


def _homepage(value: Any) -> str:
    text = _text(value, "summary")
    if not text:
        return ""
    scheme = urlsplit(text).scheme.lower()
    return text if scheme in {"https", "http"} else ""


def _sorted_versions(versions: list[MarketVersion]) -> list[MarketVersion]:
    from functools import cmp_to_key

    return sorted(versions, key=cmp_to_key(lambda left, right: _compare_versions(right.version, left.version)))


def parse_market_index(raw: Any, index_url: str) -> MarketIndex:
    """Parse an index document; invalid plugin or version entries are skipped with a warning."""
    current = _mapping(raw, "index.json")
    check_spec(current, INDEX_TYPE, "插件市场索引")
    plugins_raw = current.get("plugins")
    if not isinstance(plugins_raw, list):
        raise MarketProtocolError("插件市场索引 plugins 必须是数组")
    warnings: list[str] = []
    plugins: list[MarketPlugin] = []
    for position, item in enumerate(plugins_raw):
        try:
            plugin = _parse_plugin(item, index_url, warnings)
        except MarketProtocolError as exc:
            warnings.append(f"plugins[{position}]: {exc}")
            continue
        if any(existing.id == plugin.id for existing in plugins):
            warnings.append(f"重复的插件 id: {plugin.id}")
            continue
        plugins.append(plugin)
    return MarketIndex(
        name=_text(current.get("name")),
        generated_at=_text(current.get("generatedAt")),
        plugins=tuple(plugins),
        warnings=tuple(warnings),
    )


def parse_package_metadata(raw: Any) -> PackageMetadata:
    current = _mapping(raw, PACKAGE_METADATA_PATH)
    check_spec(current, PACKAGE_TYPE, "插件包")
    platform_name = str(current.get("platform") or "any").strip()
    if platform_name not in PLATFORMS:
        raise MarketProtocolError(f"插件包 platform 不受支持: {platform_name}")
    files_raw = current.get("files")
    if not isinstance(files_raw, list) or not files_raw:
        raise MarketProtocolError("插件包 files 不能为空")
    if len(files_raw) > MAX_PACKAGE_FILES:
        raise MarketProtocolError("插件包文件数量超过限制")
    files: list[PackageFile] = []
    seen: set[str] = set()
    for item in files_raw:
        entry = _mapping(item, "files[]")
        path = str(entry.get("path") or "").strip()
        if not path or path.casefold() in seen:
            raise MarketProtocolError(f"插件包文件路径无效或重复: {path}")
        seen.add(path.casefold())
        size = entry.get("size")
        if isinstance(size, bool) or not isinstance(size, int) or size < 0:
            raise MarketProtocolError(f"插件包文件 size 无效: {path}")
        files.append(PackageFile(
            path=path,
            sha256=_sha256(entry.get("sha256"), path),
            size=size,
            executable=bool(entry.get("executable", False)),
        ))
    return PackageMetadata(
        plugin_id=check_plugin_id(current.get("pluginId")),
        version=normalize_semver(current.get("version")),
        platform=platform_name,
        requires=parse_requirements(current.get("requires")),
        files=tuple(files),
    )

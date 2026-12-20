"""Publishing helpers: turn packages into the static market tree served by the website.

``build_market_tree`` copies packages and icons into ``<out>/packages`` and
``<out>/icons`` and merges their versions into ``<out>/index.json``; the whole
directory can then be uploaded as is (for example under
``https://www.rnncode.cn/plugin-market/v1/``).
"""

from __future__ import annotations

import hashlib
import json
import shutil
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any

from bot.atomic_files import write_json_atomic
from bot.plugins.archive_safety import sha256_file

from .package import MarketPackageError, extract_package, inspect_package
from .protocol import (
    INDEX_FILENAME,
    INDEX_TYPE,
    MARKET_SPEC,
    MAX_ICON_BYTES,
    PERMISSION_KEYS,
    check_spec,
    compare_semver,
)

_ICON_SUFFIXES = {".svg", ".png", ".webp"}
_PLUGIN_TEXT_FIELDS = ("name", "summary", "description", "publisher", "homepage", "license")


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def verify_package(path: Path | str) -> dict[str, Any]:
    """Fully extract ``path`` into a temporary directory and return its metadata."""
    with tempfile.TemporaryDirectory(prefix="orbit-plugin-verify-") as work:
        extracted = extract_package(path, Path(work) / "plugin")
    return extracted.metadata.payload()


def _icon_from_package(path: Path, manifest_raw: dict[str, Any]) -> tuple[bytes, str] | None:
    icon = str(manifest_raw.get("icon") or "").strip().replace("\\", "/")
    suffix = PurePosixPath(icon).suffix.lower()
    if not icon or suffix not in _ICON_SUFFIXES:
        return None
    with zipfile.ZipFile(path) as archive:
        try:
            info = archive.getinfo(icon)
        except KeyError:
            return None
        if info.file_size > MAX_ICON_BYTES:
            return None
        return archive.read(info), suffix


def _file_extensions(manifest_raw: dict[str, Any]) -> list[str]:
    extensions: list[str] = []
    for handler in manifest_raw.get("fileHandlers") or []:
        if not isinstance(handler, dict):
            continue
        for value in handler.get("extensions") or []:
            text = str(value or "").strip().lower()
            if text:
                text = text if text.startswith(".") else f".{text}"
                if text not in extensions:
                    extensions.append(text)
    return extensions


def _load_index(path: Path, name: str) -> dict[str, Any]:
    if not path.is_file():
        return {"type": INDEX_TYPE, "spec": MARKET_SPEC, "name": name, "generatedAt": "", "plugins": []}
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise MarketPackageError(f"{path} 不是有效的索引")
    check_spec(raw, INDEX_TYPE, "插件市场索引")
    if not isinstance(raw.get("plugins"), list):
        raise MarketPackageError(f"{path} 缺少 plugins 数组")
    return raw


def build_market_tree(
    packages: list[Path | str],
    output_dir: Path | str,
    *,
    name: str = "",
    channel: str = "stable",
    changelog: str = "",
    published_at: str = "",
    plugin_overrides: dict[str, dict[str, Any]] | None = None,
    replace: bool = False,
) -> dict[str, Any]:
    """Add ``packages`` to the market tree at ``output_dir`` and rewrite its index."""
    if channel not in {"stable", "beta"}:
        raise MarketPackageError(f"不支持的 channel: {channel}")
    out = Path(output_dir).expanduser().resolve()
    index_path = out / INDEX_FILENAME
    index = _load_index(index_path, name)
    if name:
        index["name"] = name
    plugins_by_id: dict[str, dict[str, Any]] = {
        str(item.get("id")): item for item in index["plugins"] if isinstance(item, dict) and item.get("id")
    }
    overrides = plugin_overrides or {}
    timestamp = published_at or _utc_now()
    added: list[dict[str, str]] = []
    for raw_path in packages:
        package_path = Path(raw_path).expanduser().resolve()
        verify_package(package_path)
        metadata, manifest_raw = inspect_package(package_path)
        plugin_id = metadata.plugin_id
        digest = sha256_file(package_path)
        size = package_path.stat().st_size
        relative = f"packages/{plugin_id}/{package_path.name}"
        target = out / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists() and sha256_file(target) != digest and not replace:
            raise MarketPackageError(f"{relative} 已存在且内容不同；确认替换请使用 --replace")
        if target != package_path:
            shutil.copyfile(package_path, target)

        plugin = plugins_by_id.setdefault(plugin_id, {"id": plugin_id, "versions": []})
        plugin["name"] = str(manifest_raw.get("name") or plugin.get("name") or plugin_id)
        plugin.setdefault("summary", str(manifest_raw.get("description") or ""))
        extensions = _file_extensions(manifest_raw)
        if extensions:
            plugin["fileExtensions"] = extensions
        icon = _icon_from_package(package_path, manifest_raw)
        if icon is not None:
            data, suffix = icon
            icon_digest = hashlib.sha256(data).hexdigest()
            icon_relative = f"icons/{plugin_id}-{icon_digest[:12]}{suffix}"
            (out / icon_relative).parent.mkdir(parents=True, exist_ok=True)
            (out / icon_relative).write_bytes(data)
            plugin["icon"] = {"url": icon_relative, "sha256": icon_digest, "size": len(data)}
        for key in _PLUGIN_TEXT_FIELDS:
            if key in overrides.get(plugin_id, {}):
                plugin[key] = overrides[plugin_id][key]
        if "categories" in overrides.get(plugin_id, {}):
            plugin["categories"] = list(overrides[plugin_id]["categories"])

        permissions_raw = (manifest_raw.get("runtime") or {}).get("permissions") or {}
        package_entry = {"platform": metadata.platform, "url": relative, "sha256": digest, "size": size}
        versions = plugin.setdefault("versions", [])
        version = next((item for item in versions if isinstance(item, dict) and item.get("version") == metadata.version), None)
        if version is None:
            version = {
                "version": metadata.version,
                "channel": channel,
                "publishedAt": timestamp,
                "changelog": changelog,
                "requires": metadata.requires.payload(),
                "permissions": {key: bool(permissions_raw.get(key, False)) for key in PERMISSION_KEYS},
                "packages": [],
            }
            versions.append(version)
        elif version.get("requires") != metadata.requires.payload():
            raise MarketPackageError(f"{plugin_id} {metadata.version} 的各平台包声明了不同的 requires")
        existing = next((item for item in version["packages"] if item.get("platform") == metadata.platform), None)
        if existing is not None and existing.get("sha256") != digest and not replace:
            raise MarketPackageError(
                f"{plugin_id} {metadata.version} ({metadata.platform}) 已发布且内容不同；确认替换请使用 --replace"
            )
        version["packages"] = [item for item in version["packages"] if item.get("platform") != metadata.platform]
        version["packages"].append(package_entry)
        version["packages"].sort(key=lambda item: str(item.get("platform")))
        added.append({"pluginId": plugin_id, "version": metadata.version, "platform": metadata.platform, "url": relative})

    for plugin in plugins_by_id.values():
        from functools import cmp_to_key

        plugin["versions"] = sorted(
            plugin.get("versions") or [],
            key=cmp_to_key(lambda left, right: compare_semver(str(right["version"]), str(left["version"]))),
        )
    index["plugins"] = [plugins_by_id[key] for key in sorted(plugins_by_id)]
    index["generatedAt"] = _utc_now()
    out.mkdir(parents=True, exist_ok=True)
    write_json_atomic(index_path, index)
    return {"index": str(index_path), "added": added}

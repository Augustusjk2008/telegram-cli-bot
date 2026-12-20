"""Build, inspect and extract ``.ocp`` plugin packages.

A package is a zip whose root holds ``plugin.json`` and the plugin files, plus
``META-INF/package.json`` listing every other file with its size and SHA-256.
"""

from __future__ import annotations

import hashlib
import json
import os
import stat
import zipfile
import zlib
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any

from bot.plugins.archive_safety import check_relative_parts, safe_extract, sha256_file
from bot.plugins.manifest import load_plugin_manifest
from bot.plugins.models import PluginManifest

from .protocol import (
    DEPS_DIR_NAME,
    INSTALL_RECORD_NAME,
    MAX_EXTRACTED_BYTES,
    MAX_PACKAGE_FILES,
    PACKAGE_METADATA_PATH,
    PACKAGE_SUFFIX,
    PLATFORMS,
    MarketProtocolError,
    MarketRequirements,
    PackageFile,
    PackageMetadata,
    check_plugin_id,
    normalize_semver,
    parse_package_metadata,
    validate_range,
)

MAX_METADATA_BYTES = 4 * 1024 * 1024
DEFAULT_PYTHON_REQUIREMENT = ">=3.10"
_EXCLUDED_DIR_NAMES = frozenset({
    "__pycache__",
    ".git",
    ".hg",
    ".svn",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".venv",
    "venv",
    "node_modules",
    "tests",
    DEPS_DIR_NAME,
})
_EXCLUDED_FILE_NAMES = frozenset({".DS_Store", "Thumbs.db", INSTALL_RECORD_NAME})
_EXCLUDED_SUFFIXES = (".pyc", ".pyo")
_ZIP_TIMESTAMP = (1980, 1, 1, 0, 0, 0)
_META_DIR = PACKAGE_METADATA_PATH.split("/", 1)[0]
_RESERVED_TOP_LEVEL = frozenset(name.casefold() for name in (DEPS_DIR_NAME, INSTALL_RECORD_NAME, _META_DIR))


class MarketPackageError(MarketProtocolError):
    """A plugin package is malformed or does not match what it declares."""

    def __init__(self, message: str, *, code: str = "plugin_market_package_invalid"):
        super().__init__(message, code=code)


@dataclass(frozen=True)
class ExtractedPackage:
    metadata: PackageMetadata
    manifest: PluginManifest
    root: Path


def _package_error(message: str) -> MarketPackageError:
    return MarketPackageError(message)


# Raised by zipfile for damaged member data (CRC mismatch, truncated or unsupported streams).
_CORRUPT_ZIP_ERRORS = (zipfile.BadZipFile, zlib.error, EOFError, NotImplementedError)


def _parse_metadata(raw: Any) -> PackageMetadata:
    try:
        return parse_package_metadata(raw)
    except MarketPackageError:
        raise
    except MarketProtocolError as exc:
        raise MarketPackageError(str(exc)) from exc


def package_filename(plugin_id: str, version: str, platform_name: str) -> str:
    return f"{plugin_id}-{version}-{platform_name}{PACKAGE_SUFFIX}"


def _collect_files(plugin_dir: Path) -> list[tuple[str, Path]]:
    files: list[tuple[str, Path]] = []
    for current_root, dir_names, file_names in os.walk(plugin_dir):
        current = Path(current_root)
        relative_root = current.relative_to(plugin_dir)
        kept_dirs = []
        for name in sorted(dir_names):
            path = current / name
            if name in _EXCLUDED_DIR_NAMES or (relative_root == Path(".") and name == _META_DIR):
                continue
            if path.is_symlink():
                raise MarketPackageError(f"插件目录包含符号链接: {path}")
            kept_dirs.append(name)
        dir_names[:] = kept_dirs
        for name in sorted(file_names):
            path = current / name
            if name in _EXCLUDED_FILE_NAMES or name.endswith(_EXCLUDED_SUFFIXES):
                continue
            if path.is_symlink():
                raise MarketPackageError(f"插件目录包含符号链接: {path}")
            if not path.is_file():
                continue
            relative = (relative_root / name).as_posix()
            check_relative_parts(relative, is_dir=False, error=_package_error, label="插件目录")
            files.append((relative, path))
    files.sort(key=lambda item: item[0])
    if len(files) > MAX_PACKAGE_FILES:
        raise MarketPackageError("插件目录文件数量超过限制")
    lowered = [relative.casefold() for relative, _path in files]
    if len(set(lowered)) != len(lowered):
        raise MarketPackageError("插件目录包含仅大小写不同的文件名")
    return files


def _is_executable(path: Path) -> bool:
    return os.name != "nt" and bool(path.stat().st_mode & (stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH))


def _zip_info(name: str, *, executable: bool = False) -> zipfile.ZipInfo:
    info = zipfile.ZipInfo(name, date_time=_ZIP_TIMESTAMP)
    info.compress_type = zipfile.ZIP_DEFLATED
    info.create_system = 3  # Unix, so external_attr carries POSIX mode bits.
    info.external_attr = ((0o100755 if executable else 0o100644) & 0xFFFF) << 16
    return info


def build_package(
    plugin_dir: Path | str,
    output_dir: Path | str,
    *,
    platform_name: str = "any",
    orbit_requirement: str = "",
    python_requirement: str = DEFAULT_PYTHON_REQUIREMENT,
) -> tuple[Path, PackageMetadata]:
    """Pack ``plugin_dir`` into a deterministic ``.ocp`` under ``output_dir``."""
    source = Path(plugin_dir).expanduser().resolve()
    manifest = load_plugin_manifest(source / "plugin.json")
    plugin_id = check_plugin_id(manifest.plugin_id)
    version = normalize_semver(manifest.version)
    if platform_name not in PLATFORMS:
        raise MarketPackageError(f"不支持的 platform: {platform_name}")
    requires = MarketRequirements(
        orbit=validate_range(orbit_requirement),
        manifest_schema=manifest.schema_version,
        host_api=1,
        python=validate_range(python_requirement),
        renderers=tuple(sorted({view.renderer for view in manifest.views})),
    )
    collected = _collect_files(source)
    entries: list[PackageFile] = []
    for relative, path in collected:
        data = path.read_bytes()
        entries.append(PackageFile(
            path=relative,
            sha256=hashlib.sha256(data).hexdigest(),
            size=len(data),
            executable=_is_executable(path),
        ))
    metadata = PackageMetadata(
        plugin_id=plugin_id,
        version=version,
        platform=platform_name,
        requires=requires,
        files=tuple(entries),
    )
    output = Path(output_dir).expanduser().resolve()
    output.mkdir(parents=True, exist_ok=True)
    target = output / package_filename(plugin_id, version, platform_name)
    partial = target.with_name(f".{target.name}.partial")
    try:
        with zipfile.ZipFile(partial, "w") as archive:
            for (relative, path), entry in zip(collected, entries):
                archive.writestr(_zip_info(relative, executable=entry.executable), path.read_bytes())
            archive.writestr(
                _zip_info(PACKAGE_METADATA_PATH),
                json.dumps(metadata.payload(), ensure_ascii=False, indent=2) + "\n",
            )
        os.replace(partial, target)
    finally:
        partial.unlink(missing_ok=True)
    return target, metadata


def _read_member(archive: zipfile.ZipFile, name: str, limit: int) -> bytes:
    try:
        info = archive.getinfo(name)
    except KeyError as exc:
        raise MarketPackageError(f"插件包缺少 {name}") from exc
    if info.file_size > limit:
        raise MarketPackageError(f"插件包 {name} 过大")
    try:
        with archive.open(info) as handle:
            data = handle.read(limit + 1)
    except _CORRUPT_ZIP_ERRORS as exc:
        raise MarketPackageError(f"插件包 {name} 已损坏: {exc}") from exc
    if len(data) > limit:
        raise MarketPackageError(f"插件包 {name} 过大")
    return data


def _load_json(data: bytes, name: str) -> Any:
    try:
        return json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise MarketPackageError(f"插件包 {name} 不是有效 JSON") from exc


def _open_archive(path: Path) -> zipfile.ZipFile:
    try:
        return zipfile.ZipFile(path)
    except (OSError, zipfile.BadZipFile) as exc:
        raise MarketPackageError(f"插件包不是有效的 zip 文件: {exc}") from exc


def inspect_package(path: Path | str) -> tuple[PackageMetadata, dict[str, Any]]:
    """Read the package metadata and its ``plugin.json`` without extracting files."""
    with _open_archive(Path(path)) as archive:
        metadata = _parse_metadata(_load_json(_read_member(archive, PACKAGE_METADATA_PATH, MAX_METADATA_BYTES), PACKAGE_METADATA_PATH))
        manifest_raw = _load_json(_read_member(archive, "plugin.json", MAX_METADATA_BYTES), "plugin.json")
    if not isinstance(manifest_raw, dict):
        raise MarketPackageError("插件包 plugin.json 必须是对象")
    return metadata, manifest_raw


def extract_package(
    path: Path | str,
    target_dir: Path | str,
    *,
    checkpoint: Callable[[], None] | None = None,
) -> ExtractedPackage:
    """Extract a package into the empty ``target_dir`` and verify every file it declares.

    ``checkpoint`` runs between chunks; raising from it aborts the extraction.
    """
    target = Path(target_dir)
    if target.exists() and any(target.iterdir()):
        raise MarketPackageError(f"插件包暂存目录不为空: {target}")
    with _open_archive(Path(path)) as archive:
        metadata = _parse_metadata(
            _load_json(_read_member(archive, PACKAGE_METADATA_PATH, MAX_METADATA_BYTES), PACKAGE_METADATA_PATH)
        )
        try:
            extracted = safe_extract(
                archive,
                target,
                MAX_EXTRACTED_BYTES,
                error=_package_error,
                label="插件包",
                path_message="插件包暂存路径包含符号链接",
                max_members=MAX_PACKAGE_FILES + 64,
                checkpoint=checkpoint,
            )
        except _CORRUPT_ZIP_ERRORS as exc:
            raise MarketPackageError(f"插件包已损坏: {exc}") from exc
    # Directory entries create folders too, so reserved names are checked on disk as well.
    for child in target.iterdir():
        if child.name.casefold() in _RESERVED_TOP_LEVEL and child.name != _META_DIR:
            raise MarketPackageError(f"插件包包含保留路径: {child.name}")
    meta_dir = target / _META_DIR
    if meta_dir.exists() and sorted(item.name for item in meta_dir.iterdir()) != [PACKAGE_METADATA_PATH.split("/", 1)[1]]:
        raise MarketPackageError("插件包的 META-INF 只能包含 package.json")
    declared = {item.path: item for item in metadata.files}
    found: set[str] = set()
    for parts in extracted:
        relative = PurePosixPath(*parts).as_posix()
        if relative == PACKAGE_METADATA_PATH:
            continue
        if parts[0].casefold() in _RESERVED_TOP_LEVEL:
            raise MarketPackageError(f"插件包包含保留路径: {relative}")
        if relative not in declared:
            raise MarketPackageError(f"插件包包含未声明的文件: {relative}")
        found.add(relative)
    missing = sorted(set(declared) - found)
    if missing:
        raise MarketPackageError(f"插件包缺少声明的文件: {missing[0]}")
    for relative, entry in declared.items():
        file_path = target.joinpath(*PurePosixPath(relative).parts)
        if file_path.stat().st_size != entry.size or sha256_file(file_path) != entry.sha256:
            raise MarketPackageError(f"插件包文件校验失败: {relative}", code="plugin_market_package_digest_mismatch")
        if entry.executable and os.name != "nt":
            file_path.chmod(file_path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    meta_dir = target / _META_DIR
    if meta_dir.is_dir():
        for child in sorted(meta_dir.rglob("*"), reverse=True):
            child.unlink() if child.is_file() else child.rmdir()
        meta_dir.rmdir()
    try:
        manifest = load_plugin_manifest(target / "plugin.json")
    except (OSError, ValueError) as exc:
        raise MarketPackageError(f"插件包 plugin.json 无效: {exc}") from exc
    try:
        manifest_version = normalize_semver(manifest.version)
    except MarketProtocolError:
        manifest_version = manifest.version
    if manifest.plugin_id != metadata.plugin_id or manifest_version != metadata.version:
        raise MarketPackageError(
            f"插件包声明 {metadata.plugin_id} {metadata.version}，plugin.json 为 {manifest.plugin_id} {manifest.version}"
        )
    return ExtractedPackage(metadata=metadata, manifest=manifest, root=target)

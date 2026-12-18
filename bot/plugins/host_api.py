from __future__ import annotations

import base64
import binascii
import os
import tempfile
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from bot.web.workspace_search_service import build_file_outline, normalize_workspace_path_input

from .artifacts import ArtifactStore
from .models import PluginHostLimits, PluginManifest

MAX_WORKSPACE_READ_RANGE_BYTES = 1024 * 1024
MAX_FILE_READ_GRANTS_PER_BOT = 256


class PluginHostPermissionError(RuntimeError):
    def __init__(self, permission: str):
        super().__init__(f"permission_denied:{permission}")
        self.permission = permission


def resolve_workspace_path(workspace_root: Path, candidate: str) -> Path:
    root = workspace_root.expanduser().resolve()
    raw = Path(normalize_workspace_path_input(str(candidate or "")))
    resolved = raw.expanduser().resolve() if raw.is_absolute() else (root / raw).resolve()
    if resolved != root and root not in resolved.parents:
        raise ValueError(f"路径越界: {candidate}")
    return resolved


@dataclass(frozen=True)
class PluginHostContext:
    bot_alias: str
    plugin_id: str
    workspace_root: Path


def _grant_key(path: Path) -> str:
    return os.path.normcase(str(path))


class PluginHostApi:
    def __init__(self, artifacts: ArtifactStore) -> None:
        self.artifacts = artifacts
        self._file_read_grants: dict[str, OrderedDict[str, None]] = {}

    def grant_file_read(self, bot_alias: str, path: Path) -> Path:
        """Let this Bot's plugins read one file outside the workspace, such as a chat upload."""
        resolved = path.expanduser().resolve()
        grants = self._file_read_grants.setdefault(bot_alias, OrderedDict())
        key = _grant_key(resolved)
        grants[key] = None
        grants.move_to_end(key)
        while len(grants) > MAX_FILE_READ_GRANTS_PER_BOT:
            grants.popitem(last=False)
        return resolved

    def is_file_read_granted(self, bot_alias: str, path: Path) -> bool:
        grants = self._file_read_grants.get(bot_alias)
        return bool(grants) and _grant_key(path.expanduser().resolve()) in grants

    def _resolve_readable_path(self, context: PluginHostContext, candidate: str) -> Path:
        try:
            return resolve_workspace_path(context.workspace_root, candidate)
        except ValueError:
            raw = Path(normalize_workspace_path_input(str(candidate or "")))
            if raw.is_absolute() and self.is_file_read_granted(context.bot_alias, raw):
                return raw.expanduser().resolve()
            raise

    def _require(self, allowed: bool, permission: str) -> None:
        if not allowed:
            raise PluginHostPermissionError(permission)

    def _ensure_regular_file_within_limit(self, path: Path, limit: int) -> None:
        try:
            stat = path.stat()
        except OSError as exc:
            raise ValueError(f"无法读取文件: {path}") from exc
        if not path.is_file():
            raise ValueError(f"路径不是普通文件: {path}")
        if stat.st_size > limit:
            raise ValueError(f"文件超过插件读取限额: {stat.st_size} > {limit}")

    def _read_file_bytes(self, path: Path, limits: PluginHostLimits) -> bytes:
        self._ensure_regular_file_within_limit(path, limits.read_bytes)
        with path.open("rb") as handle:
            data = handle.read(limits.read_bytes + 1)
        if len(data) > limits.read_bytes:
            raise ValueError(f"文件超过插件读取限额: {len(data)} > {limits.read_bytes}")
        return data

    def _read_file_range(
        self,
        path: Path,
        offset: object,
        length: object,
        limits: PluginHostLimits,
    ) -> dict[str, Any]:
        self._ensure_regular_file_within_limit(path, limits.read_bytes)
        if isinstance(offset, bool) or not isinstance(offset, int) or offset < 0:
            raise ValueError("offset 必须是非负整数")
        if isinstance(length, bool) or not isinstance(length, int) or length < 0:
            raise ValueError("length 必须是非负整数")
        if length > MAX_WORKSPACE_READ_RANGE_BYTES:
            raise ValueError(f"length 超过单次读取上限: {MAX_WORKSPACE_READ_RANGE_BYTES}")

        stat = path.stat()
        if offset > stat.st_size:
            raise ValueError(f"offset 超出文件范围: {offset} > {stat.st_size}")
        with path.open("rb") as handle:
            handle.seek(offset)
            content = handle.read(length)
        return {
            "path": str(path),
            "offset": offset,
            "length": len(content),
            "fileSizeBytes": stat.st_size,
            "mtimeNs": str(stat.st_mtime_ns),
            "contentBase64": base64.b64encode(content).decode("ascii"),
            "eof": offset + len(content) >= stat.st_size,
        }

    def _check_artifact_size(self, size: int, limits: PluginHostLimits) -> None:
        if size > limits.artifact_bytes:
            raise ValueError(f"插件产物大小超过限额: {size} > {limits.artifact_bytes}")

    def _estimate_base64_size(self, content: str) -> int:
        cleaned = "".join(str(content or "").split())
        if not cleaned:
            return 0
        padding = len(cleaned) - len(cleaned.rstrip("="))
        return max(0, (len(cleaned) * 3) // 4 - padding)

    def _coerce_artifact_bytes(self, params: dict[str, Any], limits: PluginHostLimits) -> bytes:
        if "contentBase64" in params:
            content = str(params.get("contentBase64") or "")
            self._check_artifact_size(self._estimate_base64_size(content), limits)
            try:
                data = base64.b64decode(content.encode("utf-8"))
            except binascii.Error as exc:
                raise ValueError("artifact base64 内容无效") from exc
            self._check_artifact_size(len(data), limits)
            return data
        text = params.get("text")
        if text is not None:
            encoding = str(params.get("encoding") or "utf-8")
            data = str(text).encode(encoding)
            self._check_artifact_size(len(data), limits)
            return data
        content = params.get("content")
        if isinstance(content, str):
            encoding = str(params.get("encoding") or "utf-8")
            data = content.encode(encoding)
            self._check_artifact_size(len(data), limits)
            return data
        raise ValueError("artifact 内容不能为空")

    def _coerce_workspace_bytes(self, params: dict[str, Any], limits: PluginHostLimits) -> bytes:
        if "contentBase64" not in params:
            raise ValueError("文件内容不能为空")
        content = str(params.get("contentBase64") or "")
        estimated_size = self._estimate_base64_size(content)
        if estimated_size > limits.write_bytes:
            raise ValueError(f"写入文件超过插件限额: {estimated_size} > {limits.write_bytes}")
        try:
            data = base64.b64decode(content.encode("ascii"), validate=True)
        except (binascii.Error, UnicodeEncodeError) as exc:
            raise ValueError("文件 base64 内容无效") from exc
        if len(data) > limits.write_bytes:
            raise ValueError(f"写入文件超过插件限额: {len(data)} > {limits.write_bytes}")
        return data

    def _write_workspace_bytes(
        self,
        path: Path,
        content: bytes,
        *,
        overwrite: bool,
    ) -> dict[str, Any]:
        if path.exists() and path.is_dir():
            raise ValueError(f"目标路径是目录: {path}")
        if path.exists() and not overwrite:
            raise ValueError(f"目标文件已存在: {path}")
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary_name = ""
        try:
            descriptor, temporary_name = tempfile.mkstemp(prefix=".orbit-plugin-", suffix=".tmp", dir=path.parent)
            with os.fdopen(descriptor, "wb") as handle:
                handle.write(content)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary_name, path)
            temporary_name = ""
        finally:
            if temporary_name:
                try:
                    os.unlink(temporary_name)
                except OSError:
                    pass
        return {"path": str(path), "size": len(content), "file_size_bytes": len(content)}

    async def dispatch(
        self,
        context: PluginHostContext,
        manifest: PluginManifest,
        method: str,
        params: dict[str, Any],
    ) -> dict[str, Any]:
        permissions = manifest.runtime.permissions
        limits = manifest.runtime.limits
        if method == "host.workspace.read_text":
            self._require(permissions.workspace_read, "workspaceRead")
            path = self._resolve_readable_path(context, str(params.get("path") or ""))
            encoding = str(params.get("encoding") or "utf-8")
            return {
                "path": str(path),
                "content": self._read_file_bytes(path, limits).decode(encoding),
            }
        if method == "host.workspace.read_bytes":
            self._require(permissions.workspace_read, "workspaceRead")
            path = self._resolve_readable_path(context, str(params.get("path") or ""))
            return {
                "path": str(path),
                "contentBase64": base64.b64encode(self._read_file_bytes(path, limits)).decode("ascii"),
            }
        if method == "host.workspace.read_range":
            self._require(permissions.workspace_read, "workspaceRead")
            path = self._resolve_readable_path(context, str(params.get("path") or ""))
            return self._read_file_range(path, params.get("offset"), params.get("length"), limits)
        if method == "host.workspace.write_bytes":
            self._require(permissions.workspace_write, "workspaceWrite")
            path = resolve_workspace_path(context.workspace_root, str(params.get("path") or ""))
            return self._write_workspace_bytes(
                path,
                self._coerce_workspace_bytes(params, limits),
                overwrite=bool(params.get("overwrite", False)),
            )
        if method == "host.workspace.mkdir":
            self._require(permissions.workspace_write, "workspaceWrite")
            path = resolve_workspace_path(context.workspace_root, str(params.get("path") or ""))
            if path.exists():
                if not path.is_dir():
                    raise ValueError(f"目标路径不是目录: {path}")
                return {"path": str(path), "created": False}
            path.mkdir(parents=True, exist_ok=True)
            return {"path": str(path), "created": True}
        if method == "host.workspace.stat":
            self._require(permissions.workspace_read, "workspaceRead")
            path = self._resolve_readable_path(context, str(params.get("path") or ""))
            if not path.exists():
                return {
                    "path": str(path),
                    "exists": False,
                    "isDir": False,
                    "size": 0,
                    "mtimeNs": 0,
                }
            stat = path.stat()
            return {
                "path": str(path),
                "exists": True,
                "isDir": path.is_dir(),
                "size": stat.st_size,
                "mtimeNs": stat.st_mtime_ns,
            }
        if method == "host.workspace.list_dir":
            self._require(permissions.workspace_list, "workspaceList")
            path = resolve_workspace_path(context.workspace_root, str(params.get("path") or "."))
            entries: list[dict[str, Any]] = []
            if not path.is_dir():
                raise ValueError(f"路径不是目录: {path}")
            for entry in path.iterdir():
                if len(entries) > limits.directory_entries:
                    break
                stat = entry.stat()
                entries.append(
                    {
                        "name": entry.name,
                        "path": str(entry),
                        "isDir": entry.is_dir(),
                        "size": stat.st_size,
                        "mtimeNs": stat.st_mtime_ns,
                    }
                )
            truncated = len(entries) > limits.directory_entries
            entries = entries[: limits.directory_entries]
            entries.sort(key=lambda item: (not item["isDir"], str(item["name"]).lower()))
            return {
                "path": str(path),
                "entries": entries,
                "truncated": truncated,
                "entryLimit": limits.directory_entries,
            }
        if method == "host.workspace.outline":
            self._require(permissions.workspace_read, "workspaceRead")
            path = resolve_workspace_path(context.workspace_root, str(params.get("path") or ""))
            self._ensure_regular_file_within_limit(path, limits.read_bytes)
            relative_path = path.relative_to(context.workspace_root.expanduser().resolve()).as_posix()
            outline = build_file_outline(context.workspace_root, relative_path)
            return {
                "path": relative_path,
                "items": list(outline.get("items") or []),
            }
        if method == "host.temp.write_artifact":
            self._require(permissions.temp_artifacts, "tempArtifacts")
            record = self.artifacts.write(
                bot_alias=context.bot_alias,
                plugin_id=context.plugin_id,
                filename=str(params.get("filename") or "artifact.bin"),
                content=self._coerce_artifact_bytes(params, limits),
                content_type=str(params.get("contentType") or params.get("content_type") or "application/octet-stream"),
                limits=limits,
            )
            return {
                "artifactId": record.artifact_id,
                "filename": record.filename,
                "sizeBytes": record.size_bytes,
                "contentType": record.content_type,
            }
        raise ValueError(f"unknown host api method: {method}")

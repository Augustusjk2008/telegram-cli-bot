from __future__ import annotations

import asyncio
import base64
import mimetypes
import ntpath
import os
import re
import shutil
import stat
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Any, AsyncIterator

from bot.manager import MultiBotManager
from bot.models import BotProfile, UserSession
from bot.runtime_paths import get_chat_attachments_dir
from bot.web import workspace_index_service
from bot.web.api_common import WebApiError, _raise, get_profile_or_raise, get_session_for_alias
from bot.web.text_encoding import UnsupportedTextEncoding, normalize_text_encoding, read_text_file, read_text_file_head

_WINDOWS_DRIVES_VIRTUAL_ROOT = "::windows-drives::"
_WINDOWS_DRIVES_DISPLAY_ROOT = "盘符列表"
_WINDOWS_DRIVE_ROOT_RE = re.compile(r"^[A-Za-z]:[\\/]*$")
_WINDOWS_STYLE_PATH_RE = re.compile(r"^[A-Za-z]:[\\/]")
_RASTER_IMAGE_CONTENT_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
}
# Chat thumbnails only serve formats browsers render inertly; SVG stays a plain attachment.
_CHAT_ATTACHMENT_IMAGE_CONTENT_TYPES = {
    **_RASTER_IMAGE_CONTENT_TYPES,
    ".avif": "image/avif",
    ".bmp": "image/bmp",
}
CHAT_ATTACHMENT_IMAGE_MAX_BYTES = 25 * 1024 * 1024


# Uploaded chunks are written from a worker thread in batches of about this size,
# so a slow disk never blocks the event loop and small chunks share one thread hop.
UPLOAD_WRITE_BATCH_BYTES = 1024 * 1024


def _open_upload_staging_file(target: Path):
    target.parent.mkdir(parents=True, exist_ok=True)
    return tempfile.NamedTemporaryFile("wb", dir=str(target.parent), prefix=f".{target.name}.", delete=False)


def _write_upload_batch(handle, batch: list[bytes]) -> None:
    handle.writelines(batch)


def _finish_upload_staging_file(handle, temp_name: str, target: Path, *, replace_existing: bool) -> Path:
    handle.close()
    if replace_existing:
        os.replace(temp_name, target)
        return target
    return _publish_attachment(Path(temp_name), target)


def _discard_upload_staging_file(handle, temp_name: str) -> None:
    try:
        handle.close()
    except OSError:
        pass
    try:
        os.remove(temp_name)
    except OSError:
        pass


async def _write_chunks(target_path: str | Path, chunks: AsyncIterator[bytes], *, replace_existing: bool) -> tuple[Path, int]:
    target = Path(target_path)
    handle = await asyncio.to_thread(_open_upload_staging_file, target)
    temp_name = handle.name
    total = 0
    published = False
    try:
        batch: list[bytes] = []
        batch_size = 0
        async for chunk in chunks:
            if not chunk:
                continue
            total += len(chunk)
            batch.append(chunk)
            batch_size += len(chunk)
            if batch_size >= UPLOAD_WRITE_BATCH_BYTES:
                await asyncio.to_thread(_write_upload_batch, handle, batch)
                batch, batch_size = [], 0
        if batch:
            await asyncio.to_thread(_write_upload_batch, handle, batch)
        if total <= 0:
            _raise(400, "empty_file", "文件内容不能为空")
        target = await asyncio.to_thread(
            _finish_upload_staging_file, handle, temp_name, target, replace_existing=replace_existing,
        )
        published = True
        return target, total
    finally:
        if not published:
            # Cleanup also runs on cancellation, so it stays synchronous; it only closes
            # and unlinks the staging file.
            _discard_upload_staging_file(handle, temp_name)


def get_browser_directory(session: UserSession) -> str:
    if isinstance(session.browse_dir, str) and session.browse_dir.strip():
        return session.browse_dir
    return session.working_dir


def is_windows_drives_virtual_root(path: str) -> bool:
    return str(path or "").strip() == _WINDOWS_DRIVES_VIRTUAL_ROOT


def is_windows_drive_root(path: str) -> bool:
    return bool(_WINDOWS_DRIVE_ROOT_RE.fullmatch(str(path or "").strip()))


def looks_like_windows_path(path: str) -> bool:
    value = str(path or "").strip()
    return bool(_WINDOWS_STYLE_PATH_RE.match(value) or is_windows_drive_root(value))


def normalize_windows_drive_root(path: str) -> str:
    value = str(path or "").strip().replace("/", "\\")
    if not is_windows_drive_root(value):
        _raise(400, "invalid_drive_root", f"无效盘符路径: {path}")
    return f"{value[0].upper()}:\\"


def display_browser_directory(path: str) -> str:
    if is_windows_drives_virtual_root(path):
        return _WINDOWS_DRIVES_DISPLAY_ROOT
    return path


def build_directory_listing_response(
    working_dir: str,
    entries: list[dict[str, Any]],
    *,
    is_virtual_root: bool = False,
) -> dict[str, Any]:
    return {
        "working_dir": display_browser_directory(working_dir),
        "supports_workspace_file_base": True,
        "entries": entries,
        "is_virtual_root": is_virtual_root,
    }


def list_windows_drive_entries() -> dict[str, Any]:
    entries: list[dict[str, Any]] = []
    for drive_code in range(ord("A"), ord("Z") + 1):
        drive_root = f"{chr(drive_code)}:\\"
        if os.path.isdir(drive_root):
            entries.append({"name": drive_root, "is_dir": True})
    return build_directory_listing_response(
        _WINDOWS_DRIVES_VIRTUAL_ROOT,
        entries,
        is_virtual_root=True,
    )


def require_real_browser_directory(browser_dir: str) -> str:
    if is_windows_drives_virtual_root(browser_dir):
        _raise(409, "virtual_directory_unsupported", "当前视图仅用于切换盘符，不能直接执行文件操作")
    return browser_dir


def file_operation_directory(
    session: UserSession, *, workspace_relative: bool, expected_directory: str | None,
) -> str:
    if workspace_relative and expected_directory is None:
        return session.working_dir
    browser_dir = require_real_browser_directory(get_browser_directory(session))
    if expected_directory is not None:
        # The client echoes a listed directory. Resolve only the server's directory;
        # a supplied path (including a Windows network share) is never opened here.
        expected = os.path.normcase(os.path.normpath(expected_directory))
        actual = os.path.realpath(browser_dir)
        if expected not in {os.path.normcase(os.path.abspath(browser_dir)), os.path.normcase(actual)}:
            _raise(409, "browse_directory_changed", "浏览目录已改变，请重新打开文件")
        browser_dir = actual
    return session.working_dir if workspace_relative else browser_dir


def resolve_browser_target_path(current_dir: str, new_path: str) -> str:
    path = str(new_path or "").strip()
    if not path:
        _raise(400, "missing_path", "路径不能为空")

    if is_windows_drives_virtual_root(path):
        return _WINDOWS_DRIVES_VIRTUAL_ROOT

    if is_windows_drives_virtual_root(current_dir):
        if path in {"..", "."}:
            return _WINDOWS_DRIVES_VIRTUAL_ROOT
        return normalize_windows_drive_root(path)

    if is_windows_drive_root(current_dir) and path == "..":
        return _WINDOWS_DRIVES_VIRTUAL_ROOT

    if looks_like_windows_path(current_dir) or looks_like_windows_path(path):
        candidate = path
        if not ntpath.isabs(candidate):
            candidate = ntpath.join(current_dir, candidate)
        return ntpath.abspath(ntpath.expanduser(candidate))

    candidate = path
    if not os.path.isabs(candidate):
        candidate = os.path.join(current_dir, candidate)
    return os.path.abspath(os.path.expanduser(candidate))


_COMPACT_CHAIN_MAX_DEPTH = 12


def _summarize_directory_children(path: str) -> tuple[int | None, str | None]:
    """Return the child count and, when the only child is a real directory, its name."""
    try:
        with os.scandir(path) as children:
            count = 0
            only_directory: str | None = None
            for child in children:
                count += 1
                if count > 1:
                    only_directory = None
                    continue
                try:
                    # Symlinks and Windows junctions are never merged, so a link cycle cannot extend a chain.
                    is_junction = getattr(child, "is_junction", None)
                    if child.is_dir(follow_symlinks=False) and not (is_junction and is_junction()):
                        only_directory = child.name
                except OSError:
                    only_directory = None
            return count, only_directory
    except OSError:
        return None, None


def _compact_directory_chain(path: str, only_directory: str | None) -> list[dict[str, Any]]:
    """Follow directories whose single child is a directory, so the tree can show them as one row."""
    chain: list[dict[str, Any]] = []
    current = path
    while only_directory and len(chain) < _COMPACT_CHAIN_MAX_DEPTH:
        current = os.path.join(current, only_directory)
        link: dict[str, Any] = {"name": only_directory}
        child_count, only_directory = _summarize_directory_children(current)
        if child_count is not None:
            link["child_count"] = child_count
        chain.append(link)
    return chain


def list_directory_entries(working_dir: str, *, include_child_counts: bool = False) -> dict[str, Any]:
    entries = []
    for entry in sorted(os.scandir(working_dir), key=lambda item: (not item.is_dir(), item.name.lower())):
        item = {
            "name": entry.name,
            "is_dir": entry.is_dir(),
        }
        if item["is_dir"] and include_child_counts:
            child_count, only_directory = _summarize_directory_children(entry.path)
            if child_count is not None:
                item["child_count"] = child_count
            compact_chain = _compact_directory_chain(entry.path, only_directory)
            if compact_chain:
                item["compact_chain"] = compact_chain
        elif entry.is_file():
            item["size"] = entry.stat().st_size
        entries.append(item)
    return build_directory_listing_response(working_dir, entries)


def list_directory_entry_items(working_dir: str, *, include_child_counts: bool = False) -> list[dict[str, Any]]:
    return list_directory_entries(working_dir, include_child_counts=include_child_counts)["entries"]


def ensure_path_within_base_dir(base_dir: str, target_dir: str) -> None:
    try:
        base_path = Path(base_dir).resolve()
        target_path = Path(target_dir).resolve()
        target_path.relative_to(base_path)
    except ValueError:
        _raise(403, "forbidden_path", "当前账号无权访问该目录")


def get_directory_listing(
    manager: MultiBotManager,
    alias: str,
    user_id: int,
    path: str | None = None,
    *,
    base_dir: str | None = None,
    restrict_to_base_dir: bool = False,
    include_child_counts: bool = False,
) -> dict[str, Any]:
    session = get_session_for_alias(manager, alias, user_id)
    browser_dir = str(base_dir or get_browser_directory(session))
    target_dir = browser_dir
    if path is not None and str(path).strip():
        target_dir = resolve_browser_target_path(browser_dir, str(path))
    if restrict_to_base_dir and base_dir:
        if is_windows_drives_virtual_root(target_dir):
            _raise(403, "forbidden_path", "当前账号无权访问该目录")
        ensure_path_within_base_dir(base_dir, target_dir)
    if is_windows_drives_virtual_root(target_dir):
        return list_windows_drive_entries()
    try:
        return list_directory_entries(target_dir, include_child_counts=include_child_counts)
    except FileNotFoundError:
        _raise(404, "working_dir_not_found", f"目录不存在: {target_dir}")
    except Exception as exc:
        _raise(500, "list_dir_failed", str(exc))


def reveal_directory_tree(
    manager: MultiBotManager,
    alias: str,
    user_id: int,
    path: str,
    *,
    allow_external_paths: bool = False,
) -> dict[str, Any]:
    session = get_session_for_alias(manager, alias, user_id)
    root = Path(require_real_browser_directory(get_browser_directory(session))).expanduser().resolve()
    raw_path = Path(str(path or "").strip())
    if not str(raw_path):
        _raise(400, "missing_path", "路径不能为空")
    target = (raw_path if raw_path.is_absolute() else root / raw_path).expanduser().resolve()
    if not allow_external_paths:
        try:
            target.relative_to(root)
        except ValueError:
            _raise(403, "forbidden_path", "当前账号无权访问该目录")
    elif not target.is_relative_to(root):
        root = target.parent
    if not target.exists():
        _raise(404, "path_not_found", "文件或文件夹不存在")

    highlight_path = target.relative_to(root).as_posix()
    branch_target = target if target.is_dir() else target.parent
    branch_paths = [""]
    if branch_target != root:
        relative_parts = branch_target.relative_to(root).parts
        branch_paths.extend(
            "/".join(relative_parts[:index])
            for index in range(1, len(relative_parts) + 1)
        )

    branches: dict[str, list[dict[str, Any]]] = {}
    for branch_path in branch_paths:
        branch_dir = root / Path(*branch_path.split("/")) if branch_path else root
        branches[branch_path] = list_directory_entry_items(str(branch_dir), include_child_counts=True)

    return {
        "root_path": str(root),
        "highlight_path": highlight_path,
        "expanded_paths": [item for item in branch_paths if item],
        "branches": branches,
    }


def get_working_directory(manager: MultiBotManager, alias: str, user_id: int) -> dict[str, Any]:
    session = get_session_for_alias(manager, alias, user_id)
    return {"working_dir": session.working_dir}


def change_working_directory(manager: MultiBotManager, alias: str, user_id: int, new_path: str) -> dict[str, Any]:
    session = get_session_for_alias(manager, alias, user_id)
    current_dir = get_browser_directory(session)
    path = resolve_browser_target_path(current_dir, new_path)
    if not is_windows_drives_virtual_root(path) and not os.path.isdir(path):
        _raise(404, "dir_not_found", f"目录不存在: {path}")

    session.browse_dir = path
    session.persist()
    return {
        "working_dir": display_browser_directory(session.browse_dir),
        "is_virtual_root": is_windows_drives_virtual_root(session.browse_dir),
    }


def resolve_safe_path(base_dir: str, filename: str, *, allow_external_paths: bool = False) -> str:
    candidate = str(filename or "").strip()
    if not candidate or candidate == "." or "\x00" in candidate:
        _raise(400, "unsafe_path", "文件路径不安全")
    if os.path.isabs(candidate) or ntpath.isabs(candidate):
        if not allow_external_paths:
            _raise(400, "unsafe_path", "不允许访问绝对路径")
        return os.path.realpath(os.path.expanduser(candidate))

    resolved_base = os.path.realpath(base_dir)
    resolved_path = os.path.realpath(os.path.join(resolved_base, os.path.expanduser(candidate)))

    try:
        if os.path.commonpath([resolved_base, resolved_path]) != resolved_base:
            _raise(400, "unsafe_path", "文件路径不安全")
    except ValueError:
        _raise(400, "unsafe_path", "文件路径不安全")

    return resolved_path


def resolve_safe_write_path(
    base_dir: str, path: str, *, allow_external_paths: bool = False, follow_leaf: bool = True,
) -> str:
    candidate = str(path or "")
    if follow_leaf:
        candidate = candidate.strip()
    if not candidate or candidate == "." or "\x00" in candidate:
        _raise(400, "unsafe_write_path", "文件路径不安全")
    absolute = os.path.isabs(candidate) or ntpath.isabs(candidate)
    if absolute and not allow_external_paths:
        _raise(400, "unsafe_write_path", "不允许写入绝对路径")
    resolved_base = os.path.realpath(base_dir)
    full_path = os.path.expanduser(candidate)
    if not absolute:
        full_path = os.path.join(resolved_base, full_path)
    if follow_leaf:
        resolved_path = os.path.realpath(full_path)
    else:
        parent, leaf = os.path.split(full_path.rstrip(os.sep + (os.altsep or "")))
        windows_alias = os.name == "nt" and (leaf.endswith((" ", ".")) or ":" in leaf)
        if leaf in {"", ".", ".."} or not parent or windows_alias:
            _raise(400, "unsafe_write_path", "文件路径不安全")
        resolved_path = os.path.join(os.path.realpath(parent), leaf)
    if absolute:
        return resolved_path

    try:
        if os.path.commonpath([resolved_base, resolved_path]) != resolved_base:
            _raise(400, "unsafe_write_path", "文件路径不安全")
    except ValueError:
        _raise(400, "unsafe_write_path", "文件路径不安全")

    return resolved_path


def _move_source_entry(directory: str, path: str, allow_external_paths: bool) -> str:
    entry = resolve_safe_write_path(directory, path, allow_external_paths=allow_external_paths, follow_leaf=False)
    if os.sep == "/" and "\\" in path and not os.path.lexists(entry):
        # Rename and move historically accepted Windows separators on POSIX hosts.
        return resolve_safe_write_path(directory, path.replace("\\", "/"), allow_external_paths=allow_external_paths, follow_leaf=False)
    return entry


def ensure_editable_text_file(path: str, encoding: str | None = None) -> str:
    try:
        return read_text_file(path, encoding).encoding
    except UnsupportedTextEncoding:
        _raise(400, "not_text_file", "文件不是可编辑的文本文件")


def write_text_file_atomically(path: str, content: str, encoding: str | None = None) -> None:
    data = content.encode(normalize_text_encoding(encoding) or "utf-8")
    mode = os.stat(path).st_mode & 0o777
    temporary_path = None
    try:
        with tempfile.NamedTemporaryFile(dir=os.path.dirname(path), delete=False) as handle:
            temporary_path = handle.name
            handle.write(data)
        if os.name == "posix":
            os.chmod(temporary_path, mode)
        os.replace(temporary_path, path)
    finally:
        try:
            if temporary_path is not None and os.path.exists(temporary_path):
                os.remove(temporary_path)
        except OSError:
            pass


def stat_file_version(path: str) -> int:
    return os.stat(path).st_mtime_ns


def ensure_file_version_advanced(path: str, previous_mtime_ns: int) -> int:
    current_mtime_ns = stat_file_version(path)
    if current_mtime_ns > previous_mtime_ns:
        return current_mtime_ns

    for step_ns in (
        100,
        1_000,
        10_000,
        100_000,
        1_000_000,
        10_000_000,
        100_000_000,
        1_000_000_000,
        2_000_000_000,
    ):
        adjusted_mtime_ns = previous_mtime_ns + step_ns
        os.utime(path, ns=(adjusted_mtime_ns, adjusted_mtime_ns))
        current_mtime_ns = stat_file_version(path)
        if current_mtime_ns > previous_mtime_ns:
            return current_mtime_ns

    _raise(500, "write_file_failed", "文件版本更新失败")


def resolve_new_directory_path(base_dir: str, name: str) -> tuple[str, str]:
    candidate = str(name or "").strip()
    if not candidate or candidate in {".", ".."} or "\x00" in candidate:
        _raise(400, "invalid_directory_name", "文件夹名称不合法")

    path_separators = {os.path.sep}
    if os.path.altsep:
        path_separators.add(os.path.altsep)
    if any(separator and separator in candidate for separator in path_separators):
        _raise(400, "invalid_directory_name", "文件夹名称不能包含路径分隔符")

    return candidate, os.path.abspath(os.path.join(base_dir, candidate))


def resolve_workdir_directory_parent(parent_path: str) -> str:
    candidate = str(parent_path or "").strip()
    if not candidate:
        _raise(400, "missing_parent_path", "父目录不能为空")
    if is_windows_drives_virtual_root(candidate):
        _raise(409, "virtual_directory_unsupported", "当前视图仅用于切换盘符，不能直接执行文件操作")

    parent_dir = os.path.realpath(os.path.abspath(os.path.expanduser(candidate)))
    if not os.path.isdir(parent_dir):
        _raise(404, "dir_not_found", f"目录不存在: {parent_dir}")
    return parent_dir


def ensure_child_path(parent_dir: str, target_path: str) -> None:
    try:
        if os.path.commonpath([os.path.realpath(parent_dir), os.path.realpath(target_path)]) != os.path.realpath(parent_dir):
            _raise(400, "unsafe_workdir_path", "文件夹路径不安全")
    except ValueError:
        _raise(400, "unsafe_workdir_path", "文件夹路径不安全")


def validate_text_filename(name: str) -> str:
    candidate = str(name or "").strip()
    if not candidate or candidate in {".", ".."} or "\x00" in candidate:
        _raise(400, "invalid_filename", "文件名不合法")

    path_separators = {os.path.sep}
    if os.path.altsep:
        path_separators.add(os.path.altsep)
    if any(separator and separator in candidate for separator in path_separators):
        _raise(400, "invalid_filename", "文件名不能包含路径分隔符")

    return candidate


def resolve_action_parent_dir(
    session: UserSession,
    parent_path: str | None = None,
    *,
    allow_external_paths: bool = False,
) -> str:
    browser_dir = require_real_browser_directory(get_browser_directory(session))
    candidate = str(parent_path or "").strip()
    if not candidate:
        return browser_dir

    resolved_base = os.path.realpath(browser_dir)
    is_absolute_candidate = os.path.isabs(candidate) or ntpath.isabs(candidate)
    if is_absolute_candidate:
        resolved_path = os.path.realpath(os.path.expanduser(candidate))
    else:
        resolved_path = os.path.realpath(os.path.join(resolved_base, os.path.expanduser(candidate)))

    if not (allow_external_paths and is_absolute_candidate):
        try:
            if os.path.commonpath([resolved_base, resolved_path]) != resolved_base:
                _raise(400, "unsafe_write_path", "文件路径不安全")
        except ValueError:
            _raise(400, "unsafe_write_path", "文件路径不安全")

    if not os.path.isdir(resolved_path):
        _raise(404, "dir_not_found", f"目录不存在: {resolved_path}")
    return resolved_path


def ensure_file_browser_supported(manager: MultiBotManager, alias: str) -> BotProfile:
    return get_profile_or_raise(manager, alias)


def sanitize_uploaded_filename(filename: str) -> str:
    candidate = os.path.basename(ntpath.basename(str(filename or "").strip()))
    if not candidate or candidate in {".", ".."} or "\x00" in candidate:
        _raise(400, "unsafe_filename", "文件名不合法")
    return candidate


def build_chat_attachment_dir(alias: str, user_id: int, *, profile: BotProfile | None = None) -> str:
    if profile is not None and profile.remote_workspace:
        control_dir = Path(profile.working_dir).expanduser().resolve()
        attachment_dir = control_dir / "attachments" / str(user_id)
        ensure_path_within_base_dir(str(control_dir), str(attachment_dir))
        if attachment_dir.resolve() != attachment_dir:
            _raise(403, "forbidden_path", "附件目录不能使用符号链接")
        return str(attachment_dir)
    return str(get_chat_attachments_dir(alias, user_id))


def _publish_attachment(staged: Path, requested: Path) -> Path:
    # Reserve only after all bytes have arrived. Exclusive creation also works
    # on removable volumes without hard links.
    target = requested
    counter = 0
    while True:
        try:
            fd = os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            break
        except FileExistsError:
            counter += 1
            target = requested.with_name(f"{requested.stem}-{counter}{requested.suffix}")
    os.close(fd)
    try:
        os.replace(staged, target)
    except OSError:
        target.unlink(missing_ok=True)
        raise
    return target


def resolve_chat_attachment_path(
    alias: str, user_id: int, saved_path: str, *, profile: BotProfile | None = None, action: str = "delete",
) -> Path:
    candidate = Path(str(saved_path or "").strip())
    if not str(candidate):
        _raise(400, "missing_saved_path", "附件路径不能为空")
    if not candidate.is_absolute():
        _raise(400, "invalid_saved_path", "附件路径必须是绝对路径")

    attachment_dir = Path(build_chat_attachment_dir(alias, user_id, profile=profile)).resolve()
    resolved_candidate = candidate.expanduser().resolve(strict=False)
    try:
        resolved_candidate.relative_to(attachment_dir)
    except ValueError:
        if action == "read":
            _raise(403, "attachment_read_forbidden", "只能读取当前 Bot 当前用户上传的附件")
        _raise(403, "attachment_delete_forbidden", "只能删除当前 Bot 当前用户上传的附件")
    return resolved_candidate


def is_remote_chat_attachment_path(profile: BotProfile, filename: str) -> bool:
    """Recognize local attachment URLs before remote file routing and scope checks."""
    candidate = Path(filename)
    if not candidate.is_absolute():
        return False
    attachment_root = Path(profile.working_dir).expanduser().resolve() / "attachments"
    return candidate.is_relative_to(attachment_root)


def _is_local_chat_attachment_path(alias: str, user_id: int, filename: str) -> bool:
    """Recognize this Bot and user's own uploads, which live outside the workspace."""
    candidate = Path(str(filename or "").strip())
    if not candidate.is_absolute():
        return False
    attachment_dir = get_chat_attachments_dir(alias, user_id).expanduser().resolve()
    return candidate.expanduser().resolve(strict=False).is_relative_to(attachment_dir)


def resolve_readable_file_path(manager, alias, user_id, browser_dir, filename, *, allow_external_paths=False) -> str:
    profile = get_profile_or_raise(manager, alias)
    if profile.remote_workspace and is_remote_chat_attachment_path(profile, filename):
        return str(resolve_chat_attachment_path(alias, user_id, filename, profile=profile))
    if not profile.remote_workspace and _is_local_chat_attachment_path(alias, user_id, filename):
        # Chat bubbles open uploads with the file preview; reading them needs no external-path right.
        return str(resolve_chat_attachment_path(alias, user_id, filename, profile=profile, action="read"))
    return resolve_safe_path(browser_dir, filename, allow_external_paths=allow_external_paths)


def invalidate_workspace_indexes(
    manager: MultiBotManager,
    alias: str,
    user_id: int,
    *paths: str | os.PathLike[str] | None,
) -> None:
    api_service = sys.modules.get("bot.web.api_service")
    hook = getattr(api_service, "_invalidate_workspace_indexes", None) if api_service is not None else None
    if callable(hook) and hook is not invalidate_workspace_indexes:
        hook(manager, alias, user_id, *paths)
        return

    session = get_session_for_alias(manager, alias, user_id)
    candidates = [session.working_dir, get_browser_directory(session), *paths]
    for candidate in candidates:
        if candidate:
            workspace_index_service.invalidate_workspace_index(candidate)


def create_directory(
    manager: MultiBotManager,
    alias: str,
    user_id: int,
    name: str,
    parent_path: str | None = None,
    *,
    allow_external_paths: bool = False,
) -> dict[str, Any]:
    ensure_file_browser_supported(manager, alias)
    session = get_session_for_alias(manager, alias, user_id)
    browser_dir = require_real_browser_directory(get_browser_directory(session))
    parent_dir = resolve_action_parent_dir(session, parent_path, allow_external_paths=allow_external_paths)
    directory_name, target_path = resolve_new_directory_path(parent_dir, name)

    if os.path.exists(target_path):
        _raise(409, "path_exists", "目标已存在")

    try:
        os.mkdir(target_path)
    except FileExistsError:
        _raise(409, "path_exists", "目标已存在")
    except Exception as exc:
        _raise(500, "create_directory_failed", str(exc))

    invalidate_workspace_indexes(manager, alias, user_id, browser_dir)
    return {
        "name": directory_name,
        "created_path": target_path,
        "working_dir": browser_dir,
    }


def create_workdir_directory(
    manager: MultiBotManager,
    alias: str,
    user_id: int,
    parent_path: str,
    name: str,
) -> dict[str, Any]:
    ensure_file_browser_supported(manager, alias)
    parent_dir = resolve_workdir_directory_parent(parent_path)
    directory_name, target_path = resolve_new_directory_path(parent_dir, name)
    ensure_child_path(parent_dir, target_path)

    if os.path.exists(target_path):
        _raise(409, "path_exists", "目标已存在")

    try:
        os.mkdir(target_path)
    except FileExistsError:
        _raise(409, "path_exists", "目标已存在")
    except PermissionError as exc:
        _raise(403, "system_permission_denied", "系统权限不足，无法创建目录")
    except OSError as exc:
        _raise(500, "create_workdir_directory_failed", f"创建目录失败: {exc}")

    invalidate_workspace_indexes(manager, alias, user_id, parent_dir)
    return {
        "name": directory_name,
        "created_path": target_path,
        "working_dir": parent_dir,
    }


def create_text_file(
    manager: MultiBotManager,
    alias: str,
    user_id: int,
    filename: str,
    content: str = "",
    parent_path: str | None = None,
    *,
    allow_external_paths: bool = False,
) -> dict[str, Any]:
    ensure_file_browser_supported(manager, alias)
    session = get_session_for_alias(manager, alias, user_id)
    browser_dir = require_real_browser_directory(get_browser_directory(session))
    parent_dir = resolve_action_parent_dir(session, parent_path, allow_external_paths=allow_external_paths)
    file_name = validate_text_filename(filename)
    target_path = os.path.abspath(os.path.join(parent_dir, file_name))

    if os.path.exists(target_path):
        _raise(409, "file_already_exists", "文件已存在")

    try:
        with open(target_path, "x", encoding="utf-8", newline="") as handle:
            handle.write(content)
    except FileExistsError:
        _raise(409, "file_already_exists", "文件已存在")
    except Exception as exc:
        _raise(500, "create_file_failed", str(exc))

    invalidate_workspace_indexes(manager, alias, user_id, browser_dir)
    return {
        "path": os.path.relpath(target_path, browser_dir).replace("\\", "/"),
        "file_size_bytes": os.path.getsize(target_path),
        "last_modified_ns": stat_file_version(target_path),
    }


def rename_path(
    manager: MultiBotManager,
    alias: str,
    user_id: int,
    path: str,
    new_name: str,
    *,
    allow_external_paths: bool = False,
) -> dict[str, Any]:
    ensure_file_browser_supported(manager, alias)
    session = get_session_for_alias(manager, alias, user_id)
    browser_dir = require_real_browser_directory(get_browser_directory(session))
    source_rel = str(path or "").replace(os.sep, "/")
    if not source_rel:
        _raise(400, "invalid_rename_path", "缺少待重命名路径")

    source_path = _move_source_entry(browser_dir, source_rel, allow_external_paths)
    target_name = validate_text_filename(new_name)

    if not os.path.lexists(source_path):
        _raise(404, "file_not_found", "文件或文件夹不存在")

    target_path = os.path.abspath(os.path.join(os.path.dirname(source_path), target_name))
    if os.path.lexists(target_path):
        _raise(409, "rename_target_exists", "目标已存在")

    try:
        os.rename(source_path, target_path)
    except FileExistsError:
        _raise(409, "rename_target_exists", "目标已存在")
    except Exception as exc:
        _raise(500, "rename_path_failed", str(exc))

    invalidate_workspace_indexes(manager, alias, user_id, browser_dir)
    target_relative_path = os.path.relpath(target_path, browser_dir).replace("\\", "/")
    return {
        "old_path": source_rel,
        "path": target_relative_path,
    }


def build_copy_filename(source_name: str, directory: str) -> str:
    stem, suffix = os.path.splitext(source_name)
    candidate = f"{stem} 副本{suffix}"
    counter = 2
    while os.path.exists(os.path.join(directory, candidate)):
        candidate = f"{stem} 副本 {counter}{suffix}"
        counter += 1
    return candidate


def copy_path(
    manager: MultiBotManager,
    alias: str,
    user_id: int,
    path: str,
    *,
    allow_external_paths: bool = False,
) -> dict[str, Any]:
    ensure_file_browser_supported(manager, alias)
    session = get_session_for_alias(manager, alias, user_id)
    browser_dir = require_real_browser_directory(get_browser_directory(session))
    source_rel = str(path or "").strip().replace("\\", "/")
    if not source_rel:
        _raise(400, "invalid_copy_path", "缺少待复制路径")

    source_path = resolve_safe_write_path(browser_dir, source_rel, allow_external_paths=allow_external_paths)
    if not os.path.isfile(source_path):
        _raise(404, "file_not_found", "文件不存在")

    target_name = build_copy_filename(os.path.basename(source_path), os.path.dirname(source_path))
    target_path = os.path.abspath(os.path.join(os.path.dirname(source_path), target_name))

    try:
        shutil.copy2(source_path, target_path)
    except FileExistsError:
        _raise(409, "copy_target_exists", "目标已存在")
    except Exception as exc:
        _raise(500, "copy_path_failed", str(exc))

    invalidate_workspace_indexes(manager, alias, user_id, browser_dir)
    target_relative_path = os.path.relpath(target_path, browser_dir).replace("\\", "/")
    return {
        "source_path": source_rel,
        "path": target_relative_path,
        "file_size_bytes": os.path.getsize(target_path),
        "last_modified_ns": stat_file_version(target_path),
    }


def _check_compress_entry(path: str) -> os.stat_result:
    info = os.lstat(path)
    if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        _raise(400, "unsupported_compress_entry", "压缩文件夹不能包含符号链接或目录联接")
    if not (stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode)):
        _raise(400, "unsupported_compress_entry", "压缩文件夹只能包含普通文件和目录")
    return info


def compress_directory(
    manager: MultiBotManager,
    alias: str,
    user_id: int,
    path: str,
    *,
    allow_external_paths: bool = False,
) -> dict[str, Any]:
    ensure_file_browser_supported(manager, alias)
    session = get_session_for_alias(manager, alias, user_id)
    browser_dir = require_real_browser_directory(get_browser_directory(session))
    source_rel = str(path or "").strip().replace("\\", "/")
    if not source_rel:
        _raise(400, "invalid_compress_path", "缺少待压缩文件夹路径")

    source_path = resolve_safe_write_path(browser_dir, source_rel, allow_external_paths=allow_external_paths)
    unresolved_source = os.path.abspath(os.path.join(os.path.realpath(browser_dir), os.path.expanduser(source_rel)))
    if os.path.normcase(unresolved_source) != os.path.normcase(source_path):
        _raise(400, "unsupported_compress_entry", "待压缩路径不能经过符号链接或目录联接")
    if os.path.normcase(source_path) == os.path.normcase(os.path.realpath(browser_dir)) or not os.path.basename(source_path):
        _raise(400, "invalid_compress_path", "请选择浏览目录中的文件夹")
    if not os.path.lexists(source_path):
        _raise(404, "dir_not_found", "文件夹不存在")

    target_path = source_path + ".zip"
    parent_dir = os.path.dirname(source_path)
    temporary_path = ""
    try:
        if not stat.S_ISDIR(_check_compress_entry(source_path).st_mode):
            _raise(400, "not_directory", "只能压缩文件夹")
        if os.path.lexists(target_path) and not stat.S_ISREG(_check_compress_entry(target_path).st_mode):
            _raise(409, "compress_target_exists", "压缩目标已存在且不是普通文件")
        with tempfile.NamedTemporaryFile(
            "wb", dir=parent_dir, prefix=f".{os.path.basename(target_path)}.", suffix=".tmp", delete=False,
        ) as handle:
            temporary_path = handle.name
            with zipfile.ZipFile(handle, "w", compression=zipfile.ZIP_DEFLATED, strict_timestamps=False) as archive:
                pending = [source_path]
                while pending:
                    entry_path = pending.pop()
                    info = _check_compress_entry(entry_path)
                    archive.write(entry_path, os.path.relpath(entry_path, parent_dir))
                    if stat.S_ISDIR(info.st_mode):
                        with os.scandir(entry_path) as entries:
                            pending.extend(entry.path for entry in entries)
        result_stat = os.stat(temporary_path)
        os.replace(temporary_path, target_path)
        temporary_path = ""
    except WebApiError:
        raise
    except Exception as exc:
        _raise(500, "compress_directory_failed", f"压缩文件夹失败: {exc}")
    finally:
        if temporary_path:
            try:
                os.remove(temporary_path)
            except OSError:
                pass

    invalidate_workspace_indexes(manager, alias, user_id, browser_dir)
    return {
        "source_path": source_rel,
        "path": os.path.relpath(target_path, browser_dir).replace("\\", "/"),
        "file_size_bytes": result_stat.st_size,
        "last_modified_ns": result_stat.st_mtime_ns,
    }


def move_path(
    manager: MultiBotManager,
    alias: str,
    user_id: int,
    path: str,
    target_parent_path: str,
    *,
    allow_external_paths: bool = False,
) -> dict[str, Any]:
    ensure_file_browser_supported(manager, alias)
    session = get_session_for_alias(manager, alias, user_id)
    browser_dir = require_real_browser_directory(get_browser_directory(session))
    source_rel = str(path or "").replace(os.sep, "/")
    if not source_rel:
        _raise(400, "invalid_move_path", "缺少待移动路径")

    source_path = _move_source_entry(browser_dir, source_rel, allow_external_paths)
    if not os.path.lexists(source_path):
        _raise(404, "path_not_found", "路径不存在")

    target_dir = resolve_action_parent_dir(
        session,
        target_parent_path,
        allow_external_paths=allow_external_paths,
    )
    target_path = os.path.abspath(os.path.join(target_dir, os.path.basename(source_path)))
    source_abs = os.path.abspath(source_path)

    source_info = os.lstat(source_abs)
    is_reparse_point = bool(getattr(source_info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)
    if stat.S_ISDIR(source_info.st_mode) and not is_reparse_point:
        try:
            if os.path.commonpath([source_abs, os.path.abspath(target_dir)]) == source_abs:
                _raise(400, "invalid_move_target", "不能将文件夹移动到自身或其子文件夹中")
        except ValueError:
            _raise(400, "invalid_move_target", "不能将文件夹移动到自身或其子文件夹中")

    if os.path.normcase(source_abs) == os.path.normcase(target_path):
        _raise(400, "same_move_target", "路径已在目标文件夹中")
    if os.path.lexists(target_path):
        _raise(409, "move_target_exists", "目标已存在")

    try:
        if is_reparse_point:
            os.rename(source_path, target_path)
        else:
            shutil.move(source_path, target_path)
    except FileExistsError:
        _raise(409, "move_target_exists", "目标已存在")
    except Exception as exc:
        _raise(500, "move_path_failed", str(exc))

    invalidate_workspace_indexes(manager, alias, user_id, browser_dir)
    target_relative_path = os.path.relpath(target_path, browser_dir).replace("\\", "/")
    return {
        "old_path": source_rel,
        "path": target_relative_path,
    }


def _find_readonly_paths(path: str) -> list[str]:
    if sys.platform != "win32":
        return []

    readonly_paths = []

    def visit(current_path: str) -> None:
        info = os.stat(current_path, follow_symlinks=False)
        if info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            return
        if info.st_file_attributes & stat.FILE_ATTRIBUTE_READONLY:
            readonly_paths.append(current_path)
        if stat.S_ISDIR(info.st_mode):
            with os.scandir(current_path) as entries:
                for entry in entries:
                    visit(entry.path)

    visit(path)
    return readonly_paths


def delete_path(
    manager: MultiBotManager,
    alias: str,
    user_id: int,
    path: str,
    *,
    allow_external_paths: bool = False,
    confirm_readonly: bool = False,
) -> dict[str, Any]:
    ensure_file_browser_supported(manager, alias)
    session = get_session_for_alias(manager, alias, user_id)
    browser_dir = require_real_browser_directory(get_browser_directory(session))
    target_path = resolve_safe_write_path(browser_dir, path, allow_external_paths=allow_external_paths, follow_leaf=False)

    if os.path.normcase(target_path) in {
        os.path.normcase(os.path.abspath(browser_dir)), os.path.normcase(os.path.realpath(browser_dir)),
    }:
        _raise(400, "cannot_delete_current_dir", "不能删除当前目录")
    if not os.path.lexists(target_path):
        _raise(404, "path_not_found", "文件或文件夹不存在")

    try:
        readonly_paths = _find_readonly_paths(target_path)
        if readonly_paths and not confirm_readonly:
            message = (
                f"文件夹 “{path}” 或其中的内容为只读。确定取消只读并删除整个文件夹吗？"
                if os.path.isdir(target_path)
                else f"文件 “{path}” 为只读文件。确定取消只读并删除吗？"
            )
            _raise(409, "readonly_confirmation_required", message)
        for readonly_path in readonly_paths:
            os.chmod(readonly_path, stat.S_IWRITE)
        info = os.lstat(target_path)
        if stat.S_ISDIR(info.st_mode):
            if getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                os.rmdir(target_path)
            else:
                shutil.rmtree(target_path)
            deleted_type = "directory"
        else:
            os.remove(target_path)
            deleted_type = "file"
    except WebApiError:
        raise
    except Exception as exc:
        _raise(500, "delete_path_failed", str(exc))

    invalidate_workspace_indexes(manager, alias, user_id, browser_dir)
    return {
        "path": path,
        "deleted_type": deleted_type,
        "working_dir": browser_dir,
    }


def save_chat_attachment(manager: MultiBotManager, alias: str, user_id: int, filename: str, data: bytes) -> dict[str, Any]:
    profile = ensure_file_browser_supported(manager, alias)
    if not data:
        _raise(400, "empty_file", "文件内容不能为空")
    attachment_dir = build_chat_attachment_dir(alias, user_id, profile=profile)
    os.makedirs(attachment_dir, exist_ok=True)
    requested = Path(attachment_dir, sanitize_uploaded_filename(filename))
    with tempfile.TemporaryDirectory(dir=attachment_dir) as directory:
        staged = Path(directory, "upload")
        staged.write_bytes(data)
        file_path = _publish_attachment(staged, requested)
    return {
        "filename": file_path.name,
        "saved_path": str(file_path),
        "size": len(data),
    }


async def save_chat_attachment_from_chunks(
    manager: MultiBotManager,
    alias: str,
    user_id: int,
    filename: str,
    chunks: AsyncIterator[bytes],
) -> dict[str, Any]:
    def prepare() -> Path:
        profile = ensure_file_browser_supported(manager, alias)
        attachment_dir = build_chat_attachment_dir(alias, user_id, profile=profile)
        os.makedirs(attachment_dir, exist_ok=True)
        return Path(attachment_dir, sanitize_uploaded_filename(filename))

    requested = await asyncio.to_thread(prepare)
    file_path, size = await _write_chunks(requested, chunks, replace_existing=False)
    return {
        "filename": file_path.name,
        "saved_path": str(file_path),
        "size": size,
    }


def delete_chat_attachment(
    manager: MultiBotManager,
    alias: str,
    user_id: int,
    saved_path: str,
) -> dict[str, Any]:
    profile = ensure_file_browser_supported(manager, alias)
    target_path = resolve_chat_attachment_path(alias, user_id, saved_path, profile=profile)

    if target_path.exists() and not target_path.is_file():
        _raise(400, "invalid_saved_path", "附件路径必须指向文件")

    existed = target_path.exists()
    if existed:
        try:
            target_path.unlink()
        except FileNotFoundError:
            existed = False
        except Exception as exc:
            _raise(500, "delete_attachment_failed", str(exc))

    return {
        "filename": target_path.name,
        "saved_path": str(target_path),
        "existed": existed,
        "deleted": existed,
    }


def get_chat_attachment_image(
    manager: MultiBotManager,
    alias: str,
    user_id: int,
    saved_path: str,
) -> dict[str, Any]:
    """Return a displayable chat attachment image owned by this Bot and user."""
    profile = ensure_file_browser_supported(manager, alias)
    target_path = resolve_chat_attachment_path(alias, user_id, saved_path, profile=profile, action="read")
    content_type = _CHAT_ATTACHMENT_IMAGE_CONTENT_TYPES.get(target_path.suffix.lower())
    if content_type is None:
        _raise(415, "unsupported_attachment_image", "附件不是可预览的图片")
    try:
        file_stat = target_path.stat()
    except FileNotFoundError:
        _raise(404, "attachment_not_found", "附件不存在或已删除")
    if not stat.S_ISREG(file_stat.st_mode):
        _raise(400, "invalid_saved_path", "附件路径必须指向文件")
    if file_stat.st_size > CHAT_ATTACHMENT_IMAGE_MAX_BYTES:
        _raise(413, "attachment_image_too_large", "图片过大，无法预览")
    return {"path": str(target_path), "content_type": content_type, "size": file_stat.st_size}


def save_uploaded_file(
    manager: MultiBotManager,
    alias: str,
    user_id: int,
    filename: str,
    data: bytes,
    *,
    parent_path: str | None = None,
    allow_external_paths: bool = False,
) -> dict[str, Any]:
    ensure_file_browser_supported(manager, alias)
    if not data:
        _raise(400, "empty_file", "文件内容不能为空")
    session = get_session_for_alias(manager, alias, user_id)
    browser_dir = require_real_browser_directory(get_browser_directory(session))
    parent_dir = resolve_action_parent_dir(session, parent_path, allow_external_paths=allow_external_paths)
    file_path = resolve_safe_write_path(parent_dir, filename, allow_external_paths=allow_external_paths)
    with open(file_path, "wb") as handle:
        handle.write(data)
    invalidate_workspace_indexes(manager, alias, user_id, browser_dir)
    return {
        "filename": filename,
        "saved_path": file_path,
        "size": len(data),
    }


async def save_uploaded_file_from_chunks(
    manager: MultiBotManager,
    alias: str,
    user_id: int,
    filename: str,
    chunks: AsyncIterator[bytes],
    *,
    parent_path: str | None = None,
    allow_external_paths: bool = False,
) -> dict[str, Any]:
    def prepare() -> tuple[str, str]:
        ensure_file_browser_supported(manager, alias)
        session = get_session_for_alias(manager, alias, user_id)
        browser_dir = require_real_browser_directory(get_browser_directory(session))
        parent_dir = resolve_action_parent_dir(session, parent_path, allow_external_paths=allow_external_paths)
        file_path = resolve_safe_write_path(parent_dir, filename, allow_external_paths=allow_external_paths)
        return browser_dir, file_path

    browser_dir, file_path = await asyncio.to_thread(prepare)
    _, size = await _write_chunks(file_path, chunks, replace_existing=True)
    await asyncio.to_thread(invalidate_workspace_indexes, manager, alias, user_id, browser_dir)
    return {
        "filename": filename,
        "saved_path": file_path,
        "size": size,
    }


def write_file_content(
    manager: MultiBotManager,
    alias: str,
    user_id: int,
    path: str,
    content: str,
    *,
    expected_mtime_ns: int | None = None,
    encoding: str | None = None,
    allow_external_paths: bool = False,
    workspace_relative: bool = False,
    expected_directory: str | None = None,
) -> dict[str, Any]:
    ensure_file_browser_supported(manager, alias)
    session = get_session_for_alias(manager, alias, user_id)
    browser_dir = file_operation_directory(session, workspace_relative=workspace_relative, expected_directory=expected_directory)
    if workspace_relative and not isinstance(path, str):
        _raise(400, "unsafe_write_path", "文件路径不安全")
    file_path = resolve_safe_write_path(browser_dir, path, allow_external_paths=allow_external_paths and not workspace_relative)
    if workspace_relative:
        # A pinned name must still designate the file at that location, even if
        # a link now points at a different file inside the workspace.
        unresolved = os.path.join(os.path.realpath(browser_dir), path)
        if ".." in Path(path).parts or os.path.normcase(os.path.normpath(unresolved)) != os.path.normcase(file_path):
            _raise(400, "unsafe_write_path", "文件路径不安全")
    if not os.path.isfile(file_path):
        _raise(404, "file_not_found", "文件不存在")

    current_mtime_ns = stat_file_version(file_path)
    if expected_mtime_ns is not None and int(expected_mtime_ns) != current_mtime_ns:
        _raise(409, "file_version_conflict", "文件已被修改，请重新打开后再试")

    detected_encoding = ensure_editable_text_file(file_path, encoding)

    try:
        write_text_file_atomically(file_path, content, detected_encoding)
        next_mtime_ns = ensure_file_version_advanced(file_path, current_mtime_ns)
    except UnsupportedTextEncoding:
        _raise(400, "unsupported_encoding", "文件不是文本文件或编码不支持")
    except Exception as exc:
        _raise(500, "write_file_failed", str(exc))

    invalidate_workspace_indexes(manager, alias, user_id, browser_dir)
    return {
        "path": path,
        "file_size_bytes": os.path.getsize(file_path),
        "last_modified_ns": next_mtime_ns,
        "encoding": detected_encoding,
    }


def _file_read_target(
    manager: MultiBotManager, alias: str, user_id: int, filename: str, allow_external_paths: bool, workspace_relative: bool,
    expected_directory: str | None,
) -> tuple[str, str]:
    session = get_session_for_alias(manager, alias, user_id)
    directory = file_operation_directory(session, workspace_relative=workspace_relative, expected_directory=expected_directory)
    if workspace_relative:
        return directory, resolve_safe_path(directory, filename)
    return directory, resolve_readable_file_path(
        manager, alias, user_id, directory, filename, allow_external_paths=allow_external_paths,
    )


def get_file_metadata(
    manager: MultiBotManager,
    alias: str,
    user_id: int,
    filename: str,
    *,
    allow_external_paths: bool = False,
    workspace_relative: bool = False,
    expected_directory: str | None = None,
) -> dict[str, Any]:
    _, file_path = _file_read_target(manager, alias, user_id, filename, allow_external_paths, workspace_relative, expected_directory)
    if not os.path.isfile(file_path):
        _raise(404, "file_not_found", "文件不存在")
    return {
        "filename": filename,
        "path": file_path,
        "size": os.path.getsize(file_path),
        "content_type": mimetypes.guess_type(file_path)[0] or "application/octet-stream",
    }


def read_file_content(
    manager: MultiBotManager,
    alias: str,
    user_id: int,
    filename: str,
    mode: str = "cat",
    lines: int = 20,
    *,
    allow_external_paths: bool = False,
    workspace_relative: bool = False,
    expected_directory: str | None = None,
) -> dict[str, Any]:
    browser_dir, file_path = _file_read_target(manager, alias, user_id, filename, allow_external_paths, workspace_relative, expected_directory)
    if not os.path.isfile(file_path):
        _raise(404, "file_not_found", "文件不存在")

    file_size = os.path.getsize(file_path)
    raster_preview = build_raster_image_preview(
        filename=filename,
        file_path=file_path,
        working_dir=browser_dir,
        mode=mode,
        file_size=file_size,
    )
    if raster_preview is not None:
        return raster_preview

    try:
        if mode == "head":
            decoded = read_text_file_head(file_path, lines)
            content_lines = decoded.text.splitlines()
            content = "\n".join(content_lines[:lines])
            is_full_content = file_size == len(decoded.text.encode(decoded.encoding, errors="replace"))
            if len(content_lines) > lines:
                is_full_content = False
        else:
            decoded = read_text_file(file_path)
            content = decoded.text
            is_full_content = True
    except UnsupportedTextEncoding:
        _raise(400, "unsupported_encoding", "文件不是文本文件或编码不支持")
    except Exception as exc:
        _raise(500, "read_file_failed", str(exc))

    return {
        "filename": filename,
        "mode": mode,
        "content": content,
        "working_dir": browser_dir,
        "file_size_bytes": file_size,
        "is_full_content": is_full_content,
        "last_modified_ns": stat_file_version(file_path),
        "encoding": decoded.encoding,
    }


def build_raster_image_preview(
    *,
    filename: str,
    file_path: str,
    working_dir: str,
    mode: str,
    file_size: int,
) -> dict[str, Any] | None:
    content_type = _RASTER_IMAGE_CONTENT_TYPES.get(Path(filename).suffix.lower())
    if not content_type:
        return None

    return {
        "filename": filename,
        "mode": mode,
        "content": "",
        "preview_kind": "image",
        "content_type": content_type,
        "content_base64": base64.b64encode(Path(file_path).read_bytes()).decode("ascii"),
        "working_dir": working_dir,
        "file_size_bytes": file_size,
        "is_full_content": True,
        "last_modified_ns": stat_file_version(file_path),
    }

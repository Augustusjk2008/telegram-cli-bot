"""Hardened zip extraction and directory replacement shared by plugin installers.

Every helper takes the error type to raise and a label for its messages, so each
installer reports failures in its own words while sharing one set of checks.
"""

from __future__ import annotations

import hashlib
import re
import shutil
import stat
import uuid
import zipfile
from collections.abc import Callable
from pathlib import Path

CHUNK_BYTES = 64 * 1024
ErrorFactory = Callable[[str], Exception]

_DRIVE_PATH_RE = re.compile(r"^[A-Za-z]:")
WINDOWS_RESERVED_NAMES = frozenset({
    "con",
    "prn",
    "aux",
    "nul",
    "conin$",
    "conout$",
    *(f"com{index}" for index in range(1, 10)),
    *(f"lpt{index}" for index in range(1, 10)),
    "com¹",
    "com²",
    "com³",
    "lpt¹",
    "lpt²",
    "lpt³",
})
WINDOWS_FORBIDDEN_NAME_CHARS = frozenset('<>:"|?*')


def remove_path(path: Path) -> None:
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path, ignore_errors=True)
    elif path.exists() or path.is_symlink():
        path.unlink(missing_ok=True)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(CHUNK_BYTES), b""):
            digest.update(chunk)
    return digest.hexdigest()


def reject_symlink_ancestors(path: Path, *, error: ErrorFactory, message: str) -> None:
    current = path
    while True:
        if current.is_symlink():
            raise error(message)
        parent = current.parent
        if parent == current:
            return
        current = parent


def check_relative_parts(raw_name: str, *, is_dir: bool, error: ErrorFactory, label: str) -> tuple[str, ...]:
    """Split an archive path into parts that are safe on Windows, macOS and Linux."""
    if not raw_name or "\x00" in raw_name:
        raise error(f"{label}包含不安全成员")
    normalized = raw_name.replace("\\", "/")
    if normalized.startswith("/") or normalized.startswith("//") or _DRIVE_PATH_RE.match(normalized):
        raise error(f"{label}包含绝对路径")
    raw_parts = normalized.split("/")
    if is_dir and raw_parts and raw_parts[-1] == "":
        raw_parts.pop()
    if not raw_parts or any(part in {"", ".", ".."} for part in raw_parts):
        raise error(f"{label}包含越界路径")
    for part in raw_parts:
        if part[-1] in ". ":
            raise error(f"{label}包含 Windows 不安全文件名")
        if any(ord(char) < 0x20 or char in WINDOWS_FORBIDDEN_NAME_CHARS for char in part):
            raise error(f"{label}包含 Windows 不安全文件名")
        device_name = part.split(".", 1)[0].rstrip(" .").casefold()
        if device_name in WINDOWS_RESERVED_NAMES:
            raise error(f"{label}包含 Windows 保留设备名")
    return tuple(raw_parts)


def zip_member_parts(member: zipfile.ZipInfo, *, error: ErrorFactory, label: str) -> tuple[str, ...]:
    parts = check_relative_parts(str(member.orig_filename or ""), is_dir=member.is_dir(), error=error, label=label)
    mode = (member.external_attr >> 16) & 0xFFFF
    file_type = stat.S_IFMT(mode)
    if file_type == stat.S_IFLNK:
        raise error(f"{label}包含符号链接")
    if file_type and file_type not in {stat.S_IFREG, stat.S_IFDIR}:
        raise error(f"{label}包含不支持的文件类型")
    return parts


def safe_extract(
    archive: zipfile.ZipFile,
    target_dir: Path,
    max_bytes: int,
    *,
    error: ErrorFactory,
    label: str,
    path_message: str,
    max_members: int | None = None,
    checkpoint: Callable[[], None] | None = None,
) -> list[tuple[str, ...]]:
    """Extract ``archive`` under ``target_dir`` and return the parts of every extracted file.

    ``checkpoint`` runs before each member and chunk; raising from it aborts the extraction.
    """
    reject_symlink_ancestors(target_dir, error=error, message=path_message)
    target_root = target_dir.resolve()
    target_root.mkdir(parents=True, exist_ok=True)
    members = archive.infolist()
    if max_members is not None and len(members) > max_members:
        raise error(f"{label}成员数量超过限制")
    seen: set[tuple[str, ...]] = set()
    files: list[tuple[str, ...]] = []
    declared_bytes = 0
    actual_bytes = 0
    for member in members:
        if checkpoint is not None:
            checkpoint()
        parts = zip_member_parts(member, error=error, label=label)
        alias = tuple(part.casefold() for part in parts)
        if alias in seen:
            raise error(f"{label}包含重复成员")
        seen.add(alias)
        lexical_destination = target_dir.joinpath(*parts)
        reject_symlink_ancestors(lexical_destination, error=error, message=path_message)
        destination = lexical_destination.resolve()
        if destination != target_root and target_root not in destination.parents:
            raise error(f"{label}包含越界路径")
        if member.is_dir():
            destination.mkdir(parents=True, exist_ok=True)
            continue
        declared_bytes += max(0, int(member.file_size))
        if declared_bytes > max_bytes:
            raise error(f"{label}解压后超过大小限制")
        destination.parent.mkdir(parents=True, exist_ok=True)
        member_bytes = 0
        with archive.open(member, "r") as source, destination.open("wb") as target:
            while True:
                chunk = source.read(CHUNK_BYTES)
                if not chunk:
                    break
                if checkpoint is not None:
                    checkpoint()
                member_bytes += len(chunk)
                actual_bytes += len(chunk)
                if actual_bytes > max_bytes:
                    raise error(f"{label}解压后超过大小限制")
                target.write(chunk)
        if member_bytes != int(member.file_size):
            raise error(f"{label}成员大小不匹配")
        files.append(parts)
    return files


def replace_dir(source: Path, target: Path) -> None:
    """Replace ``target`` with ``source``, restoring the old directory if promotion fails."""
    target.parent.mkdir(parents=True, exist_ok=True)
    backup = target.parent / f".{target.name}.backup-{uuid.uuid4().hex}"
    promoted = False
    try:
        if target.exists() or target.is_symlink():
            target.rename(backup)
        try:
            source.rename(target)
            promoted = True
        except Exception:
            if target.exists() or target.is_symlink():
                remove_path(target)
            if backup.exists() or backup.is_symlink():
                backup.rename(target)
            raise
    finally:
        remove_path(source)
        if promoted:
            remove_path(backup)

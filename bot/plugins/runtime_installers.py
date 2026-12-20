from __future__ import annotations

import re
import shutil
import tempfile
import threading
import time
import urllib.parse
import urllib.request
import uuid
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any, Mapping

from .archive_safety import (
    remove_path,
    reject_symlink_ancestors,
    replace_dir,
    safe_extract,
    sha256_file,
    zip_member_parts,
)


class RuntimeInstallerError(RuntimeError):
    """A controlled plugin runtime installation failed."""


@dataclass(frozen=True)
class RuntimeInstallSpec:
    key: str
    plugin_id: str
    version: str
    url: str
    sha256: str
    max_download_bytes: int
    target_relative_path: str
    required_member: str = "bin/dot.exe"


GRAPHVIZ_RUNTIME_KEY = "mermaid-visio/graphviz"
# Verified against the official page and checksum sidecar:
# https://graphviz.org/download/
# https://gitlab.com/api/v4/projects/4207231/packages/generic/graphviz-releases/16.1.0/
# windows_10_cmake_Release_Graphviz-16.1.0-win64.zip.sha256
GRAPHVIZ_RUNTIME_SPEC = RuntimeInstallSpec(
    key=GRAPHVIZ_RUNTIME_KEY,
    plugin_id="mermaid-visio",
    version="16.1.0",
    url=(
        "https://gitlab.com/api/v4/projects/4207231/packages/generic/graphviz-releases/"
        "16.1.0/windows_10_cmake_Release_Graphviz-16.1.0-win64.zip"
    ),
    sha256="733e49626c492242eb8dca30ea627b6ead20710e207998c7933b4909d92d6abc",
    max_download_bytes=16 * 1024 * 1024,
    target_relative_path="vendor/graphviz/win-x64",
)

RUNTIME_INSTALL_ALLOWLIST: Mapping[str, RuntimeInstallSpec] = {
    GRAPHVIZ_RUNTIME_KEY: GRAPHVIZ_RUNTIME_SPEC,
}

_INSTALL_LOCKS: dict[str, threading.Lock] = {}
_INSTALL_LOCKS_GUARD = threading.Lock()
_DOWNLOAD_CHUNK_BYTES = 64 * 1024
_DOWNLOAD_TIMEOUT_SECONDS = 60.0
_MAX_EXTRACTED_BYTES_MULTIPLIER = 8
_DRIVE_PATH_RE = re.compile(r"^[A-Za-z]:")
_ARCHIVE_LABEL = "运行时压缩包"

class _HttpsOnlyRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if urllib.parse.urlparse(str(newurl)).scheme.lower() != "https":
            raise RuntimeInstallerError("运行时下载重定向必须使用 HTTPS")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_HTTPS_OPENER = urllib.request.build_opener(_HttpsOnlyRedirectHandler)


def _runtime_install_lock(key: str) -> threading.Lock:
    with _INSTALL_LOCKS_GUARD:
        return _INSTALL_LOCKS.setdefault(key, threading.Lock())


def _remove_path(path: Path) -> None:
    remove_path(path)


def _sha256_file(path: Path) -> str:
    return sha256_file(path)


def _reject_symlink_ancestors(path: Path) -> None:
    reject_symlink_ancestors(path, error=RuntimeInstallerError, message="运行时路径包含符号链接")


def _target_path(plugin_root: Path, spec: RuntimeInstallSpec) -> Path:
    lexical_root = plugin_root.expanduser().absolute()
    _reject_symlink_ancestors(lexical_root)
    root = lexical_root.resolve()
    if not root.is_dir():
        raise RuntimeInstallerError(f"插件目录不存在: {root}")
    relative = PurePosixPath(spec.target_relative_path)
    if relative.is_absolute() or ".." in relative.parts or _DRIVE_PATH_RE.match(str(relative)):
        raise RuntimeInstallerError("运行时目标策略不安全")
    lexical_target = lexical_root.joinpath(*relative.parts)
    _reject_symlink_ancestors(lexical_target)
    target = lexical_target.resolve()
    if target == root or root not in target.parents:
        raise RuntimeInstallerError("运行时目标策略越界")
    return target


def _zip_member_parts(member: zipfile.ZipInfo) -> tuple[str, ...]:
    return zip_member_parts(member, error=RuntimeInstallerError, label=_ARCHIVE_LABEL)


def _safe_extract(archive: zipfile.ZipFile, target_dir: Path, max_bytes: int) -> None:
    safe_extract(
        archive,
        target_dir,
        max_bytes,
        error=RuntimeInstallerError,
        label=_ARCHIVE_LABEL,
        path_message="运行时路径包含符号链接",
    )


def _find_runtime_root(extract_dir: Path, required_member: str) -> Path:
    required_name = PurePosixPath(required_member).name.lower()
    candidates = [path for path in extract_dir.rglob("*") if path.name.casefold() == required_name and path.is_file()]
    candidates = [path for path in candidates if path.parent.name.lower() == "bin"]
    if not candidates:
        raise RuntimeInstallerError(f"运行时压缩包中未找到 {required_member}")
    _reject_symlink_ancestors(candidates[0].parent.parent)
    runtime_root = candidates[0].parent.parent.resolve()
    extract_root = extract_dir.resolve()
    if runtime_root == extract_root or extract_root not in runtime_root.parents:
        raise RuntimeInstallerError("运行时压缩包目录结构不安全")
    return runtime_root


def _replace_runtime_dir(source: Path, target: Path) -> None:
    """Replace a runtime directory while restoring the old one if promotion fails."""
    replace_dir(source, target)


class PluginRuntimeInstaller:
    def __init__(
        self,
        allowlist: Mapping[str, RuntimeInstallSpec] | None = None,
        *,
        timeout_seconds: float = _DOWNLOAD_TIMEOUT_SECONDS,
        opener: Any | None = None,
    ) -> None:
        self.allowlist = dict(allowlist or RUNTIME_INSTALL_ALLOWLIST)
        self.timeout_seconds = float(timeout_seconds)
        self._opener = opener

    def install(self, runtime_key: str, plugin_root: Path | str) -> dict[str, object]:
        key = str(runtime_key or "").strip()
        spec = self.allowlist.get(key)
        if spec is None:
            raise RuntimeInstallerError(f"不支持的插件运行时: {key}")
        root = Path(plugin_root)
        target = _target_path(root, spec)
        lock_key = f"{spec.key}:{target}"
        with _runtime_install_lock(lock_key):
            try:
                return self._install_locked(spec, target)
            except RuntimeInstallerError:
                raise
            except Exception as exc:
                raise RuntimeInstallerError(f"运行时安装失败: {exc}") from exc

    def _install_locked(self, spec: RuntimeInstallSpec, target: Path) -> dict[str, object]:
        created_parents: list[Path] = []
        current = target.parent
        while not current.exists():
            created_parents.append(current)
            current = current.parent
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            with tempfile.TemporaryDirectory(prefix=".runtime-install-", dir=str(target.parent)) as work_dir:
                work = Path(work_dir)
                archive_path = work / "runtime.zip"
                self._download(spec, archive_path)
                digest = _sha256_file(archive_path)
                if digest.lower() != spec.sha256.lower():
                    raise RuntimeInstallerError(f"运行时 SHA256 校验失败: {digest}")

                extract_dir = work / "extract"
                try:
                    with zipfile.ZipFile(archive_path) as archive:
                        _safe_extract(
                            archive,
                            extract_dir,
                            max_bytes=spec.max_download_bytes * _MAX_EXTRACTED_BYTES_MULTIPLIER,
                        )
                except RuntimeInstallerError:
                    raise
                except Exception as exc:
                    raise RuntimeInstallerError(f"运行时压缩包无效: {exc}") from exc

                runtime_root = _find_runtime_root(extract_dir, spec.required_member)
                staging = target.parent / f".{target.name}.staging-{uuid.uuid4().hex}"
                try:
                    shutil.copytree(runtime_root, staging)
                    (staging / "MERMAID_VISIO_GRAPHVIZ_NOTICE.txt").write_text(
                        "Graphviz runtime is installed locally for Mermaid Visio.\n"
                        "Graphviz is distributed under the Eclipse Public License 2.0.\n"
                        "License: https://graphviz.org/license/\n"
                        "EPL-2.0: https://www.eclipse.org/legal/epl-2.0/\n"
                        f"Version: {spec.version}\n",
                        encoding="utf-8",
                    )
                    _replace_runtime_dir(staging, target)
                finally:
                    _remove_path(staging)
        finally:
            for parent in created_parents:
                if parent.exists() and not any(parent.iterdir()):
                    parent.rmdir()

        return {
            "ok": True,
            "runtimeId": spec.key,
            "version": spec.version,
            "message": "Graphviz 运行时已安装",
            "dotPath": str(target / "bin" / "dot.exe"),
        }

    def _download(self, spec: RuntimeInstallSpec, destination: Path) -> None:
        parsed = urllib.parse.urlparse(spec.url)
        if parsed.scheme.lower() != "https" or not parsed.netloc:
            raise RuntimeInstallerError("运行时下载地址必须使用 HTTPS")
        started_at = time.monotonic()

        def check_elapsed() -> None:
            if time.monotonic() - started_at > self.timeout_seconds:
                raise RuntimeInstallerError("运行时下载超时")

        try:
            if self._opener is not None:
                response_context = self._opener(spec.url, timeout=self.timeout_seconds)
            else:
                response_context = _HTTPS_OPENER.open(spec.url, timeout=self.timeout_seconds)
            with response_context as response:
                check_elapsed()
                geturl = getattr(response, "geturl", None)
                response_url = geturl() if callable(geturl) else spec.url
                final_url = urllib.parse.urlparse(str(response_url or spec.url))
                if final_url.scheme.lower() != "https":
                    raise RuntimeInstallerError("运行时下载重定向必须使用 HTTPS")
                header_value = response.headers.get("Content-Length")
                expected_size: int | None = None
                if header_value is not None:
                    try:
                        expected_size = int(str(header_value).strip())
                    except ValueError as exc:
                        raise RuntimeInstallerError("运行时 Content-Length 无效") from exc
                    if expected_size < 0 or expected_size > spec.max_download_bytes:
                        raise RuntimeInstallerError("运行时下载超过大小限制")

                total = 0
                # One socket read keeps elapsed checks effective for trickle downloads.
                read_chunk = getattr(response, "read1", response.read)
                with destination.open("wb") as output:
                    while True:
                        check_elapsed()
                        chunk = read_chunk(_DOWNLOAD_CHUNK_BYTES)
                        check_elapsed()
                        if not chunk:
                            break
                        total += len(chunk)
                        if total > spec.max_download_bytes:
                            raise RuntimeInstallerError("运行时下载超过大小限制")
                        output.write(chunk)
                if expected_size is not None and total != expected_size:
                    raise RuntimeInstallerError(
                        f"运行时下载大小不匹配: expected={expected_size} actual={total}"
                    )
                if total == 0:
                    raise RuntimeInstallerError("运行时下载为空")
        except RuntimeInstallerError:
            raise
        except Exception as exc:
            raise RuntimeInstallerError(f"运行时下载失败: {exc}") from exc

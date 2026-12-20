"""HTTP access to the plugin market: size-capped reads and verified downloads."""

from __future__ import annotations

import hashlib
import http.client
import os
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .protocol import MarketProtocolError, check_market_url

DEFAULT_TIMEOUT_SECONDS = 20.0
DOWNLOAD_IDLE_TIMEOUT_SECONDS = 60.0
_CHUNK_BYTES = 64 * 1024


class MarketFetchError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class FetchResult:
    body: bytes | None
    etag: str
    not_modified: bool
    url: str


class _MarketRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        try:
            check_market_url(str(newurl), label="插件市场重定向地址")
        except MarketProtocolError as exc:
            raise MarketFetchError("plugin_market_unavailable", str(exc)) from exc
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def build_market_opener() -> Any:
    # Default handlers follow the system proxy environment (HTTP(S)_PROXY / NO_PROXY).
    return urllib.request.build_opener(_MarketRedirectHandler)


def _user_agent() -> str:
    from bot.version import APP_VERSION

    return f"OrbitSafeClaw/{APP_VERSION} plugin-market/1"


def _final_url(response: Any, fallback: str) -> str:
    geturl = getattr(response, "geturl", None)
    url = str(geturl() if callable(geturl) else fallback) or fallback
    try:
        return check_market_url(url, label="插件市场地址")
    except MarketProtocolError as exc:
        raise MarketFetchError("plugin_market_unavailable", str(exc)) from exc


def _content_length(response: Any) -> int | None:
    headers = getattr(response, "headers", None)
    value = headers.get("Content-Length") if headers is not None else None
    if value is None:
        return None
    try:
        return int(str(value).strip())
    except ValueError:
        return None


def _unavailable(exc: BaseException) -> MarketFetchError:
    if isinstance(exc, urllib.error.HTTPError):
        return MarketFetchError("plugin_market_unavailable", f"插件市场返回 HTTP {exc.code}")
    reason = getattr(exc, "reason", None) or exc
    return MarketFetchError("plugin_market_unavailable", f"无法连接插件市场: {reason}")


def fetch_bytes(
    url: str,
    *,
    max_bytes: int,
    etag: str = "",
    opener: Any | None = None,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
    accept: str = "application/json",
) -> FetchResult:
    """Read ``url`` into memory; a matching ``etag`` yields ``not_modified``."""
    headers = {"Accept": accept, "User-Agent": _user_agent()}
    if etag:
        headers["If-None-Match"] = etag
    request = urllib.request.Request(url, headers=headers)
    try:
        with (opener or build_market_opener()).open(request, timeout=timeout) as response:
            final_url = _final_url(response, url)
            declared = _content_length(response)
            if declared is not None and declared > max_bytes:
                raise MarketFetchError("plugin_market_response_too_large", "插件市场响应超过大小限制")
            body = response.read(max_bytes + 1)
            if len(body) > max_bytes:
                raise MarketFetchError("plugin_market_response_too_large", "插件市场响应超过大小限制")
            response_headers = getattr(response, "headers", None)
            new_etag = str(response_headers.get("ETag") or "") if response_headers is not None else ""
            return FetchResult(body=body, etag=new_etag, not_modified=False, url=final_url)
    except MarketFetchError:
        raise
    except urllib.error.HTTPError as exc:
        if exc.code == 304 and etag:
            return FetchResult(body=None, etag=etag, not_modified=True, url=url)
        raise _unavailable(exc) from exc
    except (urllib.error.URLError, OSError, http.client.HTTPException, ValueError) as exc:
        raise _unavailable(exc) from exc


def download_file(
    url: str,
    destination: Path,
    *,
    sha256: str,
    size: int,
    opener: Any | None = None,
    progress: Callable[[int, int], None] | None = None,
    idle_timeout: float = DOWNLOAD_IDLE_TIMEOUT_SECONDS,
    cancel: threading.Event | None = None,
) -> None:
    """Download ``url`` to ``destination`` and require the declared size and SHA-256.

    Setting ``cancel`` stops the download at the next chunk.
    """
    destination.parent.mkdir(parents=True, exist_ok=True)
    partial = destination.with_name(f".{destination.name}.part")
    request = urllib.request.Request(url, headers={"Accept": "application/octet-stream", "User-Agent": _user_agent()})
    digest = hashlib.sha256()
    total = 0
    try:
        with (opener or build_market_opener()).open(request, timeout=idle_timeout) as response:
            _final_url(response, url)
            declared = _content_length(response)
            if declared is not None and declared != size:
                raise MarketFetchError(
                    "plugin_market_package_digest_mismatch",
                    f"插件包大小与索引不符: 索引 {size}，服务器 {declared}",
                )
            read_chunk = getattr(response, "read1", None) or response.read
            last_report = 0.0
            with partial.open("wb") as output:
                while True:
                    if cancel is not None and cancel.is_set():
                        raise MarketFetchError("plugin_market_interrupted", "插件包下载已中断")
                    chunk = read_chunk(_CHUNK_BYTES)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > size:
                        raise MarketFetchError("plugin_market_package_digest_mismatch", "插件包超过索引声明的大小")
                    digest.update(chunk)
                    output.write(chunk)
                    now = time.monotonic()
                    if progress is not None and now - last_report >= 0.2:
                        last_report = now
                        progress(total, size)
        if total != size:
            raise MarketFetchError(
                "plugin_market_package_digest_mismatch",
                f"插件包大小与索引不符: 索引 {size}，实际 {total}",
            )
        if digest.hexdigest() != sha256:
            raise MarketFetchError("plugin_market_package_digest_mismatch", "插件包 SHA-256 与索引不符")
        if progress is not None:
            progress(total, size)
        os.replace(partial, destination)
    except MarketFetchError:
        raise
    except (urllib.error.URLError, TimeoutError, ConnectionError, http.client.HTTPException, ValueError) as exc:
        raise _unavailable(exc) from exc
    except OSError as exc:
        raise MarketFetchError("plugin_market_download_failed", f"保存插件包失败: {exc}") from exc
    finally:
        partial.unlink(missing_ok=True)

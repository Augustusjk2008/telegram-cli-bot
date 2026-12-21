"""Responses for workspace file downloads, which the browser's download manager owns.

Browsers resume an interrupted download with ``Range`` plus ``If-Range: <ETag>``. aiohttp's
``FileResponse`` parses ``If-Range`` only as a date and serves the range whatever entity tag it
carries, so a file changed between interruption and resume would be joined from its old start
and its new end. It also answers with a pre-compressed ``<name>.gz``/``.br`` sibling when the
client accepts that encoding, which is not the file the user asked for.

Remote files have no ``FileResponse``: ``plan_download`` applies the same rules to a version
described by its size and a whole-second modification time.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from email.utils import formatdate
import os
from pathlib import Path
from typing import Any
from urllib.parse import quote

from aiohttp import hdrs, web
from aiohttp.abc import AbstractStreamWriter

_FALLBACK_NAME = "download"


def download_name(path: str) -> str:
    """The last path segment without quotes or control characters."""
    name = str(path or "").replace("\\", "/").rstrip("/").rsplit("/", 1)[-1]
    return "".join(char for char in name if char >= " " and char not in '"\x7f') or _FALLBACK_NAME


def content_disposition(path: str, *, inline: bool = False) -> str:
    """RFC 6266 value: the UTF-8 name in ``filename*`` and an ASCII ``filename`` fallback."""
    name = download_name(path)
    fallback = name if name.isascii() else _FALLBACK_NAME
    disposition = "inline" if inline else "attachment"
    return f"{disposition}; filename=\"{fallback}\"; filename*=UTF-8''{quote(name, safe='')}"


def file_etag(st: os.stat_result) -> str:
    """The strong entity tag ``FileResponse`` sends for this version of the file."""
    return f'"{st.st_mtime_ns:x}-{st.st_size:x}"'


class DownloadFileResponse(web.FileResponse):
    """Sends exactly the requested file, and a range of it only for the version the client holds."""

    def __init__(self, path: str | os.PathLike[str], **kwargs: Any) -> None:
        super().__init__(path, **kwargs)
        self._download_path = Path(path)

    async def prepare(self, request: web.BaseRequest) -> AbstractStreamWriter | None:
        headers = request.headers.copy()
        headers.popall(hdrs.ACCEPT_ENCODING, None)
        if_range = headers.popall(hdrs.IF_RANGE, None)
        if if_range is not None and hdrs.RANGE in headers:
            try:
                st = await asyncio.get_running_loop().run_in_executor(None, os.stat, self._download_path)
            except OSError:
                st = None  # FileResponse answers the missing file itself.
            # RFC 9110 13.1.5: Last-Modified has one-second resolution, so it is no strong
            # validator; only the current strong entity tag keeps the range. Without it the
            # whole file is sent, which a browser treats as restarting the download.
            if st is None or len(if_range) != 1 or if_range[0].strip() != file_etag(st):
                del headers[hdrs.RANGE]
        return await super().prepare(request.clone(headers=headers))


def version_headers(mtime: float | None, size: int) -> dict[str, str]:
    """ETag and Last-Modified for a file version known by whole-second mtime and size.

    The tag is built the way nginx builds it, so a same-size rewrite within the same second
    goes unnoticed. Without a modification time there are no validators, and browsers then
    restart an interrupted download instead of resuming it.
    """
    if mtime is None:
        return {}
    seconds = int(mtime)
    return {"ETag": f'"{seconds:x}-{int(size):x}"', "Last-Modified": formatdate(seconds, usegmt=True)}


@dataclass(frozen=True)
class DownloadPlan:
    """The status a download request gets and the bytes it sends."""

    status: int
    start: int = 0
    length: int = 0
    headers: dict[str, str] = field(default_factory=dict)


def plan_download(request: web.BaseRequest, *, size: int, etag: str | None, mtime: float | None) -> DownloadPlan:
    """Apply If-Match, If-Unmodified-Since, If-Range and Range like ``FileResponse`` does.

    ``etag`` is the current strong tag from ``version_headers`` and ``mtime`` its time, either
    None when unknown. Chrome checks parallel slices of a download with If-Match, so a changed
    file answers 412 there; If-Range keeps a Range only for the current tag.
    """
    if_match = request.if_match
    if if_match is not None:
        if not any(tag.value == "*" or (not tag.is_weak and f'"{tag.value}"' == etag) for tag in if_match):
            return DownloadPlan(412)
    elif (since := request.if_unmodified_since) is not None and mtime is not None and int(mtime) > since.timestamp():
        return DownloadPlan(412)
    whole = DownloadPlan(200, 0, size)
    if request.method != "GET" or hdrs.RANGE not in request.headers:
        return whole
    if_range = request.headers.get(hdrs.IF_RANGE)
    if if_range is not None and (etag is None or if_range.strip() != etag):
        return whole
    unsatisfiable = DownloadPlan(416, headers={"Content-Range": f"bytes */{size}"})
    try:
        requested = request.http_range
    except ValueError:
        return unsatisfiable
    start = 0 if requested.start is None else requested.start
    if start < 0:
        start = max(0, size + start)
    stop = size if requested.stop is None else min(requested.stop, size)
    if start >= size:
        return unsatisfiable
    return DownloadPlan(206, start, stop - start, {"Content-Range": f"bytes {start}-{stop - 1}/{size}"})


def abort_transport(request: web.BaseRequest) -> None:
    """End a response whose body cannot be completed, so the client sees the transfer fail.

    Finishing it normally would leave a kept-alive connection on which the client waits for
    the promised bytes; a browser download then stalls instead of resuming.
    """
    transport = request.transport
    if transport is not None:
        transport.close()

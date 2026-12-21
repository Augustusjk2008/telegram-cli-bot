"""Responses for workspace file downloads, which the browser's download manager owns.

Browsers resume an interrupted download with ``Range`` plus ``If-Range: <ETag>``. aiohttp's
``FileResponse`` parses ``If-Range`` only as a date and serves the range whatever entity tag it
carries, so a file changed between interruption and resume would be joined from its old start
and its new end. It also answers with a pre-compressed ``<name>.gz``/``.br`` sibling when the
client accepts that encoding, which is not the file the user asked for.
"""

from __future__ import annotations

import asyncio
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

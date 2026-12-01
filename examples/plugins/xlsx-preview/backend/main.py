from __future__ import annotations

import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from plugin_sdk import PluginServer
from xlsx_parser import MAX_PAGE_SIZE, XlsxWorkbook

DEFAULT_PAGE_SIZE = 100
SESSION_COUNTER = 0
server = PluginServer("xlsx-preview")


@dataclass
class XlsxSession:
    workbook: XlsxWorkbook
    directory: tempfile.TemporaryDirectory
    default_page_size: int

    def close(self) -> None:
        try:
            self.workbook.close()
        finally:
            self.directory.cleanup()


SESSIONS: dict[str, XlsxSession] = {}


def resolve_path(input_payload: dict[str, Any]) -> str:
    path = str(input_payload.get("path") or "").strip()
    if not path:
        raise RuntimeError("缺少 XLSX 路径")
    return path


def page_size_from(context: dict[str, Any]) -> int:
    config = ((context.get("plugin") or {}).get("config") or {})
    try:
        value = int(config.get("defaultPageSize", DEFAULT_PAGE_SIZE))
    except (TypeError, ValueError):
        value = DEFAULT_PAGE_SIZE
    return max(1, min(MAX_PAGE_SIZE, value))


def load_workbook(path: str) -> tuple[XlsxWorkbook, tempfile.TemporaryDirectory]:
    content = server.read_bytes(path, error_message="读取 XLSX 失败")
    directory = tempfile.TemporaryDirectory(prefix="xlsx-preview-")
    try:
        source = Path(directory.name) / "source.xlsx"
        source.write_bytes(content)
        del content
        return XlsxWorkbook.open(source, Path(directory.name) / "workbook.sqlite"), directory
    except BaseException:
        directory.cleanup()
        raise


def open_view(input_payload: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
    global SESSION_COUNTER
    path = resolve_path(input_payload)
    page_size = page_size_from(context)
    workbook, directory = load_workbook(path)
    session = XlsxSession(workbook, directory, page_size)
    try:
        initial_window = workbook.query_window(None, offset=0, limit=page_size)
        SESSION_COUNTER += 1
        session_id = (
            f"{((context.get('host') or {}).get('botAlias') or 'main')}"
            f"-xlsx-{SESSION_COUNTER}"
        )
        SESSIONS[session_id] = session
    except BaseException:
        session.close()
        raise
    return {
        "renderer": "table",
        "title": Path(path).name,
        "mode": "session",
        "sessionId": session_id,
        "summary": {
            "columns": initial_window["columns"],
            "totalRows": initial_window["totalRows"],
            "defaultPageSize": page_size,
            "actions": [],
            "sheets": workbook.sheet_summaries(),
            "activeSheetId": initial_window["sheetId"],
        },
        "initialWindow": initial_window,
    }


def render_view(input_payload: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
    opened = open_view(input_payload, context)
    try:
        return {
            "renderer": "table",
            "title": opened["title"],
            "payload": {
                "columns": opened["summary"]["columns"],
                "rows": opened["initialWindow"]["rows"],
                "actions": opened["summary"]["actions"],
            },
        }
    finally:
        dispose_view({"sessionId": opened["sessionId"]})


def get_view_window(params: dict[str, Any]) -> dict[str, Any]:
    session_id = str(params.get("sessionId") or "")
    session = SESSIONS.get(session_id)
    if session is None:
        raise KeyError(f"XLSX 预览会话不存在: {session_id}")
    return session.workbook.query_window(
        params.get("sheetId"),
        offset=int(params.get("offset") or 0),
        limit=int(params.get("limit") or session.default_page_size),
        query=str(params.get("query") or ""),
        sort=params.get("sort") if isinstance(params.get("sort"), dict) else None,
    )


def dispose_view(params: dict[str, Any]) -> dict[str, Any]:
    session = SESSIONS.pop(str(params.get("sessionId") or ""), None)
    if session is not None:
        session.close()
    return {"disposed": session is not None}


def shutdown() -> None:
    for session_id in list(SESSIONS):
        dispose_view({"sessionId": session_id})


def render_request(params: dict[str, Any]) -> dict[str, Any]:
    context = params.get("context") if isinstance(params.get("context"), dict) else {}
    return render_view(dict(params.get("input") or {}), context)


def open_request(params: dict[str, Any]) -> dict[str, Any]:
    context = params.get("context") if isinstance(params.get("context"), dict) else {}
    return open_view(dict(params.get("input") or {}), context)


server.register_handler("plugin.render_view", render_request)
server.register_handler("plugin.open_view", open_request)
server.register_handler("plugin.get_view_window", get_view_window)
server.register_handler("plugin.dispose_view", dispose_view)


def main() -> None:
    server.run(shutdown=shutdown)


if __name__ == "__main__":
    main()

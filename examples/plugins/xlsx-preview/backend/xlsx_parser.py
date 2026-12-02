from __future__ import annotations

import json
import math
import posixpath
import re
import sqlite3
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from zipfile import BadZipFile, ZipFile
from xml.etree import ElementTree as ET
from xml.parsers import expat

from xlsx_numfmt import BUILTIN_FORMATS, NumberFormat, compile_format, format_general

SS_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
DOC_REL_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PKG_REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
NS = {"x": SS_NS, "rel": PKG_REL_NS}
# expat reports namespaced names as "<namespace> <local name>".
WORKSHEET_NAME = f"{SS_NS} worksheet"
SHEET_DATA_NAME = f"{SS_NS} sheetData"
ROW_NAME = f"{SS_NS} row"
CELL_NAME = f"{SS_NS} c"
VALUE_NAME = f"{SS_NS} v"
INLINE_NAME = f"{SS_NS} is"
TEXT_NAME = f"{SS_NS} t"
SHARED_ITEM_NAME = f"{SS_NS} si"
PHONETIC_NAME = f"{SS_NS} rPh"
ESCAPED_CHAR_RE = re.compile(r"_x([0-9A-Fa-f]{4})_")
READ_CHUNK_BYTES = 256 * 1024
MAX_UNCOMPRESSED_BYTES = 256 * 1024 * 1024
MAX_COLUMNS = 512
MAX_PAGE_SIZE = 500
INSERT_BATCH_ROWS = 2000
ROW_COLUMN_ID = "__row"


def _normalize_target(target: str) -> str:
    cleaned = str(target or "").strip().replace("\\", "/")
    if not cleaned:
        return ""
    if cleaned.startswith("/"):
        return cleaned.lstrip("/")
    return posixpath.normpath(posixpath.join("xl", cleaned))


def column_letter(index: int) -> str:
    letters = ""
    while index > 0:
        index, remainder = divmod(index - 1, 26)
        letters = chr(ord("A") + remainder) + letters
    return letters


def _column_index(cell_ref: str) -> int:
    result = 0
    for char in cell_ref:
        code = ord(char) | 0x20  # Fold ASCII letters to lower case.
        if not 97 <= code <= 122:
            break
        result = result * 26 + code - 96
    return result


def _row_index(value: str, previous: int) -> int:
    text = str(value or "").strip()
    return int(text) if text.isdigit() and int(text) > 0 else previous + 1


def _xml(archive: ZipFile, name: str) -> ET.Element | None:
    try:
        return ET.fromstring(archive.read(name))
    except KeyError:
        return None


def _expat_parser(
    start: Any, end: Any, characters: Any,
) -> expat.XMLParserType:
    parser = expat.ParserCreate(namespace_separator=" ")
    parser.buffer_text = True
    parser.StartElementHandler = start
    parser.EndElementHandler = end
    parser.CharacterDataHandler = characters
    return parser


def _unescape(text: str) -> str:
    """Decode the _xHHHH_ escapes OOXML uses for control characters."""
    if "_x" not in text:
        return text
    return ESCAPED_CHAR_RE.sub(lambda match: chr(int(match.group(1), 16)), text)


def _shared_strings(archive: ZipFile) -> list[str]:
    try:
        source = archive.open("xl/sharedStrings.xml")
    except KeyError:
        return []
    values: list[str] = []
    depth = 0
    phonetic = 0
    parts: list[str] | None = None
    capture = False

    def start(name: str, _attrs: dict[str, str]) -> None:
        nonlocal depth, phonetic, parts, capture
        depth += 1
        if depth == 2 and name == SHARED_ITEM_NAME:
            parts = []
        elif name == PHONETIC_NAME:
            phonetic += 1
        elif parts is not None and name == TEXT_NAME and not phonetic:
            capture = True

    def end(name: str) -> None:
        nonlocal depth, phonetic, parts, capture
        if depth == 2 and parts is not None:
            values.append(_unescape("".join(parts)))
            parts = None
        elif name == PHONETIC_NAME:
            phonetic -= 1
        elif name == TEXT_NAME:
            capture = False
        depth -= 1

    def characters(data: str) -> None:
        if capture and parts is not None:
            parts.append(data)

    parser = _expat_parser(start, end, characters)
    with source:
        while chunk := source.read(READ_CHUNK_BYTES):
            parser.Parse(chunk, False)
        parser.Parse(b"", True)
    return values


def _workbook_info(archive: ZipFile) -> tuple[list[tuple[str, str]], bool]:
    workbook = _xml(archive, "xl/workbook.xml")
    rels = _xml(archive, "xl/_rels/workbook.xml.rels")
    if workbook is None or rels is None:
        raise RuntimeError("XLSX 缺少工作簿元数据")

    rel_map: dict[str, str] = {}
    for rel in rels.findall("rel:Relationship", NS):
        rel_id = str(rel.attrib.get("Id") or "").strip()
        target = _normalize_target(str(rel.attrib.get("Target") or ""))
        if rel_id and target:
            rel_map[rel_id] = target

    rel_attr = f"{{{DOC_REL_NS}}}id"
    sheets: list[tuple[str, str]] = []
    for sheet in workbook.findall("x:sheets/x:sheet", NS):
        name = str(sheet.attrib.get("name") or "").strip() or "Sheet"
        rel_id = str(sheet.attrib.get(rel_attr) or "").strip()
        target = rel_map.get(rel_id)
        if target:
            sheets.append((name, target))
    properties = workbook.find("x:workbookPr", NS)
    date1904 = properties is not None and str(properties.attrib.get("date1904") or "").lower() in ("1", "true")
    return sheets, date1904


def _number_formats(archive: ZipFile) -> list[NumberFormat | None]:
    """Number format per cell style (cellXfs index); None means General."""
    styles = _xml(archive, "xl/styles.xml")
    if styles is None:
        return []
    custom: dict[int, str] = {}
    for item in styles.findall("x:numFmts/x:numFmt", NS):
        try:
            custom[int(item.attrib.get("numFmtId") or "")] = str(item.attrib.get("formatCode") or "")
        except ValueError:
            continue
    formats: list[NumberFormat | None] = []
    for style in styles.findall("x:cellXfs/x:xf", NS):
        try:
            format_id = int(style.attrib.get("numFmtId") or 0)
        except ValueError:
            format_id = 0
        code = custom.get(format_id) or BUILTIN_FORMATS.get(format_id) or "General"
        try:
            formats.append(None if code.strip().lower() == "general" else compile_format(code))
        except Exception:  # An unreadable format code falls back to General.
            formats.append(None)
    return formats


RawCell = tuple[str, str, int]


def _iter_sheet_rows(
    archive: ZipFile, target: str, shared_strings: list[str],
) -> Iterator[tuple[int, dict[int, RawCell]]]:
    """Yield (Excel row number, {column: (cell type, text, style index)}) for rows with values."""
    try:
        source = archive.open(target)
    except KeyError:
        return

    completed: list[tuple[int, dict[int, RawCell]]] = []
    path: list[str] = []
    row_map: dict[int, RawCell] | None = None
    row_number = 0
    next_column = 1
    column = 0
    cell_type = ""
    cell_style = 0
    cell_parts: list[str] | None = None
    capture = False
    in_inline = False
    phonetic = 0

    def start(name: str, attrs: dict[str, str]) -> None:
        nonlocal row_map, row_number, next_column, column, cell_type, cell_style, cell_parts, capture, in_inline, phonetic
        path.append(name)
        depth = len(path)
        if cell_parts is not None:
            if depth == 5:
                in_inline = name == INLINE_NAME
                capture = name == VALUE_NAME
            elif in_inline and name == PHONETIC_NAME:
                phonetic += 1
            elif in_inline and name == TEXT_NAME and not phonetic:
                capture = True
        elif depth == 4 and row_map is not None and name == CELL_NAME:
            column = _column_index(attrs.get("r", "")) or next_column
            next_column = column + 1
            cell_type = attrs.get("t", "")
            style = attrs.get("s", "")
            cell_style = int(style) if style.isdigit() else 0
            cell_parts = []
        elif depth == 3 and name == ROW_NAME and path[0] == WORKSHEET_NAME and path[1] == SHEET_DATA_NAME:
            row_map = {}
            row_number = _row_index(attrs.get("r", ""), row_number)
            next_column = 1

    def end(name: str) -> None:
        nonlocal row_map, cell_parts, capture, in_inline, phonetic
        depth = len(path)
        path.pop()
        if cell_parts is None:
            if depth == 3 and row_map is not None:
                if row_map:
                    completed.append((row_number, row_map))
                row_map = None
            return
        if depth == 4:
            text = "".join(cell_parts).strip()
            cell_parts = None
            capture = in_inline = False
            phonetic = 0
            if cell_type == "s":
                index = int(text) if text.isdigit() else -1
                text = shared_strings[index] if 0 <= index < len(shared_strings) else ""
            elif cell_type == "b":
                text = "TRUE" if text == "1" else "FALSE"
            elif cell_type in ("inlineStr", "str"):
                text = _unescape(text)
            if text and row_map is not None:
                row_map[column] = (cell_type, text, cell_style)
        elif name == PHONETIC_NAME and phonetic:
            phonetic -= 1
        elif capture and (depth == 5 or name == TEXT_NAME):
            capture = False

    def characters(data: str) -> None:
        if capture and cell_parts is not None:
            cell_parts.append(data)

    parser = _expat_parser(start, end, characters)
    with source:
        while chunk := source.read(READ_CHUNK_BYTES):
            parser.Parse(chunk, False)
            yield from completed
            completed.clear()
        parser.Parse(b"", True)
        yield from completed


def _sqlite_sort_value(keys_json: str, column: int) -> float | str | None:
    keys = json.loads(keys_json)
    return keys[column] if column < len(keys) else None


@dataclass(frozen=True)
class SheetIndex:
    sheet_number: int
    columns: list[dict[str, Any]]
    total_rows: int
    total_columns: int


class XlsxWorkbook:
    """Index worksheets on demand into SQLite so any page can be read cheaply."""

    def __init__(self, archive: ZipFile, connection: sqlite3.Connection) -> None:
        self._archive: ZipFile | None = archive
        self.connection = connection
        self._shared_strings = _shared_strings(archive)
        self.sheets, self._date1904 = _workbook_info(archive)
        self._formats = _number_formats(archive)
        self._indexed: dict[int, SheetIndex] = {}
        connection.create_function("xlsx_sort_value", 2, _sqlite_sort_value, deterministic=True)

    @classmethod
    def open(cls, source_path: Path, database_path: Path) -> XlsxWorkbook:
        try:
            archive = ZipFile(source_path)
        except BadZipFile as exc:
            raise RuntimeError("XLSX 文件损坏或格式不支持") from exc
        connection: sqlite3.Connection | None = None
        try:
            if sum(item.file_size for item in archive.infolist()) > MAX_UNCOMPRESSED_BYTES:
                raise RuntimeError("XLSX 解压内容超过预览限制")
            connection = sqlite3.connect(database_path)
            connection.execute("PRAGMA temp_store=FILE")
            connection.execute("PRAGMA cache_size=-2048")
            connection.execute("PRAGMA journal_mode=OFF")
            connection.execute("PRAGMA synchronous=OFF")
            connection.execute(
                "CREATE TABLE rows (sheet INTEGER NOT NULL, row_no INTEGER NOT NULL, "
                "excel_row INTEGER NOT NULL, cells_json TEXT NOT NULL, keys_json TEXT NOT NULL, "
                "search_text TEXT NOT NULL, "
                "PRIMARY KEY (sheet, row_no))"
            )
            return cls(archive, connection)
        except BaseException as exc:
            if connection is not None:
                connection.close()
            archive.close()
            if isinstance(exc, BadZipFile):
                raise RuntimeError("XLSX 文件损坏或格式不支持") from exc
            if isinstance(exc, (ET.ParseError, expat.ExpatError)):
                raise RuntimeError("XLSX XML 解析失败") from exc
            raise

    @staticmethod
    def sheet_id(sheet_number: int) -> str:
        return f"sheet-{sheet_number + 1}"

    def sheet_summaries(self) -> list[dict[str, str]]:
        return [
            {"id": self.sheet_id(number), "title": name}
            for number, (name, _target) in enumerate(self.sheets)
        ]

    def resolve_sheet(self, sheet_id: Any) -> int:
        if sheet_id in (None, ""):
            return 0
        for number in range(len(self.sheets)):
            if self.sheet_id(number) == str(sheet_id):
                return number
        raise ValueError(f"工作表不存在: {sheet_id}")

    def _cell_value(self, cell_type: str, text: str, style: int) -> tuple[str, float | str]:
        """Return a cell's display text and its sort key (numbers sort by value, not by text)."""
        number_format = self._formats[style] if style < len(self._formats) else None
        if cell_type in ("", "n"):
            try:
                number = float(text)
            except ValueError:
                return text, text.lower()
            if math.isfinite(number):
                if number_format is None:
                    return format_general(number), number
                return number_format.format_number(number, self._date1904), number
            return text, text.lower()
        if number_format is not None and cell_type in ("s", "inlineStr", "str"):
            return number_format.format_text(text), text.lower()
        return text, text.lower()

    def _index_sheet(self, sheet_number: int) -> SheetIndex:
        cached = self._indexed.get(sheet_number)
        if cached is not None:
            return cached
        archive = self._archive
        if archive is None:
            raise RuntimeError("XLSX 工作簿已关闭")
        _name, target = self.sheets[sheet_number]
        total_rows = 0
        total_columns = 0
        batch: list[tuple[int, int, int, str, str, str]] = []
        insert = "INSERT INTO rows VALUES (?, ?, ?, ?, ?, ?)"
        try:
            with self.connection:
                for excel_row, row_map in _iter_sheet_rows(archive, target, self._shared_strings):
                    width = max(row_map)
                    total_columns = max(total_columns, width)
                    cells: list[str] = []
                    keys: list[float | str | None] = []
                    for column in range(1, min(width, MAX_COLUMNS) + 1):
                        raw = row_map.get(column)
                        shown, key = self._cell_value(*raw) if raw else ("", None)
                        cells.append(shown)
                        keys.append(key)
                    if not any(cells):
                        continue
                    total_rows += 1
                    batch.append((
                        sheet_number,
                        total_rows,
                        excel_row,
                        json.dumps(cells, ensure_ascii=False, separators=(",", ":")),
                        json.dumps(keys, ensure_ascii=False, separators=(",", ":")),
                        " ".join(cells).lower(),
                    ))
                    if len(batch) >= INSERT_BATCH_ROWS:
                        self.connection.executemany(insert, batch)
                        batch.clear()
                if batch:
                    self.connection.executemany(insert, batch)
        except (ET.ParseError, expat.ExpatError) as exc:
            raise RuntimeError("XLSX XML 解析失败") from exc
        except BadZipFile as exc:
            raise RuntimeError("XLSX 文件损坏或格式不支持") from exc

        columns: list[dict[str, Any]] = [
            {"id": ROW_COLUMN_ID, "title": "行", "align": "right", "sortable": True},
        ]
        for column in range(1, min(total_columns, MAX_COLUMNS) + 1):
            letter = column_letter(column)
            columns.append({"id": letter, "title": letter, "sortable": True})
        index = SheetIndex(sheet_number, columns, total_rows, total_columns)
        self._indexed[sheet_number] = index
        if len(self._indexed) == len(self.sheets):
            # Every sheet now lives in SQLite; release the archive and string table.
            self._shared_strings = []
            archive.close()
            self._archive = None
        return index

    def query_window(
        self,
        sheet_id: Any = None,
        *,
        offset: int = 0,
        limit: int = 100,
        query: str = "",
        sort: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        offset = max(0, int(offset or 0))
        limit = max(1, min(MAX_PAGE_SIZE, int(limit or 100)))
        if not self.sheets:
            return {
                "sheetId": None,
                "columns": [],
                "offset": offset,
                "limit": limit,
                "totalRows": 0,
                "rows": [],
                "appliedSort": None,
                "notice": "工作簿为空。",
            }
        sheet_number = self.resolve_sheet(sheet_id)
        sheet = self._index_sheet(sheet_number)
        keyword = str(query or "").strip().lower()
        where = "WHERE sheet = ?" + (" AND instr(search_text, ?) > 0" if keyword else "")
        params: list[Any] = [sheet_number, keyword] if keyword else [sheet_number]
        total = (
            self.connection.execute(f"SELECT count(*) FROM rows {where}", params).fetchone()[0]
            if keyword
            else sheet.total_rows
        )

        order = "row_no ASC"
        applied_sort: dict[str, str] | None = None
        column_id = str((sort or {}).get("columnId") or "")
        column_ids = [column["id"] for column in sheet.columns]
        if column_id in column_ids:
            direction = "DESC" if str((sort or {}).get("direction") or "").lower() == "desc" else "ASC"
            applied_sort = {"columnId": column_id, "direction": direction.lower()}
            if column_id == ROW_COLUMN_ID:
                order = f"excel_row {direction}"
            else:
                # Like Excel: numbers before text when ascending, blanks last either way.
                order = f"xlsx_sort_value(keys_json, ?) {direction} NULLS LAST, row_no ASC"
                params.append(column_ids.index(column_id) - 1)

        records = self.connection.execute(
            f"SELECT excel_row, cells_json FROM rows {where} ORDER BY {order} LIMIT ? OFFSET ?",
            [*params, limit, offset],
        )
        data_columns = sheet.columns[1:]
        rows = []
        for excel_row, cells_json in records:
            cells = json.loads(cells_json)
            values: dict[str, Any] = {ROW_COLUMN_ID: excel_row}
            for index, column in enumerate(data_columns):
                values[column["id"]] = cells[index] if index < len(cells) else ""
            rows.append({"id": f"row-{excel_row}", "cells": values})

        window: dict[str, Any] = {
            "sheetId": self.sheet_id(sheet_number),
            "columns": sheet.columns,
            "offset": offset,
            "limit": limit,
            "totalRows": total,
            "rows": rows,
            "appliedSort": applied_sort,
        }
        if sheet.total_rows == 0:
            window["notice"] = "工作表为空。"
        elif sheet.total_columns > MAX_COLUMNS:
            window["notice"] = (
                f"仅显示前 {MAX_COLUMNS} 列，另有 {sheet.total_columns - MAX_COLUMNS} 列未显示。"
            )
        return window

    def close(self) -> None:
        try:
            self.connection.close()
        finally:
            if self._archive is not None:
                self._archive.close()
                self._archive = None

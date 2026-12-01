from pathlib import Path
from xml.sax.saxutils import escape
from zipfile import ZipFile

import pytest

from bot.plugins.service import PluginService

PLUGIN = Path(__file__).resolve().parents[1] / "examples/plugins/xlsx-preview"
SS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


def sheet_xml(rows: dict[int, dict[str, str]]) -> str:
    body = "".join(
        f'<row r="{number}">'
        + "".join(
            f'<c r="{column}{number}"><v>{value}</v></c>' if value.lstrip("-").isdigit()
            else f'<c r="{column}{number}" t="inlineStr"><is><t>{escape(value)}</t></is></c>'
            for column, value in cells.items()
        )
        + "</row>"
        for number, cells in rows.items()
    )
    return f'<worksheet xmlns="{SS}"><sheetData>{body}</sheetData></worksheet>'


def write_xlsx(path: Path, sheets: dict[str, dict[int, dict[str, str]]]) -> None:
    with ZipFile(path, "w") as archive:
        archive.writestr("xl/workbook.xml", (
            f'<workbook xmlns="{SS}" xmlns:r="{REL}"><sheets>'
            + "".join(f'<sheet name="{name}" sheetId="{i}" r:id="rId{i}"/>' for i, name in enumerate(sheets, 1))
            + "</sheets></workbook>"
        ))
        archive.writestr("xl/_rels/workbook.xml.rels", (
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            + "".join(
                f'<Relationship Id="rId{i}" Target="worksheets/sheet{i}.xml" Type="{REL}/worksheet"/>'
                for i in range(1, len(sheets) + 1)
            )
            + "</Relationships>"
        ))
        for i, rows in enumerate(sheets.values(), 1):
            archive.writestr(f"xl/worksheets/sheet{i}.xml", sheet_xml(rows))


@pytest.mark.asyncio
async def test_workbook_pages_through_every_row_of_each_sheet(tmp_path):
    data = {1: {"A": "name", "B": "score"}}
    data.update({n: {"A": f"item-{n}", "B": str(n * 7 % 101)} for n in range(2, 252)})
    data[300] = {"N": "far"}  # A sparse row after a gap keeps its Excel row number.
    write_xlsx(tmp_path / "book.xlsx", {"Data": data, "Notes": {2: {"C": "only note"}}})
    service = PluginService(tmp_path, tmp_path / "plugins", PLUGIN.parent, workspace_root_for=lambda _alias: tmp_path)
    await service.install_plugin(PLUGIN.name)

    async def window(session_id, **request):
        return await service.get_view_window(bot_alias="main", plugin_id=PLUGIN.name, session_id=session_id,
                                             request_payload=request, audit_context={})

    try:
        target = service.resolve_file_target(str(tmp_path / "book.xlsx"))
        opened = await service.open_view(bot_alias="main", plugin_id=target["pluginId"], view_id=target["viewId"],
                                         input_payload=target["input"], audit_context={})
        session = opened["sessionId"]
        summary, first = opened["summary"], opened["initialWindow"]
        assert opened["renderer"] == "table" and opened["mode"] == "session"
        assert [sheet["title"] for sheet in summary["sheets"]] == ["Data", "Notes"]
        assert summary["activeSheetId"] == first["sheetId"] == summary["sheets"][0]["id"]
        assert summary["totalRows"] == 252 and len(first["rows"]) == summary["defaultPageSize"] == 100
        assert [column["title"] for column in first["columns"]][:3] == ["行", "A", "B"]
        assert len(first["columns"]) == 1 + 14  # Row number plus A..N.

        (tmp_path / "book.xlsx").unlink()  # Later pages come from the session's private copy.
        last = await window(session, sheetId=first["sheetId"], offset=200, limit=100)
        assert len(last["rows"]) == 52
        assert last["rows"][-1]["cells"]["__row"] == 300 and last["rows"][-1]["cells"]["N"] == "far"

        found = await window(session, sheetId=first["sheetId"], query="ITEM-25", limit=100)
        assert found["totalRows"] == 3  # item-25, item-250, item-251

        ranked = await window(session, sheetId=first["sheetId"], limit=3, sort={"columnId": "B", "direction": "desc"})
        # Numeric, not lexicographic; like Excel, a descending sort lists text first.
        assert [row["cells"]["B"] for row in ranked["rows"]] == ["score", "100", "100"]
        assert ranked["appliedSort"] == {"columnId": "B", "direction": "desc"}

        notes = await window(session, sheetId=summary["sheets"][1]["id"], limit=100)
        assert [column["id"] for column in notes["columns"]] == ["__row", "A", "B", "C"]
        assert notes["rows"] == [{"id": "row-2", "cells": {"__row": 2, "A": "", "B": "", "C": "only note"}}]

        with pytest.raises(RuntimeError, match="工作表不存在"):
            await window(session, sheetId="sheet-9")
    finally:
        await service.shutdown()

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


def write_xlsx(
    path: Path, sheets: dict[str, dict[int, dict[str, str]] | str], parts: dict[str, str] | None = None,
    workbook_properties: str = "",
) -> None:
    """Sheets are row dictionaries or raw worksheet XML; parts adds files such as xl/styles.xml."""
    with ZipFile(path, "w") as archive:
        archive.writestr("xl/workbook.xml", (
            f'<workbook xmlns="{SS}" xmlns:r="{REL}">{workbook_properties}<sheets>'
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
            archive.writestr(f"xl/worksheets/sheet{i}.xml", rows if isinstance(rows, str) else sheet_xml(rows))
        for name, content in (parts or {}).items():
            archive.writestr(name, content)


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


@pytest.mark.parametrize(("code", "value", "shown"), [
    ("General", 0.1 + 0.2, "0.3"),
    ("General", 1e20, "1E+20"),
    ("0.00", 2.675, "2.68"),
    ("#,##0.00", -1234567.891, "-1,234,567.89"),
    ("#.00", 0.5, ".50"),
    ("0.00%", 0.12345, "12.35%"),
    ("0.00E+00", 9.999, "1.00E+01"),
    ("# ?/?", 1.5, "1 1/2"),
    ('"¥"#,##0.00;"¥"\\-#,##0.00', -1234.5, "¥-1,234.50"),
    ("[$€-407]#,##0", 1000, "€1,000"),
    ("#,##0;[Red](#,##0)", -5, "(5)"),
    ("0;-0;;@", 0, ""),
    ('0.0,,"M"', 12345678, "12.3M"),
    ("000-0000", 5551234, "555-1234"),
    ('[>=1000]#,##0,"K";0', 12345, "12K"),
    ("yyyy/m/d h:mm", 45000.75, "2023/3/15 18:00"),
    ("dddd, mmmm d", 45000, "Wednesday, March 15"),
    ('[$-804]yyyy"年"m"月"d"日" aaaa', 45000, "2023年3月15日 星期三"),
    ("h:mm AM/PM", 0.75, "6:00 PM"),
    ("[h]:mm:ss", 1.5, "36:00:00"),
    ("hh:mm:ss.000", 0.5 + 0.1234 / 86400, "12:00:00.123"),
    ("yyyy-mm-dd", 60, "1900-02-29"),  # Excel's phantom leap day
    ("yyyy-mm-dd", -1, "########"),
])
def test_number_formats_render_like_excel(monkeypatch, code, value, shown):
    monkeypatch.syspath_prepend(str(PLUGIN / "backend"))
    from xlsx_numfmt import compile_format

    assert compile_format(code).format_number(float(value)) == shown


@pytest.mark.asyncio
async def test_cells_show_their_number_formats_and_sort_by_value(tmp_path):
    styles = (
        f'<styleSheet xmlns="{SS}"><numFmts count="1"><numFmt numFmtId="164" formatCode="&quot;¥&quot;#,##0.00"/>'
        '</numFmts><cellXfs count="4"><xf numFmtId="0"/><xf numFmtId="14"/><xf numFmtId="10"/><xf numFmtId="164"/>'
        '</cellXfs></styleSheet>'
    )
    shared = (
        f'<sst xmlns="{SS}"><si><t>漢字</t><rPh sb="0" eb="2"><t>かんじ</t></rPh></si>'
        '<si><t>line_x000D_break</t></si></sst>'
    )
    # 1904 system: serial 0 is 1904-01-01, so 7000 is 1923-03-02 and 400 is 1905-02-04.
    sheet = (
        f'<worksheet xmlns="{SS}"><sheetData>'
        '<row r="1"><c r="A1" s="1"><v>7000</v></c><c r="B1" s="2"><v>0.125</v></c>'
        '<c r="C1" s="3"><v>1234.5</v></c><c r="D1" t="s"><v>0</v></c></row>'
        '<row r="2"><c r="A2" s="1"><v>400</v></c><c r="B2" s="2"><v>1</v></c>'
        '<c r="C2" s="3"><v>-2</v></c><c r="D2" t="s"><v>1</v></c></row>'
        '</sheetData></worksheet>'
    )
    write_xlsx(tmp_path / "styled.xlsx", {"Styled": sheet},
               {"xl/styles.xml": styles, "xl/sharedStrings.xml": shared}, '<workbookPr date1904="1"/>')
    service = PluginService(tmp_path, tmp_path / "plugins", PLUGIN.parent, workspace_root_for=lambda _alias: tmp_path)
    await service.install_plugin(PLUGIN.name)
    try:
        opened = await service.open_view(bot_alias="main", plugin_id=PLUGIN.name, view_id="document",
                                         input_payload={"path": "styled.xlsx"}, audit_context={})
        cells = [row["cells"] for row in opened["initialWindow"]["rows"]]
        assert [(c["A"], c["B"], c["C"], c["D"]) for c in cells] == [
            ("1923/3/2", "12.50%", "¥1,234.50", "漢字"),
            ("1905/2/4", "100.00%", "-¥2.00", "line\rbreak"),
        ]
        by_date = await service.get_view_window(
            bot_alias="main", plugin_id=PLUGIN.name, session_id=opened["sessionId"],
            request_payload={"sort": {"columnId": "A", "direction": "asc"}}, audit_context={})
        assert [row["cells"]["A"] for row in by_date["rows"]] == ["1905/2/4", "1923/3/2"]
    finally:
        await service.shutdown()

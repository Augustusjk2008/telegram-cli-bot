from __future__ import annotations

import datetime as _dt
import re
import zipfile
from dataclasses import replace
from pathlib import Path
from xml.sax.saxutils import escape

from .label_placement import label_box, label_size, place_label
from .models import FlowEdge, FlowchartIR, LayoutEdge, LayoutResult
from .outline_fit import fit_route
from .shape_geometry import fmt as _num
from .shape_geometry import geometry_xml, outline
from .structure import child_groups, ungrouped_nodes

# The namespace Visio 2013+ reads and writes. The published full schema ([MS-VSDX] and the
# "Schema map" page) still names http://schemas.microsoft.com/office/visio/2011/1/core, a
# pre-release namespace that Visio reports as a corrupt file.
CORE_NS = "http://schemas.microsoft.com/office/visio/2012/main"
REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
OFFICE_REL_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
DEFAULT_FONT = "Microsoft YaHei"
DEFAULT_TEXT_COLOR = "#111827"
DEFAULT_FILL = "#ffffff"
DEFAULT_STROKE = "#333333"
GROUP_FILL = "#f8fafc"
GROUP_STROKE = "#94a3b8"
GROUP_TEXT_COLOR = "#475569"
PAGE_MARGIN = 0.5
MIN_PAGE_SIZE = (4.0, 3.0)
LINE_WEIGHT = 0.0125
THICK_LINE_WEIGHT = 0.025
# Visio arrowhead indexes (Format Line > Arrows): filled triangle, filled dot, and
# the crossed slash, which is the closest built-in head to Mermaid's `x`.
VISIO_ARROWS = {"none": 0, "arrow": 4, "circle": 10, "cross": 23}
# Visio connection parts: the begin/end of a 1-D shape, and dynamic glue to a whole shape.
VIS_BEGIN, VIS_END, VIS_WHOLE_SHAPE = 9, 12, 3
LENGTH_UNITS = {"px": 1 / 96, "pt": 1 / 72, "in": 1.0, "cm": 1 / 2.54, "mm": 1 / 25.4}
NAMED_COLORS = {
    "black": "#000000", "white": "#ffffff", "red": "#ff0000", "green": "#008000", "blue": "#0000ff",
    "yellow": "#ffff00", "orange": "#ffa500", "purple": "#800080", "pink": "#ffc0cb", "gray": "#808080",
    "grey": "#808080", "lightgray": "#d3d3d3", "lightgrey": "#d3d3d3", "darkgray": "#a9a9a9",
    "darkgrey": "#a9a9a9", "silver": "#c0c0c0", "brown": "#a52a2a", "cyan": "#00ffff", "aqua": "#00ffff",
    "magenta": "#ff00ff", "fuchsia": "#ff00ff", "lime": "#00ff00", "maroon": "#800000", "navy": "#000080",
    "olive": "#808000", "teal": "#008080", "gold": "#ffd700", "lightblue": "#add8e6", "lightgreen": "#90ee90",
    "lightyellow": "#ffffe0", "darkblue": "#00008b", "darkgreen": "#006400", "darkred": "#8b0000",
    "coral": "#ff7f50", "salmon": "#fa8072", "tomato": "#ff6347", "violet": "#ee82ee", "indigo": "#4b0082",
    "beige": "#f5f5dc", "khaki": "#f0e68c", "lavender": "#e6e6fa", "skyblue": "#87ceeb", "steelblue": "#4682b4",
    "royalblue": "#4169e1", "crimson": "#dc143c", "chocolate": "#d2691e", "tan": "#d2b48c",
    "turquoise": "#40e0d0", "whitesmoke": "#f5f5f5", "aliceblue": "#f0f8ff", "honeydew": "#f0fff0",
    "ivory": "#fffff0", "mintcream": "#f5fffa", "linen": "#faf0e6", "slategray": "#708090",
    "slategrey": "#708090", "dimgray": "#696969", "dimgrey": "#696969", "darkorange": "#ff8c00",
}
SUPPORTED_STYLE_KEYS = {"fill", "stroke", "color", "stroke-width", "stroke-dasharray", "font-weight", "font-size"}
INVISIBLE_VALUES = {"none", "transparent"}

Placement = tuple[tuple[float, float], tuple[float, float]]


def write_vsdx(ir: FlowchartIR, layout: LayoutResult, output_path: Path) -> list[str]:
    """Write the drawing and return warnings about anything that could not be represented."""
    page = _PageWriter(ir, layout)
    page_xml = page.page_xml()
    page_width, page_height = page.page_size
    with zipfile.ZipFile(output_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", _content_types())
        archive.writestr("_rels/.rels", _root_rels())
        archive.writestr("docProps/core.xml", _core_props())
        archive.writestr("docProps/app.xml", _app_props())
        archive.writestr("visio/document.xml", _document_xml())
        archive.writestr("visio/_rels/document.xml.rels", _document_rels())
        archive.writestr("visio/pages/pages.xml", _pages_xml(page_width, page_height))
        archive.writestr("visio/pages/_rels/pages.xml.rels", _pages_rels())
        archive.writestr("visio/pages/page1.xml", page_xml)
    return page.warnings


def edge_label_positions(ir: FlowchartIR, layout: LayoutResult) -> dict[str, Placement]:
    """Centre and size of each drawn edge label, placed beside its own route."""
    visible = [edge for edge in ir.edges if edge.kind != "invisible" and edge.id in layout.edges]
    routes = [layout.edges[edge.id].points for edge in visible]
    occupied = [label_box((node.x, node.y), (node.width, node.height)) for node in layout.nodes.values()]
    positions: dict[str, Placement] = {}
    for edge in visible:
        if not edge.label:
            continue
        size = label_size(edge.label)
        center = place_label(layout.edges[edge.id].points, size, routes, occupied)
        occupied.append(label_box(center, size))
        positions[edge.id] = (center, size)
    return positions


class _PageWriter:
    """Builds page1.xml: subgraphs as Visio groups holding their members, and each
    edge as a dynamic connector glued to the shapes it joins, so moving a shape or
    a subgraph in Visio keeps its connections."""

    def __init__(self, ir: FlowchartIR, layout: LayoutResult) -> None:
        self.ir = ir
        self.children = child_groups(ir)
        self.sheet_ids: dict[str, int] = {}
        self.next_id = 1
        self.warnings: list[str] = []
        missing = [group_id for group_id in ir.groups if group_id not in layout.groups]
        missing += [node_id for node_id in ir.nodes if node_id not in layout.nodes]
        missing += [edge.id for edge in ir.edges if edge.id not in layout.edges]
        if missing:
            raise ValueError(f"布局缺少元素: {', '.join(missing)}")
        layout = replace(layout, edges={edge.id: self._fitted(edge, layout) for edge in ir.edges})
        labels = edge_label_positions(ir, layout)
        # Centre the drawing on a page with a margin; layouts start at their own origin.
        extents = [label_box((node.x, node.y), (node.width, node.height)) for node in layout.nodes.values()]
        extents += [(group.min_x, group.min_y, group.max_x, group.max_y) for group in layout.groups.values()]
        extents += [(x, y, x, y) for edge in layout.edges.values() for x, y in edge.points]
        extents += [label_box(center, size) for center, size in labels.values()]
        min_x, min_y = min(box[0] for box in extents), min(box[1] for box in extents)
        content = (max(box[2] for box in extents) - min_x, max(box[3] for box in extents) - min_y)
        self.page_size = tuple(max(minimum, extent + 2 * PAGE_MARGIN) for minimum, extent in zip(MIN_PAGE_SIZE, content))
        dx = (self.page_size[0] - content[0]) / 2 - min_x
        dy = (self.page_size[1] - content[1]) / 2 - min_y
        self.layout = _translate(layout, dx, dy)
        self.labels = {edge_id: ((x + dx, y + dy), size) for edge_id, ((x, y), size) in labels.items()}

    def _fitted(self, edge: FlowEdge, layout: LayoutResult) -> LayoutEdge:
        """The route with both ends moved onto the outlines that are drawn."""

        def drawn_outline(endpoint: str) -> list[tuple[float, float]]:
            if endpoint in layout.groups:
                frame = layout.groups[endpoint]
                return [(frame.min_x, frame.min_y), (frame.max_x, frame.min_y), (frame.max_x, frame.max_y), (frame.min_x, frame.max_y)]
            box = layout.nodes[endpoint]
            left, bottom = box.x - box.width / 2, box.y - box.height / 2
            return [(left + x, bottom + y) for x, y in outline(self.ir.nodes[endpoint].kind, box.width, box.height)]

        route = layout.edges[edge.id]
        return replace(route, points=fit_route(route.points, drawn_outline(edge.source), drawn_outline(edge.target)))

    def _take_id(self) -> int:
        shape_id = self.next_id
        self.next_id += 1
        return shape_id

    def page_xml(self) -> str:
        shapes = [self._group_xml(group_id, (0.0, 0.0), "    ") for group_id in self.children.get("", [])]
        shapes += [self._node_xml(node_id, (0.0, 0.0), "    ") for node_id in ungrouped_nodes(self.ir)]
        labels = self.labels
        connects: list[str] = []
        for edge in self.ir.edges:
            if edge.kind == "invisible":
                continue
            shape_id = self._take_id()
            begin, end = self.sheet_ids[edge.source], self.sheet_ids[edge.target]
            shapes.append(self._connector_xml(shape_id, edge, self.layout.edges[edge.id], begin, end, labels.get(edge.id)))
            connects.append(
                f'    <Connect FromSheet="{shape_id}" FromCell="BeginX" FromPart="{VIS_BEGIN}" '
                f'ToSheet="{begin}" ToCell="PinX" ToPart="{VIS_WHOLE_SHAPE}"/>'
            )
            connects.append(
                f'    <Connect FromSheet="{shape_id}" FromCell="EndX" FromPart="{VIS_END}" '
                f'ToSheet="{end}" ToCell="PinX" ToPart="{VIS_WHOLE_SHAPE}"/>'
            )
        connects_xml = "  <Connects>\n" + "\n".join(connects) + "\n  </Connects>\n" if connects else ""
        return (
            '<?xml version="1.0" encoding="utf-8"?>\n'
            f'<PageContents xmlns="{CORE_NS}" xmlns:r="{OFFICE_REL_NS}" xml:space="preserve">\n'
            "  <Shapes>\n"
            + "\n".join(shapes)
            + "\n  </Shapes>\n"
            + connects_xml
            + "</PageContents>\n"
        )

    def _group_xml(self, group_id: str, origin: tuple[float, float], indent: str) -> str:
        """A group in its parent's coordinates; members use the group's lower-left as origin."""
        group = self.ir.groups[group_id]
        frame = self.layout.groups[group_id]
        width, height = frame.max_x - frame.min_x, frame.max_y - frame.min_y
        group_sheet = self._take_id()
        self.sheet_ids[group_id] = group_sheet
        inner_origin = (frame.min_x, frame.min_y)
        inner = indent + "    "
        owner = f"subgraph {group_id}"
        style = self._style_cells(group.style, owner, fill=GROUP_FILL, stroke=GROUP_STROKE)
        text_color = self._text_color(group.style, owner, GROUP_TEXT_COLOR)
        frame_xml = (
            f'{inner}<Shape ID="{self._take_id()}" Type="Shape" LineStyle="0" FillStyle="0" TextStyle="0">\n'
            + _xform_cells(width / 2, height / 2, width, height, inner + "  ")
            + f'{inner}  <Cell N="VerticalAlign" V="0"/>\n'
            + "".join(f"{inner}  {cell}\n" for cell in style.values())
            + _character_xml(text_color, self._font_cells(group.style, owner)) + "\n"
            + _paragraph_xml() + "\n"
            + geometry_xml("process", width, height) + "\n"
            + f"{inner}  {_text_xml(group.label)}\n"
            + f"{inner}</Shape>"
        )
        members = [frame_xml]
        members += [self._group_xml(child_id, inner_origin, inner) for child_id in self.children.get(group_id, [])]
        members += [self._node_xml(node_id, inner_origin, inner) for node_id in group.node_ids]
        return (
            f'{indent}<Shape ID="{group_sheet}" Type="Group" LineStyle="0" FillStyle="0" TextStyle="0">\n'
            + _xform_cells(frame.min_x + width / 2 - origin[0], frame.min_y + height / 2 - origin[1], width, height, indent + "  ")
            + f"{indent}  <Shapes>\n"
            + "\n".join(members)
            + f"\n{indent}  </Shapes>\n"
            + f"{indent}</Shape>"
        )

    def _node_xml(self, node_id: str, origin: tuple[float, float], indent: str) -> str:
        node = self.ir.nodes[node_id]
        box = self.layout.nodes[node_id]
        shape_id = self._take_id()
        self.sheet_ids[node_id] = shape_id
        owner = f"节点 {node_id}"
        style = self._style_cells(node.style, owner, fill=DEFAULT_FILL, stroke=DEFAULT_STROKE)
        return (
            f'{indent}<Shape ID="{shape_id}" Type="Shape" LineStyle="0" FillStyle="0" TextStyle="0">\n'
            + _xform_cells(box.x - origin[0], box.y - origin[1], box.width, box.height, indent + "  ")
            + "".join(f"{indent}  {cell}\n" for cell in style.values())
            + _character_xml(self._text_color(node.style, owner, DEFAULT_TEXT_COLOR), self._font_cells(node.style, owner)) + "\n"
            + _paragraph_xml() + "\n"
            + geometry_xml(node.kind, box.width, box.height) + "\n"
            + f"{indent}  {_text_xml(node.label)}\n"
            + f"{indent}</Shape>"
        )

    def _connector_xml(
        self, shape_id: int, edge: FlowEdge, route: LayoutEdge, begin: int, end: int, label: Placement | None
    ) -> str:
        # Laid out like Visio's own Dynamic connector: Width/Height are the signed
        # End-Begin offsets and the geometry is relative to the begin point.
        points = route.points if len(route.points) >= 2 else [route.points[0], route.points[0]]
        (bx, by), (ex, ey) = points[0], points[-1]
        width, height = ex - bx, ey - by
        owner = f"连线 {edge.id}"
        line_weight = THICK_LINE_WEIGHT if edge.kind == "thick" else LINE_WEIGHT
        cells = [
            f'<Cell N="PinX" V="{_num((bx + ex) / 2)}" F="GUARD((BeginX+EndX)/2)"/>',
            f'<Cell N="PinY" V="{_num((by + ey) / 2)}" F="GUARD((BeginY+EndY)/2)"/>',
            f'<Cell N="Width" V="{_num(width)}" F="GUARD(EndX-BeginX)"/>',
            f'<Cell N="Height" V="{_num(height)}" F="GUARD(EndY-BeginY)"/>',
            f'<Cell N="LocPinX" V="{_num(width / 2)}" F="GUARD(Width*0.5)"/>',
            f'<Cell N="LocPinY" V="{_num(height / 2)}" F="GUARD(Height*0.5)"/>',
            f'<Cell N="BeginX" V="{_num(bx)}" F="_WALKGLUE(BegTrigger,EndTrigger,WalkPreference)"/>',
            f'<Cell N="BeginY" V="{_num(by)}" F="_WALKGLUE(BegTrigger,EndTrigger,WalkPreference)"/>',
            f'<Cell N="EndX" V="{_num(ex)}" F="_WALKGLUE(EndTrigger,BegTrigger,WalkPreference)"/>',
            f'<Cell N="EndY" V="{_num(ey)}" F="_WALKGLUE(EndTrigger,BegTrigger,WalkPreference)"/>',
            f'<Cell N="BegTrigger" V="2" F="_XFTRIGGER(Sheet.{begin}!EventXFMod)"/>',
            f'<Cell N="EndTrigger" V="2" F="_XFTRIGGER(Sheet.{end}!EventXFMod)"/>',
            '<Cell N="ObjType" V="2"/>',
            '<Cell N="GlueType" V="2"/>',
            '<Cell N="ShapeRouteStyle" V="1"/>',
            '<Cell N="ConLineRouteExt" V="1"/>',
            '<Cell N="NoAlignBox" V="1"/>',
            f'<Cell N="BeginArrow" V="{VISIO_ARROWS.get(edge.arrow_start, 0)}"/>',
            f'<Cell N="EndArrow" V="{VISIO_ARROWS.get(edge.arrow_end, 4)}"/>',
        ]
        line = {
            "LineWeight": f'<Cell N="LineWeight" V="{_num(line_weight)}"/>',
            "LinePattern": f'<Cell N="LinePattern" V="{2 if edge.kind == "dotted" else 1}"/>',
        }
        line.update(self._style_cells(edge.style, owner, fill=None, stroke=DEFAULT_STROKE))
        cells += line.values()
        sections = []
        if label is not None:
            (lx, ly), (text_width, text_height) = label
            tx, ty = lx - bx, ly - by
            cells += [
                f'<Cell N="TxtPinX" V="{_num(tx)}" F="SETATREF(Controls.TextPosition)"/>',
                f'<Cell N="TxtPinY" V="{_num(ty)}" F="SETATREF(Controls.TextPosition.Y)"/>',
                f'<Cell N="TxtWidth" V="{_num(text_width)}"/>',
                f'<Cell N="TxtHeight" V="{_num(text_height)}"/>',
                f'<Cell N="TxtLocPinX" V="{_num(text_width / 2)}" F="TxtWidth*0.5"/>',
                f'<Cell N="TxtLocPinY" V="{_num(text_height / 2)}" F="TxtHeight*0.5"/>',
            ]
            sections.append(
                '      <Section N="Control">\n'
                '        <Row N="TextPosition">\n'
                f'          <Cell N="X" V="{_num(tx)}"/>\n'
                f'          <Cell N="Y" V="{_num(ty)}"/>\n'
                f'          <Cell N="XDyn" V="{_num(tx)}" F="Controls.TextPosition"/>\n'
                f'          <Cell N="YDyn" V="{_num(ty)}" F="Controls.TextPosition.Y"/>\n'
                '          <Cell N="XCon" V="0"/>\n'
                '          <Cell N="YCon" V="0"/>\n'
                '          <Cell N="CanGlue" V="0"/>\n'
                '          <Cell N="Prompt" V="Reposition Text"/>\n'
                "        </Row>\n"
                "      </Section>"
            )
        rows = ['        <Row T="MoveTo" IX="1"><Cell N="X" V="0"/><Cell N="Y" V="0"/></Row>']
        for index, (x, y) in enumerate(points[1:-1], start=2):
            rows.append(f'        <Row T="LineTo" IX="{index}"><Cell N="X" V="{_num(x - bx)}"/><Cell N="Y" V="{_num(y - by)}"/></Row>')
        rows.append(
            f'        <Row T="LineTo" IX="{len(points)}"><Cell N="X" V="{_num(width)}" F="Width"/>'
            f'<Cell N="Y" V="{_num(height)}" F="Height"/></Row>'
        )
        sections.append(
            '      <Section N="Geometry" IX="0">\n'
            '        <Cell N="NoFill" V="1"/>\n'
            '        <Cell N="NoLine" V="0"/>\n'
            '        <Cell N="NoShow" V="0"/>\n'
            + "\n".join(rows)
            + "\n      </Section>"
        )
        text_color = self._text_color(edge.style, owner, DEFAULT_TEXT_COLOR)
        return (
            f'    <Shape ID="{shape_id}" NameU="Dynamic connector.{shape_id}" Name="Dynamic connector.{shape_id}" '
            'Type="Shape" LineStyle="0" FillStyle="0" TextStyle="0">\n'
            + "".join(f"      {cell}\n" for cell in cells)
            + _character_xml(text_color, self._font_cells(edge.style, owner)) + "\n"
            + _paragraph_xml() + "\n"
            + "\n".join(sections) + "\n"
            + (f"      {_text_xml(edge.label)}\n" if label is not None else "")
            + "    </Shape>"
        )

    def _style_cells(self, style: dict[str, str], owner: str, *, fill: str | None, stroke: str) -> dict[str, str]:
        """Fill and line cells by cell name, from Mermaid style properties over the defaults."""
        for key in style:
            if key not in SUPPORTED_STYLE_KEYS:
                self.warnings.append(f"{owner}: 样式 {key} 未导出")
        cells: dict[str, str] = {}
        if fill is not None:
            fill_value = style.get("fill", fill)
            if fill_value.strip().lower() in INVISIBLE_VALUES:
                cells["FillPattern"] = '<Cell N="FillPattern" V="0"/>'
            else:
                cells["FillForegnd"] = _color_cell("FillForegnd", self._color(fill_value, owner, fill))
        stroke_value = style.get("stroke", stroke)
        if stroke_value.strip().lower() in INVISIBLE_VALUES:
            cells["LinePattern"] = '<Cell N="LinePattern" V="0"/>'
        else:
            cells["LineColor"] = _color_cell("LineColor", self._color(stroke_value, owner, stroke))
            if re.search(r"[1-9]", style.get("stroke-dasharray", "")):
                cells["LinePattern"] = '<Cell N="LinePattern" V="2"/>'
        if "stroke-width" in style:
            weight = self._length(style["stroke-width"], owner)
            if weight is not None:
                cells["LineWeight"] = f'<Cell N="LineWeight" V="{_num(weight)}"/>'
        return cells

    def _text_color(self, style: dict[str, str], owner: str, default: str) -> str:
        return self._color(style["color"], owner, default) if "color" in style else default

    def _font_cells(self, style: dict[str, str], owner: str) -> list[str]:
        cells = []
        weight = style.get("font-weight", "").strip().lower()
        if weight == "bold" or (weight.isdigit() and int(weight) >= 600):
            cells.append('<Cell N="Style" V="1"/>')
        if "font-size" in style:
            size = self._length(style["font-size"], owner)
            if size is not None:
                cells.append(f'<Cell N="Size" V="{_num(size)}"/>')
        return cells

    def _color(self, value: str, owner: str, default: str) -> str:
        color = _parse_color(value)
        if color is None:
            self.warnings.append(f"{owner}: 无法识别的颜色 {value!r}，已使用默认颜色")
            return default
        return color

    def _length(self, value: str, owner: str) -> float | None:
        match = re.fullmatch(r"\s*([0-9]*\.?[0-9]+)\s*([a-z]*)\s*", value.lower())
        if match is None or match.group(2) not in {"", *LENGTH_UNITS}:
            self.warnings.append(f"{owner}: 无法识别的长度 {value!r}")
            return None
        return float(match.group(1)) * LENGTH_UNITS.get(match.group(2) or "px", 1 / 96)


def _translate(layout: LayoutResult, dx: float, dy: float) -> LayoutResult:
    return replace(
        layout,
        nodes={key: replace(node, x=node.x + dx, y=node.y + dy) for key, node in layout.nodes.items()},
        edges={key: replace(edge, points=[(x + dx, y + dy) for x, y in edge.points]) for key, edge in layout.edges.items()},
        groups={
            key: replace(group, min_x=group.min_x + dx, min_y=group.min_y + dy, max_x=group.max_x + dx, max_y=group.max_y + dy)
            for key, group in layout.groups.items()
        },
    )


def _xform_cells(pin_x: float, pin_y: float, width: float, height: float, indent: str) -> str:
    return (
        f'{indent}<Cell N="PinX" V="{_num(pin_x)}"/>\n'
        f'{indent}<Cell N="PinY" V="{_num(pin_y)}"/>\n'
        f'{indent}<Cell N="Width" V="{_num(width)}"/>\n'
        f'{indent}<Cell N="Height" V="{_num(height)}"/>\n'
        f'{indent}<Cell N="LocPinX" V="{_num(width / 2)}" F="Width*0.5"/>\n'
        f'{indent}<Cell N="LocPinY" V="{_num(height / 2)}" F="Height*0.5"/>\n'
    )


def _character_xml(color: str, extra_cells: list[str] | None = None) -> str:
    return "\n".join([
        '      <Section N="Character">',
        '        <Row IX="0">',
        f'          <Cell N="Font" V="{escape(DEFAULT_FONT)}"/>',
        f'          <Cell N="AsianFont" V="{escape(DEFAULT_FONT)}"/>',
        f'          <Cell N="ComplexScriptFont" V="{escape(DEFAULT_FONT)}"/>',
        f'          {_color_cell("Color", color)}',
        *(f"          {cell}" for cell in (extra_cells or ['<Cell N="Size" V="0.1666666666666667"/>'])),
        "        </Row>",
        "      </Section>",
    ])


def _paragraph_xml() -> str:
    return "\n".join([
        '      <Section N="Paragraph">',
        '        <Row IX="0">',
        '          <Cell N="HorzAlign" V="1"/>',
        '          <Cell N="Bullet" V="0"/>',
        "        </Row>",
        "      </Section>",
    ])


def _text_xml(label: str) -> str:
    return f"<Text><cp IX=\"0\"/><pp IX=\"0\"/>{escape(label)}</Text>"


def _color_cell(name: str, color: str) -> str:
    red, green, blue = int(color[1:3], 16), int(color[3:5], 16), int(color[5:7], 16)
    return f'<Cell N="{name}" V="{color}" F="THEMEGUARD(RGB({red},{green},{blue}))"/>'


def _parse_color(value: str) -> str | None:
    """CSS colour as #rrggbb; alpha is dropped. None when not understood."""
    text = str(value or "").strip().lower()
    if text in NAMED_COLORS:
        return NAMED_COLORS[text]
    if re.fullmatch(r"#[0-9a-f]{3,4}", text):
        return "#" + "".join(char * 2 for char in text[1:4])
    if re.fullmatch(r"#[0-9a-f]{6}([0-9a-f]{2})?", text):
        return text[:7]
    match = re.fullmatch(r"rgba?\(\s*([^)]*)\)", text)
    if match:
        parts = [part for part in re.split(r"[\s,/]+", match.group(1)) if part]
        channels = []
        for part in parts[:3]:
            try:
                number = float(part[:-1]) * 2.55 if part.endswith("%") else float(part)
            except ValueError:
                return None
            channels.append(max(0, min(255, round(number))))
        if len(channels) == 3:
            return "#" + "".join(f"{channel:02x}" for channel in channels)
    return None


def _content_types() -> str:
    return """<?xml version="1.0" encoding="UTF-8"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Override PartName="/docProps/app.xml" ContentType="application/vnd.openxmlformats-officedocument.extended-properties+xml"/>
  <Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>
  <Override PartName="/visio/document.xml" ContentType="application/vnd.ms-visio.drawing.main+xml"/>
  <Override PartName="/visio/pages/pages.xml" ContentType="application/vnd.ms-visio.pages+xml"/>
  <Override PartName="/visio/pages/page1.xml" ContentType="application/vnd.ms-visio.page+xml"/>
</Types>
"""


def _root_rels() -> str:
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<Relationships xmlns="{REL_NS}">
  <Relationship Id="rId1" Type="http://schemas.microsoft.com/visio/2010/relationships/document" Target="visio/document.xml"/>
  <Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>
  <Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/extended-properties" Target="docProps/app.xml"/>
</Relationships>
"""


def _document_rels() -> str:
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<Relationships xmlns="{REL_NS}">
  <Relationship Id="rId1" Type="http://schemas.microsoft.com/visio/2010/relationships/pages" Target="pages/pages.xml"/>
</Relationships>
"""


def _pages_rels() -> str:
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<Relationships xmlns="{REL_NS}">
  <Relationship Id="rId1" Type="http://schemas.microsoft.com/visio/2010/relationships/page" Target="page1.xml"/>
</Relationships>
"""


def _document_xml() -> str:
    return f"""<?xml version="1.0" encoding="utf-8"?>
<VisioDocument xmlns="{CORE_NS}" xmlns:r="{OFFICE_REL_NS}" xml:space="preserve">
  <FaceNames>
    <FaceName NameU="Microsoft YaHei"/>
    <FaceName NameU="Calibri"/>
  </FaceNames>
  <StyleSheets>
    <StyleSheet ID="0" NameU="No Style" Name="No Style">
      <Cell N="EnableLineProps" V="1"/>
      <Cell N="EnableFillProps" V="1"/>
      <Cell N="EnableTextProps" V="1"/>
      <Cell N="LineWeight" V="0.01041666666666667"/>
      <Cell N="LineColor" V="0"/>
      <Cell N="LinePattern" V="1"/>
      <Cell N="FillForegnd" V="1"/>
      <Cell N="FillPattern" V="1"/>
      <Cell N="VerticalAlign" V="1"/>
      <Section N="Character">
        <Row IX="0">
          <Cell N="Font" V="Microsoft YaHei"/>
          <Cell N="Color" V="0"/>
          <Cell N="Size" V="0.1666666666666667"/>
        </Row>
      </Section>
      <Section N="Paragraph">
        <Row IX="0">
          <Cell N="HorzAlign" V="1"/>
          <Cell N="Bullet" V="0"/>
        </Row>
      </Section>
    </StyleSheet>
  </StyleSheets>
  <DocumentSheet NameU="TheDoc" Name="TheDoc" LineStyle="0" FillStyle="0" TextStyle="0">
    <Cell N="DocLangID" V="zh-CN"/>
  </DocumentSheet>
</VisioDocument>
"""


def _pages_xml(width: float, height: float) -> str:
    return f"""<?xml version="1.0" encoding="utf-8"?>
<Pages xmlns="{CORE_NS}" xmlns:r="{OFFICE_REL_NS}" xml:space="preserve">
  <Page ID="0" NameU="Page-1" Name="Page-1">
    <PageSheet LineStyle="0" FillStyle="0" TextStyle="0">
      <Cell N="PageWidth" V="{_num(width)}"/>
      <Cell N="PageHeight" V="{_num(height)}"/>
      <Cell N="PageScale" V="1"/>
      <Cell N="DrawingScale" V="1"/>
    </PageSheet>
    <Rel r:id="rId1"/>
  </Page>
</Pages>
"""


def _core_props() -> str:
    now = _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0).isoformat()
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
  <dc:title>Mermaid Visio Export</dc:title>
  <dc:creator>Orbit Safe Claw</dc:creator>
  <cp:lastModifiedBy>Orbit Safe Claw</cp:lastModifiedBy>
  <dcterms:created xsi:type="dcterms:W3CDTF">{now}</dcterms:created>
  <dcterms:modified xsi:type="dcterms:W3CDTF">{now}</dcterms:modified>
</cp:coreProperties>
"""


def _app_props() -> str:
    return """<?xml version="1.0" encoding="UTF-8"?>
<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties" xmlns:vt="http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes">
  <Application>Orbit Safe Claw</Application>
</Properties>
"""



"""Mermaid flowchart parser that follows Mermaid 11.14 (front/node_modules/mermaid).

The pipeline mirrors Mermaid's own: preprocessing (front matter, directives,
comment lines, entity encoding), the flow.jison lexer with its start conditions,
a recursive-descent version of the flow.jison grammar, and a port of FlowDB's
bookkeeping (vertex/edge/subgraph/class rules). Statements that cannot be
represented in the IR raise FlowchartParseError; purely cosmetic or interactive
ones (click, accTitle, ...) add a warning to ``ir.warnings``.
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass, field
from typing import Callable

from .models import FlowEdge, FlowGroup, FlowNode, FlowchartIR


class FlowchartParseError(ValueError):
    def __init__(self, line: int, message: str) -> None:
        super().__init__(f"line {line}: {message}")
        self.line = line
        self.message = message


# ---------------------------------------------------------------------------
# Preprocessing (mermaid preprocessDiagram + Diagram.fromText + flowParser.parse)
# Every removal keeps its newlines so token line numbers stay those of the input.
# ---------------------------------------------------------------------------

_FRONT_MATTER_RE = re.compile(r"-{3}\s*[\n\r](.*?)[\n\r]-{3}\s*[\n\r]+", re.S)
_DIRECTIVE_RE = re.compile(
    r"%{2}{\s*(?:(\w+)\s*:|(\w+))\s*(?:(\w+)|((?:(?!}%{2}).|\r?\n)*))?\s*(?:}%{2})?",
    re.I | re.A,
)
_COMMENT_LINE_RE = re.compile(r"^\s*%%(?!{)[^\n]+\n?", re.M)
# Mermaid keeps a bare `%%` line and turns it into a node called "%%"; treat it as a comment.
_BARE_COMMENT_RE = re.compile(r"^[ \t]*%%[ \t]*$", re.M)
_TAG_RE = re.compile(r"<([A-Za-z0-9_]+)([^>]*)>")
_ENTITY_RE = re.compile(r"#[A-Za-z0-9_]+;")
_STYLE_LINE_SEMI_RE = re.compile(r"style.*:\S*#.*;")
_CLASSDEF_LINE_SEMI_RE = re.compile(r"classDef.*:\S*#.*;")
# Placeholders from mermaid's encodeEntities; decodeEntities turns them back into `&#..;`/`&..;`.
_ENTITY_NUM_START = "\ufb02\u00b0\u00b0"
_ENTITY_START = "\ufb02\u00b0"
_ENTITY_END = "\u00b6\u00df"

_OTHER_DIAGRAMS = (
    "sequenceDiagram", "classDiagram-v2", "classDiagram", "stateDiagram-v2", "stateDiagram",
    "erDiagram", "gantt", "pie", "journey", "gitGraph", "mindmap", "timeline", "quadrantChart",
    "requirementDiagram", "requirement", "C4Context", "C4Container", "C4Component", "C4Dynamic",
    "C4Deployment", "sankey-beta", "sankey", "xychart-beta", "xychart", "block-beta", "block",
    "packet-beta", "packet", "kanban", "architecture-beta", "architecture", "radar-beta",
    "treemap-beta", "treemap", "info", "zenuml",
)


def _keep_newlines(match: re.Match[str]) -> str:
    return "\n" * match.group(0).count("\n")


def _encode_entities(text: str) -> str:
    text = _STYLE_LINE_SEMI_RE.sub(lambda m: m.group(0)[:-1], text)
    text = _CLASSDEF_LINE_SEMI_RE.sub(lambda m: m.group(0)[:-1], text)

    def encode(match: re.Match[str]) -> str:
        inner = match.group(0)[1:-1]
        start = _ENTITY_NUM_START if re.fullmatch(r"\+?[0-9]+", inner) else _ENTITY_START
        return start + inner + _ENTITY_END

    return _ENTITY_RE.sub(encode, text)


def _preprocess(code: str, warnings: list[str]) -> str:
    text = code.replace("\r\n", "\n").replace("\r", "\n")
    text = _TAG_RE.sub(
        lambda m: "<" + m.group(1) + re.sub(r'="([^"]*)"', r"='\1'", m.group(2)) + ">", text
    )
    front_matter = _FRONT_MATTER_RE.match(text)
    if front_matter:
        title = re.search(r"^title\s*:\s*(.+?)\s*$", front_matter.group(1), re.M)
        if title:
            warnings.append(f"front matter 中的标题未导出: {title.group(1).strip("\"'")}")
        text = _keep_newlines(front_matter) + text[front_matter.end():]
    text = _DIRECTIVE_RE.sub(_keep_newlines, text)
    text = _COMMENT_LINE_RE.sub(_keep_newlines, text)
    text = _BARE_COMMENT_RE.sub("", text)
    _check_diagram_type(text)
    text = _encode_entities(text) + "\n"
    return re.sub(r"}\s*\n", lambda m: "}" + _keep_newlines(m), text)


def _check_diagram_type(text: str) -> None:
    stripped = text.lstrip()
    line = text[: len(text) - len(stripped)].count("\n") + 1
    if re.match(r"(graph|flowchart)", stripped):
        return
    for name in _OTHER_DIAGRAMS:
        if re.match(re.escape(name) + r"(?![\w-])", stripped):
            raise FlowchartParseError(line, f"不支持 {name} 图：第一条有效语句必须是 flowchart 或 graph")
    raise FlowchartParseError(line, "第一条有效语句必须是 flowchart 或 graph")


# ---------------------------------------------------------------------------
# Lexer: a port of the flow.jison lexer. Rules are tried in the listed order and
# the first match wins; each start condition enables a fixed subset of rules.
# ---------------------------------------------------------------------------

_B = r"(?![A-Za-z0-9_])"  # JavaScript's ASCII-only \b after a keyword


@dataclass(frozen=True)
class _Token:
    type: str
    text: str
    line: int


@dataclass
class _LexRule:
    pattern: re.Pattern[str]
    token: str | None = None
    push: str | None = None
    pop: bool = False
    action: Callable[["_Lexer", str], str | None] | None = None


def _rule(pattern: str, token: str | None = None, *, push: str | None = None, pop: bool = False,
          action: Callable[["_Lexer", str], str | None] | None = None) -> _LexRule:
    return _LexRule(re.compile(pattern), token, push, pop, action)


def _graph_keyword(lexer: "_Lexer", _text: str) -> str:
    if lexer.first_graph:
        lexer.first_graph = False
        lexer.states.append("dir")
    return "GRAPH"


def _pop_then_push(state: str) -> Callable[["_Lexer", str], None]:
    def action(lexer: "_Lexer", _text: str) -> None:
        lexer.pop_state()
        lexer.states.append(state)

    return action


_RULES: dict[int, _LexRule] = {
    0: _rule(r"accTitle\s*:\s*", "acc_title", push="acc_title"),
    1: _rule(r"[^\n]*", "acc_title_value", pop=True),
    2: _rule(r"accDescr\s*:\s*", "acc_descr", push="acc_descr"),
    3: _rule(r"[^\n]*", "acc_descr_value", pop=True),
    4: _rule(r"accDescr\s*\{\s*", push="acc_descr_multiline"),
    5: _rule(r"[\}]", pop=True),
    6: _rule(r"[^\}]*", "acc_descr_multiline_value"),
    7: _rule(r"@\{", "SHAPE_DATA_START", push="shapeData"),
    8: _rule(r'["]', "SHAPE_DATA", push="shapeDataStr"),
    9: _rule(r'["]', "SHAPE_DATA", pop=True),
    10: _rule(r'[^"]+', "SHAPE_DATA_STR"),
    11: _rule(r'[^}^"]+', "SHAPE_DATA"),
    12: _rule(r"\}", pop=True),
    13: _rule(r"call\s+", push="callbackname"),
    14: _rule(r"\(\s*\)", pop=True),
    15: _rule(r"\(", action=_pop_then_push("callbackargs")),
    16: _rule(r"[^(]*", "CALLBACKNAME"),
    17: _rule(r"\)", pop=True),
    18: _rule(r"[^)]*", "CALLBACKARGS"),
    19: _rule(r'[^`"]+', "MD_STR"),
    20: _rule(r'[`]["]', pop=True),
    21: _rule(r'["][`]', push="md_string"),
    22: _rule(r'[^"]+', "STR"),
    23: _rule(r'["]', pop=True),
    24: _rule(r'["]', push="string"),
    25: _rule(r"style" + _B, "STYLE"),
    26: _rule(r"default" + _B, "DEFAULT"),
    27: _rule(r"linkStyle" + _B, "LINKSTYLE"),
    28: _rule(r"interpolate" + _B, "INTERPOLATE"),
    29: _rule(r"classDef" + _B, "CLASSDEF"),
    30: _rule(r"class" + _B, "CLASS"),
    31: _rule(r"href\s", "HREF"),
    32: _rule(r"click\s+", push="click"),
    33: _rule(r"\s", pop=True),
    34: _rule(r"[^\s]*", "CLICK"),
    35: _rule(r"flowchart-elk" + _B, action=_graph_keyword),
    36: _rule(r"graph" + _B, action=_graph_keyword),
    37: _rule(r"flowchart" + _B, action=_graph_keyword),
    38: _rule(r"subgraph" + _B, "subgraph"),
    39: _rule(r"end" + _B + r"\s*", "end"),
    40: _rule(r"_self" + _B, "LINK_TARGET"),
    41: _rule(r"_blank" + _B, "LINK_TARGET"),
    42: _rule(r"_parent" + _B, "LINK_TARGET"),
    43: _rule(r"_top" + _B, "LINK_TARGET"),
    44: _rule(r"(\r?\n)*\s*\n", "NODIR", pop=True),
    45: _rule(r"\s*LR" + _B, "DIR", pop=True),
    46: _rule(r"\s*RL" + _B, "DIR", pop=True),
    47: _rule(r"\s*TB" + _B, "DIR", pop=True),
    48: _rule(r"\s*BT" + _B, "DIR", pop=True),
    49: _rule(r"\s*TD" + _B, "DIR", pop=True),
    50: _rule(r"\s*BR" + _B, "DIR", pop=True),
    51: _rule(r"\s*<", "DIR", pop=True),
    52: _rule(r"\s*>", "DIR", pop=True),
    53: _rule(r"\s*\^", "DIR", pop=True),
    54: _rule(r"\s*v" + _B, "DIR", pop=True),
    55: _rule(r".*direction\s+TB[^\n]*", "direction_tb"),
    56: _rule(r".*direction\s+BT[^\n]*", "direction_bt"),
    57: _rule(r".*direction\s+RL[^\n]*", "direction_rl"),
    58: _rule(r".*direction\s+LR[^\n]*", "direction_lr"),
    59: _rule(r".*direction\s+TD[^\n]*", "direction_td"),
    60: _rule(r'[^\s"]+@(?=[^{"])', "LINK_ID"),
    61: _rule(r"[0-9]+", "NUM"),
    62: _rule(r"#", "BRKT"),
    63: _rule(r":::", "STYLE_SEPARATOR"),
    64: _rule(r":", "COLON"),
    65: _rule(r"&", "AMP"),
    66: _rule(r";", "SEMI"),
    67: _rule(r",", "COMMA"),
    68: _rule(r"\*", "MULT"),
    69: _rule(r"\s*[xo<]?--+[-xo>]\s*", "LINK", pop=True),
    70: _rule(r"\s*[xo<]?--\s*", "START_LINK", push="edgeText"),
    71: _rule(r"[^-]|-(?!-)", "EDGE_TEXT"),
    72: _rule(r"\s*[xo<]?==+[=xo>]\s*", "LINK", pop=True),
    73: _rule(r"\s*[xo<]?==\s*", "START_LINK", push="thickEdgeText"),
    74: _rule(r"[^=]", "EDGE_TEXT"),
    75: _rule(r"\s*[xo<]?-?\.+-[xo>]?\s*", "LINK", pop=True),
    76: _rule(r"\s*[xo<]?-\.\s*", "START_LINK", push="dottedEdgeText"),
    77: _rule(r"[^.]", "EDGE_TEXT"),
    78: _rule(r"\s*~~[~]+\s*", "LINK"),
    79: _rule(r"[-/)][)]", "-)", pop=True),
    80: _rule(r"[^()\[\]{}]", "TEXT"),
    81: _rule(r"\(-", "(-", push="ellipseText"),
    82: _rule(r"\]\)", "STADIUMEND", pop=True),
    83: _rule(r"\(\[", "STADIUMSTART", push="text"),
    84: _rule(r"\]\]", "SUBROUTINEEND", pop=True),
    85: _rule(r"\[\[", "SUBROUTINESTART", push="text"),
    86: _rule(r"\[\|", "VERTEX_WITH_PROPS_START"),
    87: _rule(r">", "TAGEND", push="text"),
    88: _rule(r"\)\]", "CYLINDEREND", pop=True),
    89: _rule(r"\[\(", "CYLINDERSTART", push="text"),
    90: _rule(r"\)\)\)", "DOUBLECIRCLEEND", pop=True),
    91: _rule(r"\(\(\(", "DOUBLECIRCLESTART", push="text"),
    92: _rule(r"[\\(?=\]]\]", "TRAPEND", pop=True),
    93: _rule(r"/(?=\])\]", "INVTRAPEND", pop=True),
    94: _rule(r"/(?!\])|\\(?!\])|[^\\\[\](){}/]+", "TEXT"),
    95: _rule(r"\[/", "TRAPSTART", push="trapText"),
    96: _rule(r"\[\\", "INVTRAPSTART", push="trapText"),
    97: _rule(r"<", "TAGSTART"),
    98: _rule(r">", "TAGEND"),
    99: _rule(r"\^", "UP"),
    100: _rule(r"\\\|", "SEP"),
    101: _rule(r"v" + _B, "DOWN"),
    102: _rule(r"\*", "MULT"),
    103: _rule(r"#", "BRKT"),
    104: _rule(r"&", "AMP"),
    105: _rule(r"(?:[A-Za-z0-9!\"#$%&'*+.`?\\_/]|-(?=[^>\-.]))+", "NODE_STRING"),
    106: _rule(r"-", "MINUS"),
    # Mermaid lists the letters of Unicode 6 explicitly; Python's isalpha() is the same class.
    107: _rule(r"[^\x00-\x7f]", "UNICODE_TEXT"),
    108: _rule(r"\|", "PIPE", pop=True),
    109: _rule(r"\|", "PIPE", push="text"),
    110: _rule(r"\)", "PE", pop=True),
    111: _rule(r"\(", "PS", push="text"),
    112: _rule(r"\]", "SQE", pop=True),
    113: _rule(r"\[", "SQS", push="text"),
    114: _rule(r"\}", "DIAMOND_STOP", pop=True),
    115: _rule(r"\{", "DIAMOND_START", push="text"),
    116: _rule(r'[^\[\](){}|"]+', "TEXT"),
    117: _rule(r'"', "QUOTE"),
    118: _rule(r"(\r?\n)+", "NEWLINE"),
    119: _rule(r"\s", "SPACE"),
    120: _rule(r"$", "EOF"),
}

# Bracket rules that every start condition shares, in jison's order.
_SHARED = [21, 24, 78, 81, 83, 85, 89, 91, 95, 96, 109, 111, 113, 115]


def _condition(*extra: int) -> list[int]:
    return sorted(set(_SHARED) | set(extra))


_CONDITIONS: dict[str, list[int]] = {
    "shapeDataStr": _condition(9, 10),
    "shapeData": _condition(8, 11, 12),
    "callbackargs": _condition(17, 18),
    "callbackname": _condition(14, 15, 16),
    "click": _condition(33, 34),
    "dottedEdgeText": _condition(75, 77),
    "thickEdgeText": _condition(72, 74),
    "edgeText": _condition(69, 71),
    "trapText": _condition(92, 93, 94),
    "ellipseText": _condition(79, 80),
    "text": _condition(82, 84, 88, 90, 108, 110, 112, 114, 116),
    "dir": _condition(*range(44, 55)),
    "acc_descr_multiline": _condition(5, 6),
    "acc_descr": _condition(3),
    "acc_title": _condition(1),
    "md_string": _condition(19, 20),
    "string": _condition(22, 23),
    "INITIAL": [
        0, 2, 4, 7, 13, 21, 24, 25, 26, 27, 28, 29, 30, 31, 32, 35, 36, 37, 38, 39, 40, 41, 42, 43,
        55, 56, 57, 58, 59, 60, 61, 62, 63, 64, 65, 66, 67, 68, 69, 70, 72, 73, 75, 76, 78, 81, 83,
        85, 86, 87, 89, 91, 95, 96, 97, 98, 99, 100, 101, 102, 103, 104, 105, 106, 107, 109, 111,
        113, 115, 117, 118, 119, 120,
    ],
}


class _Lexer:
    def __init__(self, text: str) -> None:
        self.text = text
        self.states = ["INITIAL"]
        self.first_graph = True
        self._next_at = self._next_break = self._next_direction = self._next_newline = -1

    def pop_state(self) -> None:
        if len(self.states) > 1:
            self.states.pop()

    def tokenize(self) -> list[_Token]:
        text = self.text
        tokens: list[_Token] = []
        pos = 0
        line = 1
        line_pos = 0
        done = False
        while not done:
            done = pos >= len(text)
            line += text.count("\n", line_pos, pos)
            line_pos = pos
            state = self.states[-1]
            for index in _CONDITIONS[state]:
                if index in _GUARDED_RULES and not self._may_match(index, pos):
                    continue
                rule = _RULES[index]
                match = rule.pattern.match(text, pos)
                if match is None:
                    continue
                matched = match.group(0)
                if index == 107 and not (matched.isalpha() and ord(matched) < 0x10000):
                    continue
                break
            else:
                if pos >= len(text):
                    break
                if state == "dir":
                    raise FlowchartParseError(line, "flowchart/graph 后的方向无效，只能是 TB、TD、BT、LR 或 RL")
                raise FlowchartParseError(line, f"无法识别的字符: {text[pos]!r}")
            pos = match.end()
            token_type = rule.token
            if rule.action is not None:
                token_type = rule.action(self, matched)
            if rule.pop:
                self.pop_state()
            if rule.push:
                self.states.append(rule.push)
            if token_type == "SHAPE_DATA_START":
                tokens.append(_Token("SHAPE_DATA", "", line))
            elif token_type == "SHAPE_DATA_STR":
                tokens.append(_Token("SHAPE_DATA", re.sub(r"\n\s*", "<br/>", matched), line))
            elif token_type is not None:
                tokens.append(_Token(token_type, matched, line))
        tokens.append(_Token("$end", "", self.text.count("\n") + 1))
        return tokens

    def _may_match(self, index: int, pos: int) -> bool:
        # Cheap pre-checks for the rules that rescan the rest of the line or word,
        # so long single-line diagrams stay linear.
        if index == 60:
            if self._next_at < pos:
                self._next_at = _find(self.text, "@", pos)
            if self._next_break < pos:
                found = _WORD_BREAK_RE.search(self.text, pos)
                self._next_break = found.start() if found else len(self.text)
            return self._next_at < self._next_break
        if self._next_direction < pos:
            self._next_direction = _find(self.text, "direction", pos)
        if self._next_newline < pos:
            self._next_newline = _find(self.text, "\n", pos)
        return self._next_direction < self._next_newline


def _find(text: str, needle: str, start: int) -> int:
    found = text.find(needle, start)
    return len(text) + 1 if found < 0 else found


_GUARDED_RULES = frozenset({55, 56, 57, 58, 59, 60})
_WORD_BREAK_RE = re.compile(r'[\s"]')


# ---------------------------------------------------------------------------
# FlowDB port: the bookkeeping Mermaid does while the grammar reduces.
# ---------------------------------------------------------------------------


@dataclass
class _Text:
    text: str
    type: str  # "text", "string" or "markdown"


@dataclass
class _Vertex:
    id: str
    text: str | None = None
    label_type: str = "text"
    type: str | None = None
    type_line: int = 0
    styles: list[str] = field(default_factory=list)
    classes: list[str] = field(default_factory=list)


@dataclass
class _LinkInfo:
    type: str
    stroke: str
    length: int
    text: _Text | None = None
    id: str | None = None


@dataclass
class _Edge:
    start: str
    end: str
    type: str
    stroke: str
    length: int
    id: str
    text: str = ""
    label_type: str = "text"
    classes: list[str] = field(default_factory=list)
    style: list[str] | None = None


@dataclass
class _SubGraph:
    id: str
    nodes: list[str]
    title: str
    label_type: str
    dir: str
    parent: str = ""
    classes: list[str] = field(default_factory=list)


@dataclass
class _ClassDef:
    styles: list[str] = field(default_factory=list)
    text_styles: list[str] = field(default_factory=list)


# Shape names accepted by `A@{ shape: ... }` (mermaid's shapesDefs plus the documented
# lowercase internal names) and the IR kind each one maps to; None means "not representable".
_SHAPE_KINDS: dict[str, str | None] = {
    name: kind
    for kind, names in {
        "process": "rect proc process rectangle",
        "rounded": "rounded event",
        "stadium": "stadium terminal pill",
        "subroutine": "fr-rect subprocess subproc framed-rectangle subroutine",
        "database": "cyl db database cylinder",
        "circle": "circle circ",
        "double_circle": "dbl-circ double-circle doublecircle",
        "decision": "diam decision diamond question",
        "hexagon": "hex hexagon prepare",
        "lean_right": "lean-r lean-right in-out",
        "lean_left": "lean-l lean-left out-in",
        "trapezoid": "trap-b priority trapezoid-bottom trapezoid",
        "trapezoid_alt": "trap-t manual trapezoid-top inv-trapezoid",
        "asymmetric": "odd",
    }.items()
    for name in names.split()
}
_SHAPE_KINDS.update(dict.fromkeys((
    "bang cloud text notch-rect card notched-rectangle lin-rect lined-rectangle lined-process "
    "lin-proc shaded-process sm-circ start small-circle fr-circ stop framed-circle fork join "
    "hourglass collate brace comment brace-l brace-r braces bolt com-link lightning-bolt doc "
    "document delay half-rounded-rectangle h-cyl das horizontal-cylinder lin-cyl disk "
    "lined-cylinder curv-trap curved-trapezoid display div-rect div-proc divided-rectangle "
    "divided-process tri extract triangle win-pane internal-storage window-pane f-circ junction "
    "filled-circle notch-pent loop-limit notched-pentagon flip-tri manual-file flipped-triangle "
    "sl-rect manual-input sloped-rectangle docs documents st-doc stacked-document st-rect procs "
    "processes stacked-rectangle bow-rect stored-data bow-tie-rectangle cross-circ summary "
    "crossed-circle tag-doc tagged-document tag-rect tagged-rectangle tag-proc tagged-process "
    "flag paper-tape lin-doc lined-document state choice note icon anchor"
).split()))

# Vertex types produced by the bracket syntax.
_CLASSIC_KINDS = {
    "square": "process",
    "rect": "process",
    "round": "rounded",
    "stadium": "stadium",
    "subroutine": "subroutine",
    "cylinder": "database",
    "circle": "circle",
    "doublecircle": "double_circle",
    "diamond": "decision",
    "hexagon": "hexagon",
    "odd": "asymmetric",
    "trapezoid": "trapezoid",
    "inv_trapezoid": "trapezoid_alt",
    "lean_right": "lean_right",
    "lean_left": "lean_left",
}

_EDGE_ARROWS = {
    "arrow_open": ("none", "none"),
    "arrow_point": ("none", "arrow"),
    "arrow_circle": ("none", "circle"),
    "arrow_cross": ("none", "cross"),
    "double_arrow_point": ("arrow", "arrow"),
    "double_arrow_circle": ("circle", "circle"),
    "double_arrow_cross": ("cross", "cross"),
}
_EDGE_KINDS = {"normal": "solid", "thick": "thick", "dotted": "dotted", "invisible": "invisible", "INVALID": "solid"}


def _sanitize_label_type(label_type: str | None) -> str:
    return label_type if label_type in {"markdown", "string", "text"} else "markdown"


def _strip_label(text: str) -> str:
    text = text.strip()
    if len(text) >= 2 and text.startswith('"') and text.endswith('"'):
        text = text[1:-1]
    return text


class _FlowDb:
    def __init__(self, warnings: list[str]) -> None:
        self.warnings = warnings
        self.direction = "TB"
        self.vertices: dict[str, _Vertex] = {}
        self.edges: list[_Edge] = []
        self.edge_by_id: dict[str, _Edge] = {}
        self.link_counts: dict[tuple[str, str], int] = {}
        self.default_edge_style: list[str] = []
        self.classes: dict[str, _ClassDef] = {}
        self.subgraphs: list[_SubGraph] = []
        self.subgraph_lookup: dict[str, _SubGraph] = {}

    def set_direction(self, value: str) -> None:
        value = value.strip()
        for marker, direction in (("<", "RL"), ("^", "BT"), (">", "LR"), ("v", "TB")):
            if marker in value:
                value = direction
        self.direction = "TB" if value == "BR" else value

    def add_vertex(self, vertex_id: str, line: int, text: _Text | None = None, shape: str | None = None,
                   styles: list[str] | None = None, metadata: str | None = None,
                   props: dict[str, str] | None = None) -> None:
        if not vertex_id.strip():
            return
        doc = _parse_shape_data(metadata, line) if metadata is not None else None
        if vertex_id in self.edge_by_id:
            # `e1@{ animate: true }` targets an edge; animation and curve are not exported.
            return
        vertex = self.vertices.get(vertex_id)
        if vertex is None:
            vertex = self.vertices[vertex_id] = _Vertex(id=vertex_id)
        if text is not None:
            vertex.text = _strip_label(text.text)
            vertex.label_type = text.type
        elif vertex.text is None:
            vertex.text = vertex_id
        if shape is not None:
            vertex.type = shape
            vertex.type_line = line
        if styles:
            vertex.styles.extend(styles)
        if props:
            self.warnings.append(f"节点 {vertex_id} 的属性未导出: {', '.join(props)}")
        if doc is not None:
            self._apply_shape_data(vertex, doc, line)

    def _apply_shape_data(self, vertex: _Vertex, doc: dict[str, str], line: int) -> None:
        shape = doc.get("shape")
        if shape:
            if shape != shape.lower() or "_" in shape:
                raise FlowchartParseError(line, f"节点形状名必须是小写且不含下划线: {shape}")
            if shape not in _SHAPE_KINDS:
                raise FlowchartParseError(line, f"Mermaid 没有这种节点形状: {shape}")
            vertex.type = "@" + shape
            vertex.type_line = line
        if doc.get("label"):
            vertex.text = doc["label"]
            vertex.label_type = _sanitize_label_type(doc.get("labelType"))
        for key in ("icon", "img"):
            if doc.get(key):
                self.warnings.append(f"节点 {vertex.id} 的 {key} 未导出")
                if not doc.get("label", "").strip() and vertex.text == vertex.id:
                    vertex.text = ""
        ignored = [key for key in ("form", "pos", "constraint", "w", "h") if doc.get(key)]
        if ignored:
            self.warnings.append(f"节点 {vertex.id} 的属性未导出: {', '.join(ignored)}")

    def add_link(self, starts: list[str], ends: list[str], info: _LinkInfo, line: int) -> None:
        link_id = info.id.replace("@", "", 1) if info.id else None
        for start in starts:
            for end in ends:
                use_id = link_id if start == starts[-1] and end == ends[0] else None
                self._add_single_link(start, end, info, use_id, line)

    def _add_single_link(self, start: str, end: str, info: _LinkInfo, link_id: str | None, line: int) -> None:
        if info.type == "INVALID":
            # Mermaid keeps the link and draws it as a plain arrow.
            self.warnings.append(f"第 {line} 行连线 {start} → {end} 的两端写法不一致，按实线箭头导出")
        if link_id and link_id not in self.edge_by_id:
            edge_id = link_id
        else:
            existing = self.link_counts.get((start, end), 0)
            # Mermaid numbers repeated links 0, 2, 3, ... (it skips 1).
            edge_id = f"L_{start}_{end}_{existing + 1 if existing else 0}"
        edge = _Edge(start=start, end=end, type=info.type, stroke=info.stroke,
                     length=min(info.length, 10), id=edge_id)
        if info.text is not None:
            edge.text = _strip_label(info.text.text)
            edge.label_type = _sanitize_label_type(info.text.type)
        self.edges.append(edge)
        self.edge_by_id.setdefault(edge_id, edge)
        self.link_counts[(start, end)] = self.link_counts.get((start, end), 0) + 1

    def update_link(self, positions: list[str], styles: list[str], line: int) -> None:
        for position in positions:
            if position == "default":
                self.default_edge_style = styles
                continue
            index = int(position)
            if index >= len(self.edges):
                raise FlowchartParseError(
                    line, f"linkStyle 序号 {index} 超出范围，当前只有 {len(self.edges)} 条连线（序号从 0 开始）"
                )
            edge = self.edges[index]
            edge.style = list(styles)
            if edge.style and not any(style.startswith("fill") for style in edge.style):
                edge.style.append("fill:none")

    def add_class(self, ids: str, styles: list[str]) -> None:
        joined = ",".join(styles).replace("\\,", "\x00").replace(",", ";").replace("\x00", ",")
        items = joined.split(";")
        for class_id in ids.split(","):
            class_def = self.classes.setdefault(class_id, _ClassDef())
            for item in items:
                if "color" in item:
                    class_def.text_styles.append(item.replace("fill", "bgFill", 1))
                class_def.styles.append(item)

    def set_class(self, ids: str, class_name: str) -> None:
        for item_id in ids.split(","):
            vertex = self.vertices.get(item_id)
            if vertex is not None:
                vertex.classes.append(class_name)
            edge = self.edge_by_id.get(item_id)
            if edge is not None:
                edge.classes.append(class_name)
            subgraph = self.subgraph_lookup.get(item_id)
            if subgraph is not None:
                subgraph.classes.append(class_name)

    def add_subgraph(self, id_text: _Text, items: list[object], title: _Text, same: bool) -> _SubGraph:
        subgraph_id: str | None = id_text.text.strip()
        if same and re.search(r"\s", title.text):
            subgraph_id = None
        members: list[str] = []
        direction = ""
        for item in _flatten(items):
            if isinstance(item, _Direction):
                direction = item.value
            elif item.strip() and item not in members:
                members.append(item)
        if subgraph_id is None:
            subgraph_id = f"subGraph{len(self.subgraphs)}"
        owned = {node for subgraph in self.subgraphs for node in subgraph.nodes}
        subgraph = _SubGraph(
            id=subgraph_id,
            nodes=[node for node in members if node not in owned],
            title=title.text.strip(),
            label_type=_sanitize_label_type(title.type),
            dir=direction,
        )
        self.subgraphs.append(subgraph)
        self.subgraph_lookup[subgraph_id] = subgraph
        return subgraph

    # -- conversion to the IR ---------------------------------------------------

    def compiled_styles(self, class_names: list[str]) -> list[str]:
        compiled: list[str] = []
        for name in class_names:
            class_def = self.classes.get(name)
            if class_def is not None:
                compiled.extend(style.strip() for style in class_def.styles)
                compiled.extend(style.strip() for style in class_def.text_styles)
        return compiled

    def to_ir(self) -> FlowchartIR:
        ir = FlowchartIR(direction=self.direction, warnings=self.warnings)
        group_ids = {subgraph.id for subgraph in self.subgraphs}
        for vertex in self.vertices.values():
            if vertex.type == "ellipse":
                raise FlowchartParseError(vertex.type_line, f"Mermaid 11 无法渲染节点 {vertex.id} 的 (-...-) 椭圆形状")
            if vertex.id in group_ids:
                class_names = vertex.classes
            else:
                class_names = ["default", "node", *vertex.classes]
            ir.nodes[vertex.id] = FlowNode(
                id=vertex.id,
                label=display_text(vertex.text or "", vertex.label_type),
                kind=self._kind(vertex),
                style=_styles_to_dict([*self.compiled_styles(class_names), *vertex.styles]),
            )
        for index, edge in enumerate(self.edges, start=1):
            arrow_start, arrow_end = _EDGE_ARROWS.get(edge.type, ("none", "arrow"))
            if edge.stroke == "invisible":
                arrow_start = arrow_end = "none"
            ir.edges.append(
                FlowEdge(
                    id=f"e{index}",
                    source=edge.start,
                    target=edge.end,
                    label=display_text(edge.text, edge.label_type),
                    kind=_EDGE_KINDS[edge.stroke],
                    arrow_start=arrow_start,
                    arrow_end=arrow_end,
                    length=edge.length,
                    style=_styles_to_dict(
                        [*self.compiled_styles(edge.classes), *self.default_edge_style, *(edge.style or [])]
                    ),
                )
            )
        for subgraph in self.subgraphs:
            members = [node for node in subgraph.nodes if node in self.vertices]
            for node_id in members:
                ir.nodes[node_id].group_id = subgraph.id
            existing = ir.groups.get(subgraph.id)
            if existing is not None:
                # Mermaid keeps both entries and its layout merges them into one cluster
                # whose title and direction come from the subgraph that closed first.
                existing.node_ids.extend(members)
                if existing.parent_id == subgraph.id:
                    existing.parent_id = subgraph.parent
                self.warnings.append(f"subgraph {subgraph.id} 重复定义，已合并为一个子图")
                continue
            # Mermaid styles a subgraph from the same-named vertex when one exists
            # (`style S fill:..`, `S:::cls`), otherwise from classes given to the subgraph.
            vertex_node = ir.nodes.get(subgraph.id)
            ir.groups[subgraph.id] = FlowGroup(
                id=subgraph.id,
                label=display_text(subgraph.title, subgraph.label_type),
                node_ids=members,
                parent_id=subgraph.parent,
                direction=subgraph.dir,
                style=dict(vertex_node.style) if vertex_node is not None
                else _styles_to_dict(self.compiled_styles(subgraph.classes)),
            )
        for group in ir.groups.values():
            seen = {group.id}
            parent = group.parent_id
            while parent:
                if parent in seen:
                    group.parent_id = ""
                    break
                seen.add(parent)
                parent = ir.groups[parent].parent_id if parent in ir.groups else ""
        return ir

    def _kind(self, vertex: _Vertex) -> str:
        if vertex.type is None:
            return "process"
        if vertex.type.startswith("@"):
            kind = _SHAPE_KINDS[vertex.type[1:]]
            if kind is None:
                self.warnings.append(f"节点 {vertex.id} 的形状 {vertex.type[1:]} 无对应 Visio 形状，按矩形导出")
                return "process"
            return kind
        return _CLASSIC_KINDS[vertex.type]


@dataclass(frozen=True)
class _Direction:
    value: str


def _flatten(items: list[object]) -> list[object]:
    flat: list[object] = []
    for item in items:
        if isinstance(item, list):
            flat.extend(item)
        else:
            flat.append(item)
    return flat


def _styles_to_dict(styles: list[str]) -> dict[str, str]:
    # Mermaid's styles2Map: later entries win; the value is the text between the first two colons.
    result: dict[str, str] = {}
    for style in styles:
        parts = style.split(":")
        key = parts[0].strip()
        if len(parts) < 2 or not key:
            continue
        result[key] = parts[1].strip()
    return result


def _parse_shape_data(metadata: str, line: int) -> dict[str, str]:
    """The YAML subset used by `@{ ... }`: a flow mapping on one line or a block mapping."""
    entries: list[str]
    if "\n" not in metadata:
        entries = _split_flow_mapping(metadata, line)
    else:
        entries = [item for item in metadata.split("\n") if item.strip()]
    result: dict[str, str] = {}
    for entry in entries:
        # YAML separates key and value with ": " (or a colon ending the entry);
        # an entry without one is a key with a null value, which Mermaid ignores.
        match = re.fullmatch(r"\s*(.*?)\s*:(?:\s+(.*?)|)\s*", entry, re.S)
        if match is None or not match.group(2):
            continue
        key = match.group(1)
        if len(key) >= 2 and key[0] == key[-1] and key[0] in "\"'":
            key = key[1:-1]
        result[key] = _yaml_scalar(match.group(2), line)
    return result


def _split_flow_mapping(text: str, line: int) -> list[str]:
    entries: list[str] = []
    current = ""
    quote = ""
    for char in text:
        if quote:
            current += char
            if char == quote:
                quote = ""
        elif char in "\"'":
            quote = char
            current += char
        elif char == ",":
            entries.append(current)
            current = ""
        else:
            current += char
    if quote:
        raise FlowchartParseError(line, "节点属性中的引号没有闭合")
    entries.append(current)
    if entries[-1].strip() == "":
        entries.pop()  # YAML allows a trailing comma
    for entry in entries:
        if not entry.strip() or re.search(r"[{}\[\]]", re.sub(r"\"[^\"]*\"|'[^']*'", "", entry)):
            raise FlowchartParseError(line, f"无法解析节点属性: {text.strip()}")
    return entries


def _yaml_scalar(value: str, line: int) -> str:
    if len(value) >= 2 and value[0] == value[-1] == '"':
        inner = value[1:-1]
        return re.sub(r'\\(["\\/nt])', lambda m: {"n": "\n", "t": "\t"}.get(m.group(1), m.group(1)), inner)
    if len(value) >= 2 and value[0] == value[-1] == "'":
        return value[1:-1].replace("''", "'")
    if value[:1] in {'"', "'", "[", "{"}:
        raise FlowchartParseError(line, f"无法解析节点属性值: {value}")
    return value


# ---------------------------------------------------------------------------
# Label text: what Mermaid shows (labelHelper -> createText with htmlLabels).
# ---------------------------------------------------------------------------

_MD_ESCAPABLE = r"""!"#$%&'()*+,\-./:;<=>?@[\]\\^_`{|}~"""


def _markdown_to_html(text: str) -> str:
    escaped: list[str] = []

    def protect(match: re.Match[str]) -> str:
        escaped.append(match.group(1))
        return f"\x00{len(escaped) - 1}\x00"

    text = re.sub(r"\\([" + _MD_ESCAPABLE + r"])", protect, text)
    text = re.sub(r"\*\*(?=\S)(.+?)(?<=\S)\*\*", r"<strong>\1</strong>", text, flags=re.S)
    text = re.sub(r"(?<![A-Za-z0-9])__(?=\S)(.+?)(?<=\S)__(?![A-Za-z0-9])", r"<strong>\1</strong>", text, flags=re.S)
    text = re.sub(r"\*(?=[^\s*])(.+?)(?<=[^\s*])\*", r"<em>\1</em>", text, flags=re.S)
    text = re.sub(r"(?<![A-Za-z0-9])_(?=[^\s_])(.+?)(?<=[^\s_])_(?![A-Za-z0-9])", r"<em>\1</em>", text, flags=re.S)
    paragraphs = [part for part in re.split(r"\n[ \t]*\n", text.strip("\n")) if part.strip()]
    text = "".join("<p>" + re.sub(r"\n *", "<br/>", part.strip()) + "</p>" for part in paragraphs)
    return re.sub(r"\x00(\d+)\x00", lambda m: escaped[int(m.group(1))], text)


def display_text(text: str, label_type: str) -> str:
    """Plain text of a Mermaid label: line breaks as "\\n", HTML and markdown markers removed."""
    text = text.replace(_ENTITY_NUM_START, "&#").replace(_ENTITY_START, "&").replace(_ENTITY_END, ";")
    if label_type == "markdown":
        text = _markdown_to_html(text)
    else:
        text = re.sub(r"\\n|\n", "<br />", text)
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.I)
    # As in a browser, a tag that is never closed swallows the rest of the label.
    text = re.sub(r"</?[A-Za-z][^>]*(?:>|$)", "", text)
    text = html.unescape(text)
    lines = [re.sub(r"\s+", " ", line).strip() for line in text.split("\n")]
    return "\n".join(lines).strip()


# ---------------------------------------------------------------------------
# Parser: recursive descent over the flow.jison grammar.
# ---------------------------------------------------------------------------

_ID_TOKENS = {"NUM", "NODE_STRING", "DOWN", "MINUS", "DEFAULT", "COMMA", "COLON", "AMP", "BRKT", "MULT", "UNICODE_TEXT"}
_TEXT_TOKENS = {"TEXT", "TAGSTART", "TAGEND", "UNICODE_TEXT"}
_EDGE_TEXT_TOKENS = {"EDGE_TEXT", "UNICODE_TEXT"}
_TEXT_NO_TAGS_TOKENS = {
    "NUM", "NODE_STRING", "SPACE", "MINUS", "AMP", "UNICODE_TEXT", "COLON", "MULT", "BRKT", "START_LINK",
    # flow.jison `keywords`
    "GRAPH", "DIR", "subgraph", "end", "STYLE", "LINKSTYLE", "CLASSDEF", "CLASS", "CLICK", "DOWN", "UP",
}
_STYLE_TOKENS = {"NUM", "NODE_STRING", "COLON", "UNIT", "SPACE", "BRKT", "STYLE", "PCT"}
_ALPHA_NUM_TOKENS = {"NUM", "UNICODE_TEXT", "NODE_STRING", "DIR", "DOWN", "MINUS", "COMMA", "COLON", "AMP", "BRKT", "MULT"}
_SEPARATORS = {"NEWLINE", "SEMI", "EOF"}
_LINK_STARTS = {"LINK", "START_LINK", "LINK_ID"}
_DIRECTIONS = {"direction_tb": "TB", "direction_bt": "BT", "direction_rl": "RL", "direction_lr": "LR", "direction_td": "TD"}
# vertex shapes: opening token -> (closing token, vertex type)
_SHAPES = {
    "SQS": ("SQE", "square"),
    "DOUBLECIRCLESTART": ("DOUBLECIRCLEEND", "doublecircle"),
    "(-": ("-)", "ellipse"),
    "STADIUMSTART": ("STADIUMEND", "stadium"),
    "SUBROUTINESTART": ("SUBROUTINEEND", "subroutine"),
    "CYLINDERSTART": ("CYLINDEREND", "cylinder"),
    "TAGEND": ("SQE", "odd"),
}
_TOKEN_NAMES = {
    "NEWLINE": "换行", "SPACE": "空格", "SEMI": "“;”", "EOF": "结尾", "$end": "结尾", "end": "“end”",
    "LINK": "连线", "START_LINK": "连线", "PIPE": "“|”", "AMP": "“&”",
}


class _Parser:
    def __init__(self, tokens: list[_Token], db: _FlowDb) -> None:
        self.tokens = tokens
        self.pos = 0
        self.db = db
        # Subgraphs closed inside each currently open subgraph, innermost last.
        self.open_groups: list[list[_SubGraph]] = []
        self.vertex_line = 0

    # -- token helpers -----------------------------------------------------------

    def peek(self, offset: int = 0) -> _Token:
        return self.tokens[min(self.pos + offset, len(self.tokens) - 1)]

    def at(self, *types: str) -> bool:
        return self.peek().type in types

    def advance(self) -> _Token:
        token = self.peek()
        self.pos = min(self.pos + 1, len(self.tokens) - 1)
        return token

    def error(self, message: str, token: _Token | None = None) -> FlowchartParseError:
        token = token or self.peek()
        return FlowchartParseError(token.line, message)

    def unexpected(self, expected: str) -> FlowchartParseError:
        token = self.peek()
        found = _TOKEN_NAMES.get(token.type) or f"“{token.text.strip() or token.type}”"
        return self.error(f"语法错误：此处需要{expected}，但遇到{found}")

    def expect(self, token_type: str, expected: str) -> _Token:
        if not self.at(token_type):
            raise self.unexpected(expected)
        return self.advance()

    def skip_spaces(self) -> bool:
        skipped = False
        while self.at("SPACE"):
            self.advance()
            skipped = True
        return skipped

    def separator(self) -> None:
        if not self.at(*_SEPARATORS):
            raise self.unexpected("换行或“;”")
        self.advance()

    # -- document structure ----------------------------------------------------

    def parse(self) -> None:
        while self.at("SPACE", "NEWLINE"):
            self.advance()
        if not self.at("GRAPH"):
            raise self.error("第一条有效语句必须是 flowchart 或 graph")
        self.advance()
        if self.at("NODIR"):
            self.advance()
            self.db.set_direction("TB")
        elif self.at("DIR"):
            self.db.set_direction(self.advance().text)
            if self.skip_spaces():
                self.expect("NEWLINE", "换行")
            elif self.at("SEMI", "NEWLINE"):
                self.advance()
            else:
                raise self.unexpected("换行或“;”")
        else:
            raise self.error("flowchart/graph 后的方向无效，只能是 TB、TD、BT、LR 或 RL")
        self.parse_document(None)

    def parse_document(self, opener: _Token | None) -> list[object]:
        items: list[object] = []
        while True:
            token = self.peek()
            if token.type in {"SEMI", "NEWLINE", "SPACE", "EOF"}:
                self.advance()
            elif token.type == "$end":
                if opener is not None:
                    raise self.error("subgraph 未关闭", opener)
                return items
            elif token.type == "end":
                if opener is None:
                    raise self.error("end 没有匹配的 subgraph")
                self.advance()
                return items
            else:
                items.append(self.parse_statement())

    def parse_statement(self) -> object:
        token = self.peek()
        kind = token.type
        if kind == "subgraph":
            return self.parse_subgraph()
        if kind in _DIRECTIONS:
            self.advance()
            if not re.fullmatch(r"\s*direction\s+(TB|BT|RL|LR|TD)\s*;?\s*", token.text):
                # Mermaid's lexer turns any line containing `direction XX` into a direction
                # statement and drops everything else on it.
                raise self.error(
                    f"这一行含有“direction {_DIRECTIONS[kind]}”，Mermaid 会把整行当作 direction 语句并丢弃其余内容",
                    token,
                )
            if not self.open_groups:
                # Mermaid accepts a top-level `direction` statement and ignores it.
                self.db.warnings.append(f"第 {token.line} 行的 direction 只在 subgraph 内生效，已忽略")
                return []
            return _Direction(_DIRECTIONS[kind])
        if kind in {"acc_title", "acc_descr"}:
            self.advance()
            self.expect(f"{kind}_value", "说明文字")
            self.db.warnings.append(f"第 {token.line} 行的 {token.text.split(':')[0].strip()} 未导出")
            return []
        if kind == "acc_descr_multiline_value":
            self.advance()
            self.db.warnings.append(f"第 {token.line} 行的 accDescr 未导出")
            return []
        statement = {
            "STYLE": self.parse_style,
            "LINKSTYLE": self.parse_link_style,
            "CLASSDEF": self.parse_class_def,
            "CLASS": self.parse_class,
            "CLICK": self.parse_click,
        }.get(kind)
        if statement is not None:
            statement()
            self.separator()
            return []
        nodes = self.parse_vertex_statement()
        self.separator()
        return nodes

    def parse_subgraph(self) -> str:
        opener = self.advance()
        if not self.at("SPACE"):
            raise self.error("subgraph 需要 ID 或标题", opener)
        self.advance()
        id_text = self.parse_text_no_tags()
        title, same = id_text, True
        if self.at("SQS"):
            self.advance()
            title, same = self.parse_text(), False
            self.expect("SQE", "“]”")
        self.separator()
        self.open_groups.append([])
        items = self.parse_document(opener)
        children = self.open_groups.pop()
        subgraph = self.db.add_subgraph(id_text, items, title, same)
        # A nested subgraph's parent is known only once the parent closes (IDs may be generated).
        for child in children:
            child.parent = subgraph.id
        if self.open_groups:
            self.open_groups[-1].append(subgraph)
        return subgraph.id

    # -- vertices and links ----------------------------------------------------

    def parse_vertex_statement(self) -> list[str]:
        ids, shape_data = self.parse_node()
        if shape_data is not None:
            self.db.add_vertex(ids[-1], self.peek().line, metadata=shape_data)
        else:
            self.skip_spaces()
        statement, nodes = ids, list(ids)
        while self.at(*_LINK_STARTS):
            line = self.peek().line
            link = self.parse_link()
            targets, shape_data = self.parse_node()
            if shape_data is not None:
                self.db.add_vertex(targets[-1], line, metadata=shape_data)
            self.db.add_link(statement, targets, link, line)
            if shape_data is None:
                self.skip_spaces()
            statement = targets
            nodes.extend(targets)
        # Mermaid orders these last-target-first; membership only needs the set, so keep source order.
        return nodes

    def parse_node(self) -> tuple[list[str], str | None]:
        ids = [self.parse_styled_vertex()]
        while True:
            shape_data = self.parse_shape_data() if self.at("SHAPE_DATA") else None
            after_data = self.pos
            if self.at("SPACE"):
                self.skip_spaces()
                if self.at("AMP"):
                    self.advance()
                    if not self.skip_spaces():
                        raise self.error("“&” 两侧都需要空格")
                    ids.append(self.parse_styled_vertex())
                    if shape_data is not None:
                        self.db.add_vertex(ids[-2], self.peek().line, metadata=shape_data)
                    continue
            self.pos = after_data
            return ids, shape_data

    def parse_shape_data(self) -> str:
        parts = []
        while self.at("SHAPE_DATA"):
            parts.append(self.advance().text)
        return "".join(parts)

    def parse_styled_vertex(self) -> str:
        vertex_id = self.parse_vertex()
        if self.at("STYLE_SEPARATOR"):
            self.advance()
            self.db.set_class(vertex_id, self.parse_id_string("类名"))
        return vertex_id

    def parse_id_string(self, what: str = "节点 ID") -> str:
        if not self.at(*_ID_TOKENS):
            raise self.unexpected(what)
        parts = []
        while self.at(*_ID_TOKENS):
            parts.append(self.advance().text)
        return "".join(parts)

    def parse_vertex(self) -> str:
        line = self.vertex_line = self.peek().line
        vertex_id = self.parse_id_string()
        opener = self.peek().type
        shape: str
        if opener in _SHAPES:
            closer, shape = _SHAPES[opener]
            self.advance()
            text = self.parse_text()
            self.expect_shape_end(closer, vertex_id)
        elif opener == "PS":
            self.advance()
            if self.at("PS"):
                self.advance()
                text = self.parse_text()
                self.expect_shape_end("PE", vertex_id)
                self.expect_shape_end("PE", vertex_id)
                shape = "circle"
            else:
                text = self.parse_text()
                self.expect_shape_end("PE", vertex_id)
                shape = "round"
        elif opener == "DIAMOND_START":
            self.advance()
            if self.at("DIAMOND_START"):
                self.advance()
                text = self.parse_text()
                self.expect_shape_end("DIAMOND_STOP", vertex_id)
                self.expect_shape_end("DIAMOND_STOP", vertex_id)
                shape = "hexagon"
            else:
                text = self.parse_text()
                self.expect_shape_end("DIAMOND_STOP", vertex_id)
                shape = "diamond"
        elif opener in {"TRAPSTART", "INVTRAPSTART"}:
            self.advance()
            text = self.parse_text()
            if not self.at("TRAPEND", "INVTRAPEND"):
                self.expect_shape_end("TRAPEND", vertex_id)
            closer = self.advance().type
            shape = {
                ("TRAPSTART", "TRAPEND"): "trapezoid",
                ("TRAPSTART", "INVTRAPEND"): "lean_right",
                ("INVTRAPSTART", "INVTRAPEND"): "inv_trapezoid",
                ("INVTRAPSTART", "TRAPEND"): "lean_left",
            }[(opener, closer)]
        elif opener == "VERTEX_WITH_PROPS_START":
            self.advance()
            prop = self.expect("NODE_STRING", "属性名").text
            self.expect("COLON", "“:”")
            value = self.expect("NODE_STRING", "属性值").text
            self.expect("PIPE", "“|”")
            text = self.parse_text()
            self.expect_shape_end("SQE", vertex_id)
            self.db.add_vertex(vertex_id, line, text, "rect", props={prop: value})
            return vertex_id
        else:
            self.db.add_vertex(vertex_id, line)
            return vertex_id
        self.db.add_vertex(vertex_id, line, text, shape)
        return vertex_id

    def expect_shape_end(self, closer: str, vertex_id: str) -> None:
        if not self.at(closer):
            line = self.peek().line if self.peek().type != "$end" else self.vertex_line
            raise FlowchartParseError(
                line, f"节点 {vertex_id} 的形状没有正确闭合；文字中含括号、方括号、花括号、| 或引号时请整体用双引号包裹"
            )
        self.advance()

    def parse_text(self) -> _Text:
        token = self.peek()
        if token.type == "STR":
            text = _Text(self.advance().text, "string")
        elif token.type == "MD_STR":
            text = _Text(self.advance().text, "markdown")
        elif token.type in _TEXT_TOKENS:
            text = _Text(self.advance().text, "text")
        else:
            raise self.unexpected("文字")
        while self.at(*_TEXT_TOKENS):
            text.text += self.advance().text
        return text

    def parse_text_no_tags(self) -> _Text:
        token = self.peek()
        if token.type in {"STR", "MD_STR"}:
            text = _Text(self.advance().text, "markdown" if token.type == "MD_STR" else "text")
        elif token.type in _TEXT_NO_TAGS_TOKENS:
            text = _Text(self.advance().text, "text")
        else:
            raise self.unexpected("subgraph ID 或标题")
        while self.at(*_TEXT_NO_TAGS_TOKENS):
            text.text += self.advance().text
        return text

    def parse_link(self) -> _LinkInfo:
        link_id = self.advance().text if self.at("LINK_ID") else None
        if self.at("LINK"):
            info = _destruct_link(self.advance().text)
            if self.at("PIPE"):
                self.advance()
                info.text = self.parse_text()
                self.expect("PIPE", "连线文字结尾的“|”")
                if self.at("SPACE"):
                    self.advance()
        elif self.at("START_LINK"):
            start = self.advance().text
            token = self.peek()
            if token.type == "STR":
                text = _Text(self.advance().text, "string")
            elif token.type == "MD_STR":
                text = _Text(self.advance().text, "markdown")
            elif token.type in _EDGE_TEXT_TOKENS:
                text = _Text(self.advance().text, "text")
            else:
                raise self.unexpected("连线文字")
            while self.at(*_EDGE_TEXT_TOKENS):
                text.text += self.advance().text
            end = self.expect("LINK", "连线结尾")
            info = _destruct_link(end.text, start)
            info.text = text
        else:
            raise self.unexpected("连线")
        info.id = link_id
        return info

    # -- styling and interaction statements -----------------------------------

    def parse_styles(self) -> list[str]:
        styles = []
        while True:
            if not self.at(*_STYLE_TOKENS):
                raise self.unexpected("样式")
            style = ""
            while self.at(*_STYLE_TOKENS):
                style += self.advance().text
            styles.append(style)
            if not self.at("COMMA"):
                return styles
            self.advance()

    def parse_style(self) -> None:
        line = self.advance().line
        self.expect("SPACE", "空格")
        vertex_id = self.parse_id_string()
        self.expect("SPACE", "空格")
        self.db.add_vertex(vertex_id, line, styles=self.parse_styles())

    def parse_class_def(self) -> None:
        self.advance()
        self.expect("SPACE", "空格")
        ids = self.parse_id_string("类名")
        self.expect("SPACE", "空格")
        self.db.add_class(ids, self.parse_styles())

    def parse_class(self) -> None:
        self.advance()
        self.expect("SPACE", "空格")
        ids = self.parse_id_string()
        self.expect("SPACE", "空格")
        self.db.set_class(ids, self.parse_id_string("类名"))

    def parse_link_style(self) -> None:
        line = self.advance().line
        self.expect("SPACE", "空格")
        if self.at("DEFAULT"):
            self.advance()
            positions = ["default"]
        else:
            positions = [self.expect("NUM", "连线序号").text]
            while self.at("COMMA"):
                self.advance()
                positions.append(self.expect("NUM", "连线序号").text)
        self.expect("SPACE", "空格")
        if self.at("INTERPOLATE"):
            # The curve type is cosmetic; the line is still exported.
            self.advance()
            self.expect("SPACE", "空格")
            self.parse_alpha_num()
            if not self.at("SPACE"):
                return
            self.advance()
        self.db.update_link(positions, self.parse_styles(), line)

    def parse_alpha_num(self) -> str:
        if not self.at(*_ALPHA_NUM_TOKENS):
            raise self.unexpected("名称")
        parts = []
        while self.at(*_ALPHA_NUM_TOKENS):
            parts.append(self.advance().text)
        return "".join(parts)

    def parse_click(self) -> None:
        token = self.advance()
        if self.at("CALLBACKNAME"):
            self.advance()
            if self.at("CALLBACKARGS"):
                self.advance()
            self.optional_space_then("STR")
        elif self.at("HREF", "STR"):
            if self.advance().type == "HREF":
                self.expect("STR", "链接地址")
            self.optional_space_then("STR")
            self.optional_space_then("LINK_TARGET")
        else:
            self.parse_alpha_num()
            self.optional_space_then("STR")
        self.db.warnings.append(f"第 {token.line} 行的 click 交互未导出")

    def optional_space_then(self, token_type: str) -> bool:
        if self.at("SPACE") and self.peek(1).type == token_type:
            self.advance()
            self.advance()
            return True
        return False


def _destruct_link(end_text: str, start_text: str | None = None) -> _LinkInfo:
    """FlowDB.destructLink: arrow type, stroke and length from the link token(s)."""
    text = end_text.strip()
    line = text[:-1]
    arrow = "arrow_open"
    last = text[-1:]
    for marker, name, opener in (("x", "arrow_cross", "x"), (">", "arrow_point", "<"), ("o", "arrow_circle", "o")):
        if last == marker:
            arrow = name
            if text.startswith(opener):
                arrow = "double_" + name
                line = line[1:]
            break
    stroke = "normal"
    length = len(line) - 1
    if line.startswith("="):
        stroke = "thick"
    if line.startswith("~"):
        stroke = "invisible"
    dots = line.count(".")
    if dots:
        stroke = "dotted"
        length = dots
    if start_text is None:
        return _LinkInfo(arrow, stroke, length)

    start = start_text.strip()
    start_arrow = {"<": "arrow_point", "x": "arrow_cross", "o": "arrow_circle"}.get(start[:1], "arrow_open")
    if start_arrow != "arrow_open":
        start = start[1:]
    start_stroke = "dotted" if "." in start else "thick" if "=" in start else "normal"
    if start_stroke != stroke:
        return _LinkInfo("INVALID", "INVALID", 1)
    if start_arrow == "arrow_open":
        start_arrow = arrow
    elif start_arrow != arrow:
        return _LinkInfo("INVALID", "INVALID", 1)
    else:
        start_arrow = "double_" + start_arrow
    return _LinkInfo(start_arrow, stroke, length)


def parse_flowchart(code: str) -> FlowchartIR:
    warnings: list[str] = []
    source = _preprocess(code, warnings)
    db = _FlowDb(warnings)
    _Parser(_Lexer(source).tokenize(), db).parse()
    ir = db.to_ir()
    if not ir.nodes and not ir.edges:
        raise FlowchartParseError(1, "Mermaid 图为空")
    return ir

"""Display cell values the way Excel number formats show them (ECMA-376 18.8.30-31)."""

from __future__ import annotations

import math
import re
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Context, Decimal
from fractions import Fraction
from functools import lru_cache
from typing import Any

BUILTIN_FORMATS: dict[int, str] = {
    0: "General",
    1: "0",
    2: "0.00",
    3: "#,##0",
    4: "#,##0.00",
    5: '"$"#,##0_);\\("$"#,##0\\)',
    6: '"$"#,##0_);[Red]\\("$"#,##0\\)',
    7: '"$"#,##0.00_);\\("$"#,##0.00\\)',
    8: '"$"#,##0.00_);[Red]\\("$"#,##0.00\\)',
    9: "0%",
    10: "0.00%",
    11: "0.00E+00",
    12: "# ?/?",
    13: "# ??/??",
    # Excel shows the short date (14, 22) in the viewer's locale; use an unambiguous order.
    14: "yyyy/m/d",
    15: "d-mmm-yy",
    16: "d-mmm",
    17: "mmm-yy",
    18: "h:mm AM/PM",
    19: "h:mm:ss AM/PM",
    20: "h:mm",
    21: "h:mm:ss",
    22: "yyyy/m/d h:mm",
    27: 'yyyy"年"m"月"',
    28: 'm"月"d"日"',
    29: 'm"月"d"日"',
    30: "m-d-yy",
    31: 'yyyy"年"m"月"d"日"',
    32: 'h"时"mm"分"',
    33: 'h"时"mm"分"ss"秒"',
    34: '上午/下午h"时"mm"分"',
    35: '上午/下午h"时"mm"分"ss"秒"',
    36: 'yyyy"年"m"月"',
    37: "#,##0_);(#,##0)",
    38: "#,##0_);[Red](#,##0)",
    39: "#,##0.00_);(#,##0.00)",
    40: "#,##0.00_);[Red](#,##0.00)",
    41: '_(* #,##0_);_(* \\(#,##0\\);_(* "-"_);_(@_)',
    42: '_("$"* #,##0_);_("$"* \\(#,##0\\);_("$"* "-"_);_(@_)',
    43: '_(* #,##0.00_);_(* \\(#,##0.00\\);_(* "-"??_);_(@_)',
    44: '_("$"* #,##0.00_);_("$"* \\(#,##0.00\\);_("$"* "-"??_);_(@_)',
    45: "mm:ss",
    46: "[h]:mm:ss",
    47: "mm:ss.0",
    48: "##0.0E+0",
    49: "@",
    50: 'yyyy"年"m"月"',
    51: 'm"月"d"日"',
    52: 'yyyy"年"m"月"',
    53: 'm"月"d"日"',
    54: 'm"月"d"日"',
    55: '上午/下午h"时"mm"分"',
    56: '上午/下午h"时"mm"分"ss"秒"',
    57: 'yyyy"年"m"月"',
    58: 'm"月"d"日"',
}
SYSTEM_LONG_DATE = 'yyyy"年"m"月"d"日"'
SYSTEM_LONG_TIME = "h:mm:ss"
MAX_SERIAL = 2958465  # 9999-12-31
OVERFLOW_TEXT = "########"
MEMO_SIZE = 65536
EN_MONTHS = (
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
)
EN_DAYS = ("Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday")
ZH_MONTHS = ("一月", "二月", "三月", "四月", "五月", "六月", "七月", "八月", "九月", "十月", "十一月", "十二月")
ZH_DAYS = "日一二三四五六"
CONDITION_RE = re.compile(r"^\s*(<=|>=|<>|<|>|=)\s*(-?\d+(?:\.\d*)?(?:[eE][+-]?\d+)?)\s*$")
DECIMAL = Context(prec=1000, rounding=ROUND_HALF_UP)
EPOCH_1900 = date(1899, 12, 30)
EPOCH_1904 = date(1904, 1, 1)

Token = tuple[Any, ...]


def format_general(value: float) -> str:
    """Excel's General format, without the column-width rounding."""
    if value.is_integer() and abs(value) < 1e15:
        return str(int(value))
    text = repr(value)
    if "e" not in text and len(text.lstrip("-0.").replace(".", "")) <= 15:
        return text
    magnitude = abs(value)
    if 1e-9 <= magnitude < 1e15:
        text = format(Decimal(f"{value:.15g}"), "f")
        return text.rstrip("0").rstrip(".") if "." in text else text
    mantissa, _, exponent = f"{value:.14E}".partition("E")
    if "." in mantissa:
        mantissa = mantissa.rstrip("0").rstrip(".")
    sign = "-" if exponent.startswith("-") else "+"
    return f"{mantissa}E{sign}{exponent.lstrip('+-').rjust(2, '0')}"


def _split_sections(code: str) -> list[str]:
    sections: list[str] = []
    current: list[str] = []
    quoted = bracket = False
    index = 0
    while index < len(code):
        char = code[index]
        if quoted:
            quoted = char != '"'
        elif bracket:
            bracket = char != "]"
        elif char in "\\_*":
            current.append(code[index:index + 2])
            index += 2
            continue
        elif char == '"':
            quoted = True
        elif char == "[":
            bracket = True
        elif char == ";":
            sections.append("".join(current))
            current = []
            index += 1
            continue
        current.append(char)
        index += 1
    sections.append("".join(current))
    return sections


def _is_chinese_locale(locale: str) -> bool:
    code = locale.strip().lower()
    if code.startswith("zh"):
        return True
    try:
        lcid = int(code, 16)
    except ValueError:
        return False
    return (lcid & 0xFFFF & 0x3FF) == 0x04


def _tokenize(text: str) -> tuple[list[Token], tuple[str, float] | None, bool, str]:
    tokens: list[Token] = []
    condition: tuple[str, float] | None = None
    chinese = False
    system = ""
    index, length = 0, len(text)
    while index < length:
        char = text[index]
        lower = char.lower()
        if char == '"':
            end = text.find('"', index + 1)
            end = length if end < 0 else end
            tokens.append(("lit", text[index + 1:end]))
            index = end + 1
        elif char == "\\":
            tokens.append(("lit", text[index + 1:index + 2]))
            index += 2
        elif char == "_":
            tokens.append(("lit", " "))
            index += 2
        elif char == "*":
            tokens.append(("lit", " "))  # Repeat-to-fill: one space stands in for the padding.
            index += 2
        elif char == "[":
            end = text.find("]", index + 1)
            end = length if end < 0 else end
            inner = text[index + 1:end]
            index = end + 1
            folded = inner.lower()
            if folded and folded[0] in "hms" and folded == folded[0] * len(folded):
                tokens.append(("elapsed", folded[0], len(folded)))
            elif inner.startswith("$"):
                symbol, _, locale = inner[1:].partition("-")
                if symbol:
                    tokens.append(("lit", symbol))
                upper = locale.upper()
                if upper.endswith("F800") or upper == "X-SYSDATE":
                    system = SYSTEM_LONG_DATE
                elif upper.endswith("F400") or upper == "X-SYSTIME":
                    system = SYSTEM_LONG_TIME
                chinese = chinese or _is_chinese_locale(locale)
            elif match := CONDITION_RE.match(inner):
                condition = (match.group(1), float(match.group(2)))
            # Colours, [DBNum…] and other modifiers do not change the characters shown.
        elif text[index:index + 7].lower() == "general":
            tokens.append(("general",))
            index += 7
        elif char in "0#?":
            tokens.append(("digit", char))
            index += 1
        elif char in ".,%/@":
            tokens.append(({".": "dot", ",": "comma", "%": "percent", "/": "slash", "@": "text"}[char],))
            index += 1
        elif lower == "e" and index + 1 < length and text[index + 1] in "+-":
            tokens.append(("exp", char, text[index + 1]))
            index += 2
        elif text[index:index + 5].upper() == "AM/PM":
            tokens.append(("ampm", text[index:index + 5]))
            index += 5
        elif text[index:index + 3].upper() == "A/P":
            tokens.append(("ampm", text[index:index + 3]))
            index += 3
        elif text.startswith("上午/下午", index):
            tokens.append(("ampm", "上午/下午"))
            index += 5
        elif lower in "ymdhs" or (lower == "a" and text[index:index + 3].lower() == "aaa"):
            end = index
            while end < length and text[end].lower() == lower:
                end += 1
            tokens.append(("date", lower, end - index))
            index = end
        else:
            tokens.append(("lit", char))
            index += 1
    return tokens, condition, chinese, system


def _round(value: float, places: int) -> Decimal:
    # Excel keeps 15 significant digits and rounds half away from zero.
    return Decimal(f"{value:.15g}").quantize(Decimal(1).scaleb(-places), context=DECIMAL)


def _group(digits: str) -> str:
    head = len(digits) % 3 or 3
    return ",".join([digits[:head], *(digits[i:i + 3] for i in range(head, len(digits), 3))])


def _serial_date(days: int, date1904: bool) -> tuple[int, int, int]:
    if date1904:
        day = EPOCH_1904 + timedelta(days=days)
        return day.year, day.month, day.day
    if days == 0:
        return 1900, 1, 0
    if days == 60:  # Excel keeps Lotus 1-2-3's 29 February 1900.
        return 1900, 2, 29
    day = EPOCH_1900 + timedelta(days=days + 1 if days < 60 else days)
    return day.year, day.month, day.day


class _Section:
    def __init__(self, text: str) -> None:
        tokens, self.condition, self.chinese, system = _tokenize(text)
        if system:
            tokens, _condition, chinese, _system = _tokenize(system)
            self.chinese = self.chinese or chinese
        self.tokens = tokens
        kinds = {token[0] for token in tokens}
        if kinds & {"date", "ampm", "elapsed"}:
            self.kind = "date"
            self._compile_date()
        elif "digit" in kinds:
            self.kind = "number"
            self._compile_number()
        elif "general" in kinds:
            self.kind = "general"
        elif "text" in kinds:
            self.kind = "text"
        else:
            self.kind = "literal"

    # Dates and times -------------------------------------------------------
    def _compile_date(self) -> None:
        tokens: list[Token] = []
        source = self.tokens
        index = 0
        while index < len(source):
            token = source[index]
            if token[0] == "dot" and index + 1 < len(source) and source[index + 1] == ("digit", "0"):
                end = index + 1
                while end < len(source) and source[end] == ("digit", "0"):
                    end += 1
                tokens.append(("subsec", end - index - 1))
                index = end
                continue
            tokens.append(token)
            index += 1
        timed = [i for i, token in enumerate(tokens) if token[0] in ("date", "elapsed")]
        for position, index in enumerate(timed):
            token = tokens[index]
            if token[:2] != ("date", "m"):
                continue
            before = tokens[timed[position - 1]] if position else None
            after = tokens[timed[position + 1]] if position + 1 < len(timed) else None
            if (before and before[1] == "h") or (after and after[1] == "s"):
                tokens[index] = ("minute", token[2])
        self.tokens = tokens
        self.hour12 = any(token[0] == "ampm" for token in tokens)
        self.subsec = min(3, max((token[1] for token in tokens if token[0] == "subsec"), default=0))

    def render_date(self, value: float, date1904: bool) -> str:
        if value < 0 or value >= MAX_SERIAL + 1:
            return OVERFLOW_TEXT
        scale = 10 ** self.subsec
        units = round(value * 86400 * scale)
        days, remainder = divmod(units, 86400 * scale)
        seconds, fraction = divmod(remainder, scale)
        total_seconds = units // scale
        hour, minute, second = seconds // 3600, seconds // 60 % 60, seconds % 60
        try:
            year, month, day = _serial_date(int(days), date1904)
        except OverflowError:
            return OVERFLOW_TEXT
        weekday = (days + (1462 if date1904 else 0) + 6) % 7
        chinese = self.chinese
        parts: list[str] = []
        for token in self.tokens:
            kind = token[0]
            if kind == "date":
                letter, count = token[1], token[2]
                if letter == "y":
                    parts.append(f"{year % 100:02d}" if count <= 2 else f"{year:04d}")
                elif letter == "m":
                    if count <= 2:
                        parts.append(f"{month:0{count}d}")
                    elif chinese:
                        parts.append(f"{month}月" if count == 3 else ZH_MONTHS[month - 1])
                    else:
                        name = EN_MONTHS[month - 1]
                        parts.append(name[:3] if count == 3 else name[0] if count == 5 else name)
                elif letter == "d":
                    if count <= 2:
                        parts.append(f"{day:0{count}d}")
                    elif chinese:
                        parts.append(("周" if count == 3 else "星期") + ZH_DAYS[weekday])
                    else:
                        parts.append(EN_DAYS[weekday][:3] if count == 3 else EN_DAYS[weekday])
                elif letter == "a":
                    parts.append(("" if count == 3 else "星期") + ZH_DAYS[weekday])
                elif letter == "h":
                    shown = (hour % 12 or 12) if self.hour12 else hour
                    parts.append(f"{shown:0{min(count, 2)}d}")
                elif letter == "s":
                    parts.append(f"{second:0{min(count, 2)}d}")
            elif kind == "minute":
                parts.append(f"{minute:0{min(token[1], 2)}d}")
            elif kind == "elapsed":
                total = {"h": total_seconds // 3600, "m": total_seconds // 60, "s": total_seconds}[token[1]]
                parts.append(str(total).rjust(token[2], "0"))
            elif kind == "subsec":
                parts.append("." + str(fraction).rjust(self.subsec, "0")[:token[1]])
            elif kind == "ampm":
                morning, _, evening = ("上午/下午" if chinese and token[1].upper() == "AM/PM" else token[1]).partition("/")
                parts.append(morning if hour < 12 else evening)
            else:
                parts.append(_literal(token))
        return "".join(parts)

    # Numbers ---------------------------------------------------------------
    def _compile_number(self) -> None:
        tokens = self.tokens
        self.percent = sum(token[0] == "percent" for token in tokens)
        self.exp_index = next((i for i, token in enumerate(tokens) if token[0] == "exp"), None)
        self.fraction: dict[str, Any] | None = None
        digits = [i for i, token in enumerate(tokens) if token[0] == "digit"]
        slash = next(
            (i for i, token in enumerate(tokens) if token[0] == "slash" and i > digits[0]),
            None,
        ) if self.exp_index is None else None
        if slash is not None:
            self._compile_fraction(slash)
        mantissa_end = self.exp_index if self.exp_index is not None else len(tokens)
        self.dot_index = next(
            (i for i, token in enumerate(tokens[:mantissa_end]) if token[0] == "dot"),
            None,
        ) if self.fraction is None else None
        int_end = self.dot_index if self.dot_index is not None else mantissa_end
        self.int_digits = [i for i in digits if i < int_end]
        self.dec_digits = [i for i in digits if int_end < i < mantissa_end]
        self.exp_digits = [i for i in digits if i > mantissa_end]
        self.literal_commas: set[int] = set()
        self.scale = 0
        self.grouping = False
        last_int = self.int_digits[-1] if self.int_digits else -1
        for index, token in enumerate(tokens):
            if token[0] != "comma":
                continue
            if self.int_digits and self.int_digits[0] < index < last_int:
                self.grouping = True
            elif index > last_int >= 0 or (self.dec_digits and index > self.dec_digits[-1]):
                previous = tokens[index - 1]
                if previous[0] == "digit" or (previous[0] == "comma" and index - 1 not in self.literal_commas):
                    self.scale += 1
                else:
                    self.literal_commas.add(index)
            else:
                self.literal_commas.add(index)
        self.simple = self._simple_layout()

    def _simple_layout(self) -> tuple[str, int, str, str] | None:
        """Prefix, decimals, Decimal format spec and suffix for plain layouts such as "¥"#,##0.00%."""
        tokens = self.tokens
        if self.exp_index is not None or self.fraction is not None or self.scale or self.literal_commas:
            return None
        ints = [tokens[i][1] for i in self.int_digits]
        if not ints or ints[-1] != "0" or "0" in ints[:-1] or "?" in ints:
            return None
        if any(tokens[i][1] != "0" for i in self.dec_digits) or (self.dot_index is not None and not self.dec_digits):
            return None
        first, last = self.int_digits[0], (self.dec_digits or self.int_digits)[-1]
        if any(token[0] not in ("digit", "comma", "dot") for token in tokens[first:last + 1]):
            return None
        prefix = "".join(_literal(token) for token in tokens[:first])
        suffix = "".join(_literal(token) for token in tokens[last + 1:])
        return prefix, len(self.dec_digits), ",f" if self.grouping else "f", suffix

    def _compile_fraction(self, slash: int) -> None:
        tokens = self.tokens
        numerator: list[int] = []
        index = slash - 1
        while index >= 0 and tokens[index][0] == "digit":
            numerator.insert(0, index)
            index -= 1
        if not numerator:
            return
        whole = [i for i in range(index + 1) if tokens[i][0] == "digit"]
        denominator: list[int] = []
        fixed = ""
        index = slash + 1
        if index < len(tokens) and tokens[index][0] == "lit" and tokens[index][1][:1] in "123456789":
            while index < len(tokens) and (
                (tokens[index][0] == "lit" and tokens[index][1].isdigit()) or tokens[index] == ("digit", "0")
            ):
                fixed += tokens[index][1] if tokens[index][0] == "lit" else "0"
                tokens[index] = ("lit", "")
                index += 1
            tokens[slash + 1] = ("lit", fixed)
        else:
            while index < len(tokens) and tokens[index][0] == "digit":
                denominator.append(index)
                index += 1
        self.fraction = {
            "slash": slash,
            "whole": whole,
            "numerator": numerator,
            "denominator": denominator,
            "fixed": int(fixed) if fixed else 0,
            "fixed_index": slash + 1 if fixed else -1,
        }

    @staticmethod
    def _fill(tokens: list[Token], indices: list[int], digits: str, assigned: dict[int, str]) -> None:
        """Fill integer placeholders from the right; the leftmost one takes any extra digits."""
        remaining = list(digits)
        for index in reversed(indices):
            if remaining:
                assigned[index] = remaining.pop()
            else:
                placeholder = tokens[index][1]
                assigned[index] = "0" if placeholder == "0" else " " if placeholder == "?" else ""
        if remaining and indices:
            assigned[indices[0]] = "".join(remaining) + assigned[indices[0]]

    def _fill_integer(self, digits: str, assigned: dict[int, str]) -> str:
        tokens, indices = self.tokens, self.int_digits
        if not indices:
            return digits
        if not self.grouping:
            self._fill(tokens, indices, digits, assigned)
            return ""
        zeros = sum(tokens[i][1] == "0" for i in indices)
        digits = digits.rjust(zeros, "0")
        for index in indices:
            assigned[index] = ""
        assigned[indices[0]] = _group(digits) if digits else ""
        return ""

    def _fill_decimals(self, digits: str, assigned: dict[int, str]) -> None:
        tokens, indices = self.tokens, self.dec_digits
        digits = digits.ljust(len(indices), "0")
        shown = [digits[position] for position in range(len(indices))]
        for position in range(len(indices) - 1, -1, -1):
            placeholder = tokens[indices[position]][1]
            if shown[position] != "0" or placeholder == "0":
                break
            shown[position] = "" if placeholder == "#" else " "
        for position, index in enumerate(indices):
            assigned[index] = shown[position]

    def render_number(self, value: float) -> str:
        value *= 100 ** self.percent
        value /= 1000 ** self.scale
        if self.simple is not None:
            prefix, places, spec, suffix = self.simple
            return prefix + format(_round(value, places), spec) + suffix
        assigned: dict[int, str] = {}
        overflow = ""
        exponent_text = ""
        hide_fraction = False
        if self.fraction is not None:
            hide_fraction = self._render_fraction(value, assigned)
        else:
            if self.exp_index is not None:
                value, exponent = self._scientific(value)
                sign = self.tokens[self.exp_index]
                exponent_text = sign[1] + ("-" if exponent < 0 else "+" if sign[2] == "+" else "")
                self._fill(self.tokens, self.exp_digits, str(abs(exponent)), assigned)
            integer, _, decimals = format(_round(value, len(self.dec_digits)), "f").partition(".")
            overflow = self._fill_integer("" if integer == "0" else integer, assigned)
            self._fill_decimals(decimals, assigned)
        parts: list[str] = []
        fraction = self.fraction or {}
        for index, token in enumerate(self.tokens):
            kind = token[0]
            if kind == "digit":
                parts.append(assigned.get(index, ""))
            elif kind == "dot":
                parts.append(overflow + "." if index == self.dot_index else ".")
            elif kind == "comma":
                parts.append("," if index in self.literal_commas else "")
            elif kind == "percent":
                parts.append("%")
            elif kind == "exp":
                parts.append(exponent_text)
            elif kind == "slash":
                parts.append("" if hide_fraction and index == fraction.get("slash") else "/")
            elif kind == "lit":
                if not (hide_fraction and index == fraction.get("fixed_index")):
                    parts.append(token[1])
        if overflow and self.dot_index is None:
            parts.insert(0, overflow)
        return "".join(parts)

    def _scientific(self, value: float) -> tuple[float, int]:
        if value == 0:
            return 0.0, 0
        width = len(self.int_digits)
        exponent = math.floor(math.log10(value))
        engineering = width > 1 and any(self.tokens[i][1] == "#" for i in self.int_digits)
        step = width if engineering else 1
        exponent = exponent // width * width if engineering else exponent - max(width, 1) + 1
        limit = Decimal(10) ** (width if engineering else max(width, 1))
        while True:
            mantissa = Decimal(f"{value:.15g}").scaleb(-exponent, context=DECIMAL)
            if _round(float(mantissa), len(self.dec_digits)) < limit:
                return float(mantissa), exponent
            exponent += step

    def _render_fraction(self, value: float, assigned: dict[int, str]) -> bool:
        spec = self.fraction or {}
        whole_indices, fixed = spec["whole"], spec["fixed"]
        whole = int(value) if whole_indices else 0
        remainder = value - whole
        if fixed:
            numerator = int(_round(remainder * fixed, 0))
            denominator = fixed
        else:
            limit = 10 ** len(spec["denominator"]) - 1
            approximation = Fraction(remainder).limit_denominator(max(limit, 1))
            numerator, denominator = approximation.numerator, approximation.denominator
        if whole_indices and numerator and numerator == denominator:
            whole, numerator = whole + 1, 0
        hide = bool(whole_indices) and numerator == 0
        if whole_indices:
            self._fill(self.tokens, whole_indices, str(whole) if whole or hide else "", assigned)
        if hide:
            for index in spec["numerator"] + spec["denominator"]:
                assigned[index] = ""
            return True
        self._fill(self.tokens, spec["numerator"], str(numerator), assigned)
        for position, index in enumerate(spec["denominator"]):
            assigned[index] = str(denominator) if position == 0 else ""
        return False


LITERAL_MARKS = {"dot": ".", "comma": ",", "percent": "%", "slash": "/"}


def _literal(token: Token) -> str:
    """Text of a token that has no number or date meaning in its section."""
    kind = token[0]
    if kind == "lit":
        return token[1]
    if kind == "digit":
        return "0" if token[1] == "0" else ""
    if kind == "exp":
        return token[1] + token[2]
    return LITERAL_MARKS.get(kind, "")


def _condition_matches(condition: tuple[str, float], value: float) -> bool:
    operator, threshold = condition
    return {
        "<": value < threshold,
        "<=": value <= threshold,
        ">": value > threshold,
        ">=": value >= threshold,
        "=": value == threshold,
        "<>": value != threshold,
    }[operator]


class NumberFormat:
    def __init__(self, code: str) -> None:
        self.code = code
        sections = [_Section(text) for text in _split_sections(code)[:4]]
        last = sections[-1]
        if last.kind == "text" or (len(sections) == 4 and any(token[0] == "text" for token in last.tokens)):
            self.text_section: _Section | None = last
            sections = sections[:-1]
        else:
            self.text_section = None
        self.sections = sections or [_Section("General")]
        self.conditional = any(section.condition for section in self.sections[:2])
        self.is_date = self.sections[0].kind == "date"
        # Columns repeat values (dates, round amounts); remember recent results per date system.
        self._memo: tuple[dict[float, str], dict[float, str]] = ({}, {})

    def _pick(self, value: float) -> tuple[_Section | None, bool]:
        """Return the section for a value and whether Excel adds a minus sign."""
        sections = self.sections
        if self.conditional:
            for section in sections[:2]:
                if section.condition and _condition_matches(section.condition, value):
                    operator, threshold = section.condition
                    explicit_negative = operator in ("<", "<=") and threshold <= 0
                    return section, value < 0 and not explicit_negative
            rest = [section for section in sections[:3] if not section.condition]
            return (rest[0] if rest else None), value < 0
        if value < 0 and len(sections) >= 2:
            return sections[1], False
        if value == 0 and len(sections) >= 3:
            return sections[2], False
        return sections[0], value < 0

    def format_number(self, value: float, date1904: bool = False) -> str:
        memo = self._memo[date1904]
        text = memo.get(value)
        if text is None:
            if len(memo) >= MEMO_SIZE:
                memo.clear()
            text = memo[value] = self._format_number(value, date1904)
        return text

    def _format_number(self, value: float, date1904: bool) -> str:
        if not math.isfinite(value):
            return format_general(value)
        section, minus = self._pick(value)
        if section is None:
            return OVERFLOW_TEXT
        number = abs(value)
        kind = section.kind
        if kind == "date":
            if minus:
                return OVERFLOW_TEXT
            text = section.render_date(number, date1904)
        elif kind == "number":
            text = section.render_number(number)
        elif kind in ("general", "text"):
            general = format_general(number)
            text = "".join(general if token[0] in ("general", "text") else _literal(token) for token in section.tokens)
        else:
            text = "".join(_literal(token) for token in section.tokens)
        text = text.strip()
        return f"-{text}" if minus and text else text

    def format_text(self, text: str) -> str:
        section = self.text_section
        if section is None:
            return text
        return "".join(text if token[0] == "text" else _literal(token) for token in section.tokens).strip()


@lru_cache(maxsize=512)
def compile_format(code: str) -> NumberFormat:
    return NumberFormat(code)

from __future__ import annotations

import math
import unicodedata
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from typing import Iterable, Literal, cast


ProviderKind = Literal["openai_official", "claude_official", "base_url", "unknown"]
UsageProvider = Literal["codex", "claude"]
KNOWN_USAGE_PROVIDERS = ("codex", "claude")
GENERAL_CODEX_RATE_LIMIT_ID = "codex"
SECONDARY_CODEX_RATE_LIMIT_ID = "codex_bengalfox"
GPT_RESERVE_RATE_LIMIT_ID = "base_model_inference"
KNOWN_CODEX_RATE_LIMIT_IDS = (
    GENERAL_CODEX_RATE_LIMIT_ID,
    SECONDARY_CODEX_RATE_LIMIT_ID,
    GPT_RESERVE_RATE_LIMIT_ID,
)
GENERAL_CLAUDE_RATE_LIMIT_ID = "claude"
CLAUDE_OVERAGE_RATE_LIMIT_ID = "claude_overage_included"
SQLITE_INT64_MAX = 2**63 - 1
MAX_ORIGIN_LABEL_LENGTH = 64
_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
_LATE_READING_MAX_DELAY = timedelta(minutes=5)
# A larger drop inside one window is a refill, which both services have made.
_LATE_READING_MAX_DROP_PERCENT = 5.0
# Codex reports the reset of one and the same window a few seconds apart.
_SAME_WINDOW_RESET_TOLERANCE = timedelta(minutes=2)


def epoch_milliseconds(value: datetime) -> int:
    """Exact integer milliseconds; float timestamps could shift a sample by 1 ms."""

    delta = value.astimezone(timezone.utc) - _EPOCH
    return delta.days * 86_400_000 + delta.seconds * 1_000 + delta.microseconds // 1_000


def epoch_seconds(value: datetime) -> int:
    delta = value.astimezone(timezone.utc) - _EPOCH
    return delta.days * 86_400 + delta.seconds


def datetime_from_epoch_milliseconds(value: int) -> datetime:
    return _EPOCH + timedelta(milliseconds=value)


def datetime_from_epoch_seconds(value: int) -> datetime:
    return _EPOCH + timedelta(seconds=value)


def normalize_origin_label(value: object) -> str | None:
    """Return a short printable machine label, or ``None`` for a local sample."""

    if not isinstance(value, str):
        return None
    printable = "".join(char for char in value if unicodedata.category(char)[0] != "C")
    label = " ".join(printable.split())[:MAX_ORIGIN_LABEL_LENGTH].rstrip()
    return label or None


def normalize_usage_provider(value: object) -> UsageProvider:
    normalized = str(value or "").strip().lower()
    if normalized not in KNOWN_USAGE_PROVIDERS:
        raise ValueError("不支持的额度 Provider")
    return cast(UsageProvider, normalized)


def normalize_credits_balance(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    normalized = value.strip()
    if not normalized:
        return None
    try:
        parsed = Decimal(normalized)
    except InvalidOperation:
        return None
    if not parsed.is_finite() or parsed < 0:
        return None
    return normalized


@dataclass(frozen=True, slots=True)
class CodexRateLimitSample:
    sampled_at: datetime
    used_percent: float
    window_minutes: int
    resets_at: datetime
    plan_type: str | None = None
    limit_id: str = GENERAL_CODEX_RATE_LIMIT_ID
    credits_balance: str | None = None
    # Machine label of an imported sample; ``None`` marks a sample taken here.
    origin: str | None = None

    def __post_init__(self) -> None:
        for field_name in ("sampled_at", "resets_at"):
            value = getattr(self, field_name)
            if (
                not isinstance(value, datetime)
                or value.tzinfo is None
                or value.utcoffset() is None
            ):
                raise ValueError(f"{field_name} 必须是带时区的时间")
            try:
                timestamp = value.timestamp()
            except (OSError, OverflowError, ValueError) as exc:
                raise ValueError(f"{field_name} 无效") from exc
            if not math.isfinite(timestamp) or timestamp < 0:
                raise ValueError(f"{field_name} 无效")
        if (
            isinstance(self.used_percent, bool)
            or not isinstance(self.used_percent, (int, float))
            or (
                isinstance(self.used_percent, float)
                and not math.isfinite(self.used_percent)
            )
            or not 0 <= self.used_percent <= 100
        ):
            raise ValueError("used_percent 必须在 0 到 100 之间")
        object.__setattr__(self, "used_percent", float(self.used_percent))
        if (
            isinstance(self.window_minutes, bool)
            or not isinstance(self.window_minutes, int)
            or self.window_minutes <= 0
            or self.window_minutes > SQLITE_INT64_MAX
        ):
            raise ValueError("window_minutes 必须是 SQLite 有符号 64 位正整数")
        if self.plan_type is not None and not isinstance(self.plan_type, str):
            raise ValueError("plan_type 必须是字符串或空值")
        if self.credits_balance is not None:
            normalized_credits_balance = normalize_credits_balance(self.credits_balance)
            if normalized_credits_balance is None:
                raise ValueError("credits_balance 必须是非负十进制字符串或空值")
            object.__setattr__(self, "credits_balance", normalized_credits_balance)
        normalized_limit_id = str(self.limit_id or "").strip()
        if not normalized_limit_id:
            raise ValueError("limit_id 不能为空")
        object.__setattr__(self, "limit_id", normalized_limit_id)
        if self.origin is not None and not isinstance(self.origin, str):
            raise ValueError("origin 必须是字符串或空值")
        object.__setattr__(self, "origin", normalize_origin_label(self.origin))


def without_late_readings(samples: Iterable[CodexRateLimitSample]) -> tuple[CodexRateLimitSample, ...]:
    """Leave out readings that were already outdated when they arrived.

    ``samples`` are in time order. Neither service says when it computed a
    percentage, so a sample carries the time it was read. With several turns
    running, an older value can be read after a newer one and would show as
    quota coming back. Usage only grows within a window: a slightly lower value
    soon after a higher one is the older of the two. One that lasts longer than
    the delay is kept, because the service did correct it.
    """

    kept: list[CodexRateLimitSample] = []
    latest_by_series: dict[tuple[str, int], CodexRateLimitSample] = {}
    for sample in samples:
        series = (sample.limit_id, sample.window_minutes)
        latest = latest_by_series.get(series)
        if (
            latest is not None
            and 0 < latest.used_percent - sample.used_percent <= _LATE_READING_MAX_DROP_PERCENT
            and sample.sampled_at - latest.sampled_at <= _LATE_READING_MAX_DELAY
            and abs(sample.resets_at - latest.resets_at) <= _SAME_WINDOW_RESET_TOLERANCE
        ):
            continue
        latest_by_series[series] = sample
        kept.append(sample)
    return tuple(kept)


@dataclass(frozen=True, slots=True)
class ProviderInfo:
    """A safe provider identity; raw TOML contents are never retained."""

    key: str
    kind: ProviderKind
    base_url: str | None
    resolution: str = "resolved"


DayLike = date | datetime | int | str


def day_number(value: DayLike) -> int:
    """Return a ``YYYYMMDD`` day key in the server's local calendar."""

    if isinstance(value, datetime):
        if value.tzinfo is not None:
            value = value.astimezone()
        value = value.date()
    if isinstance(value, date):
        return value.year * 10_000 + value.month * 100 + value.day
    if isinstance(value, bool):
        raise ValueError("日期不能是布尔值")
    if isinstance(value, int):
        text = str(value)
    elif isinstance(value, str):
        text = value.strip().replace("-", "")
    else:
        raise ValueError("日期格式无效")
    if len(text) != 8 or not text.isdigit():
        raise ValueError("日期必须是 YYYY-MM-DD 或 YYYYMMDD")
    parsed = date(int(text[:4]), int(text[4:6]), int(text[6:]))
    return parsed.year * 10_000 + parsed.month * 100 + parsed.day


def day_from_number(value: int) -> date:
    text = str(value)
    if len(text) != 8 or not text.isdigit():
        raise ValueError("数据库中的日期无效")
    return date(int(text[:4]), int(text[4:6]), int(text[6:]))

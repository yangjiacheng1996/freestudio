"""Small, dependency-free five-field cron parser and next-run calculator."""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

_MONTH_NAMES = {
    "jan": 1,
    "feb": 2,
    "mar": 3,
    "apr": 4,
    "may": 5,
    "jun": 6,
    "jul": 7,
    "aug": 8,
    "sep": 9,
    "oct": 10,
    "nov": 11,
    "dec": 12,
}
_WEEKDAY_NAMES = {"sun": 0, "mon": 1, "tue": 2, "wed": 3, "thu": 4, "fri": 5, "sat": 6}


@dataclass(frozen=True)
class CronField:
    values: frozenset[int]
    any: bool


@dataclass(frozen=True)
class CronExpression:
    minute: CronField
    hour: CronField
    day: CronField
    month: CronField
    weekday: CronField


def _number(raw: str, names: dict[str, int] | None) -> int:
    lowered = raw.lower()
    if names and lowered in names:
        return names[lowered]
    try:
        return int(raw)
    except ValueError as exc:
        raise ValueError(f"非法 cron 数值：{raw}") from exc


def _field(
    raw: str,
    minimum: int,
    maximum: int,
    names: dict[str, int] | None = None,
    weekday: bool = False,
) -> CronField:
    if not raw:
        raise ValueError("cron 字段不能为空")
    if raw == "*":
        return CronField(frozenset(range(minimum, maximum + 1)), True)
    values: set[int] = set()
    for part in raw.split(","):
        if not part:
            raise ValueError("cron 列表包含空项")
        base, separator, step_raw = part.partition("/")
        if separator and (not step_raw or "/" in step_raw):
            raise ValueError(f"非法 cron step：{part}")
        step = 1
        if separator:
            try:
                step = int(step_raw)
            except ValueError as exc:
                raise ValueError(f"非法 cron step：{part}") from exc
            if step <= 0:
                raise ValueError("cron step 必须大于 0")
        if base == "*":
            start, end = minimum, maximum
        elif "-" in base:
            start_raw, end_raw = base.split("-", 1)
            start = _number(start_raw, names)
            end = _number(end_raw, names)
            if start > end:
                raise ValueError(f"cron 范围起点大于终点：{base}")
        else:
            start = _number(base, names)
            end = maximum if separator else start
        if start < minimum or end > maximum:
            raise ValueError(f"cron 字段越界：{part}")
        values.update(range(start, end + 1, step))
    if weekday:
        values = {0 if value == 7 else value for value in values}
    if not values:
        raise ValueError("cron 字段没有有效值")
    return CronField(frozenset(values), False)


def parse_cron(expression: str) -> CronExpression:
    if not isinstance(expression, str):
        raise ValueError("cron 必须是字符串")
    parts = expression.strip().split()
    if len(parts) != 5:
        raise ValueError("cron 必须严格使用五段式：分 时 日 月 星期")
    if any(marker in expression for marker in ("@", "?", "L", "W", "#", "H")):
        raise ValueError("不支持 @、L、W、#、H 等扩展语法")
    return CronExpression(
        minute=_field(parts[0], 0, 59),
        hour=_field(parts[1], 0, 23),
        day=_field(parts[2], 1, 31),
        month=_field(parts[3], 1, 12, _MONTH_NAMES),
        weekday=_field(parts[4], 0, 7, _WEEKDAY_NAMES, weekday=True),
    )


_UTC_ALIASES = frozenset({"UTC", "ETC/UTC", "GMT", "Z", "ETC/GMT"})


def resolve_timezone(value: str | None):
    if value is None or not value.strip():
        return datetime.now().astimezone().tzinfo
    key = value.strip()
    if key.upper() in _UTC_ALIASES:
        return UTC
    try:
        return ZoneInfo(key)
    except ZoneInfoNotFoundError as exc:
        raise ValueError(f"非法时区：{value}") from exc


def _timezone(value: str | None):
    return resolve_timezone(value)


def _day_matches(candidate: datetime, expression: CronExpression) -> bool:
    day_match = candidate.day in expression.day.values
    weekday = (candidate.weekday() + 1) % 7
    weekday_match = weekday in expression.weekday.values
    if expression.day.any and expression.weekday.any:
        return True
    if expression.day.any:
        return weekday_match
    if expression.weekday.any:
        return day_match
    return day_match or weekday_match


def next_run(
    expression: str, timezone: str | None = None, after: datetime | None = None
) -> datetime | None:
    """Return the next matching local time, or None when no occurrence exists."""
    parsed = parse_cron(expression)
    tz = _timezone(timezone)
    if after is None:
        current = datetime.now(tz)
    elif after.tzinfo is None:
        current = after.replace(tzinfo=tz)
    else:
        current = after.astimezone(tz)
    candidate = current.replace(second=0, microsecond=0) + timedelta(minutes=1)
    deadline = candidate + timedelta(days=366 * 10)
    iterations = 0
    while candidate <= deadline and iterations < 1_000_000:
        iterations += 1
        if candidate.month not in parsed.month.values:
            next_month = candidate.replace(day=1, hour=0, minute=0) + timedelta(days=32)
            candidate = next_month.replace(day=1)
            continue
        if not _day_matches(candidate, parsed):
            candidate = (candidate + timedelta(days=1)).replace(hour=0, minute=0)
            continue
        if candidate.hour not in parsed.hour.values:
            candidate = (candidate + timedelta(hours=1)).replace(minute=0)
            continue
        if candidate.minute not in parsed.minute.values:
            candidate += timedelta(minutes=1)
            continue
        return candidate
    return None


def default_timezone() -> str:
    tz = datetime.now().astimezone().tzinfo
    key = getattr(tz, "key", None)
    candidates = [key, os.environ.get("TZ")]
    try:
        candidates.append(Path("/etc/timezone").read_text(encoding="utf-8").strip())
    except OSError:
        pass
    for candidate in candidates:
        if not candidate:
            continue
        try:
            resolve_timezone(candidate)
        except ValueError:
            continue
        return candidate.strip()
    return "UTC"

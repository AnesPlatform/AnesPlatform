from __future__ import annotations

from datetime import date, datetime, time, timedelta
import math
import re
import uuid
from typing import Any, Iterable

from dateutil import parser as date_parser


def new_id(length: int = 8) -> str:
    return uuid.uuid4().hex[:length]


def is_blank(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, float) and math.isnan(value):
        return True
    return str(value).strip() == ""


def truthy(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"true", "1", "yes", "نعم", "موافق"}


def split_multi(value: Any) -> list[str]:
    if is_blank(value):
        return []
    return [part.strip() for part in re.split(r"\s*,\s*|\s*،\s*", str(value)) if part.strip()]


def excel_serial_to_datetime(value: float) -> datetime:
    # Google/Excel serial epoch compatible for the serials used in the attached workbook.
    return datetime(1899, 12, 30) + timedelta(days=float(value))


def parse_datetime(value: Any) -> datetime | None:
    if is_blank(value):
        return None
    if isinstance(value, datetime):
        return value
    if isinstance(value, date):
        return datetime.combine(value, time.min)
    if isinstance(value, (int, float)):
        try:
            return excel_serial_to_datetime(float(value))
        except Exception:
            return None
    text = str(value).strip()
    try:
        if re.fullmatch(r"\d+(?:\.\d+)?", text):
            return excel_serial_to_datetime(float(text))
        return date_parser.parse(text, dayfirst=False)
    except Exception:
        try:
            return date_parser.parse(text, dayfirst=True)
        except Exception:
            return None


def parse_date(value: Any) -> date | None:
    dt = parse_datetime(value)
    return dt.date() if dt else None


def parse_time(value: Any) -> time | None:
    if is_blank(value):
        return None
    if isinstance(value, time):
        return value
    if isinstance(value, datetime):
        return value.time().replace(microsecond=0)
    if isinstance(value, (int, float)):
        seconds = round((float(value) % 1) * 86400)
        seconds %= 86400
        return time(seconds // 3600, (seconds % 3600) // 60, seconds % 60)
    text = str(value).strip()
    for fmt in ("%H:%M:%S", "%H:%M"):
        try:
            return datetime.strptime(text, fmt).time()
        except ValueError:
            pass
    dt = parse_datetime(text)
    return dt.time().replace(microsecond=0) if dt else None


def fmt_date(value: date | datetime | None) -> str:
    if value is None:
        return ""
    d = value.date() if isinstance(value, datetime) else value
    return d.strftime("%m/%d/%Y")


def fmt_datetime(value: datetime | None) -> str:
    return value.strftime("%m/%d/%Y %H:%M:%S") if value else ""


def fmt_time(value: time | datetime | None) -> str:
    if value is None:
        return ""
    t = value.time() if isinstance(value, datetime) else value
    return t.strftime("%H:%M:%S")


def combine_date_time(d: date, t: time) -> datetime:
    return datetime.combine(d, t)


def safe_float(value: Any, default: float | None = None) -> float | None:
    if is_blank(value):
        return default
    try:
        return float(value)
    except Exception:
        return default


def safe_int(value: Any, default: int | None = None) -> int | None:
    v = safe_float(value)
    return int(v) if v is not None else default


def index_by(rows: Iterable[dict[str, Any]], key: str) -> dict[str, dict[str, Any]]:
    return {str(r.get(key, "")): r for r in rows if not is_blank(r.get(key))}

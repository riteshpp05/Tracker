import re
import uuid
import datetime
from decimal import Decimal, ROUND_HALF_UP
from django.urls import re_path

UUID_RE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$",
    re.IGNORECASE,
)


def ep(route: str, view, name: str = None):
    """Register route supporting Django path converters and optional trailing slash."""
    cleaned = route.strip("/")
    if not cleaned:
        return re_path(r"^$", view, name=name)
    # Convert <str:param>, <slug:param>, <uuid:param>, <int:param>, or <param> to named regex groups
    regex = re.sub(r"<int:([a-zA-Z_][a-zA-Z0-9_]*)>", r"(?P<\1>[0-9]+)", cleaned)
    regex = re.sub(r"<(?:[a-zA-Z_]+:)?([a-zA-Z_][a-zA-Z0-9_]*)>", r"(?P<\1>[^/]+)", regex)
    return re_path(rf"^{regex}/?$", view, name=name)


def is_valid_uuid(val) -> bool:
    if not val:
        return False
    return bool(UUID_RE.match(str(val).strip()))


def js_round(value) -> int:
    """Replicate JS Math.round (half-up for positives, away-from-zero semantics on positive INR)."""
    if value is None:
        return 0
    d = Decimal(str(float(value)))
    if d >= 0:
        return int(d.quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    # JS Math.round(-x.5) rounds toward +infinity (-1.5 -> -1)
    frac = d - d.to_integral_value(rounding="ROUND_FLOOR")
    if frac >= Decimal("0.5"):
        return int(d.to_integral_value(rounding="ROUND_CEILING"))
    return int(d.to_integral_value(rounding="ROUND_FLOOR"))


def round2(value) -> float:
    return float(Decimal(str(float(value or 0))).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def hhmm_to_minutes(val):
    """Parse 'HH:MM', 'HH.MM', or integer minutes; mirrors Express timeUtils."""
    if val is None or val == "":
        return None
    if isinstance(val, int) and not isinstance(val, bool):
        return val
    if isinstance(val, float):
        return int(round(val))
    s = str(val).strip()
    if ":" in s:
        parts = s.split(":")
        if len(parts) != 2:
            return None
        try:
            h = int(parts[0])
            m = int(parts[1])
        except ValueError:
            return None
        if h < 0 or m < 0 or m >= 60:
            return None
        return h * 60 + m
    if "." in s:
        parts = s.split(".")
        if len(parts) == 2:
            try:
                h = int(parts[0])
                m = int(parts[1])
                if h >= 0 and 0 <= m < 60:
                    return h * 60 + m
            except ValueError:
                pass
    try:
        return int(round(float(s)))
    except ValueError:
        return None


def parse_hours_or_minutes_input(val) -> int:
    res = hhmm_to_minutes(val)
    return res if res is not None else 0


def minutes_to_hhmm(minutes) -> str:
    if minutes is None:
        return "00:00"
    total = int(round(float(minutes)))
    sign = "-" if total < 0 else ""
    total = abs(total)
    h = total // 60
    m = total % 60
    return f"{sign}{h:02d}:{m:02d}"


def minutes_to_readable(minutes) -> str:
    if not minutes:
        return "0 mins"
    total = int(round(float(minutes)))
    h = total // 60
    m = total % 60
    if h > 0 and m > 0:
        return f"{h}h {m}m"
    if h > 0:
        return f"{h}h"
    return f"{m}m"


def to_float(val, default=0.0) -> float:
    if val is None or val == "":
        return default
    return float(val)


def to_int(val, default=0) -> int:
    if val is None or val == "":
        return default
    return int(float(val))


def iso_date(val):
    if val is None:
        return None
    if isinstance(val, datetime.datetime):
        return val.date().isoformat()
    if isinstance(val, datetime.date):
        return val.isoformat()
    return str(val).split("T")[0]


def iso_dt(val):
    if val is None:
        return None
    if isinstance(val, datetime.datetime):
        return val.isoformat()
    if isinstance(val, datetime.date):
        return val.isoformat()
    return str(val)

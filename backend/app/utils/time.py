"""Store UTC, show Asia/Kolkata, financial year April to March (blueprint §14)."""
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")


def now_utc() -> datetime:
    return datetime.now(UTC)


def today_ist() -> date:
    return datetime.now(IST).date()


def financial_year(moment: datetime | None = None) -> str:
    """April 2026 to March 2027 -> '2026-27'."""
    d = (moment or now_utc()).astimezone(IST).date()
    start = d.year if d.month >= 4 else d.year - 1
    return f"{start}-{str(start + 1)[-2:]}"


def ist_day_bounds(start: date, end: date) -> tuple[datetime, datetime]:
    """[start 00:00 IST, end+1 00:00 IST) as UTC datetimes, for 'from'..'to' inclusive date ranges."""
    lo = datetime.combine(start, time.min, IST).astimezone(UTC)
    hi = datetime.combine(end + timedelta(days=1), time.min, IST).astimezone(UTC)
    return lo, hi

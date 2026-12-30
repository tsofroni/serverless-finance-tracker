"""Validation for how often a recurring expense or income repeats.

A recurrence is stored as {"interval": <int>, "unit": "week"|"month"|"year"},
e.g. {"interval": 2, "unit": "month"} means "every 2 months".

A recurring transaction also stores nextDue (YYYY-MM-DD): the date of the
next copy the recurring-generator Lambda will add.
"""
import calendar
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

UNITS = ("week", "month", "year")
MAX_INTERVAL = {"week": 52, "month": 24, "year": 10}
DEFAULT = {"interval": 1, "unit": "month"}


def parse_recurrence(body):
    """Return (recurring, recurrence, error_message) from a request body.

    recurrence is None when the transaction is not recurring. A recurring
    request without a recurrence (older clients) defaults to monthly.
    """
    recurring = bool(body.get("recurring", False))
    if not recurring:
        return False, None, None

    raw = body.get("recurrence")
    if raw is None:
        return True, {"interval": Decimal(DEFAULT["interval"]), "unit": DEFAULT["unit"]}, None
    if not isinstance(raw, dict):
        return True, None, "recurrence must be an object with interval and unit"

    unit = raw.get("unit")
    if unit not in UNITS:
        return True, None, f"recurrence.unit must be one of: {', '.join(UNITS)}"

    interval = raw.get("interval")
    if isinstance(interval, bool) or not isinstance(interval, int):
        return True, None, "recurrence.interval must be a whole number"
    if not 1 <= interval <= MAX_INTERVAL[unit]:
        return True, None, f"recurrence.interval must be between 1 and {MAX_INTERVAL[unit]} for unit '{unit}'"

    return True, {"interval": Decimal(interval), "unit": unit}, None


def _add_months(day, months):
    """Add whole months, clamping to the month's last day (31 Jan + 1 = 28/29 Feb)."""
    total = day.month - 1 + months
    year, month = day.year + total // 12, total % 12 + 1
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def occurrence(anchor, recurrence, k):
    """The k-th repeat of a transaction dated `anchor` (k=0 is the anchor itself).

    Always counted from the anchor rather than from the previous repeat, so a
    series starting on the 31st returns to the 31st after a short month.
    """
    interval = int(recurrence["interval"])
    if recurrence["unit"] == "week":
        return anchor + timedelta(weeks=interval * k)
    months = interval * k * (12 if recurrence["unit"] == "year" else 1)
    return _add_months(anchor, months)


def first_occurrence_on_or_after(anchor, recurrence, day):
    """The earliest repeat (never the anchor itself) that falls on or after `day`."""
    k = 1
    while occurrence(anchor, recurrence, k) < day:
        k += 1
    return occurrence(anchor, recurrence, k)


def next_due(date_str, recurrence, today=None):
    """ISO date of the next repeat to add, counting from today (UTC).

    Missed repeats before today are not back-filled: entering a recurring
    expense dated months ago does not create an entry for every past month.
    Raises ValueError if date_str is not YYYY-MM-DD.
    """
    today = today or datetime.now(timezone.utc).date()
    anchor = date.fromisoformat(date_str)
    return first_occurrence_on_or_after(anchor, recurrence, today).isoformat()

"""Validation for how often a recurring expense or income repeats.

A recurrence is stored as {"interval": <int>, "unit": "week"|"month"|"year"},
e.g. {"interval": 2, "unit": "month"} means "every 2 months".
"""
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

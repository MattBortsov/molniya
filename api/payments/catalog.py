"""Server-side prices. Never accept an amount supplied by the browser."""
from dataclasses import dataclass

@dataclass(frozen=True)
class Plan:
    id: str
    amount: int
    paid_months: int
    bonus_months: int

PLANS = {
    "molniya_12": Plan("molniya_12", 1_400_000, 12, 0),
    "molniya_24": Plan("molniya_24", 2_800_000, 24, 3),
}
CATALOG_VERSION = "v1"


def current_catalog():
    """Freeze the offer at order creation, using Moscow time."""
    from datetime import datetime, timezone, timedelta
    today = datetime.now(timezone(timedelta(hours=3)))
    if (today.year, today.month) == (2026, 12):
        from dataclasses import replace
        return "dec-2026", {**PLANS, "molniya_12": replace(PLANS["molniya_12"], bonus_months=3)}
    return CATALOG_VERSION, PLANS

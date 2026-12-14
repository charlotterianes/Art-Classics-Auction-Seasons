"""The New York auction calendar and helpers that tag a sale date with its season."""
from __future__ import annotations

import calendar

import pandas as pd

MONTH_ABBR = [calendar.month_abbr[i] for i in range(1, 13)]

# Season labels used across the app
SPRING_MARQUEE = "Spring marquee (May)"
FALL_MARQUEE = "Fall marquee (Nov)"
MASTERS_WEEK = "Masters Week (Jan)"
OFF_CALENDAR = "Other New York sales"

CALENDAR_INFO = [
    {
        "when": "Late Jan",
        "name": MASTERS_WEEK,
        "what": "Old Master paintings and drawings; usually the smallest of the three big weeks.",
    },
    {
        "when": "Mid-late May",
        "name": SPRING_MARQUEE,
        "what": "Evening sales of Impressionist & Modern, Post-War & Contemporary, plus single-owner collection sales.",
    },
    {
        "when": "Mid-Nov",
        "name": FALL_MARQUEE,
        "what": "The year's second big week, with the same mix of evening sales and named collections.",
    },
]


def meteorological_season(month: int) -> str:
    return {12: "Winter", 1: "Winter", 2: "Winter", 3: "Spring", 4: "Spring", 5: "Spring",
            6: "Summer", 7: "Summer", 8: "Summer"}.get(month, "Autumn")


def marquee_label(month: int) -> str:
    if month == 5:
        return SPRING_MARQUEE
    if month == 11:
        return FALL_MARQUEE
    if month == 1:
        return MASTERS_WEEK
    return OFF_CALENDAR


def tag_dates(df: pd.DataFrame, date_col: str = "sale_date") -> pd.DataFrame:
    """Add year, month, month_name, calendar_season and marquee columns."""
    out = df.copy()
    d = pd.to_datetime(out[date_col])
    out["year"] = d.dt.year
    out["month"] = d.dt.month
    out["month_name"] = d.dt.month.map(lambda m: calendar.month_abbr[int(m)] if pd.notna(m) else None)
    out["calendar_season"] = d.dt.month.map(lambda m: meteorological_season(int(m)) if pd.notna(m) else None)
    out["marquee"] = d.dt.month.map(lambda m: marquee_label(int(m)) if pd.notna(m) else None)
    return out


def next_marquee(today: pd.Timestamp | None = None) -> tuple[str, int]:
    """Name of the next May/Nov marquee season and how many months away it is."""
    today = today or pd.Timestamp.today()
    for add in range(0, 13):
        m = (today.month - 1 + add) % 12 + 1
        if m in (5, 11):
            return (SPRING_MARQUEE if m == 5 else FALL_MARQUEE), add
    return SPRING_MARQUEE, 12

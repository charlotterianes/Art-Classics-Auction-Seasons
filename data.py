"""Load the curated CSVs, the optional refreshed data, and build the combined lot table."""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from .seasons import tag_dates

DATA_DIR = Path(__file__).resolve().parent.parent / "data"

LOT_COLUMNS = [
    "lot_id", "title", "artist", "year_made", "category", "price_usd_m", "sale_date",
    "house", "city", "sale_name", "source", "note",
]

HOUSE_ALIASES = {
    "philips": "Phillips",
    "phillips de pury & company": "Phillips",
    "phillips de pury": "Phillips",
    "christies": "Christie's",
    "christie's": "Christie's",
    "sothebys": "Sotheby's",
    "sotheby's": "Sotheby's",
}


def normalise_house(name: str) -> str:
    key = str(name).strip().lower().replace("’", "'")
    return HOUSE_ALIASES.get(key, str(name).strip())


def load_curated_lots(path: Path | None = None) -> pd.DataFrame:
    df = pd.read_csv(path or DATA_DIR / "lots.csv", parse_dates=["sale_date"], dtype={"year_made": "string"})
    missing = set(LOT_COLUMNS) - set(df.columns)
    if missing:
        raise ValueError(f"lots.csv is missing columns: {sorted(missing)}")
    df["house"] = df["house"].map(normalise_house)
    return df


def load_wikipedia_lots(path: Path | None = None) -> pd.DataFrame | None:
    p = path or DATA_DIR / "wikipedia_auctions.csv"
    if not p.exists():
        return None
    df = pd.read_csv(p, parse_dates=["sale_date"], dtype={"year_made": "string"})
    return df


def _dedupe_key(df: pd.DataFrame) -> pd.Series:
    return df["sale_date"].dt.strftime("%Y-%m-%d") + "|" + df["price_usd_m"].round(0).astype(int).astype(str)


def combine_lots(curated: pd.DataFrame, wiki: pd.DataFrame | None) -> pd.DataFrame:
    """Curated lots plus any New York lots found on Wikipedia that aren't already in the curated set.

    Two lots count as the same sale if they share a sale date and a price rounded to $1M.
    """
    base = curated.copy()
    base["origin"] = "curated"
    if wiki is None or wiki.empty:
        return tag_dates(base)
    w = wiki.copy()
    w = w[w["city"].fillna("").str.contains("New York", case=False)]
    known = set(_dedupe_key(base))
    w = w[~_dedupe_key(w).isin(known)].copy()
    if w.empty:
        return tag_dates(base)
    w["origin"] = "auto (Wikipedia)"
    next_id = int(base["lot_id"].max()) + 1
    w["lot_id"] = range(next_id, next_id + len(w))
    for col in LOT_COLUMNS:
        if col not in w.columns:
            w[col] = pd.NA
    w["category"] = w["category"].fillna("Unclassified")
    combined = pd.concat([base, w[LOT_COLUMNS + ["origin"]]], ignore_index=True)
    return tag_dates(combined)


def new_wikipedia_lots(curated: pd.DataFrame, wiki: pd.DataFrame | None) -> pd.DataFrame:
    """New York lots on Wikipedia that the curated file doesn't have yet."""
    if wiki is None or wiki.empty:
        return pd.DataFrame(columns=LOT_COLUMNS)
    w = wiki[wiki["city"].fillna("").str.contains("New York", case=False)]
    known = set(_dedupe_key(curated))
    return w[~_dedupe_key(w).isin(known)].sort_values("sale_date", ascending=False)


def load_seasons(path: Path | None = None) -> pd.DataFrame:
    df = pd.read_csv(path or DATA_DIR / "seasons.csv")
    df["period_dt"] = pd.to_datetime(df["period"] + "-01")
    df["year"] = df["period_dt"].dt.year
    df["month"] = df["period_dt"].dt.month
    df["season"] = df["month"].map({5: "May", 11: "Nov"})
    return df


def load_price_history(path: Path | None = None) -> pd.DataFrame:
    df = pd.read_csv(path or DATA_DIR / "price_history.csv", parse_dates=["event_date"])
    return df


def load_news(path: Path | None = None) -> list[dict]:
    p = path or DATA_DIR / "news.json"
    if not p.exists():
        return []
    return json.loads(p.read_text(encoding="utf-8"))


def load_refresh_log(path: Path | None = None) -> dict | None:
    p = path or DATA_DIR / "refresh_log.json"
    if not p.exists():
        return None
    return json.loads(p.read_text(encoding="utf-8"))

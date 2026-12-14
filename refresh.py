"""Refresh live data. Run from the dashboard's button, or from a terminal:

    python -m auction.refresh

Each source is fetched independently, so one failing never breaks the others.

  1. Wikipedia "List of most expensive paintings"  -> data/wikipedia_auctions.csv (new big lots)
  2. FRED CPI (CPIAUCSL)                           -> data/cpi.csv (inflation adjustment)
  3. Google News RSS                               -> data/news.json (latest headlines)

Season totals (data/seasons.csv) have no free API, so those stay hand-curated.
"""
from __future__ import annotations

import json
import re
import sys
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from io import StringIO
from pathlib import Path

import pandas as pd

from .data import DATA_DIR, normalise_house

USER_AGENT = "art-auction-tracker/1.0 (personal learning project)"
WIKI_URL = "https://en.wikipedia.org/wiki/List_of_most_expensive_paintings"
FRED_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv?id=CPIAUCSL"
NEWS_QUERY = "Christie's OR Sotheby's OR Phillips auction results New York"
NEWS_URL = "https://news.google.com/rss/search?" + urllib.parse.urlencode(
    {"q": NEWS_QUERY, "hl": "en-US", "gl": "US", "ceid": "US:en"}
)


def http_get(url: str, timeout: int = 30) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="replace")


# ---- parsing (pure functions, unit-tested) ---------------------------------------
def _clean(text) -> str:
    s = re.sub(r"\[[^\]]*\]", "", str(text))          # drop footnote markers like [12]
    return re.sub(r"\s+", " ", s).strip()


def _to_number(text) -> float | None:
    m = re.search(r"\d[\d,]*\.?\d*", _clean(text))
    return float(m.group(0).replace(",", "")) if m else None


def _flatten_columns(df: pd.DataFrame) -> list[str]:
    cols = []
    for c in df.columns:
        if isinstance(c, tuple):
            c = " ".join(str(p) for p in c if "Unnamed" not in str(p))
        cols.append(_clean(c).lower())
    return cols


def parse_wikipedia_html(html: str) -> pd.DataFrame:
    """Return the auction rows (not private sales) from the most-expensive-paintings table."""
    tables = pd.read_html(StringIO(html))
    target = None
    for t in tables:
        cols = _flatten_columns(t)
        if any("auction house" in c for c in cols) and any("original" in c for c in cols):
            target = t.copy()
            target.columns = cols
            break
    if target is None:
        raise ValueError("Could not find the sales table on the Wikipedia page (layout may have changed).")

    def col(*needles):
        for c in target.columns:
            if all(n in c for n in needles):
                return c
        raise ValueError(f"Missing column containing {needles}; found {list(target.columns)}")

    c_name, c_artist = col("name"), col("artist")
    c_year, c_price = col("year"), col("original")
    c_date, c_house = col("date"), col("auction house")

    rows = []
    for _, r in target.iterrows():
        house_cell = _clean(r[c_house])
        if not house_cell or house_cell.lower() in {"nan", "private sale"} or "private" in house_cell.lower():
            continue
        price = _to_number(r[c_price])
        date = pd.to_datetime(_clean(r[c_date]), errors="coerce")
        if price is None or pd.isna(date):
            continue
        house, _, city = house_cell.partition(",")
        rows.append({
            "title": _clean(r[c_name]),
            "artist": _clean(r[c_artist]),
            "year_made": _clean(r[c_year]),
            "price_usd_m": price,
            "sale_date": date.normalize(),
            "house": normalise_house(house),
            "city": city.strip(),
            "sale_name": "",
            "source": "Wikipedia list of most expensive paintings (auto)",
            "note": "",
            "category": "Unclassified",
        })
    out = pd.DataFrame(rows)
    if out.empty:
        raise ValueError("Parsed the table but found no auction rows.")
    return out.sort_values("sale_date", ascending=False).reset_index(drop=True)


def parse_cpi_csv(text: str) -> pd.DataFrame:
    df = pd.read_csv(StringIO(text))
    df.columns = ["date", "cpi"] + list(df.columns[2:])
    df = df[["date", "cpi"]]
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    df["cpi"] = pd.to_numeric(df["cpi"], errors="coerce")
    df = df.dropna().sort_values("date")
    if len(df) < 24:
        raise ValueError("CPI download looked too short.")
    return df.reset_index(drop=True)


def parse_news_rss(xml_text: str, limit: int = 15) -> list[dict]:
    root = ET.fromstring(xml_text)
    items = []
    for it in root.iterfind(".//item"):
        title = (it.findtext("title") or "").strip()
        link = (it.findtext("link") or "").strip()
        pub = (it.findtext("pubDate") or "").strip()
        source = (it.findtext("source") or "").strip()
        if title and link:
            items.append({"title": title, "link": link, "published": pub, "source": source})
    def key(x):
        try:
            return pd.to_datetime(x["published"], utc=True)
        except Exception:
            return pd.Timestamp.min.tz_localize("UTC")
    return sorted(items, key=key, reverse=True)[:limit]


# ---- fetchers ---------------------------------------------------------------------
def refresh_wikipedia(data_dir: Path = DATA_DIR) -> str:
    df = parse_wikipedia_html(http_get(WIKI_URL))
    df.to_csv(data_dir / "wikipedia_auctions.csv", index=False)
    ny = int(df["city"].str.contains("New York", case=False).sum())
    return f"{len(df)} auction sales read ({ny} in New York)"


def refresh_cpi(data_dir: Path = DATA_DIR) -> str:
    df = parse_cpi_csv(http_get(FRED_URL))
    df.to_csv(data_dir / "cpi.csv", index=False)
    return f"{len(df)} months, latest {df['date'].iloc[-1]:%b %Y}"


def refresh_news(data_dir: Path = DATA_DIR) -> str:
    items = parse_news_rss(http_get(NEWS_URL))
    (data_dir / "news.json").write_text(json.dumps(items, indent=2, ensure_ascii=False), encoding="utf-8")
    return f"{len(items)} headlines"


SOURCES = {
    "Wikipedia auction list": refresh_wikipedia,
    "US CPI (inflation)": refresh_cpi,
    "Latest news headlines": refresh_news,
}


def run_all(data_dir: Path = DATA_DIR, sources: dict | None = None) -> dict:
    """Run every refresher, never raising. Writes data/refresh_log.json and returns it."""
    results = {}
    for name, fn in (sources or SOURCES).items():
        try:
            results[name] = {"ok": True, "message": fn(data_dir)}
        except Exception as exc:  # noqa: BLE001 - we want to report any failure, not crash the dashboard
            results[name] = {"ok": False, "message": f"{type(exc).__name__}: {exc}"[:300]}
    log = {"refreshed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "results": results}
    (data_dir / "refresh_log.json").write_text(json.dumps(log, indent=2), encoding="utf-8")
    return log


if __name__ == "__main__":
    log = run_all()
    for name, r in log["results"].items():
        print(("OK   " if r["ok"] else "FAIL ") + name + ": " + r["message"])
    sys.exit(0 if all(r["ok"] for r in log["results"].values()) else 1)

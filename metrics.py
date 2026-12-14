"""Inflation adjustment, season comparisons, artist leaderboards, and plain-English takeaways."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from .data import DATA_DIR


# ---- inflation ---------------------------------------------------------------
@dataclass
class CpiIndex:
    """US CPI-U lookups. Monthly if data/cpi.csv exists (from the refresh), otherwise annual averages."""

    monthly: pd.Series | None   # index = month start timestamps
    annual: pd.Series | None    # index = year (int)
    label: str                  # e.g. "Oct 2026" or "2025 (approx.)"

    @property
    def now(self) -> float:
        return float(self.monthly.iloc[-1]) if self.monthly is not None else float(self.annual.iloc[-1])

    def at(self, ts: pd.Timestamp) -> float:
        if self.monthly is not None:
            first = self.monthly.index[0]
            key = max(pd.Timestamp(ts.year, ts.month, 1), first)
            idx = self.monthly.index.searchsorted(key, side="right") - 1
            return float(self.monthly.iloc[max(idx, 0)])
        year = min(max(int(ts.year), int(self.annual.index.min())), int(self.annual.index.max()))
        return float(self.annual.loc[year])

    def factor(self, ts: pd.Timestamp) -> float:
        return self.now / self.at(ts)


def load_cpi(data_dir: Path | None = None) -> CpiIndex:
    d = data_dir or DATA_DIR
    live = d / "cpi.csv"
    if live.exists():
        df = pd.read_csv(live, parse_dates=["date"]).dropna().sort_values("date")
        if len(df) > 12:
            s = df.set_index("date")["cpi"]
            return CpiIndex(monthly=s, annual=None, label=f"{s.index[-1]:%b %Y}")
    fb = pd.read_csv(d / "cpi_fallback.csv").set_index("year")["cpi"]
    return CpiIndex(monthly=None, annual=fb, label=f"{int(fb.index.max())} (approx.)")


def add_inflation(lots: pd.DataFrame, cpi: CpiIndex) -> pd.DataFrame:
    out = lots.copy()
    out["cpi_factor"] = out["sale_date"].map(cpi.factor)
    out["price_now_usd_m"] = out["price_usd_m"] * out["cpi_factor"]
    return out


# ---- lots & seasons ------------------------------------------------------------
def filter_lots(
    lots: pd.DataFrame,
    months: list[int] | None = None,
    marquee: list[str] | None = None,
    houses: list[str] | None = None,
    categories: list[str] | None = None,
    min_price: float = 0.0,
    years: tuple[int, int] | None = None,
) -> pd.DataFrame:
    m = pd.Series(True, index=lots.index)
    if months:
        m &= lots["month"].isin(months)
    if marquee:
        m &= lots["marquee"].isin(marquee)
    if houses:
        m &= lots["house"].isin(houses)
    if categories:
        m &= lots["category"].isin(categories)
    if years:
        m &= lots["year"].between(years[0], years[1])
    m &= lots["price_usd_m"] >= min_price
    return lots[m]


def month_profile(lots: pd.DataFrame) -> pd.DataFrame:
    """Lots, total and average price by calendar month (index 1..12)."""
    g = lots.groupby("month")["price_usd_m"].agg(lots="count", total="sum", average="mean")
    return g.reindex(range(1, 13)).fillna({"lots": 0, "total": 0})


def season_summary(lots: pd.DataFrame) -> pd.DataFrame:
    """One row per year and marquee season: number of lots, total, and the top lot."""
    rows = []
    for (year, marquee), g in lots.groupby(["year", "marquee"]):
        top = g.loc[g["price_usd_m"].idxmax()]
        rows.append({
            "year": int(year), "season": marquee, "lots": len(g),
            "total_usd_m": g["price_usd_m"].sum(), "top_lot": top["title"],
            "top_artist": top["artist"], "top_price_usd_m": top["price_usd_m"],
        })
    return pd.DataFrame(rows).sort_values(["year", "season"], ascending=[False, True]).reset_index(drop=True)


def record_flags(lots: pd.DataFrame) -> pd.DataFrame:
    """Mark lots that beat every earlier price for the same artist within this dataset."""
    out = lots.sort_values("sale_date").copy()
    prev_max = out.groupby("artist")["price_usd_m"].transform(lambda s: s.cummax().shift(1))
    out["new_high_for_artist"] = out["price_usd_m"] > prev_max.fillna(0)
    out["is_first_for_artist"] = prev_max.isna()
    return out.sort_index()


def artist_leaderboard(lots: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for artist, g in lots.groupby("artist"):
        top = g.loc[g["price_usd_m"].idxmax()]
        rows.append({
            "artist": artist, "lots": len(g), "top_price_usd_m": top["price_usd_m"],
            "top_work": top["title"], "top_sale": top["sale_date"], "total_usd_m": g["price_usd_m"].sum(),
        })
    return pd.DataFrame(rows).sort_values("top_price_usd_m", ascending=False).reset_index(drop=True)


def artist_records(lots: pd.DataFrame, as_of: pd.Timestamp | None = None) -> pd.DataFrame:
    """Each artist's record in this dataset, in nominal dollars and in today's dollars.

    Only the top result matters here, so gaps in coverage of smaller sales can't distort it.
    `record_is_real_peak` is False when an older sale was bigger once inflation is allowed for.
    """
    as_of = as_of or pd.Timestamp.today()
    rows = []
    for artist, g in lots.groupby("artist"):
        nom = g.loc[g["price_usd_m"].idxmax()]
        real = g.loc[g["price_now_usd_m"].idxmax()]
        rows.append({
            "artist": artist, "lots": len(g),
            "record_work": nom["title"], "record_date": nom["sale_date"], "record_usd_m": nom["price_usd_m"],
            "record_in_today_usd_m": nom["price_now_usd_m"],
            "years_standing": (as_of - nom["sale_date"]).days / 365.25,
            "real_peak_work": real["title"], "real_peak_date": real["sale_date"],
            "real_peak_in_today_usd_m": real["price_now_usd_m"],
            "record_is_real_peak": nom.name == real.name,
        })
    return pd.DataFrame(rows).sort_values("record_usd_m", ascending=False).reset_index(drop=True)


def record_ladder(lots: pd.DataFrame, artist: str) -> pd.DataFrame:
    """Successive new highs for one artist (each row beat every earlier sale in the dataset)."""
    g = lots[lots["artist"] == artist].sort_values("sale_date")
    prev = g["price_usd_m"].cummax().shift(1)
    out = g[(prev.isna()) | (g["price_usd_m"] > prev)]
    return out[["sale_date", "title", "price_usd_m", "price_now_usd_m", "house"]].reset_index(drop=True)


# ---- season totals (hand-curated seasons.csv) -----------------------------------
def season_totals_with_change(seasons: pd.DataFrame, house: str, scope: str) -> pd.DataFrame:
    """Totals for one house + scope by period, with change vs the same season a year earlier."""
    s = seasons[(seasons["house"] == house) & (seasons["scope"] == scope)].sort_values("period_dt").copy()
    prior = s.set_index(["season", "year"])["total_usd_m"]
    s["prior_year_usd_m"] = [prior.get((r.season, r.year - 1)) for r in s.itertuples()]
    s["yoy"] = s["total_usd_m"] / s["prior_year_usd_m"] - 1
    return s


def latest_period(seasons: pd.DataFrame) -> str:
    return str(seasons["period"].max())


def takeaways(seasons: pd.DataFrame, lots: pd.DataFrame) -> list[str]:
    """Short plain-English bullets for the snapshot tab, built from the data."""
    out: list[str] = []
    latest = latest_period(seasons)
    name = pd.Timestamp(latest + "-01").strftime("%B %Y")
    ev = seasons[(seasons["period"] == latest) & (seasons["house"] == "All three houses") & (seasons["scope"] == "evening")]
    if not ev.empty:
        total = float(ev["total_usd_m"].iloc[0])
        prev = seasons[(seasons["month"] == pd.Timestamp(latest + "-01").month)
                       & (seasons["year"] == int(latest[:4]) - 1)
                       & (seasons["house"] == "All three houses") & (seasons["scope"] == "evening")]
        if not prev.empty:
            p = float(prev["total_usd_m"].iloc[0])
            out.append(f"{name}: the three houses' evening sales made about ${total/1000:.2f}B, "
                       f"{total/p-1:+.0%} vs ${p/1000:.2f}B a year earlier.")
        else:
            out.append(f"{name}: the three houses' evening sales made about ${total/1000:.2f}B.")
    ym = pd.Timestamp(latest + "-01")
    cur = lots[(lots["year"] == ym.year) & (lots["month"] == ym.month)]
    if not cur.empty:
        top = cur.loc[cur["price_usd_m"].idxmax()]
        out.append(f"Top lot in the data: {top['artist']}, {top['title']}, ${top['price_usd_m']:.1f}M at {top['house']}.")
        n_big = int((cur["price_usd_m"] >= 50).sum())
        out.append(f"{n_big} lot(s) in the data sold for $50M or more that month.")
    return out

import json
import sys
import tempfile
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from auction import data as D, metrics as M, refresh as R, seasons as S  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"


def _lots():
    cur = D.load_curated_lots()
    return M.add_inflation(D.combine_lots(cur, None), M.load_cpi(DATA))


# ---- data integrity ---------------------------------------------------------------
def test_lots_are_clean():
    lots = D.load_curated_lots()
    assert lots["price_usd_m"].gt(0).all()
    assert lots["sale_date"].notna().all()
    assert lots["lot_id"].is_unique
    assert set(lots["house"]) <= {"Christie's", "Sotheby's", "Phillips"}
    assert set(lots["category"]) <= {"Old Master", "Impressionist & Modern", "Post-War & Contemporary"}


def test_headline_lots_present():
    lots = D.load_curated_lots().set_index("title")
    assert lots.loc["Salvator Mundi", "price_usd_m"] == 450.3
    assert lots.loc["Portrait of Elisabeth Lederer", "sale_date"] == pd.Timestamp("2025-11-18")
    assert lots.loc["Châtaigniers en fleurs (Blossoming Chestnut Trees)", "price_usd_m"] == 190.4
    assert lots.loc["Number 7A", "sale_date"] == pd.Timestamp("2026-05-18")


def test_seasons_file():
    s = D.load_seasons()
    assert {"period", "house", "scope", "total_usd_m", "kind", "source"} <= set(s.columns)
    assert s["total_usd_m"].gt(0).all()
    assert s["kind"].isin(["reported", "derived"]).all()
    assert not s.duplicated(["period", "house", "scope"]).any()


# ---- seasons ----------------------------------------------------------------------------
def test_marquee_tagging():
    t = S.tag_dates(pd.DataFrame({"sale_date": pd.to_datetime(["2026-05-18", "2025-11-18", "2021-01-21", "2020-06-30"])}))
    assert list(t["marquee"]) == [S.SPRING_MARQUEE, S.FALL_MARQUEE, S.MASTERS_WEEK, S.OFF_CALENDAR]
    assert list(t["calendar_season"]) == ["Spring", "Autumn", "Winter", "Summer"]


def test_next_marquee():
    assert S.next_marquee(pd.Timestamp("2026-12-14")) == (S.SPRING_MARQUEE, 5)
    assert S.next_marquee(pd.Timestamp("2026-05-01")) == (S.SPRING_MARQUEE, 0)
    assert S.next_marquee(pd.Timestamp("2026-06-10")) == (S.FALL_MARQUEE, 5)


def test_big_lots_cluster_in_may_and_november():
    lots = _lots()
    big = lots[lots["price_usd_m"] >= 50]
    share = big["month"].isin([5, 11]).mean()
    assert share > 0.8, share


# ---- inflation -----------------------------------------------------------------------------
def test_inflation_matches_wikipedia_adjusted_column():
    """Wikipedia's 'Adjusted' column is in 2025 dollars; my fallback CPI should agree within 1%."""
    cpi = M.load_cpi(DATA)
    cases = [  # (price, sale date, Wikipedia adjusted)
        (450.3, "2017-11-15", 591.5),   # Salvator Mundi
        (195.0, "2022-05-09", 214.5),   # Marilyn
        (82.5, "1990-05-15", 203.3),    # Dr Gachet
        (170.4, "2015-11-09", 231.5),   # Nu couché
        (53.9, "1987-11-11", 152.7),    # Irises
    ]
    for price, d, expected in cases:
        got = price * cpi.factor(pd.Timestamp(d))
        assert abs(got / expected - 1) < 0.01, (d, got, expected)


def test_monthly_cpi_used_when_present():
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        (td / "cpi_fallback.csv").write_text((DATA / "cpi_fallback.csv").read_text())
        months = pd.date_range("2024-01-01", periods=30, freq="MS")
        pd.DataFrame({"date": months, "cpi": [300 + i for i in range(30)]}).to_csv(td / "cpi.csv", index=False)
        cpi = M.load_cpi(td)
        assert cpi.monthly is not None
        assert cpi.now == 329
        assert abs(cpi.factor(pd.Timestamp("2024-01-15")) - 329 / 300) < 1e-9
        # a date before the series starts uses the first month rather than crashing
        assert abs(cpi.factor(pd.Timestamp("1990-05-15")) - 329 / 300) < 1e-9


# ---- analysis ---------------------------------------------------------------------------------
def test_artist_records_nominal_vs_real():
    rec = M.artist_records(_lots(), as_of=pd.Timestamp("2026-12-14")).set_index("artist")
    vg = rec.loc["Vincent van Gogh"]
    assert vg["record_usd_m"] == 190.4 and vg["record_date"] == pd.Timestamp("2026-11-18")
    assert vg["real_peak_work"] == "Portrait of Dr. Gachet"      # 1990 sale is bigger once inflation is allowed for
    assert not bool(vg["record_is_real_peak"])
    assert vg["real_peak_in_today_usd_m"] > vg["record_in_today_usd_m"]
    assert abs(vg["years_standing"] - 26 / 365.25) < 1e-6              # 18 Nov to 14 Dec 2026 = 26 days
    # Warhol's Marilyn (2022) is both the nominal record and the real-terms peak
    w = rec.loc["Andy Warhol"]
    assert w["record_usd_m"] == 195.0 and bool(w["record_is_real_peak"])
    # Pollock has a single lot and it is both
    assert rec.loc["Jackson Pollock", "lots"] == 1


def test_record_ladder():
    lad = M.record_ladder(_lots(), "Vincent van Gogh")
    assert list(lad["price_usd_m"]) == sorted(lad["price_usd_m"])        # strictly climbing
    assert lad["price_usd_m"].iloc[-1] == 190.4
    assert lad["title"].iloc[0] == "Irises"                              # earliest in the data (1987)


def test_record_flags_and_leaderboard():
    lots = _lots()
    flagged = M.record_flags(lots)
    k = flagged[flagged["title"] == "Châtaigniers en fleurs (Blossoming Chestnut Trees)"].iloc[0]
    assert bool(k["new_high_for_artist"])  # beats every earlier Van Gogh in the data
    k2 = flagged[flagged["title"] == "Verger avec cyprès"].iloc[0]
    assert bool(k2["new_high_for_artist"])
    lb = M.artist_leaderboard(lots)
    assert lb.iloc[0]["artist"].startswith("Leonardo")


def test_season_totals_yoy():
    s = D.load_seasons()
    t = M.season_totals_with_change(s, "Christie's", "week").set_index("period")
    assert abs(t.loc["2026-05", "yoy"] - (1450 / 693 - 1)) < 1e-9
    assert pd.isna(t.loc["2024-05", "yoy"])
    e = M.season_totals_with_change(s, "All three houses", "evening").set_index("period")
    assert abs(e.loc["2026-11", "yoy"] - (2030 / 1900 - 1)) < 1e-9


def test_takeaways_mention_the_latest_season():
    lines = M.takeaways(D.load_seasons(), _lots())
    assert any("November 2026" in l and "%" in l for l in lines)
    assert any("Châtaigniers" in l and "190.4" in l for l in lines)


def test_filters():
    lots = _lots()
    nov = M.filter_lots(lots, months=[11])
    assert nov["month"].eq(11).all() and len(nov) > 10
    big_chr = M.filter_lots(lots, houses=["Christie's"], min_price=150)
    assert big_chr["house"].eq("Christie's").all() and big_chr["price_usd_m"].ge(150).all()


# ---- refresh parsing (offline fixtures) ----------------------------------------------------------
WIKI_HTML = """
<table class="wikitable">
<tr><th>Adjusted (million USD)</th><th>Original (million USD)</th><th>Name</th><th>Image</th><th>Artist</th>
<th>Year</th><th>Date of sale</th><th>Rank at sale</th><th>Seller</th><th>Buyer</th><th>Auction house</th></tr>
<tr><td>591.5</td><td>$450.3[1]</td><td>Salvator Mundi</td><td></td><td>Leonardo da Vinci</td><td>c. 1500</td><td>November 15, 2017</td><td>1</td><td>x</td><td>y</td><td>Christie's, New York</td></tr>
<tr><td>300</td><td>$300</td><td>Interchange</td><td></td><td>Willem de Kooning</td><td>1955</td><td>September 2015</td><td>1</td><td>x</td><td>y</td><td>Private sale</td></tr>
<tr><td>101</td><td>85</td><td>Untitled</td><td></td><td>Jean-Michel Basquiat</td><td>1982</td><td>May 18, 2022</td><td>2</td><td>x</td><td>y</td><td>Philips, New York</td></tr>
<tr><td>5</td><td>$1,200.5</td><td>Wasserschlangen II</td><td></td><td>Gustav Klimt</td><td>1904</td><td>not a date</td><td>2</td><td>x</td><td>y</td><td>Christie's, London</td></tr>
<tr><td>9</td><td>$6[a]</td><td>Painting in London</td><td></td><td>Someone</td><td>1999</td><td>June 24, 2008</td><td>2</td><td>x</td><td>y</td><td>Christie's, London</td></tr>
</table>
"""


def test_parse_wikipedia_html():
    df = R.parse_wikipedia_html(WIKI_HTML)
    assert len(df) == 3                                  # private sale and unparseable date dropped
    mundi = df[df["title"] == "Salvator Mundi"].iloc[0]
    assert mundi["price_usd_m"] == 450.3                 # "$450.3[1]" cleaned
    assert mundi["house"] == "Christie's" and mundi["city"] == "New York"
    bas = df[df["artist"].str.contains("Basquiat")].iloc[0]
    assert bas["house"] == "Phillips"                    # "Philips" normalised
    assert set(df["city"]) == {"New York", "London"}


def test_parse_wikipedia_html_fails_loudly_on_layout_change():
    try:
        R.parse_wikipedia_html("<table><tr><th>a</th></tr><tr><td>1</td></tr></table>")
    except ValueError as e:
        assert "sales table" in str(e)
    else:
        raise AssertionError("expected ValueError")


def test_parse_cpi_csv():
    rows = "\n".join(f"{d:%Y-%m-%d},{300+i}.5" for i, d in enumerate(pd.date_range("2023-01-01", periods=30, freq="MS")))
    for header in ("observation_date,CPIAUCSL", "DATE,CPIAUCSL"):
        df = R.parse_cpi_csv(header + "\n" + rows + "\n2025-07-01,.\n")
        assert len(df) == 30 and df["cpi"].iloc[-1] == 329.5   # '.' (missing) row dropped


def test_parse_news_rss():
    xml = """<?xml version="1.0"?><rss><channel>
    <item><title>Old story</title><link>http://a</link><pubDate>Mon, 03 Nov 2025 10:00:00 GMT</pubDate><source>A</source></item>
    <item><title>New story</title><link>http://b</link><pubDate>Tue, 17 Nov 2026 10:00:00 GMT</pubDate><source>B</source></item>
    <item><title></title><link>http://c</link></item></channel></rss>"""
    items = R.parse_news_rss(xml)
    assert [i["title"] for i in items] == ["New story", "Old story"]


def test_combine_dedupes_and_flags_new_wikipedia_lots():
    cur = D.load_curated_lots()
    wiki = pd.DataFrame([
        # already known (same date, same price rounded)
        {"title": "Meules", "artist": "Claude Monet", "year_made": "1890", "price_usd_m": 110.7,
         "sale_date": pd.Timestamp("2019-05-14"), "house": "Sotheby's", "city": "New York"},
        # genuinely new New York lot
        {"title": "Future Masterpiece", "artist": "Someone", "year_made": "2027", "price_usd_m": 123.4,
         "sale_date": pd.Timestamp("2027-05-12"), "house": "Christie's", "city": "New York"},
        # new but outside New York: excluded
        {"title": "London lot", "artist": "Other", "year_made": "1900", "price_usd_m": 99.0,
         "sale_date": pd.Timestamp("2027-06-30"), "house": "Sotheby's", "city": "London"},
    ])
    combined = D.combine_lots(cur, wiki)
    assert len(combined) == len(cur) + 1
    new = combined[combined["title"] == "Future Masterpiece"].iloc[0]
    assert new["origin"] == "auto (Wikipedia)" and new["category"] == "Unclassified"
    assert new["marquee"] == S.SPRING_MARQUEE and new["year"] == 2027
    assert new["lot_id"] not in set(cur["lot_id"])
    assert len(D.new_wikipedia_lots(cur, wiki)) == 1


def test_run_all_survives_failures_and_logs():
    def good(_d): return "fine"
    def bad(_d): raise RuntimeError("network down")
    with tempfile.TemporaryDirectory() as td:
        log = R.run_all(Path(td), {"good": good, "bad": bad})
        assert log["results"]["good"]["ok"] and not log["results"]["bad"]["ok"]
        assert "network down" in log["results"]["bad"]["message"]
        saved = json.loads((Path(td) / "refresh_log.json").read_text())
        assert saved["results"]["bad"]["ok"] is False


if __name__ == "__main__":
    passed = 0
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
            passed += 1
    print(f"ALL {passed} PASSED")

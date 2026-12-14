# 🖼️ Art Auction Tracker

A dashboard for New York's big art-auction seasons (the **May** and **November** marquee sales at
Christie's, Sotheby's and Phillips). It shows what the artworks are, what they sold for, how that compares
with other seasons and months, and where prices stand today once inflation is allowed for.

## Run it
```bash
pip install -r requirements.txt
streamlit run app.py
```

Click **🔄 Refresh data** in the sidebar to pull in the latest information. Each source is fetched
independently, and the sidebar shows which ones worked.

## What the Refresh button updates
| Source | Updates | File written |
|---|---|---|
| Wikipedia "List of most expensive paintings" | New big New York sales not yet in `data/lots.csv` (shown as "Unclassified") | `data/wikipedia_auctions.csv` |
| FRED CPI (CPIAUCSL) | Inflation adjustment to the latest month | `data/cpi.csv` |
| Google News RSS | Latest auction headlines | `data/news.json` |

**What it does not update:** season totals (`data/seasons.csv`). No free API publishes them, so they are
hand-curated from press reports, with the source on every row. Add a row after each sale week.
You can also run the refresh from a terminal: `python -m auction.refresh`.

## Dashboard tabs
- **Snapshot:** latest season in plain English, biggest lots, totals by house with year-on-year change, the sale calendar.
- **Explore by month / season:** filter all lots by month, season, house, category, price and year.
- **Artist records:** each artist's record in nominal dollars vs today's dollars, and how a record has climbed over time.
- **Price history of one work:** repeat sales of a single painting (currently Salvator Mundi).
- **News & new lots:** headlines, and lots on Wikipedia that your file doesn't have yet.

## Data and caveats
- `data/lots.csv`: 91 New York auction lots (1987 to Nov 2026), curated from Wikipedia's list and press reports. It is a list of
  the *biggest* sales, so it shows where record prices cluster, not total market turnover.
- Prices are USD millions **including the buyer's premium**, unless a note says otherwise.
- Press totals for the same week differ by definition (evening vs whole week, with or without fees). For example,
  May 2026 is quoted from about $1.8B to over $2.5B, and November 2026 from $2.03B (evening sales) to $2.44B or $2.8B
  (whole week). The dashboard keeps these as separate scopes. Rows marked `derived` are calculated from other figures.
- A few dates differ between sources (for example Rothko's *Brown and Blacks in Reds* is reported as 14 or 15 May 2026).
  The notes column says where.
- Inflation uses US CPI-U. Without a refresh it uses annual averages (`data/cpi_fallback.csv`, 2025 approximate).
  After a refresh it uses the latest monthly value.
- The Wikipedia auto-import is parsed from the page's table. If Wikipedia changes the layout, the refresh reports an
  error instead of silently loading wrong data.
- This is a personal learning project, not investment advice.

## Tests
```bash
python tests/test_auction.py                         # 20 logic and parsing tests, offline
python tests/smoke_app_with_fake_streamlit.py        # runs app.py end to end against a fake Streamlit
python tests/smoke_app_with_fake_streamlit.py --click-refresh
```

## Project layout
```
app.py                 Streamlit dashboard
auction/data.py        loaders and merging of curated + auto lots
auction/metrics.py     inflation, records, season comparisons, takeaways
auction/seasons.py     sale calendar and month/season tagging
auction/refresh.py     the Refresh button's fetchers and parsers
data/                  lots.csv, seasons.csv, price_history.csv, cpi_fallback.csv
```

## Sources and attribution
Auction results and season totals were gathered from: Sotheby's, Christie's, The Art Newspaper, Artnet News, Artsy,
Apollo, Ocula, ARTDAI via USA Art News, Barnebys, Heni, Withers, Rehs Galleries, Artplugged, Whitewall, CBS News,
and Wikipedia. Wikipedia text and tables are available under CC BY-SA 4.0; the refresh button reads them at run time.
Check each site's terms before adding automated sources of your own.

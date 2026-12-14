"""Art Auction Tracker: New York marquee sales (May and November), lots, prices over time."""
from datetime import datetime, timezone

import pandas as pd
import streamlit as st

from auction import data as D
from auction import metrics as M
from auction import refresh as R
from auction import seasons as S

st.set_page_config(page_title="Art Auction Tracker", page_icon="🖼️", layout="wide")


@st.cache_data(show_spinner=False)
def load_everything():
    curated = D.load_curated_lots()
    wiki = D.load_wikipedia_lots()
    lots = D.combine_lots(curated, wiki)
    cpi = M.load_cpi()
    lots = M.add_inflation(lots, cpi)
    return {
        "curated": curated,
        "wiki": wiki,
        "lots": lots,
        "cpi_label": cpi.label,
        "seasons": D.load_seasons(),
        "history": D.load_price_history(),
        "news": D.load_news(),
        "log": D.load_refresh_log(),
    }


def money(x: float) -> str:
    return f"${x:,.1f}M" if x < 1000 else f"${x/1000:,.2f}B"


# ---- sidebar: refresh ----------------------------------------------------------------
with st.sidebar:
    st.header("Data")
    if st.button("🔄 Refresh data", type="primary"):
        with st.spinner("Fetching Wikipedia, inflation data and news..."):
            st.session_state["refresh_result"] = R.run_all()
        st.cache_data.clear()
        st.rerun()

    res = st.session_state.get("refresh_result")
    if res:
        for name, r in res["results"].items():
            (st.success if r["ok"] else st.error)(f"**{name}**: {r['message']}")

app = load_everything()
lots, seasons, history = app["lots"], app["seasons"], app["history"]

with st.sidebar:
    log = app["log"]
    if log:
        when = datetime.fromisoformat(log["refreshed_at"]).astimezone(timezone.utc)
        st.caption(f"Last refreshed {when:%d %b %Y %H:%M} UTC")
    else:
        st.caption("Never refreshed. Showing the built-in dataset.")
    st.caption(f"Inflation adjusted to **{app['cpi_label']}** US dollars.")
    st.caption(
        "Prices are in USD millions and include the buyer's premium (fees) unless a note says otherwise."
    )
    st.caption("Refresh updates new lots, CPI and headlines. Season totals are hand-curated in `data/seasons.csv`.")

st.title("🖼️ Art Auction Tracker")
st.caption("New York's big May and November sales at Christie's, Sotheby's and Phillips.")

tab_snap, tab_explore, tab_artists, tab_history, tab_news = st.tabs(
    ["Snapshot", "Explore by month / season", "Artist records", "Price history of one work", "News & new lots"]
)

# ---- Snapshot -------------------------------------------------------------------------
with tab_snap:
    latest = M.latest_period(seasons)
    label = pd.Timestamp(latest + "-01").strftime("%B %Y")
    st.subheader(f"Latest marquee season in the data: {label}")
    for line in M.takeaways(seasons, lots):
        st.markdown(f"- {line}")

    ym = pd.Timestamp(latest + "-01")
    cur = lots[(lots["year"] == ym.year) & (lots["month"] == ym.month)].sort_values("price_usd_m", ascending=False)

    c1, c2, c3 = st.columns(3)
    ev = seasons[(seasons["period"] == latest) & (seasons["house"] == "All three houses") & (seasons["scope"] == "evening")]
    if not ev.empty:
        c1.metric("Evening sales, all houses", money(float(ev["total_usd_m"].iloc[0])))
    if not cur.empty:
        c2.metric("Top lot", money(float(cur["price_usd_m"].iloc[0])), cur["artist"].iloc[0])
        c3.metric("Lots in the data", len(cur))

    st.markdown("**Biggest lots this season**")
    if cur.empty:
        st.info("No lots recorded for this season yet.")
    else:
        st.dataframe(
            cur[["title", "artist", "price_usd_m", "house", "sale_name", "note"]],
            hide_index=True,
            column_config={"price_usd_m": st.column_config.NumberColumn("Price ($M)", format="%.1f")},
        )

    st.markdown("**Season totals by house**")
    scope_names = {"week": "Whole marquee week", "evening": "Evening sales (all)",
                   "evening 20th century": "20th Century evening sale",
                   "evening 21st century": "21st Century evening sale",
                   "evening night": "Single biggest evening"}
    scopes = [s for s in scope_names if s in set(seasons["scope"])]
    scope = st.selectbox("Scope", scopes, format_func=lambda s: scope_names[s])
    houses = sorted(seasons.loc[seasons["scope"] == scope, "house"].unique())
    house = st.selectbox("House", houses, index=0)
    tbl = M.season_totals_with_change(seasons, house, scope)
    if tbl.empty:
        st.info("Nothing recorded for that combination.")
    else:
        tbl["label"] = tbl["period"]
        st.bar_chart(tbl.set_index("label")["total_usd_m"])
        show = tbl[["period", "total_usd_m", "yoy", "kind", "source", "note"]]
        st.dataframe(
            show, hide_index=True,
            column_config={
                "total_usd_m": st.column_config.NumberColumn("Total ($M)", format="%.1f"),
                "yoy": st.column_config.NumberColumn("vs same season last year", format="percent"),
            },
        )
        st.caption("'derived' rows are calculated from other reported figures. Press totals vary by definition "
                   "(evening vs whole week, with or without fees), so compare like with like.")

    with st.expander("How the New York sales calendar works"):
        st.dataframe(pd.DataFrame(S.CALENDAR_INFO).rename(columns={"when": "When", "name": "Season", "what": "What sells"}),
                     hide_index=True)
        nxt, months = S.next_marquee()
        st.write(f"Next marquee season: **{nxt}**, in {months} month(s).")

# ---- Explore ------------------------------------------------------------------------
with tab_explore:
    st.subheader("Filter the lots")
    f1, f2, f3, f4 = st.columns(4)
    month_pick = f1.multiselect("Month", list(range(1, 13)), format_func=lambda m: S.MONTH_ABBR[m - 1])
    season_pick = f2.multiselect("Season", [S.SPRING_MARQUEE, S.FALL_MARQUEE, S.MASTERS_WEEK, S.OFF_CALENDAR])
    house_pick = f3.multiselect("Auction house", sorted(lots["house"].dropna().unique()))
    cat_pick = f4.multiselect("Category", sorted(lots["category"].dropna().unique()))
    g1, g2 = st.columns(2)
    min_price = g1.slider("Minimum price ($M)", 0, 200, 0, 5)
    ymin, ymax = int(lots["year"].min()), int(lots["year"].max())
    years = g2.slider("Years", ymin, ymax, (ymin, ymax))

    view = M.filter_lots(lots, month_pick, season_pick, house_pick, cat_pick, min_price, years)
    view = M.record_flags(view).sort_values("price_usd_m", ascending=False)
    st.write(f"**{len(view)} lots**, total {money(float(view['price_usd_m'].sum()))}")

    st.dataframe(
        view[["title", "artist", "year_made", "category", "price_usd_m", "price_now_usd_m",
              "sale_date", "house", "marquee", "sale_name", "note"]],
        hide_index=True,
        column_config={
            "price_usd_m": st.column_config.NumberColumn("Price then ($M)", format="%.1f"),
            "price_now_usd_m": st.column_config.NumberColumn("In today's $M", format="%.1f"),
            "sale_date": st.column_config.DateColumn("Sale date"),
        },
    )

    if not view.empty:
        a, b = st.columns(2)
        prof = M.month_profile(view)
        prof.index = [S.MONTH_ABBR[i - 1] for i in prof.index]
        with a:
            st.markdown("**Which months do big lots sell in?**")
            st.bar_chart(prof["lots"])
        with b:
            st.markdown("**Total value by month ($M)**")
            st.bar_chart(prof["total"])
        st.caption("The lot list is a curated set of the biggest sales, so it shows where record prices cluster, "
                   "not total market turnover.")

        st.markdown("**Season by season (from the lots above)**")
        st.dataframe(M.season_summary(view), hide_index=True,
                     column_config={"total_usd_m": st.column_config.NumberColumn("Total ($M)", format="%.1f"),
                                    "top_price_usd_m": st.column_config.NumberColumn("Top price ($M)", format="%.1f")})

# ---- Artists --------------------------------------------------------------------------
with tab_artists:
    st.subheader("Who sits at the top?")
    lb = M.artist_leaderboard(lots)
    st.dataframe(lb.head(25), hide_index=True,
                 column_config={"top_price_usd_m": st.column_config.NumberColumn("Top price ($M)", format="%.1f"),
                                "total_usd_m": st.column_config.NumberColumn("Total ($M)", format="%.1f"),
                                "top_sale": st.column_config.DateColumn("Top sale")})
    st.subheader("Where are the records now? Nominal vs inflation-adjusted")
    rec = M.artist_records(lots)
    only_two = st.checkbox("Only artists with 2+ lots", value=True)
    if only_two:
        rec = rec[rec["lots"] >= 2]
    st.dataframe(
        rec[["artist", "record_work", "record_date", "record_usd_m", "record_in_today_usd_m", "years_standing",
             "record_is_real_peak", "real_peak_work", "real_peak_in_today_usd_m"]],
        hide_index=True,
        column_config={
            "record_usd_m": st.column_config.NumberColumn("Record ($M)", format="%.1f"),
            "record_in_today_usd_m": st.column_config.NumberColumn("Record in today's $M", format="%.1f"),
            "years_standing": st.column_config.NumberColumn("Years standing", format="%.1f"),
            "record_is_real_peak": st.column_config.CheckboxColumn("Also the real-terms peak?"),
            "real_peak_in_today_usd_m": st.column_config.NumberColumn("Real-terms peak, today's $M", format="%.1f"),
            "record_date": st.column_config.DateColumn("Record sale"),
        },
    )
    st.caption("When 'Also the real-terms peak?' is unticked, an older sale was bigger once inflation is allowed for "
               "(for example Van Gogh's new 2026 record is still below Dr. Gachet's 1990 price in today's dollars).")

    st.subheader("How an artist's record has climbed")
    who = st.selectbox("Artist", list(rec["artist"]) if len(rec) else [])
    if who:
        ladder = M.record_ladder(lots, who)
        st.bar_chart(ladder.set_index("title")["price_usd_m"])
        st.dataframe(ladder, hide_index=True,
                     column_config={"price_usd_m": st.column_config.NumberColumn("Price ($M)", format="%.1f"),
                                    "price_now_usd_m": st.column_config.NumberColumn("In today's $M", format="%.1f"),
                                    "sale_date": st.column_config.DateColumn("Sale date")})

# ---- Price history ----------------------------------------------------------------------
with tab_history:
    st.subheader("One painting's price history")
    works = sorted(history["work"].unique())
    work = st.selectbox("Work", works)
    h = history[history["work"] == work].sort_values("event_date").copy()
    h["price_usd_known"] = h["price_usd"]
    chart_df = h.dropna(subset=["price_usd"])
    if not chart_df.empty:
        import altair as alt

        chart = (
            alt.Chart(chart_df)
            .mark_line(point=True)
            .encode(
                x=alt.X("event_date:T", title="Year"),
                y=alt.Y("price_usd:Q", scale=alt.Scale(type="log"), title="Price (USD, log scale)"),
                tooltip=["event_date:T", "price_usd:Q", "channel:N", "venue:N"],
            )
        )
        st.altair_chart(chart)
    st.dataframe(
        h[["event_date", "channel", "venue", "price_original", "currency_original", "price_usd", "note"]],
        hide_index=True,
        column_config={"event_date": st.column_config.DateColumn("Date", format="YYYY")},
    )
    st.caption("Dates marked 'not given' in the note are placed at the start of the year. "
               "Private sales are shown because they are part of the work's history, but they are not auction results.")

# ---- News & new lots -----------------------------------------------------------------------
with tab_news:
    st.subheader("Latest headlines")
    if not app["news"]:
        st.info("Click **Refresh data** in the sidebar to load headlines.")
    for item in app["news"][:12]:
        src = f" ({item['source']})" if item.get("source") else ""
        st.markdown(f"- [{item['title']}]({item['link']}){src}")

    st.subheader("New big lots found on Wikipedia")
    new = D.new_wikipedia_lots(app["curated"], app["wiki"])
    if app["wiki"] is None:
        st.info("Click **Refresh data** to compare against Wikipedia's list of the most expensive paintings.")
    elif new.empty:
        st.success("Nothing new: every New York auction sale on Wikipedia's list is already in the dataset.")
    else:
        st.write("These sales are on Wikipedia's list but not in `data/lots.csv`. They are already included in the "
                 "tables above, marked 'Unclassified', so you can promote them into `lots.csv` when you want to add detail.")
        st.dataframe(new[["title", "artist", "price_usd_m", "sale_date", "house", "city"]],
                     hide_index=True)

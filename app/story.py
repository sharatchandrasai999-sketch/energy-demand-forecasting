"""Project story tab: an interactive walk from the idea and the data sources to the finished solution."""
import re
from pathlib import Path

import duckdb
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

AMBER, BLUE, RED, GREEN, CYAN, GREY, PURPLE = "#f59e0b", "#3b82f6", "#ef4444", "#22c55e", "#06b6d4", "#64748b", "#a855f7"
SEASON_COLORS = {"Winter": BLUE, "Spring": GREEN, "Summer": RED, "Autumn": AMBER}
ROOT = Path(__file__).resolve().parents[1]

STEPS = ["💡 Idea", "📦 Sources", "🧹 Cleaning", "🔎 SQL exploration", "🧩 Features",
         "🧠 Modelling", "🧪 Testing", "🚀 Solution"]

CSS = """
<style>
.stepper {display:flex; align-items:center; margin: 6px 0 18px 0;}
.stp {display:flex; flex-direction:column; align-items:center; min-width:86px;}
.stp .dot {width:36px; height:36px; border-radius:50%; display:flex; align-items:center; justify-content:center;
  background:#131c31; color:#64748b; font-weight:800; border:2px solid #334155;}
.stp.done .dot {background:rgba(34,197,94,.18); color:#86efac; border-color:#22c55e;}
.stp.active .dot {background:#f59e0b; color:#0b1220; border-color:#f59e0b; box-shadow:0 0 0 6px rgba(245,158,11,.22);}
.stp .lbl {font-size:.78rem; color:#64748b; margin-top:6px; text-align:center;}
.stp.done .lbl {color:#94a3b8;}
.stp.active .lbl {color:#f8fafc; font-weight:700;}
.sbar {flex:1; height:3px; background:#334155; margin-bottom:24px; border-radius:2px;}
.sbar.done {background:#22c55e;}
.chap {background:linear-gradient(160deg,#131c31,#0f172a); border:1px solid #1e293b; border-radius:18px; padding:20px 22px;}
.chap .kick {color:#f59e0b; font-size:.78rem; text-transform:uppercase; letter-spacing:.08em; font-weight:700;}
.chap h3 {margin:2px 0 10px 0; color:#f8fafc;}
.chap .q {background:rgba(59,130,246,.12); border-left:3px solid #3b82f6; padding:10px 12px; border-radius:8px;
  color:#dbeafe; margin-bottom:12px;}
.chap .lab {color:#94a3b8; font-size:.8rem; text-transform:uppercase; letter-spacing:.06em; margin-top:6px;}
.chap ul {margin:6px 0 10px 0; padding-left:20px; color:#cbd5e1;}
.chap li {margin-bottom:5px; line-height:1.45;}
.chap .res {background:rgba(34,197,94,.12); border-left:3px solid #22c55e; padding:10px 12px; border-radius:8px; color:#dcfce7;}
.src {background:#131c31; border:1px solid #1e293b; border-radius:14px; padding:14px 16px; margin-bottom:10px;}
.src h4 {margin:0 0 4px 0; color:#f8fafc; font-size:1rem;}
.src p {margin:0 0 6px 0; color:#94a3b8; font-size:.9rem;}
.src a {color:#93c5fd; margin-right:12px; font-size:.85rem;}
.tile {background:#131c31; border:1px solid #1e293b; border-radius:14px; padding:12px 14px; text-align:center;}
.tile .n {font-size:1.6rem; font-weight:800; color:#f8fafc;}
.tile .t {font-size:.78rem; color:#94a3b8; text-transform:uppercase; letter-spacing:.05em;}
.tile .x {font-size:.78rem; color:#64748b; margin-top:2px;}
</style>
"""

SOURCES = [
    ("⚡", "PJM East hourly electricity demand",
     "Megawatts used every hour from 1 Jan 2002 to 3 Aug 2018. PJM runs the grid for all or parts of 13 US "
     "states and DC; "
     "PJM East covers the Philadelphia, New Jersey, Baltimore and Washington DC area.",
     "Public dataset 'Hourly Energy Consumption' on Kaggle, downloaded from a public GitHub mirror of it.",
     [("Kaggle dataset", "https://www.kaggle.com/datasets/robikscube/hourly-energy-consumption"),
      ("GitHub mirror", "https://github.com/panambY/Hourly_Energy_Consumption"),
      ("PJM", "https://www.pjm.com")]),
    ("🌡️", "Open-Meteo historical weather",
     "Hourly temperature, feels-like temperature, humidity, rain and cloud cover for 4 cities, 2002-2018.",
     "Free archive API, no key needed. The 4 cities are blended into one regional reading, weighted by metro population.",
     [("API docs", "https://open-meteo.com/en/docs/historical-weather-api")]),
    ("📅", "US federal holidays",
     "Name of every federal holiday from 2002 to 2018, so the model knows when offices close.",
     "Python 'holidays' package.",
     [("PyPI page", "https://pypi.org/project/holidays/")]),
]
# name, lat, lon, weight (metro population in millions, rounded) - same as src/fetch_weather.py
CITIES = [("Philadelphia", 39.95, -75.17, 6.2), ("Newark", 40.74, -74.17, 5.0),
          ("Baltimore", 39.29, -76.61, 2.8), ("Washington DC", 38.91, -77.04, 6.3)]

SQL_QUESTIONS = {
    "⏰ What time of day is busiest, by season?": """SELECT season, hour, ROUND(AVG(demand_mw)) AS avg_mw
FROM energy_hourly
WHERE NOT is_weekend AND NOT is_holiday      -- normal working days only
GROUP BY season, hour
ORDER BY season, hour""",
    "🌡️ At what temperature is demand lowest?": """SELECT ROUND(temp_c) AS temp_c, ROUND(AVG(demand_mw)) AS avg_mw, COUNT(*) AS hours
FROM energy_hourly
GROUP BY ROUND(temp_c)
HAVING COUNT(*) >= 50                        -- skip rare extremes
ORDER BY temp_c""",
    "📉 Is yearly energy use going up or down?": """SELECT year, ROUND(SUM(demand_mw) / 1e6, 1) AS energy_twh
FROM energy_hourly
WHERE year BETWEEN 2002 AND 2017             -- full years only
GROUP BY year
ORDER BY year""",
    "🔥 Which 10 days hit the highest peaks?": """SELECT CAST(ts AS DATE) AS day,
       ROUND(MAX(demand_mw)) AS peak_mw,
       ROUND(MAX(temp_c), 1) AS max_temp_c
FROM energy_hourly
GROUP BY CAST(ts AS DATE)
ORDER BY peak_mw DESC
LIMIT 10""",
    "🏖️ How much lower are weekends and holidays?": """SELECT CASE WHEN is_holiday THEN 'Holiday'
            WHEN is_weekend THEN 'Weekend'
            ELSE 'Weekday' END AS day_type,
       ROUND(AVG(demand_mw)) AS avg_mw,
       COUNT(*) / 24 AS days
FROM energy_hourly
GROUP BY day_type
ORDER BY avg_mw DESC""",
}

GROUPS = {"Calendar": ["hour", "dow", "month", "day_of_year", "is_weekend", "is_holiday", "year"],
          "Weather": ["temp_c", "feels_like_c", "humidity", "cloud_pct", "temp_24h_mean", "temp_72h_mean",
                      "temp_day_max", "cooling_deg", "heating_deg"],
          "Memory (past demand)": ["lag_168", "lag_336", "lag_168_daily_mean"]}
GROUP_COLORS = {"Calendar": BLUE, "Weather": RED, "Memory (past demand)": PURPLE}


# ---------- helpers ----------------------------------------------------------------------
def stepper(active):
    parts = []
    for i, s in enumerate(STEPS):
        cls = "done" if i < active else ("active" if i == active else "")
        mark = "✓" if i < active else str(i + 1)
        parts.append(f'<div class="stp {cls}"><div class="dot">{mark}</div><div class="lbl">{s}</div></div>')
        if i < len(STEPS) - 1:
            parts.append(f'<div class="sbar {"done" if i < active else ""}"></div>')
    return '<div class="stepper">' + "".join(parts) + "</div>"


def chapter(i, question, did, result, tools):
    lis = "".join(f"<li>{d}</li>" for d in did)
    tags = "".join(f'<span class="tag">{t}</span>' for t in tools)
    st.markdown(
        f'<div class="chap"><div class="kick">Chapter {i + 1} of {len(STEPS)}</div><h3>{STEPS[i]}</h3>'
        f'<div class="q">❓ {question}</div><div class="lab">What I did</div><ul>{lis}</ul>'
        f'<div class="res">✅ {result}</div><div style="margin-top:12px">{tags}</div></div>',
        unsafe_allow_html=True)


def tile(n, t, x=""):
    return f'<div class="tile"><div class="n">{n}</div><div class="t">{t}</div><div class="x">{x}</div></div>'


def quality_log():
    text = (ROOT / "reports" / "data_quality.md").read_text(encoding="utf-8")
    return {k: int(v.replace(",", "")) for k, v in re.findall(r"\*\*(.+?)\*\*: ([\d,]+)", text)}


@st.cache_resource
def sql_connection(_df):
    con = duckdb.connect()
    con.register("energy_hourly", _df[["ts", "demand_mw", "temp_c", "hour", "year", "season",
                                       "is_weekend", "is_holiday"]])
    return con


@st.cache_data
def run_sql(sql, _con):
    return _con.execute(sql).df()


def sql_chart(question, r):
    if question.startswith("⏰"):
        fig = px.line(r, x="hour", y="avg_mw", color="season", color_discrete_map=SEASON_COLORS, markers=True,
                      labels={"avg_mw": "Average MW", "hour": "Hour of day", "season": ""})
    elif question.startswith("🌡️"):
        fig = px.line(r, x="temp_c", y="avg_mw", markers=True, labels={"avg_mw": "Average MW", "temp_c": "Temperature (°C)"})
        low = r.loc[r.avg_mw.idxmin()]
        fig.add_annotation(x=low.temp_c, y=low.avg_mw, text=f"Lowest at {low.temp_c:.0f}°C", arrowcolor="#f8fafc",
                           font=dict(color="#f8fafc"), ay=-50)
        fig.update_traces(line_color=AMBER)
    elif question.startswith("📉"):
        fig = px.bar(r, x="year", y="energy_twh", text="energy_twh", labels={"energy_twh": "Energy (TWh)", "year": ""})
        fig.update_traces(marker_color=BLUE, textposition="outside")
        fig.update_yaxes(range=[r.energy_twh.min() * 0.85, r.energy_twh.max() * 1.05])
    elif question.startswith("🔥"):
        r = r.assign(label=pd.to_datetime(r.day).dt.strftime("%d %b %Y")).iloc[::-1]
        fig = px.bar(r, x="peak_mw", y="label", orientation="h", color="max_temp_c", color_continuous_scale="Inferno",
                     text="peak_mw", labels={"peak_mw": "Peak MW", "label": "", "max_temp_c": "Max °C"})
        fig.update_traces(texttemplate="%{text:,.0f}", textposition="inside")
        fig.update_xaxes(range=[r.peak_mw.min() * 0.9, r.peak_mw.max() * 1.01])
    else:
        fig = px.bar(r, x="day_type", y="avg_mw", color="day_type", text="avg_mw",
                     color_discrete_map={"Weekday": AMBER, "Weekend": BLUE, "Holiday": GREEN},
                     labels={"avg_mw": "Average MW", "day_type": ""})
        fig.update_traces(texttemplate="%{text:,.0f}", textposition="outside", showlegend=False)
    return fig


def gaps_table(df):
    f = df.loc[df.was_filled, ["ts"]].copy()
    f["grp"] = (f.ts.diff() != pd.Timedelta(hours=1)).cumsum()
    return f.groupby("grp").ts.agg(["min", "max", "count"]).reset_index(drop=True)


def feature_view(df, name, friendly):
    s = df[[name, "demand_mw"]].dropna()
    if s[name].nunique() > 40:
        bins = pd.cut(s[name], 40)
        g = s.groupby(bins, observed=True).demand_mw.agg(["mean", "size"]).reset_index()
        g["x"] = g[name].apply(lambda b: b.mid)
        g = g[g["size"] >= 30]
    else:
        g = s.groupby(name).demand_mw.agg(["mean", "size"]).reset_index().rename(columns={name: "x"})
        g["x"] = g["x"].astype(float)
    fig = px.line(g, x="x", y="mean", markers=True,
                  labels={"x": friendly.get(name, name), "mean": "Average demand (MW)"})
    fig.update_traces(line_color=CYAN)
    return fig


# ---------- main --------------------------------------------------------------------------
def render(ctx):
    df, meta, adv, imp = ctx["df"], ctx["meta"], ctx["adv"], ctx["importance"]
    preds, chart, friendly = ctx["test_preds"], ctx["chart"], ctx["friendly"]
    st.markdown(CSS, unsafe_allow_html=True)
    st.markdown('<div class="section">📖 How this project was built, start to finish</div>'
                '<div class="sub">From a public CSV to a working forecasting tool in 8 chapters. '
                'Click any chapter, or use Next to walk through it like a presentation.</div>',
                unsafe_allow_html=True)

    if not st.session_state.get("story_step"):
        st.session_state.story_step = STEPS[0]

    def move(d):
        i = STEPS.index(st.session_state.story_step or STEPS[0])
        st.session_state.story_step = STEPS[max(0, min(len(STEPS) - 1, i + d))]

    st.segmented_control("Chapter", STEPS, key="story_step", label_visibility="collapsed")
    i = STEPS.index(st.session_state.story_step or STEPS[0])
    st.markdown(stepper(i), unsafe_allow_html=True)
    left, right = st.columns([1, 1.35], gap="large")
    gb, nv, lin = meta["test"]["gradient_boosting"], meta["test"]["naive_last_week"], meta["test"]["linear"]

    # 1. IDEA ---------------------------------------------------------------------------
    if i == 0:
        with left:
            chapter(i, "Can weather and the calendar predict a region's electricity use accurately enough to "
                       "warn about grid-stress days a week ahead?",
                    ["Grid operators must decide in advance how many power plants to run. Too little power means "
                     "costly emergency purchases or blackouts; too much wastes fuel and money.",
                     "Demand swings with heat, cold, time of day, weekends and holidays, so it should be predictable.",
                     "I set three goals: beat the simple 'same as last week' guess by a wide margin, catch most "
                     "high-stress days, and explain in plain English what drives demand."],
                    "A clear, business-relevant question with a measurable answer: forecast error and stress days caught.",
                    ["Problem framing", "Success metrics", "Domain research"])
        with right:
            s = ctx["hot_start"]
            w = df[(df.ts >= s) & (df.ts < s + pd.Timedelta(days=7))]
            fig = go.Figure()
            fig.add_trace(go.Scatter(x=w.ts, y=w.demand_mw / 1000, name="Demand (GW)", fill="tozeroy",
                                     line=dict(color=AMBER, width=2), fillcolor="rgba(245,158,11,.15)"))
            fig.add_trace(go.Scatter(x=w.ts, y=w.temp_c, name="Temperature (°C)", yaxis="y2",
                                     line=dict(color=RED, width=2, dash="dot")))
            fig.add_hline(y=ctx["alert_mw"] / 1000, line_dash="dash", line_color="#f8fafc",
                          annotation_text="Grid-stress level", annotation_font_color="#f8fafc")
            fig.update_layout(title="The challenge in one picture: demand follows the heat (hottest week of 2018)",
                              yaxis=dict(title="GW", range=[20, max(w.demand_mw.max() / 1000 * 1.08, 52)]),
                              yaxis2=dict(title="°C", overlaying="y", side="right", showgrid=False, tickformat=".0f"),
                              legend=dict(orientation="h", y=-0.15))
            chart(fig, 430)
            sens = adv["sensitivity_mw_per_degC"]
            t = st.columns(3)
            t[0].markdown(tile(f"{df.demand_mw.max() / 1000:.1f} GW", "All-time peak", "2 Aug 2006"), unsafe_allow_html=True)
            t[1].markdown(tile("66%", "Daily swing", "summer weekday, 4 am vs 5 pm"), unsafe_allow_html=True)
            t[2].markdown(tile(f"+{sens['Summer']:,.0f} MW", "Per +1°C in summer", "about a large power plant"),
                          unsafe_allow_html=True)

    # 2. SOURCES ------------------------------------------------------------------------
    elif i == 1:
        with left:
            st.markdown(f'<div class="chap" style="margin-bottom:10px"><div class="kick">Chapter 2 of {len(STEPS)}</div>'
                        f'<h3>{STEPS[1]}</h3><div class="q" style="margin-bottom:0">❓ Where does the data come from, and '
                        'can anyone check it? Every source below is public and free.</div></div>', unsafe_allow_html=True)
            for icon, name, what, who, links in SOURCES:
                a = "".join(f'<a href="{u}" target="_blank">🔗 {t}</a>' for t, u in links)
                st.markdown(f'<div class="src"><h4>{icon} {name}</h4><p>{what}</p><p><i>{who}</i></p>{a}</div>',
                            unsafe_allow_html=True)
        with right:
            c = pd.DataFrame(CITIES, columns=["city", "lat", "lon", "weight"])
            c["share"] = (c.weight / c.weight.sum() * 100).round(0)
            fig = go.Figure(go.Scattergeo(
                lat=c.lat, lon=c.lon, text=c.city, mode="markers+text",
                textposition=["top center", "top center", "top right", "middle left"],
                marker=dict(size=c.weight * 7, color=AMBER, opacity=.8, line=dict(color="#f8fafc", width=1)),
                textfont=dict(color="#f8fafc", size=13),
                customdata=c[["weight", "share"]],
                hovertemplate="<b>%{text}</b><br>Metro ≈ %{customdata[0]} M people<br>Weight %{customdata[1]:.0f}%<extra></extra>"))
            fig.update_geos(scope="north america", resolution=50, showsubunits=True, subunitcolor="#64748b",
                            showland=True, landcolor="#1e293b", showocean=True, oceancolor="#0b1220",
                            bgcolor="rgba(0,0,0,0)", showlakes=False, lataxis_range=[37.4, 41.8],
                            lonaxis_range=[-80, -72], projection_type="mercator", showcountries=False,
                            showcoastlines=True, coastlinecolor="#64748b", showframe=False)
            fig.update_layout(title="Weather stations blended into one regional temperature (bubble = population)")
            chart(fig, 420)
            fig = px.bar(c.sort_values("share"), x="share", y="city", orientation="h", text="share",
                         labels={"share": "Share of the regional temperature (%)", "city": ""})
            fig.update_traces(marker_color=AMBER, texttemplate="%{text:.0f}%", textposition="outside")
            fig.update_layout(title="How much each city counts", xaxis_range=[0, 40])
            chart(fig, 230)
            with st.expander("👀 Peek at the raw demand file, exactly as downloaded"):
                raw = ROOT / "data" / "raw" / "PJME_hourly.csv"
                if raw.exists():
                    st.dataframe(pd.read_csv(raw, nrows=6), hide_index=True, width="stretch")
                    st.caption("Two columns only: a timestamp and megawatts. Note the file isn't even in time order: "
                               "it starts on 31 Dec 2002.")
                else:
                    st.caption("Raw file not included in this deployment.")

    # 3. CLEANING -----------------------------------------------------------------------
    elif i == 2:
        q = quality_log()
        with left:
            chapter(i, "Can I trust the data? Every hour must appear exactly once, with a weather reading.",
                    [f"Sorted the file and found <b>{q.get('duplicate timestamps', 0)}</b> hours that appeared twice. "
                     "All were 2 a.m. on the November clock-change night, so I averaged each pair.",
                     f"Built a complete hourly calendar and found <b>{q.get('missing hours', 0)}</b> missing hours. "
                     "29 of them were daylight-saving clock-change nights; one (10 Dec 2010, midnight) was a genuine gap in the source file. "
                     "Each gap was a single hour, so I filled it by drawing a straight line between its neighbours.",
                     "Checked for meter glitches (readings below half the weekly median): "
                     f"<b>{q.get('glitch readings removed', 0)}</b> found.",
                     "Joined weather and holidays by timestamp, then saved one clean table (Parquet + DuckDB)."],
                    f"{q.get('clean rows', len(df)):,} clean hours, no gaps, and "
                    f"{q.get('hours without weather', 0)} hours missing weather.",
                    ["pandas", "Data validation", "Time-series cleaning", "DuckDB"])
        with right:
            t = st.columns(4)
            t[0].markdown(tile(f"{q.get('raw rows', 0):,}", "Raw rows"), unsafe_allow_html=True)
            t[1].markdown(tile(q.get("duplicate timestamps", 0), "Duplicates", "merged"), unsafe_allow_html=True)
            t[2].markdown(tile(q.get("missing hours", 0), "Missing hours", "filled"), unsafe_allow_html=True)
            t[3].markdown(tile(f"{q.get('clean rows', 0):,}", "Clean hours", "ready"), unsafe_allow_html=True)
            gaps = gaps_table(df)
            if len(gaps):
                def why(ts):
                    return "🕑 clock change" if ts.day_of_week == 6 and ts.month in (3, 4, 10, 11) and ts.hour in (2, 3) \
                        else "⚠️ data gap"
                opts = {f"{r['min']:%d %b %Y %H:%M} · {why(r['min'])}": k for k, r in gaps.iterrows()}
                pick = st.selectbox("🔍 Inspect a repaired gap", list(opts), key="story_gap")
                g = gaps.loc[opts[pick]]
                win = df[(df.ts >= g["min"] - pd.Timedelta(hours=18)) & (df.ts <= g["max"] + pd.Timedelta(hours=18))]
                fill = win[win.was_filled]
                fig = go.Figure()
                fig.add_trace(go.Scatter(x=win.ts, y=win.demand_mw, name="Recorded", mode="lines+markers",
                                         line=dict(color=BLUE), marker=dict(size=5)))
                fig.add_trace(go.Scatter(x=fill.ts, y=fill.demand_mw, name="Filled by me", mode="markers",
                                         marker=dict(color=AMBER, size=13, symbol="diamond",
                                                     line=dict(color="#f8fafc", width=1))))
                fig.update_layout(title="Orange diamonds were missing in the source and filled in",
                                  yaxis_title="MW", legend=dict(orientation="h", y=-0.2))
                chart(fig, 340)

    # 4. SQL ----------------------------------------------------------------------------
    elif i == 3:
        con = sql_connection(df)
        with left:
            chapter(i, "What patterns are hiding in 145,000 hours of data?",
                    ["Loaded the clean table into DuckDB, a fast SQL database that runs inside Python.",
                     "Asked business questions in SQL: busiest hours, temperature effect, long-term trend, "
                     "record days, weekends and holidays.",
                     "Pick a question on the right: its SQL runs live on all 145,392 hours every time you choose."],
                    "Demand is lowest near 15°C and climbs fast in heat; summer weekdays peak near 5 pm; "
                    "yearly energy use fell about 9% from 2007 to 2017.",
                    ["SQL", "DuckDB", "Exploratory analysis", "Aggregation"])
        with right:
            qn = st.selectbox("💬 Pick a business question", list(SQL_QUESTIONS), key="story_sql")
            with st.expander("🧾 The SQL behind it", expanded=True):
                st.code(SQL_QUESTIONS[qn], language="sql")
            r = run_sql(SQL_QUESTIONS[qn], con)
            fig = sql_chart(qn, r)
            fig.update_layout(title=f"Live result: {qn[2:].strip()}")
            chart(fig, 430)
            with st.expander(f"Result table ({len(r)} rows)"):
                st.dataframe(r, hide_index=True, width="stretch")

    # 5. FEATURES -----------------------------------------------------------------------
    elif i == 4:
        with left:
            chapter(i, "How do I turn a timestamp and a weather report into numbers a model can learn from?",
                    ["<b>Calendar</b>: hour, weekday, month, day of year, weekend, holiday.",
                     "<b>Weather</b>: temperature now, its 24-hour and 72-hour averages (buildings store heat), "
                     "the day's high, feels-like, humidity, cloud.",
                     "<b>Comfort gap</b>: how many degrees above or below 15°C, the point where demand is lowest.",
                     "<b>Memory</b>: demand at the same hour 1 and 2 weeks earlier. I avoided yesterday's demand "
                     "so the model can forecast a full week ahead without peeking."],
                    "19 features in 3 families. The time of day and the last 24 hours of temperature matter most.",
                    ["Feature engineering", "Domain knowledge", "Leakage prevention"])
        with right:
            fi = imp.rename("mw").reset_index()
            fi.columns = ["feature", "mw"]
            fi["group"] = fi.feature.map({f: g for g, fs in GROUPS.items() for f in fs}).fillna("Calendar")
            fi["name"] = fi.feature.map(lambda f: friendly.get(f, f))
            fi = fi.sort_values("mw")
            fig = px.bar(fi, x="mw", y="name", color="group", orientation="h", color_discrete_map=GROUP_COLORS,
                         labels={"mw": "Extra error if this feature is scrambled (MW)", "name": "", "group": ""})
            fig.update_yaxes(categoryorder="total ascending")
            fig.update_layout(title="Which features the model leans on", legend=dict(orientation="h", y=-0.15))
            chart(fig, 470)
            choices = ["temp_c", "hour", "dow", "temp_72h_mean", "humidity", "lag_168", "month"]
            pick = st.selectbox("📈 See how one feature relates to demand", choices,
                                format_func=lambda f: friendly.get(f, f), key="story_feat")
            chart(feature_view(df, pick, friendly), 300)

    # 6. MODELLING ----------------------------------------------------------------------
    elif i == 5:
        names = meta["model_names"]
        with left:
            chapter(i, "Which approach forecasts best, and does machine learning beat simple rules?",
                    ["<b>Naive</b>: assume each hour equals the same hour last week. The bar to beat.",
                     "<b>Linear regression</b>: a straight-line formula over all features.",
                     "<b>Gradient boosting</b>: hundreds of small decision trees, each fixing the last one's errors. "
                     "It can learn curved and combined effects, like 'hot + weekday + 5 pm'.",
                     "Trained on 2002-2016, then scored on 2017-2018, which the models never saw."],
                    f"Gradient boosting: {gb['MAPE_pct']:.1f}% average error vs {lin['MAPE_pct']:.1f}% (linear) "
                    f"and {nv['MAPE_pct']:.1f}% (naive).",
                    ["scikit-learn", "Gradient boosting", "Baselines", "Model comparison"])
        with right:
            p = preds.sort_values("ts")
            weeks = list(pd.date_range(p.ts.min().normalize(), p.ts.max().normalize() - pd.Timedelta(days=7), freq="7D"))
            default = min(weeks, key=lambda d: abs(d - ctx["hot_start"]))
            wk = st.select_slider("Pick any test week", weeks, value=default, key="story_week",
                                  format_func=lambda d: f"{d:%d %b %Y}")
            models = st.multiselect("Models to show", list(names), default=list(names),
                                    format_func=lambda m: names[m], key="story_models")
            w = p[(p.ts >= wk) & (p.ts < wk + pd.Timedelta(days=7))]
            colors = {"naive_last_week": GREY, "linear": BLUE, "gradient_boosting": AMBER}
            fig = go.Figure(go.Scatter(x=w.ts, y=w.actual_mw / 1000, name="What actually happened",
                                       line=dict(color="#f8fafc", width=3)))
            for m in models:
                fig.add_trace(go.Scatter(x=w.ts, y=w[m] / 1000, name=names[m], line=dict(color=colors.get(m), width=2,
                                         dash="dot" if m != "gradient_boosting" else None)))
            fig.update_layout(title="Forecast vs reality, hour by hour", yaxis_title="GW",
                              legend=dict(orientation="h", y=-0.18))
            chart(fig, 380)
            if models:
                cols = st.columns(len(models))
                for c, m in zip(cols, models):
                    e = (abs(w[m] - w.actual_mw) / w.actual_mw).mean() * 100
                    short = {"naive_last_week": "Naive", "linear": "Linear", "gradient_boosting": "Boosting"}.get(m, m)
                    c.metric(f"{short} error", f"{e:.1f}%", help=f"{names[m]}: average hourly error this week")

    # 7. TESTING ------------------------------------------------------------------------
    elif i == 6:
        with left:
            chapter(i, "Would this hold up in the real world, or did I just get lucky?",
                    ["Split strictly by time, never shuffled: the model never sees the future it's tested on.",
                     "Tuned settings on 2015-2016, then took the 'final exam' on 2017-2018 exactly once.",
                     "Walk-forward backtest: re-trained and tested year by year from 2008 to 2018.",
                     "Added an 80% confidence band and calibrated it on held-out data.",
                     "Hunted for days the model got badly wrong, and traced them to storms and holidays."],
                    f"Error stayed between {min(v['model'] for v in adv['backtest_by_year'].values()):.1f}% and "
                    f"{max(v['model'] for v in adv['backtest_by_year'].values()):.1f}% in every one of 11 years. "
                    f"Caught {gb['alert_days_caught']} of {gb['alert_days_actual']} stress days.",
                    ["Time-based validation", "Backtesting", "Conformal prediction", "Error analysis"])
        with right:
            tl = pd.DataFrame([
                ("Step 1: tune", "Train", "2002-01-01", "2015-01-01"),
                ("Step 1: tune", "Validate", "2015-01-01", "2017-01-01"),
                ("Step 2: final exam", "Train", "2002-01-01", "2017-01-01"),
                ("Step 2: final exam", "Test (never seen)", "2017-01-01", "2018-08-03"),
            ], columns=["stage", "part", "start", "end"])
            fig = px.timeline(tl, x_start="start", x_end="end", y="stage", color="part",
                              color_discrete_map={"Train": BLUE, "Validate": AMBER, "Test (never seen)": GREEN})
            fig.update_yaxes(autorange="reversed", title="")
            fig.update_layout(title="Data split by time", legend=dict(orientation="h", y=-0.3, title=""))
            chart(fig, 230)
            bt = pd.DataFrame(adv["backtest_by_year"]).T.reset_index().rename(columns={"index": "year"})
            fig = go.Figure([go.Bar(x=bt.year, y=bt.naive, name="Naive guess", marker_color=GREY),
                             go.Bar(x=bt.year, y=bt.model, name="My model", marker_color=AMBER,
                                    text=bt.model, textposition="outside")])
            fig.update_layout(title="Walk-forward backtest: error every year (lower is better)", barmode="group",
                              yaxis_title="Average error (%)", legend=dict(orientation="h", y=-0.2))
            chart(fig, 330)

    # 8. SOLUTION -----------------------------------------------------------------------
    else:
        with left:
            chapter(i, "What does the finished product do for a grid planner?",
                    ["<b>7-day forecast</b> with a confidence band and a red flag on likely grid-stress days.",
                     "<b>Heatwave simulator</b>: drag a slider to see what +3°C does to next week's peak.",
                     "<b>Storm detector</b>: lists days the grid behaved unusually, with the likely reason.",
                     "<b>Business view</b>: translates forecast errors into energy and an illustrative cost.",
                     "<b>Next</b>: plug in live weather forecasts, add an AI analyst that answers questions in "
                     "plain English, and deploy it online."],
                    f"Error cut from {nv['MAPE_pct']:.0f}% to {gb['MAPE_pct']:.1f}%, stress days caught up from "
                    f"{nv['alert_days_caught']} to {gb['alert_days_caught']} of {gb['alert_days_actual']}.",
                    ["Streamlit", "Plotly", "Storytelling", "Decision support"])
        with right:
            names = meta["model_names"]
            order = ["naive_last_week", "linear", "gradient_boosting"]
            lab = ["Naive", "Linear", "Boosting"]
            colors = [GREY, BLUE, AMBER]
            a, b = st.columns(2)
            with a:
                fig = go.Figure(go.Bar(x=lab, y=[meta["test"][m]["MAPE_pct"] for m in order], marker_color=colors,
                                       text=[f"{meta['test'][m]['MAPE_pct']:.1f}%" for m in order], textposition="outside"))
                fig.update_layout(title="Average error (lower is better)", yaxis_title="%")
                chart(fig, 330)
            with b:
                fig = go.Figure(go.Bar(x=lab, y=[meta["test"][m]["alert_days_caught"] for m in order],
                                       marker_color=colors, textposition="outside",
                                       text=[f"{meta['test'][m]['alert_days_caught']}/{gb['alert_days_actual']}"
                                             for m in order]))
                fig.update_layout(title="Stress days caught (higher is better)",
                                  yaxis=dict(range=[0, gb["alert_days_actual"] * 1.2]))
                chart(fig, 330)
            st.markdown('<div class="src"><h4>👉 Try the solution yourself</h4><p>Open <b>⚡ 7-day forecast</b> and '
                        'drag the heatwave slider in the sidebar, then visit <b>🌪️ Storms & surprises</b> to see '
                        'Hurricane Sandy in the data.</p></div>', unsafe_allow_html=True)

    st.write("")
    n = st.columns([1, 3, 1])
    n[0].button("◀ Previous", on_click=move, args=(-1,), disabled=i == 0, width="stretch", key="story_prev")
    n[1].progress((i + 1) / len(STEPS), text=f"Chapter {i + 1} of {len(STEPS)}: {STEPS[i]}")
    n[2].button("Next ▶", on_click=move, args=(1,), disabled=i == len(STEPS) - 1, width="stretch",
                key="story_next")

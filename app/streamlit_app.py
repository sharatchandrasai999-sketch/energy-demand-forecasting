"""Predicting the Grid: interactive energy demand forecasting dashboard.

Run:  streamlit run app/streamlit_app.py
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import plotly.io as pio
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import analyst  # noqa: E402
import story  # noqa: E402
from events import EVENT_RANGES, label_event  # noqa: E402,F401
from features import FRIENDLY  # noqa: E402
from forecast import daily_summary, forecast_window, load_band_models, load_features, load_model  # noqa: E402

st.set_page_config(page_title="Predicting the Grid", page_icon="⚡", layout="wide")

# ---------- look & feel ------------------------------------------------------------
AMBER, BLUE, RED, GREEN, CYAN, GREY, PURPLE = "#f59e0b", "#3b82f6", "#ef4444", "#22c55e", "#06b6d4", "#64748b", "#a855f7"
SEASON_COLORS = {"Winter": BLUE, "Spring": GREEN, "Summer": RED, "Autumn": AMBER}
pio.templates["grid"] = go.layout.Template(pio.templates["plotly_dark"])
pio.templates["grid"].layout.update(
    paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)", font=dict(color="#cbd5e1", size=13),
    xaxis=dict(gridcolor="rgba(148,163,184,0.12)", zerolinecolor="rgba(148,163,184,0.25)"),
    yaxis=dict(gridcolor="rgba(148,163,184,0.12)", zerolinecolor="rgba(148,163,184,0.25)"),
    colorway=[BLUE, AMBER, RED, GREEN, PURPLE, CYAN], margin=dict(l=10, r=10, t=50, b=10),
    hoverlabel=dict(bgcolor="#131c31"))
pio.templates.default = "grid"

st.markdown("""
<style>
.block-container {padding-top: 1.6rem; max-width: 1400px;}
[data-testid="stMetric"] {background: linear-gradient(145deg,#131c31,#0f172a); border: 1px solid #1e293b;
  border-radius: 16px; padding: 16px 18px; box-shadow: 0 4px 18px rgba(0,0,0,.25);}
[data-testid="stMetricLabel"] p {color:#94a3b8; font-size: .85rem; text-transform: uppercase; letter-spacing: .04em;}
[data-testid="stMetricValue"] {font-size: clamp(1.25rem, 1.55vw, 1.9rem); font-weight: 700; color: #f8fafc;}
[data-testid="stMetricValue"], [data-testid="stMetricValue"] *, [data-testid="stMetricLabel"], [data-testid="stMetricLabel"] * {
  white-space: normal !important; overflow: visible !important; text-overflow: clip !important; line-height: 1.2;}
.hero {background: radial-gradient(circle at 10% 20%, rgba(245,158,11,.25), transparent 40%),
  radial-gradient(circle at 90% 10%, rgba(59,130,246,.30), transparent 45%), linear-gradient(135deg,#0f172a,#131c31);
  border:1px solid #1e293b; border-radius: 22px; padding: 28px 32px; margin-bottom: 18px;}
.hero h1 {font-size: 2.6rem; margin: 0; color: #f8fafc;}
.hero p {color:#cbd5e1; font-size: 1.1rem; margin: 6px 0 14px 0;}
.tag {display:inline-block; padding: 4px 12px; margin: 0 6px 6px 0; border-radius: 999px; font-size: .8rem;
  background: rgba(59,130,246,.15); color:#93c5fd; border:1px solid rgba(59,130,246,.35);}
.card {background:#131c31; border:1px solid #1e293b; border-radius:16px; padding:16px 18px; height:100%;}
.card h4 {margin:0 0 6px 0; color:#f8fafc; font-size:1.05rem;}
.card p {margin:0; color:#94a3b8; font-size:.92rem; line-height:1.45;}
.big {font-size: 1.7rem; font-weight: 800;}
.day {border-radius:16px; padding:14px 10px; text-align:center; border:1px solid #1e293b; background:#131c31;}
.day.stress {background: linear-gradient(180deg, rgba(239,68,68,.28), #131c31); border-color: rgba(239,68,68,.6);}
.day .d {color:#94a3b8; font-size:.8rem; text-transform:uppercase; letter-spacing:.05em;}
.day .i {font-size:1.8rem; margin:4px 0;}
.day .g {font-size:1.35rem; font-weight:800; color:#f8fafc;}
.day .s {color:#94a3b8; font-size:.8rem;}
.section {font-size:1.25rem; font-weight:700; color:#f8fafc; margin: 18px 0 4px 0;}
.sub {color:#94a3b8; margin-bottom: 8px;}
</style>
""", unsafe_allow_html=True)


def section(title, sub=None):
    st.markdown(f'<div class="section">{title}</div>' + (f'<div class="sub">{sub}</div>' if sub else ""),
                unsafe_allow_html=True)


def card(icon, title, text, color=AMBER):
    return (f'<div class="card"><h4><span style="color:{color}">{icon}</span> {title}</h4><p>{text}</p></div>')


def chart(fig, h=420):
    fig.update_layout(height=h)
    st.plotly_chart(fig, width="stretch", config={"displaylogo": False})


# ---------- data ---------------------------------------------------------------------
@st.cache_resource
def get_data():
    load_model(); load_band_models()
    return load_features()


@st.cache_data
def get_meta():
    meta = json.loads((ROOT / "models" / "metrics.json").read_text())
    adv = json.loads((ROOT / "models" / "advanced.json").read_text())
    imp = pd.read_csv(ROOT / "models" / "feature_importance.csv", index_col=0)["mae_increase_mw"]
    preds = pd.read_parquet(ROOT / "data" / "processed" / "test_predictions.parquet")
    back = pd.read_parquet(ROOT / "data" / "processed" / "backtest_predictions.parquet")
    unusual = pd.read_csv(ROOT / "data" / "processed" / "unusual_days.csv", parse_dates=["date"])
    return meta, adv, imp, preds, back, unusual


SEASON = {12: "Winter", 1: "Winter", 2: "Winter", 3: "Spring", 4: "Spring", 5: "Spring",
          6: "Summer", 7: "Summer", 8: "Summer", 9: "Autumn", 10: "Autumn", 11: "Autumn"}


@st.cache_data
def daily_history():
    df = get_data()
    d = df.assign(date=df.ts.dt.normalize()).groupby("date").agg(
        avg_mw=("demand_mw", "mean"), peak_mw=("demand_mw", "max"), temp=("temp_c", "mean"),
        weekend=("is_weekend", "max"), holiday=("is_holiday", "max"), month=("month", "first"),
        year=("year", "first"), dow=("dow", "first")).reset_index()
    d["season"] = d.month.map(SEASON)
    return d


df = get_data()
meta, adv, importance, test_preds, backtest, unusual = get_meta()
hist = daily_history()
test_start = pd.Timestamp(meta["test_period"][0]).normalize()
last_start = pd.Timestamp(meta["test_period"][1]).normalize() - pd.Timedelta(days=7)
test = df[df.ts >= test_start]
ALL_TIME_PEAK = float(df.demand_mw.max())
gb, naive = meta["test"]["gradient_boosting"], meta["test"]["naive_last_week"]


def week_start_for(ts):
    return min(max(ts.normalize() - pd.Timedelta(days=3), test_start + pd.Timedelta(days=7)), last_start)


PRESETS = {
    "🔥 Hottest week (Jul 2018)": week_start_for(test.loc[test.demand_mw.idxmax(), "ts"]),
    "🥶 Coldest week (Jan 2018)": week_start_for(test.loc[test.temp_c.idxmin(), "ts"]),
    "🎄 Christmas week 2017": pd.Timestamp("2017-12-22"),
    "🌸 Mild spring week": pd.Timestamp("2018-04-23"),
    "📅 Pick a date...": None,
}

# ---------- sidebar --------------------------------------------------------------------
with st.sidebar:
    st.markdown("## ⚡ Forecast controls")
    preset = st.selectbox("Week to forecast", list(PRESETS))
    if PRESETS[preset] is None:
        start = pd.Timestamp(st.date_input("Week starts on", value=pd.Timestamp("2018-06-01"),
                                           min_value=test_start + pd.Timedelta(days=7), max_value=last_start))
    else:
        start = PRESETS[preset]
    st.caption(f"{start:%a %d %b %Y} → {start + pd.Timedelta(days=6):%a %d %b %Y}")
    st.markdown("### 🌡️ Heatwave simulator")
    offset = st.slider("Make the week hotter / colder (°C)", -5.0, 5.0, 0.0, 0.5,
                       help="Shifts every hour's temperature, then re-runs the forecast.")
    alert_mw = st.number_input("Grid-stress alert level (MW)", 30_000, 65_000, int(meta["alert_mw"]), 500,
                               help="Default: 95th percentile of daily peaks since 2012.")
    show_actual = st.toggle("Show what actually happened", value=True)
    show_band = st.toggle("Show likely-range band", value=True,
                          help="Aims for 80% of hours; held 75% of real hours in testing.")
    st.divider()
    st.caption("Forecasts use a gradient-boosting model trained on 2002-2016. "
               "All weeks shown are from 2017-2018, which the model never saw.")

# ---------- hero ----------------------------------------------------------------------------
st.markdown(f"""
<div class="hero">
  <h1>⚡ Predicting the Grid</h1>
  <p>Forecasting electricity demand for <b>PJM East</b>, the grid behind Philadelphia, New Jersey, Baltimore and
  Washington DC, and finding out what makes it spike.</p>
  <span class="tag">SQL · DuckDB</span><span class="tag">Python · pandas</span><span class="tag">Machine learning</span>
  <span class="tag">Time-series forecasting</span><span class="tag">Uncertainty bands</span>
  <span class="tag">Anomaly detection</span><span class="tag">Streamlit · Plotly</span>
</div>""", unsafe_allow_html=True)

t_story, t_ai, *tabs = st.tabs(["📖 Project story", "🤖 Ask the analyst", "🏠 Overview", "⚡ 7-day forecast", "🔍 What drives demand",
                          "🎯 Model lab", "🌪️ Storms & surprises", "💰 Business impact", "ℹ️ How it works"])

# =========================================== PROJECT STORY ======================================
with t_story:
    story.render(dict(df=df, meta=meta, adv=adv, importance=importance, test_preds=test_preds, chart=chart,
                      friendly=FRIENDLY, hot_start=PRESETS["🔥 Hottest week (Jul 2018)"], alert_mw=alert_mw))

# =========================================== AI ANALYST =========================================
with t_ai:
    analyst.render(dict(meta=meta, adv=adv, start=start, offset=offset, alert_mw=alert_mw))

# =========================================== OVERVIEW ===========================================
with tabs[0]:
    k = st.columns(6)
    k[0].metric("Hours analysed", f"{len(df):,}")
    k[1].metric("Years of data", "16.6")
    k[2].metric("Forecast error", f"{gb['MAPE_pct']:.1f}%", f"vs {naive['MAPE_pct']:.0f}% naive", delta_color="off")
    k[3].metric("Stress days caught", f"{gb['alert_days_caught']}/{gb['alert_days_actual']}")
    k[4].metric("Years backtested", "11", f"avg {adv['backtest_overall_mape']:.1f}% error", delta_color="off")
    k[5].metric("Unusual days found", adv["unusual_days_count"], "incl. 2 hurricanes", delta_color="off")

    section("The pulse of the grid", "Daily peak demand, 2002-2018. Drag the slider below the chart to zoom in on any period.")
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=hist.date, y=hist.peak_mw / 1000, mode="lines", line=dict(color=BLUE, width=1),
                             fill="tozeroy", fillcolor="rgba(59,130,246,.12)", name="Daily peak"))
    roll = hist.set_index("date").peak_mw.rolling(365, center=True).mean() / 1000
    fig.add_trace(go.Scatter(x=roll.index, y=roll.values, line=dict(color=AMBER, width=3), name="1-year average"))
    peak_day = hist.loc[hist.peak_mw.idxmax()]
    for x, y, text in [(peak_day.date, peak_day.peak_mw / 1000, f"🔥 All-time peak {peak_day.peak_mw / 1000:.1f} GW"),
                       (pd.Timestamp("2012-10-30"), hist.set_index("date").loc["2012-10-30", "peak_mw"] / 1000, "🌀 Sandy"),
                       (pd.Timestamp("2014-01-07"), hist.set_index("date").loc["2014-01-07", "peak_mw"] / 1000, "🥶 Polar vortex")]:
        fig.add_annotation(x=x, y=y, text=text, showarrow=True, arrowhead=2, arrowcolor="#e5e7eb",
                           ax=0, ay=-40 if "Sandy" not in text else 40, font=dict(color="#f8fafc"),
                           bgcolor="rgba(19,28,49,.85)", bordercolor="#334155")
    fig.update_layout(yaxis_title="GW", yaxis_range=[15, 66], legend=dict(orientation="h", y=1.1),
                      xaxis=dict(rangeslider=dict(visible=True, thickness=0.08), type="date"))
    chart(fig, 460)

    left, right = st.columns([3, 2])
    with left:
        section("16 years at a glance", "Every square is one week; brighter means more electricity used.")
        h = hist.assign(week=hist.date.dt.isocalendar().week.astype(int).clip(upper=52))
        pv = h.pivot_table(index="year", columns="week", values="avg_mw", aggfunc="mean") / 1000
        fig = px.imshow(pv, color_continuous_scale="Inferno", aspect="auto",
                        labels=dict(x="Week of year", y="", color="Avg GW"))
        fig.update_yaxes(dtick=1)
        chart(fig, 430)
    with right:
        section("Four things the data says")
        st.markdown(card("🌡️", "Heat beats cold, 2 to 1",
                         f"Each +1°C in summer adds about <b>{adv['sensitivity_mw_per_degC']['Summer']:,.0f} MW</b>; each "
                         f"−1°C in winter adds about <b>{-adv['sensitivity_mw_per_degC']['Winter']:,.0f} MW</b>.", RED),
                    unsafe_allow_html=True)
        st.write("")
        st.markdown(card("🕔", "5 pm on a hot weekday is the danger zone",
                         "Summer demand swings 66% between 4 am and late afternoon. Of the days that topped 50 GW, 294 of 313 were in summer.", AMBER),
                    unsafe_allow_html=True)
        st.write("")
        st.markdown(card("📉", "Demand peaked in 2007",
                         "Yearly use fell 8.8% from 2007 to 2017, likely from efficiency gains like LEDs (still a hypothesis).", BLUE),
                    unsafe_allow_html=True)
        st.write("")
        st.markdown(card("🌀", "Storms show up as missing demand",
                         "Hurricane Sandy cut demand up to 33% below forecast as homes lost power. The model flagged it on its own.", PURPLE),
                    unsafe_allow_html=True)

# =========================================== FORECAST ===========================================
with tabs[1]:
    base = forecast_window(start, temp_offset_c=0.0, df=df)
    whatif = forecast_window(start, temp_offset_c=offset, df=df) if offset else base
    days = daily_summary(whatif, alert_mw)
    base_days = daily_summary(base, alert_mw)
    peak_row = days.loc[days.forecast_peak_mw.idxmax()]
    err = (abs(base.actual_mw - base.forecast_mw) / base.actual_mw).mean() * 100
    inside = ((base.actual_mw >= base.low_mw) & (base.actual_mw <= base.high_mw)).mean() * 100

    g, kp = st.columns([1.1, 2])
    with g:
        fig = go.Figure(go.Indicator(
            mode="gauge+number+delta" if offset else "gauge+number", value=peak_row.forecast_peak_mw / 1000,
            number=dict(suffix=" GW", valueformat=".1f", font=dict(size=40, color="#f8fafc")),
            delta=dict(reference=base_days.forecast_peak_mw.max() / 1000, valueformat="+.1f",
                       increasing=dict(color=RED), decreasing=dict(color=GREEN)) if offset else None,
            title=dict(text="Forecast weekly peak", font=dict(size=15, color="#94a3b8")),
            gauge=dict(axis=dict(range=[20, 65], tickcolor="#64748b"), bar=dict(color=AMBER, thickness=0.3),
                       bgcolor="rgba(0,0,0,0)", borderwidth=0,
                       steps=[dict(range=[20, alert_mw / 1000 * 0.9], color="rgba(34,197,94,.25)"),
                              dict(range=[alert_mw / 1000 * 0.9, alert_mw / 1000], color="rgba(245,158,11,.3)"),
                              dict(range=[alert_mw / 1000, 65], color="rgba(239,68,68,.35)")],
                       threshold=dict(line=dict(color="#f8fafc", width=3), value=ALL_TIME_PEAK / 1000))))
        fig.add_annotation(x=0.5, y=-0.08, xref="paper", yref="paper", showarrow=False,
                           text="White line = all-time record (62.0 GW)", font=dict(size=11, color="#94a3b8"))
        fig.update_layout(margin=dict(l=35, r=35, t=40, b=35))
        chart(fig, 290)
    with kp:
        r1 = st.columns(3)
        r1[0].metric("Forecast peak", f"{peak_row.forecast_peak_mw / 1000:,.1f} GW",
                     delta=f"{(peak_row.forecast_peak_mw - base_days.forecast_peak_mw.max()) / 1000:+.1f} GW vs normal"
                     if offset else None, delta_color="inverse")
        r1[1].metric("Riskiest day", f"{pd.Timestamp(peak_row.date):%a %d %b}", f"peak ≈ {peak_row.peak_hour}:00",
                     delta_color="off")
        r1[2].metric("Grid-stress days", f"{int(days.alert.sum())} of 7",
                     delta=f"{int(days.alert.sum() - base_days.alert.sum()):+d} vs normal" if offset else None,
                     delta_color="inverse")
        r2 = st.columns(3)
        r2[0].metric("Energy this week", f"{whatif.forecast_mw.sum() / 1e6:,.2f} TWh",
                     delta=f"{(whatif.forecast_mw.sum() / base.forecast_mw.sum() - 1) * 100:+.1f}% vs normal"
                     if offset else None, delta_color="inverse")
        r2[1].metric("Model error this week", f"{err:.1f}%", help="Average hourly error vs what actually happened (normal weather).")
        r2[2].metric("Hours inside band", f"{inside:.0f}%", help="Share of hours where actual demand landed inside the 80% band.")

    # day cards
    cols = st.columns(7)
    for c, (_, r) in zip(cols, days.iterrows()):
        stress = bool(r.alert)
        icon = "🔥" if stress and r.max_temp_c > 20 else ("🥶" if stress else ("🎉" if isinstance(r.holiday, str) else "✅"))
        c.markdown(f"""<div class="day {'stress' if stress else ''}">
            <div class="d">{pd.Timestamp(r.date):%a %d %b}</div><div class="i">{icon}</div>
            <div class="g">{r.forecast_peak_mw / 1000:.1f} GW</div>
            <div class="s">🌡️ {r.max_temp_c:.0f}°C · ⏰ {r.peak_hour}:00</div>
            <div class="s">{'Grid stress' if stress else (r.holiday if isinstance(r.holiday, str) else 'Normal')}</div></div>""",
                   unsafe_allow_html=True)

    fig = go.Figure()
    if show_band:
        fig.add_trace(go.Scatter(x=pd.concat([whatif.ts, whatif.ts[::-1]]),
                                 y=pd.concat([whatif.high_mw, whatif.low_mw[::-1]]) / 1000, fill="toself",
                                 fillcolor="rgba(59,130,246,.18)", line=dict(width=0), name="80% confidence band",
                                 hoverinfo="skip"))
    if show_actual:
        fig.add_trace(go.Scatter(x=base.ts, y=base.actual_mw / 1000, name="Actual", line=dict(color="#f8fafc", width=2)))
    fig.add_trace(go.Scatter(x=base.ts, y=base.forecast_mw / 1000, name="Forecast", line=dict(color=BLUE, width=3, dash="dash")))
    if offset:
        fig.add_trace(go.Scatter(x=whatif.ts, y=whatif.forecast_mw / 1000, name=f"What-if ({offset:+.1f}°C)",
                                 line=dict(color=AMBER if offset > 0 else CYAN, width=3)))
    fig.add_hline(y=alert_mw / 1000, line=dict(color=RED, dash="dot"), annotation_text="Grid-stress level",
                  annotation_position="top left", annotation_font_color=RED)
    fig.update_layout(title="Hour-by-hour forecast", yaxis_title="Demand (GW)",
                      legend=dict(orientation="h", y=1.02, x=1, xanchor="right", yanchor="bottom"), hovermode="x unified")
    chart(fig, 460)

    left, right = st.columns([3, 2])
    with left:
        hm = whatif.assign(day=whatif.ts.dt.strftime("%a %d"), hour=whatif.ts.dt.hour).pivot_table(
            index="day", columns="hour", values="forecast_mw", sort=False) / 1000
        fig = px.imshow(hm, color_continuous_scale="Turbo", aspect="auto", labels=dict(x="Hour of day", y="", color="GW"))
        fig.update_layout(title="When the grid is busiest this week")
        chart(fig, 360)
    with right:
        hot_days = days[days.alert]
        lines = [f"**Riskiest moment:** {pd.Timestamp(peak_row.date):%A} around **{peak_row.peak_hour}:00**, "
                 f"forecast **{peak_row.forecast_peak_mw / 1000:,.1f} GW** with a high of {peak_row.max_temp_c:.0f}°C."]
        lines.append(f"**{len(hot_days)} stress day(s):** " + ", ".join(pd.to_datetime(hot_days.date).dt.strftime("%a"))
                     if len(hot_days) else "**No stress days expected** this week.")
        if offset:
            lines.append(f"**What-if {offset:+.1f}°C:** weekly peak **{(days.forecast_peak_mw.max() - base_days.forecast_peak_mw.max()) / 1000:+.1f} GW**, "
                         f"energy **{(whatif.forecast_mw.sum() / base.forecast_mw.sum() - 1) * 100:+.1f}%**.")
        lines.append(f"**Reliability:** actual demand stayed inside the band in {inside:.0f}% of hours this week.")
        section("📝 Analyst summary")
        st.info("\n\n".join(lines))
        if abs(offset) >= 4:
            st.caption("Tree models can't extrapolate far past temperatures seen in training, so very large "
                       "what-ifs on already-extreme days are likely underestimated.")
        out = whatif.assign(**{c: whatif[c].round(0) for c in ["forecast_mw", "low_mw", "high_mw"]})
        st.download_button("⬇️ Download this forecast (CSV)", out.to_csv(index=False), "forecast.csv", "text/csv",
                           width="stretch")

# =========================================== DRIVERS ===========================================
with tabs[2]:
    left, right = st.columns(2)
    with left:
        section("🌡️ The U-curve", "Each dot is one weekday. Heating on the left, air-conditioning on the right.")
        wd = hist[(hist.weekend == 0) & (hist.holiday == 0)]
        fig = px.scatter(wd, x="temp", y=wd.avg_mw / 1000, color="season", opacity=0.45,
                         color_discrete_map=SEASON_COLORS,
                         labels={"temp": "Average daily temperature (°C)", "y": "Average demand (GW)", "season": ""})
        fig.update_traces(marker=dict(size=5))
        fig.add_vline(x=15, line=dict(color="#f8fafc", dash="dash"), annotation_text="Sweet spot ≈ 15°C")
        chart(fig, 420)
    with right:
        section("🔥 Each extra degree costs...", "Model simulation: change in demand for every +1°C, by season.")
        s = pd.Series(adv["sensitivity_mw_per_degC"]).reindex(["Winter", "Spring", "Summer", "Autumn"])
        fig = go.Figure(go.Bar(x=s.index, y=s.values, marker_color=[SEASON_COLORS[i] for i in s.index],
                               text=[f"{v:+,.0f} MW" for v in s.values], textposition="outside"))
        fig.update_layout(yaxis_title="MW per +1°C", yaxis_range=[s.min() * 1.4, s.max() * 1.25])
        chart(fig, 420)
        st.caption(f"At 4-7 pm on summer weekdays, +1°C adds about **{adv['summer_peak_mw_per_degC']:,.0f} MW**, "
                   "roughly the output of a large power plant. In winter, warmer means *less* demand.")

    section("🗓️ The rhythm of demand", "Average demand by hour of day and month. Summer afternoons glow.")
    pm = df.pivot_table(index="hour", columns="month", values="demand_mw", aggfunc="mean") / 1000
    pm.columns = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    fig = px.imshow(pm, color_continuous_scale="Inferno", aspect="auto", origin="lower",
                    labels=dict(x="", y="Hour of day", color="Avg GW"), text_auto=".0f")
    chart(fig, 520)

    a, b, c = st.columns(3)
    with a:
        section("📅 Weekdays vs weekends")
        order = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
        wk = hist[hist.holiday == 0].assign(day=hist.date.dt.day_name()).groupby("day").avg_mw.mean().reindex(order) / 1000 * 24
        fig = go.Figure(go.Bar(x=[d[:3] for d in order], y=wk.values,
                               marker_color=[BLUE] * 5 + [AMBER] * 2, text=[f"{v:.0f}" for v in wk.values],
                               textposition="outside"))
        fig.update_layout(yaxis_title="GWh per day", yaxis_range=[wk.min() * 0.85, wk.max() * 1.06])
        chart(fig, 340)
    with b:
        section("🕒 A typical day, by season")
        prof = (df[df.is_weekend == 0].assign(season=df.month.map(SEASON))
                .groupby(["season", "hour"], as_index=False).demand_mw.mean())
        fig = px.line(prof, x="hour", y=prof.demand_mw / 1000, color="season", color_discrete_map=SEASON_COLORS,
                      labels={"hour": "Hour", "y": "GW", "season": ""})
        fig.update_traces(line=dict(width=3))
        fig.update_layout(legend=dict(orientation="h", y=1.15))
        chart(fig, 340)
    with c:
        section("📉 The long decline")
        yr = df[df.year.between(2003, 2017)].groupby("year").demand_mw.sum() / 1e6
        fig = go.Figure(go.Scatter(x=yr.index, y=yr.values, mode="lines+markers", line=dict(color=AMBER, width=3),
                                   fill="tozeroy", fillcolor="rgba(245,158,11,.12)"))
        fig.add_annotation(x=yr.idxmax(), y=yr.max(), text=f"Peak {yr.idxmax()}", showarrow=True, ay=-30)
        fig.update_layout(yaxis_title="TWh per year", yaxis_range=[yr.min() * 0.95, yr.max() * 1.03])
        chart(fig, 340)

# =========================================== MODEL LAB ===========================================
with tabs[3]:
    k = st.columns(4)
    k[0].metric("Test error (2017-18)", f"{gb['MAPE_pct']:.1f}%", f"{gb['MAE_MW']:,.0f} MW per hour", delta_color="off")
    k[1].metric("Backtest error (2008-18)", f"{adv['backtest_overall_mape']:.1f}%", "11 years, each unseen", delta_color="off")
    k[2].metric("Peak-day error", f"{gb['top5pct_peak_days_MAPE_pct']:.1f}%", "hottest 5% of days", delta_color="off")
    k[3].metric("Confidence band hit-rate", f"{adv['interval_coverage_pct']:.0f}%", "target 80%", delta_color="off")

    left, right = st.columns(2)
    with left:
        section("🏁 The race", "Hourly error on 2017-2018. Lower is better.")
        names = meta["model_names"]
        order = ["naive_last_week", "linear", "gradient_boosting"]
        fig = go.Figure(go.Bar(y=[names[k_] for k_ in order], x=[meta["test"][k_]["MAPE_pct"] for k_ in order],
                               orientation="h", marker_color=[GREY, AMBER, BLUE],
                               text=[f"{meta['test'][k_]['MAPE_pct']:.1f}%" for k_ in order], textposition="outside"))
        fig.update_layout(xaxis_title="MAPE (%)", xaxis_range=[0, 13])
        chart(fig, 330)
    with right:
        section("📆 Not a lucky year", "Walk-forward backtest: each year forecast using only the years before it.")
        by = pd.DataFrame(adv["backtest_by_year"]).T
        fig = go.Figure([go.Bar(x=by.index, y=by.naive, name="Naive", marker_color=GREY),
                         go.Bar(x=by.index, y=by.model, name="Gradient boosting", marker_color=BLUE,
                                text=[f"{v:.1f}" for v in by.model], textposition="outside")])
        fig.update_layout(barmode="group", yaxis_title="MAPE (%)", legend=dict(orientation="h", y=1.15))
        chart(fig, 330)

    left, right = st.columns(2)
    with left:
        section("🎯 Every day of 2017-2018", "Forecast vs actual daily peak. Dots on the line = perfect forecast.")
        dp = (test_preds.assign(date=test_preds.ts.dt.date).groupby("date")[["actual_mw", "gradient_boosting"]].max()
              / 1000).reset_index()
        dp["err"] = (dp.gradient_boosting / dp.actual_mw - 1) * 100
        fig = px.scatter(dp, x="actual_mw", y="gradient_boosting", color="err", color_continuous_scale="RdBu_r",
                         range_color=[-8, 8], hover_data={"date": True, "err": ":.1f"},
                         labels={"actual_mw": "Actual peak (GW)", "gradient_boosting": "Forecast peak (GW)", "err": "Error %"})
        lo, hi = dp[["actual_mw", "gradient_boosting"]].min().min(), dp[["actual_mw", "gradient_boosting"]].max().max()
        fig.add_trace(go.Scatter(x=[lo, hi], y=[lo, hi], mode="lines", line=dict(color="#f8fafc", dash="dash"), showlegend=False))
        chart(fig, 420)
    with right:
        section("🔥 Where it struggles", "Average error by hour and month. Darker = harder to predict.")
        tp = test_preds.assign(hour=test_preds.ts.dt.hour, month=test_preds.ts.dt.month,
                               ape=(test_preds.actual_mw - test_preds.gradient_boosting).abs() / test_preds.actual_mw * 100)
        em = tp.pivot_table(index="hour", columns="month", values="ape")
        em.columns = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"][:len(em.columns)]
        fig = px.imshow(em, color_continuous_scale="Blues", aspect="auto", origin="lower",
                        labels=dict(x="", y="Hour of day", color="MAPE %"))
        chart(fig, 420)

    left, right = st.columns([3, 2])
    with left:
        section("🧠 What the model looks at", "How much worse the forecast gets when each input is scrambled.")
        imp = importance.head(10).rename(index=FRIENDLY)[::-1]
        fig = go.Figure(go.Bar(x=imp.values, y=imp.index, orientation="h",
                               marker=dict(color=imp.values, colorscale="Blues")))
        fig.update_layout(xaxis_title="Extra error (MW)")
        chart(fig, 400)
    with right:
        section("🧩 Error by conditions")
        et = pd.Series(adv["error_by_temp"])
        fig = go.Figure(go.Bar(x=et.index, y=et.values, marker_color=[BLUE, BLUE, GREEN, AMBER, RED, RED],
                               text=[f"{v:.1f}%" for v in et.values], textposition="outside"))
        fig.update_layout(title="Error by temperature (°C)", yaxis_title="MAPE (%)", yaxis_range=[0, et.max() * 1.3])
        chart(fig, 400)

# =========================================== STORMS =============================================
with tabs[4]:
    section("🌪️ When reality broke from the forecast",
            f"Every day 2008-2018, forecast by a model that had never seen that year. Red dots are days more than "
            f"{adv['unusual_threshold_pct']:.0f}% off (over 3 standard deviations). The model wasn't told about any storm.")
    dd = backtest.assign(date=backtest.ts.dt.normalize()).groupby("date").agg(
        a=("demand_mw", "sum"), p=("pred", "sum")).reset_index()
    dd["gap"] = (dd.a / dd.p - 1) * 100
    un = unusual.copy()
    un[["event", "why"]] = un.date.apply(lambda d: pd.Series(label_event(d)))
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=dd.date, y=dd.gap, mode="lines", line=dict(color="rgba(148,163,184,.5)", width=1),
                             name="Daily gap"))
    fig.add_trace(go.Scatter(x=un.date, y=un.gap_pct, mode="markers", name="Unusual day",
                             marker=dict(color=RED, size=10, line=dict(color="#f8fafc", width=1)),
                             text=un.event, hovertemplate="%{x|%d %b %Y}<br>%{text}<br>%{y:+.1f}%<extra></extra>"))
    for d_, t_, ay in [("2012-10-30", "🌀 Hurricane Sandy", 30), ("2011-08-28", "🌀 Hurricane Irene", 40),
                       ("2012-06-30", "⛈️ Derecho", 60), ("2014-01-07", "🥶 Polar vortex", -40)]:
        y_ = un.set_index("date").loc[d_, "gap_pct"]
        fig.add_annotation(x=d_, y=y_, text=t_, showarrow=True, arrowhead=2, ay=ay, arrowcolor="#e5e7eb",
                           bgcolor="rgba(19,28,49,.9)", bordercolor="#334155", font=dict(color="#f8fafc"))
    fig.add_hline(y=0, line=dict(color="#64748b"))
    fig.update_layout(yaxis_title="Actual vs forecast (%)", legend=dict(orientation="h", y=1.1), yaxis_range=[-36, 18])
    chart(fig, 460)

    left, right = st.columns([2, 3])
    with left:
        section("🔎 Zoom into an event")
        choices = {"🌀 Hurricane Sandy (Oct 2012)": "2012-10-27", "🌀 Hurricane Irene (Aug 2011)": "2011-08-25",
                   "⛈️ June 2012 derecho": "2012-06-27", "🥶 Polar vortex (Jan 2014)": "2014-01-04",
                   "🎄 Christmas 2009": "2009-12-21"}
        ev = st.radio("Event", list(choices), label_visibility="collapsed")
        s0 = pd.Timestamp(choices[ev])
        win = backtest[(backtest.ts >= s0) & (backtest.ts < s0 + pd.Timedelta(days=8))]
        lost = (win.pred - win.demand_mw).clip(lower=0).sum() / 1000
        st.metric("Biggest daily gap", f"{dd[(dd.date >= s0) & (dd.date < s0 + pd.Timedelta(days=8))].gap.abs().max():.0f}%")
        st.metric("Energy gap over the window", f"{(win.demand_mw.sum() - win.pred.sum()) / 1000:+,.0f} GWh")
    with right:
        fig = go.Figure()
        fig.add_trace(go.Scatter(x=win.ts, y=win.pred / 1000, name="Expected (model)", line=dict(color=BLUE, width=3, dash="dash")))
        fig.add_trace(go.Scatter(x=win.ts, y=win.demand_mw / 1000, name="Actual", line=dict(color="#f8fafc", width=2),
                                 fill="tonexty", fillcolor="rgba(239,68,68,.25)"))
        fig.update_layout(title=ev, yaxis_title="GW", legend=dict(orientation="h", y=1.02, x=1, xanchor="right", yanchor="bottom"), hovermode="x unified")
        chart(fig, 380)

    section("🗂️ The case files", "Each unusual day, matched to a known event where one exists.")
    grouped = un.groupby("event").agg(days=("date", "count"), worst=("gap_pct", lambda s: s.loc[s.abs().idxmax()]),
                                      first=("date", "min"), why=("why", "first")).sort_values("worst", key=abs, ascending=False)
    cols = st.columns(3)
    for i, (name, r) in enumerate(grouped.iterrows()):
        color = RED if r.worst < 0 else AMBER
        cols[i % 3].markdown(card(name.split(" ")[0], " ".join(name.split(" ")[1:]),
                                  f"<span class='big' style='color:{color}'>{r.worst:+.0f}%</span> "
                                  f"· {r.days} day(s) · first {r.first:%d %b %Y}<br>{r.why}", color),
                             unsafe_allow_html=True)
        cols[i % 3].write("")

# =========================================== BUSINESS IMPACT =====================================
with tabs[5]:
    section("💰 Why a better forecast matters",
            "Every MW forecast wrong has to be bought last-minute or wasted as spare capacity.")
    mis = adv["misforecast_twh_per_year"]
    left, right = st.columns([3, 2])
    with left:
        fig = go.Figure(go.Bar(x=["Naive (last week)", "Linear regression", "Gradient boosting"],
                               y=[mis["naive"], mis["linear"], mis["gradient_boosting"]],
                               marker_color=[GREY, AMBER, BLUE],
                               text=[f"{v} TWh" for v in mis.values()], textposition="outside"))
        fig.update_layout(title="Energy forecast wrong per year", yaxis_title="TWh per year",
                          yaxis_range=[0, mis["naive"] * 1.2])
        chart(fig, 400)
    with right:
        price = st.slider("Illustrative cost of each MWh forecast wrong ($)", 1, 100, 20,
                          help="Assumption for illustration only. Real costs depend on market prices and reserves.")
        save_naive = (mis["naive"] - mis["gradient_boosting"]) * 1e6 * price / 1e6
        save_lin = (mis["linear"] - mis["gradient_boosting"]) * 1e6 * price / 1e6
        st.metric("Error reduced vs naive", f"{(1 - mis['gradient_boosting'] / mis['naive']) * 100:.0f}%",
                  f"{mis['naive'] - mis['gradient_boosting']:.1f} TWh less per year", delta_color="off")
        st.metric("Illustrative saving vs naive", f"${save_naive:,.0f}M / year")
        st.metric("Illustrative saving vs linear model", f"${save_lin:,.0f}M / year")
        st.caption("⚠️ Dollar figures are an illustration based on the price you pick, not a real market estimate.")

    a, b = st.columns(2)
    with a:
        caught, total, false = gb["alert_days_caught"], gb["alert_days_actual"], gb["false_alerts"]
        fig = go.Figure(go.Pie(labels=["Caught", "Missed"], values=[caught, total - caught], hole=0.65,
                               marker=dict(colors=[GREEN, RED]), textinfo="label+value"))
        fig.update_layout(title="Grid-stress days in 2017-2018", showlegend=False,
                          annotations=[dict(text=f"<b>{caught}/{total}</b><br>caught", showarrow=False, font=dict(size=22))])
        chart(fig, 360)
        st.caption(f"Only {false} false alarms over 19 months. The naive method caught {naive['alert_days_caught']} and raised "
                   f"{naive['false_alerts']} false alarms.")
    with b:
        st.markdown(card("🏭", "Who would use this",
                         "Grid operators scheduling power plants, utilities buying energy a day ahead, and "
                         "city planners preparing for heatwaves.", BLUE), unsafe_allow_html=True)
        st.write("")
        st.markdown(card("📣", "Peak alerts",
                         "Knowing a stress day is coming lets operators line up reserve plants and ask big customers "
                         "to cut use for a few hours (\"demand response\").", AMBER), unsafe_allow_html=True)
        st.write("")
        st.markdown(card("🌍", "Climate angle",
                         f"Summer demand rises about {adv['sensitivity_mw_per_degC']['Summer']:,.0f} MW per °C. "
                         "Hotter summers mean more peak stress, which the heatwave simulator lets you explore.", RED),
                    unsafe_allow_html=True)

# =========================================== HOW IT WORKS ======================================
with tabs[6]:
    section("🛠️ From raw data to forecast")
    st.graphviz_chart("""
digraph {
  rankdir=LR; bgcolor="transparent";
  node [shape=box, style="rounded,filled", fillcolor="#131c31", color="#3b82f6", fontcolor="#e5e7eb", fontname="Helvetica", fontsize=12];
  edge [color="#64748b"];
  A [label="PJM hourly demand\\n145k hours"]; B [label="Open-Meteo weather\\n4 cities, weighted"]; C [label="US holidays"];
  D [label="Clean + merge\\npandas, DuckDB SQL"]; E [label="Features\\ncalendar, temperature, last week"];
  F [label="3 models compared\\nnaive · linear · gradient boosting"]; G [label="Checks\\n11-year backtest\\n80% confidence band"];
  H [label="Dashboard\\nforecast · what-if · alerts"]; I [label="Unusual-day detector"];
  A -> D; B -> D; C -> D; D -> E -> F -> G -> H; G -> I;
}""")
    a, b, c = st.columns(3)
    a.markdown(card("📦", "Data",
                    "Hourly PJM East demand 2002-2018 (public Kaggle dataset) · hourly weather from Open-Meteo "
                    "for Philadelphia, Newark, Baltimore and Washington DC · US federal holidays.", BLUE), unsafe_allow_html=True)
    b.markdown(card("🧪", "Method",
                    "Strict time-based split (train 2002-14, tune 2015-16, test 2017-18) · gradient boosting · "
                    "conformal-calibrated quantile models for the band · walk-forward backtest 2008-2018.", GREEN),
               unsafe_allow_html=True)
    c.markdown(card("⚠️", "Limitations",
                    "Recorded weather stands in for a weather forecast, so live accuracy would be lower · the band "
                    f"covers {adv['interval_coverage_pct']:.0f}% of hours vs an 80% target · data ends Aug 2018.", RED),
               unsafe_allow_html=True)

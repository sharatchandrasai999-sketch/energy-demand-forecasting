"""Export compact JSON for the static story website in site/.

Every number on the website comes from these files, which come from the real pipeline outputs.
Run after train.py and advanced.py:  python src/export_site_data.py
"""
import json
import re
import sys
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from events import label_event  # noqa: E402
from features import FRIENDLY  # noqa: E402
from forecast import forecast_window, load_features  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "site" / "data"
OUT.mkdir(parents=True, exist_ok=True)

GROUPS = {"Calendar": ["hour", "dow", "month", "day_of_year", "is_weekend", "is_holiday", "year"],
          "Weather": ["temp_c", "feels_like_c", "humidity", "cloud_pct", "temp_24h_mean", "temp_72h_mean",
                      "temp_day_max", "cooling_deg", "heating_deg"],
          "Memory": ["lag_168", "lag_336", "lag_168_daily_mean"]}
CITIES = [("Philadelphia", 39.95, -75.17, 6.2), ("Newark", 40.74, -74.17, 5.0),
          ("Baltimore", 39.29, -76.61, 2.8), ("Washington DC", 38.91, -77.04, 6.3)]

SQL = [
    ("busy", "What time of day is busiest, by season?", """SELECT season, hour, ROUND(AVG(demand_mw)) AS avg_mw
FROM energy_hourly
WHERE NOT is_weekend AND NOT is_holiday      -- normal working days only
GROUP BY season, hour
ORDER BY season, hour"""),
    ("temp", "At what temperature is demand lowest?", """SELECT ROUND(temp_c) AS temp_c, ROUND(AVG(demand_mw)) AS avg_mw, COUNT(*) AS hours
FROM energy_hourly
GROUP BY ROUND(temp_c)
HAVING COUNT(*) >= 50                        -- skip rare extremes
ORDER BY temp_c"""),
    ("trend", "Is yearly energy use going up or down?", """SELECT year, ROUND(SUM(demand_mw) / 1e6, 1) AS energy_twh
FROM energy_hourly
WHERE year BETWEEN 2002 AND 2017             -- full years only
GROUP BY year
ORDER BY year"""),
    ("peaks", "Which 10 days hit the highest peaks?", """SELECT CAST(ts AS DATE) AS day,
       ROUND(MAX(demand_mw)) AS peak_mw,
       ROUND(MAX(temp_c), 1) AS max_temp_c
FROM energy_hourly
GROUP BY CAST(ts AS DATE)
ORDER BY peak_mw DESC
LIMIT 10"""),
    ("daytype", "How much lower are weekends and holidays?", """SELECT CASE WHEN is_holiday THEN 'Holiday'
            WHEN is_weekend THEN 'Weekend'
            ELSE 'Weekday' END AS day_type,
       ROUND(AVG(demand_mw)) AS avg_mw,
       COUNT(*) / 24 AS days
FROM energy_hourly
GROUP BY day_type
ORDER BY avg_mw DESC"""),
]

ZOOMS = [("sandy", "🌀 Hurricane Sandy", "Oct 2012", "2012-10-27"),
         ("irene", "🌀 Hurricane Irene", "Aug 2011", "2011-08-25"),
         ("derecho", "⛈️ June 2012 derecho", "Jun 2012", "2012-06-27"),
         ("vortex", "🥶 Polar vortex", "Jan 2014", "2014-01-04"),
         ("xmas", "🎄 Christmas", "Dec 2009", "2009-12-21")]


def r1(a):
    return [None if pd.isna(v) else round(float(v), 1) for v in a]


def r2(a):
    return [None if pd.isna(v) else round(float(v), 2) for v in a]


def ints(a):
    return [None if pd.isna(v) else int(round(float(v))) for v in a]


def hourly(frame, col, start, hours):
    """Values of `col` for every hour from start, None where missing."""
    idx = pd.date_range(start, periods=hours, freq="h")
    return frame.set_index("ts")[col].reindex(idx)


def dump(name, obj):
    path = OUT / name
    path.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"{name}: {path.stat().st_size / 1024:.0f} KB")


def main():
    df = load_features()
    meta = json.loads((ROOT / "models" / "metrics.json").read_text())
    adv = json.loads((ROOT / "models" / "advanced.json").read_text())
    imp = pd.read_csv(ROOT / "models" / "feature_importance.csv", index_col=0)["mae_increase_mw"]
    preds = pd.read_parquet(ROOT / "data" / "processed" / "test_predictions.parquet").sort_values("ts")
    back = pd.read_parquet(ROOT / "data" / "processed" / "backtest_predictions.parquet").sort_values("ts")
    unusual = pd.read_csv(ROOT / "data" / "processed" / "unusual_days.csv", parse_dates=["date"])
    qtext = (ROOT / "reports" / "data_quality.md").read_text(encoding="utf-8")
    quality = {k: int(v.replace(",", "")) for k, v in re.findall(r"\*\*(.+?)\*\*: ([\d,]+)", qtext)}

    test_start = pd.Timestamp(meta["test_period"][0]).normalize()
    last_start = pd.Timestamp(meta["test_period"][1]).normalize() - pd.Timedelta(days=7)
    test = df[df.ts >= test_start]

    def week_start_for(ts):
        return min(max(ts.normalize() - pd.Timedelta(days=3), test_start + pd.Timedelta(days=7)), last_start)

    presets = [("hot", "🔥 Hottest week", week_start_for(test.loc[test.demand_mw.idxmax(), "ts"])),
               ("cold", "🥶 Coldest week", week_start_for(test.loc[test.temp_c.idxmin(), "ts"])),
               ("xmas", "🎄 Christmas week", pd.Timestamp("2017-12-22")),
               ("spring", "🌸 Mild spring week", pd.Timestamp("2018-04-23"))]
    hot = presets[0][2]

    # ---------- daily history -------------------------------------------------------------
    daily = df.assign(date=df.ts.dt.normalize()).groupby("date").agg(
        peak=("demand_mw", "max"), avg=("demand_mw", "mean"), temp=("temp_c", "mean"),
        year=("year", "first"), doy=("day_of_year", "first")).reset_index()
    peak_row = df.loc[df.demand_mw.idxmax()]
    hm = daily.assign(week=((daily.doy - 1) // 7).clip(upper=51)).groupby(["year", "week"])["avg"].mean().unstack()

    # ---------- SQL -----------------------------------------------------------------------
    con = duckdb.connect()
    con.register("energy_hourly", df[["ts", "demand_mw", "temp_c", "hour", "year", "season",
                                      "is_weekend", "is_holiday"]])
    sql_out = []
    for key, q, sql in SQL:
        r = con.execute(sql).df()
        for c in r.columns:
            if pd.api.types.is_datetime64_any_dtype(r[c]):
                r[c] = r[c].dt.strftime("%Y-%m-%d")
            elif not pd.api.types.is_numeric_dtype(r[c]):
                r[c] = r[c].map(lambda v: v.isoformat() if hasattr(v, "isoformat") else str(v))
        sql_out.append(dict(key=key, q=q, sql=sql, cols=list(r.columns),
                            rows=json.loads(r.to_json(orient="values"))))
    busy = con.execute(SQL[0][2]).df()
    summer = busy[busy.season == "Summer"].set_index("hour").avg_mw
    swing = dict(low_hour=int(summer.idxmin()), low_mw=float(summer.min()), high_hour=int(summer.idxmax()),
                 high_mw=float(summer.max()), pct=round((summer.max() / summer.min() - 1) * 100))

    # ---------- cleaning: every repaired hour with context ---------------------------------
    gaps = []
    for ts in df.loc[df.was_filled, "ts"]:
        dst = ts.day_of_week == 6 and ts.month in (3, 4, 10, 11) and ts.hour in (2, 3)
        s = ts - pd.Timedelta(hours=12)
        gaps.append(dict(ts=ts.strftime("%Y-%m-%d %H:%M"), kind="dst" if dst else "gap", start=s.strftime("%Y-%m-%d %H:%M"),
                         v=ints(hourly(df, "demand_mw", s, 25))))

    # ---------- features -----------------------------------------------------------------
    group_of = {f: g for g, fs in GROUPS.items() for f in fs}
    feats = [dict(f=f, name=FRIENDLY.get(f, f), group=group_of.get(f, "Calendar"), mw=round(float(v)))
             for f, v in imp.sort_values(ascending=False).items()]
    curves = {}
    for f in ["temp_c", "hour", "dow", "temp_72h_mean", "humidity", "lag_168", "month"]:
        s = df[[f, "demand_mw"]].dropna()
        if s[f].nunique() > 40:
            g = s.groupby(pd.cut(s[f], 40), observed=True).demand_mw.agg(["mean", "size"]).reset_index()
            g["x"] = g[f].apply(lambda b: b.mid)
            g = g[g["size"] >= 30]
        else:
            g = s.groupby(f).demand_mw.agg(["mean", "size"]).reset_index().rename(columns={f: "x"})
        curves[f] = dict(name=FRIENDLY.get(f, f), x=r1(g.x.astype(float)), y=ints(g["mean"]))

    # ---------- model race (all test hours) -------------------------------------------------
    p0 = preds.ts.min()
    n = int((preds.ts.max() - p0) / pd.Timedelta(hours=1)) + 1
    race = dict(start=p0.strftime("%Y-%m-%d %H:%M"), hot=hot.strftime("%Y-%m-%d"),
                names=meta["model_names"],
                **{c: ints(hourly(preds, c, p0, n) / 10) for c in
                   ["actual_mw", "naive_last_week", "linear", "gradient_boosting"]})  # tens of MW

    # ---------- heatwave simulator: real model output for each offset ----------------------
    whatif = dict(alert_mw=meta["alert_mw"], offsets=list(range(-5, 6)), weeks=[])
    for key, label, start in presets:
        base = forecast_window(start, 168, 0.0, df)
        wk = dict(key=key, label=label, start=start.strftime("%Y-%m-%d"), actual=ints(base.actual_mw / 10),
                  temp=r1(base.temp_c), runs={})
        for off in whatif["offsets"]:
            w = base if off == 0 else forecast_window(start, 168, float(off), df)
            wk["runs"][str(off)] = dict(f=ints(w.forecast_mw / 10), lo=ints(w.low_mw / 10), hi=ints(w.high_mw / 10))
        whatif["weeks"].append(wk)

    # ---------- storms ---------------------------------------------------------------------
    dd = back.assign(date=back.ts.dt.normalize()).groupby("date").agg(a=("demand_mw", "sum"), p=("pred", "sum"))
    dd["gap"] = (dd.a / dd.p - 1) * 100
    didx = pd.date_range(dd.index.min(), dd.index.max(), freq="D")
    un = []
    for _, r in unusual.iterrows():
        name, why = label_event(r.date)
        un.append(dict(d=r.date.strftime("%Y-%m-%d"), gap=round(float(r.gap_pct), 1), temp=round(float(r.temp), 1),
                       event=name, why=why))
    zooms = []
    for key, name, when, s0 in ZOOMS:
        s0 = pd.Timestamp(s0)
        win = back[(back.ts >= s0) & (back.ts < s0 + pd.Timedelta(days=8))]
        wd = dd.loc[s0:s0 + pd.Timedelta(days=7)]
        zooms.append(dict(key=key, name=name, when=when, start=s0.strftime("%Y-%m-%d"),
                          actual=ints(hourly(win, "demand_mw", s0, 192) / 10), pred=ints(hourly(win, "pred", s0, 192) / 10),
                          worst=round(float(wd.gap.loc[wd.gap.abs().idxmax()]), 1),
                          gwh=round(float((win.demand_mw.sum() - win.pred.sum()) / 1000))))

    gb = meta["test"]["gradient_boosting"]
    story = dict(
        meta=dict(test=meta["test"], validation=meta["validation"], names=meta["model_names"], alert_mw=meta["alert_mw"],
                  test_period=meta["test_period"], rows=len(df), first=df.ts.min().strftime("%Y-%m-%d"),
                  last=df.ts.max().strftime("%Y-%m-%d"), years=round((df.ts.max() - df.ts.min()).days / 365.25, 1)),
        adv={k: adv[k] for k in ["backtest_by_year", "backtest_overall_mape", "interval_coverage_pct",
                                 "interval_raw_coverage_calib_pct", "interval_avg_width_mw", "error_by_temp",
                                 "error_by_daytype", "unusual_days_count", "unusual_threshold_pct",
                                 "sensitivity_mw_per_degC", "summer_peak_mw_per_degC", "misforecast_twh_per_year"]
             if k in adv},
        peak=dict(gw=round(float(peak_row.demand_mw) / 1000, 1), date=peak_row.ts.strftime("%Y-%m-%d %H:%M"),
                  temp=round(float(peak_row.temp_c), 1)),
        swing=swing,
        daily=dict(start=daily.date.min().strftime("%Y-%m-%d"),
                   peak=r1(daily.set_index("date").peak.reindex(pd.date_range(daily.date.min(), daily.date.max())) / 1000)),
        heatmap=dict(years=[int(y) for y in hm.index], z=[r1(row / 1000) for row in hm.values]),
        hotweek=dict(start=hot.strftime("%Y-%m-%d %H:%M"), mw=ints(hourly(df, "demand_mw", hot, 168)),
                     temp=r1(hourly(df, "temp_c", hot, 168))),
        cities=[dict(name=c, lat=la, lon=lo, w=w) for c, la, lo, w in CITIES],
        quality=quality, gaps=gaps, sql=sql_out, features=feats, curves=curves,
        storms=dict(start=didx[0].strftime("%Y-%m-%d"), gap=r1(dd.gap.reindex(didx)), unusual=un, zooms=zooms),
        presets=[dict(key=k, label=lab, start=s.strftime("%Y-%m-%d")) for k, lab, s in presets],
    )
    dump("story.json", story)
    dump("race.json", race)
    dump("whatif.json", whatif)
    print("summer swing:", swing, "| peak:", story["peak"], "| alert caught:", gb["alert_days_caught"])


if __name__ == "__main__":
    main()

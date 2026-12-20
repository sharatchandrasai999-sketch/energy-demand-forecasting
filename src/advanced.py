"""Stage 3b: deeper model analysis.

1. Walk-forward backtest: for each year 2008-2018, train only on earlier years, forecast that year.
   Shows the accuracy is stable, not a lucky test period, and gives honest out-of-sample
   predictions for 11 years.
2. Confidence bands: P10 / P90 quantile models -> "80% of the time, demand lands inside this band".
3. Error analysis: where does the model struggle (hour, month, temperature, holidays)?
4. Unusual days: days where reality broke sharply from the forecast (storms, outages, events).
5. Temperature sensitivity: how many MW each extra degree adds, by season, using the model itself.

Outputs: models/*.joblib, models/advanced.json, data/processed/*.parquet, reports/figures/09-14*.png
"""
import json
import time
from pathlib import Path

import joblib
import matplotlib
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns
from sklearn.ensemble import HistGradientBoostingRegressor

from features import FEATURES, build_features
from forecast import forecast_window  # noqa: F401  (keeps import path consistent for the app)
from train import gbm

matplotlib.use("Agg")
ROOT = Path(__file__).resolve().parents[1]
MODELS, FIG, PROC = ROOT / "models", ROOT / "reports" / "figures", ROOT / "data" / "processed"
TEST_START = pd.Timestamp("2017-01-01")
BLUE, ORANGE, RED, GREY = "#2563eb", "#f97316", "#dc2626", "#9ca3af"
sns.set_theme(style="whitegrid", context="talk")


def mape(y, p):
    return float(np.mean(np.abs(y - p) / y) * 100)


def quantile_model(q):
    return HistGradientBoostingRegressor(loss="quantile", quantile=q, max_iter=600, learning_rate=0.05,
                                         max_leaf_nodes=63, min_samples_leaf=40, random_state=42)


def season_of(m):
    return {12: "Winter", 1: "Winter", 2: "Winter", 3: "Spring", 4: "Spring", 5: "Spring",
            6: "Summer", 7: "Summer", 8: "Summer", 9: "Autumn", 10: "Autumn", 11: "Autumn"}[m]


def main():
    df = build_features(pd.read_parquet(PROC / "energy_hourly.parquet")).dropna(subset=FEATURES)
    out = {}

    # 1. Walk-forward backtest ----------------------------------------------------------
    wf = []
    for year in range(2008, 2019):
        t0 = time.time()
        tr, te = df[df.year < year], df[df.year == year]
        m = gbm().fit(tr[FEATURES], tr.demand_mw)
        wf.append(te[["ts", "demand_mw", "lag_168", "temp_c", "holiday_name", "is_weekend"]]
                  .assign(pred=m.predict(te[FEATURES])))
        print(f"backtest {year}: MAPE {mape(te.demand_mw, wf[-1].pred):.2f}%  ({time.time() - t0:.0f}s)")
    wf = pd.concat(wf)
    wf.to_parquet(PROC / "backtest_predictions.parquet", index=False)
    by_year = wf.groupby(wf.ts.dt.year).apply(
        lambda g: pd.Series({"model": mape(g.demand_mw, g.pred), "naive": mape(g.demand_mw, g.lag_168)}))
    out["backtest_by_year"] = by_year.round(2).to_dict(orient="index")
    out["backtest_overall_mape"] = round(mape(wf.demand_mw, wf.pred), 2)

    fig, ax = plt.subplots(figsize=(13, 5.5))
    x = np.arange(len(by_year))
    ax.bar(x - 0.2, by_year.naive, 0.4, color=GREY, label="Naive (same hour last week)")
    b = ax.bar(x + 0.2, by_year.model, 0.4, color=BLUE, label="Gradient boosting")
    ax.bar_label(b, fmt="%.1f", fontsize=11, padding=2)
    ax.set_xticks(x, [str(y) for y in by_year.index])
    ax.set(title="Walk-forward backtest: each year forecast using only earlier years", ylabel="Hourly error, MAPE (%)")
    ax.legend(fontsize=12)
    fig.tight_layout(); fig.savefig(FIG / "09_backtest_by_year.png", dpi=120); plt.close(fig)

    # 2. Confidence bands (P10 / P90) -------------------------------------------------------
    # Raw quantile models are over-confident on new data, so we use conformalized quantile
    # regression (CQR): train P10/P90 on 2002-2014, measure how far reality falls outside the band
    # on 2015-2016, widen the band by that amount, then check coverage on the untouched 2017-2018.
    train, calib = df[df.ts < pd.Timestamp("2015-01-01")], df[(df.ts >= "2015-01-01") & (df.ts < TEST_START)]
    test = df[df.ts >= TEST_START]
    qm = {q: quantile_model(q).fit(train[FEATURES], train.demand_mw) for q in (0.1, 0.9)}
    lo_c, hi_c = qm[0.1].predict(calib[FEATURES]), qm[0.9].predict(calib[FEATURES])
    raw_cov = float(np.mean((calib.demand_mw >= lo_c) & (calib.demand_mw <= hi_c)) * 100)
    score = np.maximum(lo_c - calib.demand_mw.values, calib.demand_mw.values - hi_c)
    n = len(score)
    widen = float(np.quantile(score, min(1.0, np.ceil((n + 1) * 0.8) / n)))
    for q, m in qm.items():
        joblib.dump(m, MODELS / f"model_p{int(q * 100)}.joblib", compress=3)
    lo, hi = qm[0.1].predict(test[FEATURES]) - widen, qm[0.9].predict(test[FEATURES]) + widen
    inside = (test.demand_mw.values >= lo) & (test.demand_mw.values <= hi)
    out["interval_raw_coverage_calib_pct"] = round(raw_cov, 1)
    out["interval_widen_mw"] = round(widen, 0)
    out["interval_coverage_pct"] = round(float(inside.mean() * 100), 1)
    out["interval_avg_width_mw"] = round(float(np.mean(hi - lo)), 0)
    print(f"raw coverage on calibration {raw_cov:.1f}% -> widen by {widen:,.0f} MW -> "
          f"test coverage {out['interval_coverage_pct']}% (target 80%), avg width {out['interval_avg_width_mw']:,.0f} MW")

    # 3. Error analysis on the test period ---------------------------------------------------
    tp = pd.read_parquet(PROC / "test_predictions.parquet").merge(
        test[["ts", "temp_c", "is_holiday", "is_weekend", "month", "hour"]], on="ts")
    tp["ape"] = (tp.actual_mw - tp.gradient_boosting).abs() / tp.actual_mw * 100
    heat = tp.pivot_table(index="hour", columns="month", values="ape", aggfunc="mean")
    fig, ax = plt.subplots(figsize=(13, 8))
    sns.heatmap(heat, cmap="Blues", annot=False, cbar_kws={"label": "MAPE (%)"}, ax=ax)
    ax.set_xticklabels(["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"])
    ax.set(title="Where the model struggles: error by hour and month", xlabel="", ylabel="Hour of day")
    fig.tight_layout(); fig.savefig(FIG / "10_error_heatmap.png", dpi=120); plt.close(fig)
    tp["temp_bin"] = pd.cut(tp.temp_c, [-30, 0, 10, 20, 25, 30, 45],
                            labels=["< 0", "0-10", "10-20", "20-25", "25-30", "> 30"])
    out["error_by_temp"] = tp.groupby("temp_bin", observed=True).ape.mean().round(2).to_dict()
    out["error_by_daytype"] = {
        "Weekday": round(tp[(tp.is_weekend == 0) & (tp.is_holiday == 0)].ape.mean(), 2),
        "Weekend": round(tp[tp.is_weekend == 1].ape.mean(), 2),
        "Holiday": round(tp[tp.is_holiday == 1].ape.mean(), 2)}
    out["error_worst_month"] = int(tp.groupby("month").ape.mean().idxmax())
    out["error_best_month"] = int(tp.groupby("month").ape.mean().idxmin())

    # 4. Unusual days (from honest walk-forward predictions) -----------------------------------
    d = wf.assign(date=wf.ts.dt.date).groupby("date").agg(
        actual_gwh=("demand_mw", lambda s: s.sum() / 1000), pred_gwh=("pred", lambda s: s.sum() / 1000),
        temp=("temp_c", "mean"), holiday=("holiday_name", "first")).reset_index()
    d["gap_pct"] = (d.actual_gwh / d.pred_gwh - 1) * 100
    sd = d.gap_pct.std()
    d["z"] = (d.gap_pct - d.gap_pct.mean()) / sd
    unusual = d[d.z.abs() >= 3].sort_values("gap_pct")
    unusual.to_csv(PROC / "unusual_days.csv", index=False)
    out["unusual_days_count"] = int(len(unusual))
    out["unusual_threshold_pct"] = round(float(3 * sd), 1)
    print("\nMost unusual days (actual vs forecast):")
    print(pd.concat([unusual.head(12), unusual.tail(6)])[["date", "gap_pct", "temp", "holiday"]].to_string(index=False))

    fig, ax = plt.subplots(figsize=(14, 5.5))
    ax.plot(pd.to_datetime(d.date), d.gap_pct, color=GREY, lw=0.6)
    ax.scatter(pd.to_datetime(unusual.date), unusual.gap_pct, color=RED, s=30, zorder=3, label="Unusual day (> 3σ)")
    ax.axhline(0, color="black", lw=1)
    ax.set(title="Actual vs forecast, every day 2008-2018 (out-of-sample)", ylabel="Actual vs forecast (%)")
    ax.legend(fontsize=12)
    fig.tight_layout(); fig.savefig(FIG / "11_unusual_days.png", dpi=120); plt.close(fig)

    # 5. Temperature sensitivity, measured with the model ----------------------------------------
    from features import add_weather_features
    model = joblib.load(MODELS / "model.joblib")
    sens = []
    base_pred = model.predict(test[FEATURES])
    for off in (-3, -2, -1, 1, 2, 3):
        shifted = test.copy()
        for c in ("temp_c", "feels_like_c"):
            shifted[c] = shifted[c] + off
        shifted = add_weather_features(shifted)
        delta = model.predict(shifted[FEATURES]) - base_pred
        for s, g in pd.DataFrame({"season": test.month.map(season_of).values, "delta": delta}).groupby("season"):
            sens.append({"offset": off, "season": s, "mw_per_deg": g.delta.mean() / off})
    sens = pd.DataFrame(sens).groupby("season").mw_per_deg.mean()
    out["sensitivity_mw_per_degC"] = sens.round(0).to_dict()
    # Peak-hour sensitivity in summer (5-7 pm on summer weekdays)
    mask = (test.month.isin([6, 7, 8]) & test.hour.between(16, 19) & (test.is_weekend == 0)).values
    shifted = test.copy()
    for c in ("temp_c", "feels_like_c"):
        shifted[c] = shifted[c] + 1
    shifted = add_weather_features(shifted)
    out["summer_peak_mw_per_degC"] = round(float((model.predict(shifted[FEATURES]) - base_pred)[mask].mean()), 0)

    fig, ax = plt.subplots(figsize=(10, 5.5))
    order = ["Winter", "Spring", "Summer", "Autumn"]
    vals = sens.reindex(order)
    bars = ax.bar(order, vals, color=[BLUE, "#16a34a", RED, ORANGE])
    ax.bar_label(bars, fmt="%+.0f MW", padding=3, fontsize=13)
    ax.axhline(0, color="black", lw=1)
    ax.set(title="Change in demand for each +1°C, by season (model simulation)", ylabel="MW per °C")
    fig.tight_layout(); fig.savefig(FIG / "12_temperature_sensitivity.png", dpi=120); plt.close(fig)

    # 6. Business impact: mis-forecast energy per year ---------------------------------------------
    hours = len(tp)
    yr = 8760 / hours
    out["misforecast_twh_per_year"] = {
        "naive": round(float((tp.actual_mw - tp.naive_last_week).abs().sum() * yr / 1e6), 1),
        "linear": round(float((tp.actual_mw - tp.linear).abs().sum() * yr / 1e6), 1),
        "gradient_boosting": round(float((tp.actual_mw - tp.gradient_boosting).abs().sum() * yr / 1e6), 1)}

    (MODELS / "advanced.json").write_text(json.dumps(out, indent=2, default=str))
    print(json.dumps(out, indent=2, default=str))


if __name__ == "__main__":
    main()

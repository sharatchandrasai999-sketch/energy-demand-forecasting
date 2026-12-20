"""Stage 3: train and compare forecasting models on a strict time-based split.

Train: 2002-2014 | Validation: 2015-2016 (model tuning) | Test: 2017-01 to 2018-08 (never seen)
The final model is refit on train + validation and scored once on the test period.

Models compared
  1. Naive "same hour last week"           (what you'd get with no model at all)
  2. Linear regression: calendar + temperature (a classic analyst model)
  3. Gradient boosting (HistGradientBoosting) on all features
"""
import json
from pathlib import Path

import joblib
import matplotlib
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.inspection import permutation_importance
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from features import FEATURES, FRIENDLY, build_features

matplotlib.use("Agg")
ROOT = Path(__file__).resolve().parents[1]
MODELS, FIG, PROC = ROOT / "models", ROOT / "reports" / "figures", ROOT / "data" / "processed"
MODELS.mkdir(exist_ok=True)
ALERT_MW = 49_400  # grid-stress threshold: 95th percentile of daily peaks since 2012

VALID_START, TEST_START = pd.Timestamp("2015-01-01"), pd.Timestamp("2017-01-01")


def metrics(y, p):
    y, p = np.asarray(y), np.asarray(p)
    return {"MAE_MW": float(np.mean(np.abs(y - p))),
            "MAPE_pct": float(np.mean(np.abs(y - p) / y) * 100),
            "RMSE_MW": float(np.sqrt(np.mean((y - p) ** 2)))}


def linear_model():
    cat = ["hour", "dow", "month", "is_holiday"]
    num = ["temp_c", "cooling_deg", "heating_deg", "temp_72h_mean", "humidity", "lag_168"]
    pre = ColumnTransformer([("cat", OneHotEncoder(handle_unknown="ignore"), cat),
                             ("num", StandardScaler(), num)])
    return make_pipeline(pre, Ridge(alpha=1.0)), cat + num


def gbm():
    return HistGradientBoostingRegressor(max_iter=800, learning_rate=0.05, max_leaf_nodes=63,
                                         min_samples_leaf=40, l2_regularization=1.0, random_state=42)


def daily_peaks(ts, y, p):
    d = pd.DataFrame({"date": pd.to_datetime(ts).dt.date, "y": y, "p": p}).groupby("date").max()
    return d


def main():
    df = build_features(pd.read_parquet(PROC / "energy_hourly.parquet")).dropna(subset=FEATURES)
    train = df[df.ts < VALID_START]
    valid = df[(df.ts >= VALID_START) & (df.ts < TEST_START)]
    test = df[df.ts >= TEST_START]
    fit = df[df.ts < TEST_START]
    print(f"train {len(train):,}  valid {len(valid):,}  test {len(test):,} hours")

    # Validation round: confirms the boosting setup beats the linear model before touching the test set.
    val = {}
    lin, lin_cols = linear_model()
    lin.fit(train[lin_cols], train.demand_mw)
    val["linear"] = metrics(valid.demand_mw, lin.predict(valid[lin_cols]))
    g = gbm().fit(train[FEATURES], train.demand_mw)
    val["gradient_boosting"] = metrics(valid.demand_mw, g.predict(valid[FEATURES]))
    val["naive_last_week"] = metrics(valid.demand_mw, valid.lag_168)
    print("validation:", json.dumps({k: round(v["MAPE_pct"], 2) for k, v in val.items()}))

    # Final fit on everything before the test period, scored once on test.
    lin.fit(fit[lin_cols], fit.demand_mw)
    model = gbm().fit(fit[FEATURES], fit.demand_mw)
    preds = pd.DataFrame({"ts": test.ts.values, "actual_mw": test.demand_mw.values,
                          "naive_last_week": test.lag_168.values,
                          "linear": lin.predict(test[lin_cols]),
                          "gradient_boosting": model.predict(test[FEATURES])})
    preds.to_parquet(PROC / "test_predictions.parquet", index=False)
    joblib.dump(model, MODELS / "model.joblib", compress=3)

    names = {"naive_last_week": "Naive (same hour last week)", "linear": "Linear regression",
             "gradient_boosting": "Gradient boosting"}
    results = {}
    for k in names:
        m = metrics(preds.actual_mw, preds[k])
        dp = daily_peaks(preds.ts, preds.actual_mw, preds[k])
        m["daily_peak_MAPE_pct"] = metrics(dp.y, dp.p)["MAPE_pct"]
        hot = dp[dp.y >= dp.y.quantile(0.95)]
        m["top5pct_peak_days_MAPE_pct"] = metrics(hot.y, hot.p)["MAPE_pct"]
        real, flagged = dp.y >= ALERT_MW, dp.p >= ALERT_MW
        m["alert_days_actual"] = int(real.sum())
        m["alert_days_caught"] = int((real & flagged).sum())
        m["false_alerts"] = int((~real & flagged).sum())
        results[k] = {kk: round(v, 2) if isinstance(v, float) else v for kk, v in m.items()}

    # What does the model rely on? Permutation importance on a sample of the test period.
    sample = test.sample(min(10_000, len(test)), random_state=0)
    pi = permutation_importance(model, sample[FEATURES], sample.demand_mw, n_repeats=3,
                                random_state=0, scoring="neg_mean_absolute_error")
    imp = pd.Series(pi.importances_mean, index=FEATURES).sort_values(ascending=False)
    imp.rename("mae_increase_mw").to_csv(MODELS / "feature_importance.csv")

    meta = {"test_period": [str(test.ts.min()), str(test.ts.max())], "alert_mw": ALERT_MW,
            "validation": val, "test": results, "model_names": names}
    (MODELS / "metrics.json").write_text(json.dumps(meta, indent=2))

    charts(preds, results, names, imp)
    report(meta, imp)


def charts(preds, results, names, imp):
    sns.set_theme(style="whitegrid", context="talk")
    # 1. Model comparison
    fig, ax = plt.subplots(figsize=(11, 5))
    vals = [results[k]["MAPE_pct"] for k in names]
    bars = ax.barh(list(names.values()), vals, color=["#9ca3af", "#f97316", "#2563eb"])
    ax.bar_label(bars, fmt="%.1f%%", padding=4)
    ax.set(title="Average forecast error on 2017-2018 (lower is better)", xlabel="MAPE (%)",
           xlim=(0, max(vals) * 1.2))
    fig.tight_layout(); fig.savefig(FIG / "06_model_comparison.png", dpi=120); plt.close(fig)

    # 2. Hottest test week: forecast vs actual
    p = preds.set_index("ts")
    peak_day = p["actual_mw"].idxmax().normalize()
    wk = p.loc[peak_day - pd.Timedelta(days=3): peak_day + pd.Timedelta(days=4)]
    fig, ax = plt.subplots(figsize=(14, 6))
    ax.plot(wk.index, wk.actual_mw / 1000, color="black", lw=2.5, label="Actual")
    ax.plot(wk.index, wk.gradient_boosting / 1000, color="#2563eb", lw=2.5, ls="--", label="Gradient boosting")
    ax.plot(wk.index, wk.naive_last_week / 1000, color="#9ca3af", lw=1.5, label="Naive (last week)")
    ax.axhline(ALERT_MW / 1000, color="#dc2626", ls=":", lw=2, label="Grid-stress level")
    ax.set(title=f"Forecast vs actual around the highest-demand day of the test period ({peak_day.date()})",
           ylabel="Demand (GW)")
    ax.legend(loc="upper left", fontsize=12)
    fig.autofmt_xdate(); fig.tight_layout(); fig.savefig(FIG / "07_forecast_peak_week.png", dpi=120); plt.close(fig)

    # 3. Feature importance
    top = imp.head(10)[::-1]
    fig, ax = plt.subplots(figsize=(11, 6))
    ax.barh([FRIENDLY[i] for i in top.index], top.values, color="#2563eb")
    ax.set(title="What the model relies on most", xlabel="Error increase (MW) when the input is scrambled")
    fig.tight_layout(); fig.savefig(FIG / "08_feature_importance.png", dpi=120); plt.close(fig)


def report(meta, imp):
    t, n = meta["test"], meta["model_names"]
    rows = "\n".join(
        f"| {n[k]} | {v['MAPE_pct']:.1f}% | {v['MAE_MW']:,.0f} | {v['daily_peak_MAPE_pct']:.1f}% | "
        f"{v['top5pct_peak_days_MAPE_pct']:.1f}% | {v['alert_days_caught']}/{v['alert_days_actual']} | {v['false_alerts']} |"
        for k, v in t.items())
    g, nv = t["gradient_boosting"], t["naive_last_week"]
    md = f"""# Forecast results (stage 3)

**Test period:** {meta['test_period'][0][:10]} to {meta['test_period'][1][:10]}, never used for training or tuning.
**Grid-stress alert level:** {meta['alert_mw']:,} MW (95th percentile of daily peaks since 2012).

| Model | Hourly error (MAPE) | Avg error (MW) | Daily-peak error | Error on hottest 5% of days | Stress days caught | False alarms |
|---|---|---|---|---|---|---|
{rows}

## Takeaways

- Gradient boosting cuts the average hourly error from **{nv['MAPE_pct']:.1f}%** (naive) to **{g['MAPE_pct']:.1f}%**,
  i.e. about **{nv['MAE_MW'] - g['MAE_MW']:,.0f} MW** closer per hour.
- Daily peaks, the number grid operators plan around, are forecast within **{g['daily_peak_MAPE_pct']:.1f}%** on average.
- It caught **{g['alert_days_caught']} of {g['alert_days_actual']}** grid-stress days, with **{g['false_alerts']}** false alarms.
- Most important inputs: {'; '.join(FRIENDLY[c].lower() for c in imp.head(4).index)}.
- Caveat: recorded weather stands in for the weather forecast, so real-world error would be somewhat higher.

![comparison](figures/06_model_comparison.png)
![peak week](figures/07_forecast_peak_week.png)
![importance](figures/08_feature_importance.png)
"""
    (ROOT / "reports" / "forecast_results.md").write_text(md, encoding="utf-8")
    print(md)


if __name__ == "__main__":
    main()

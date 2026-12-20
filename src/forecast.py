"""Load the trained model and produce a 7-day forecast, optionally with a temperature what-if."""
from functools import lru_cache
from pathlib import Path

import joblib
import pandas as pd

from features import FEATURES, add_weather_features, build_features

ROOT = Path(__file__).resolve().parents[1]
MODEL_PATH = ROOT / "models" / "model.joblib"
DATA_PATH = ROOT / "data" / "processed" / "energy_hourly.parquet"
CONTEXT_H = 72  # hours of history needed for the rolling temperature features


@lru_cache(maxsize=1)
def load_model():
    return joblib.load(MODEL_PATH)


@lru_cache(maxsize=1)
def load_band_models():
    """P10/P90 quantile models plus the calibration widening (conformal) from advanced.py."""
    import json
    p = ROOT / "models"
    widen = json.loads((p / "advanced.json").read_text())["interval_widen_mw"]
    return joblib.load(p / "model_p10.joblib"), joblib.load(p / "model_p90.joblib"), widen


@lru_cache(maxsize=1)
def load_features() -> pd.DataFrame:
    return build_features(pd.read_parquet(DATA_PATH))


def forecast_window(start: pd.Timestamp, hours: int = 168, temp_offset_c: float = 0.0,
                    df: pd.DataFrame | None = None) -> pd.DataFrame:
    """Forecast `hours` hours from `start`. Returns ts, actual, forecast, temp_c (after offset)."""
    df = load_features() if df is None else df
    start = pd.Timestamp(start)
    end = start + pd.Timedelta(hours=hours)
    ctx = df[(df["ts"] >= start - pd.Timedelta(hours=CONTEXT_H)) & (df["ts"] < end)].copy()
    in_window = ctx["ts"] >= start
    if temp_offset_c:
        for c in ("temp_c", "feels_like_c"):
            ctx.loc[in_window, c] += temp_offset_c
        ctx = add_weather_features(ctx)
    win = ctx[in_window].copy()
    win["forecast_mw"] = load_model().predict(win[FEATURES])
    p10, p90, widen = load_band_models()
    win["low_mw"] = p10.predict(win[FEATURES]) - widen
    win["high_mw"] = p90.predict(win[FEATURES]) + widen
    # keep the band around the point forecast even where quantile models cross it
    win["low_mw"] = win[["low_mw", "forecast_mw"]].min(axis=1)
    win["high_mw"] = win[["high_mw", "forecast_mw"]].max(axis=1)
    return win[["ts", "demand_mw", "forecast_mw", "low_mw", "high_mw", "temp_c", "is_holiday",
                "holiday_name"]].rename(
        columns={"demand_mw": "actual_mw"}).reset_index(drop=True)


def daily_summary(win: pd.DataFrame, alert_mw: float) -> pd.DataFrame:
    d = win.assign(date=win["ts"].dt.date).groupby("date").agg(
        forecast_peak_mw=("forecast_mw", "max"), actual_peak_mw=("actual_mw", "max"),
        forecast_gwh=("forecast_mw", lambda s: s.sum() / 1000), max_temp_c=("temp_c", "max"),
        peak_hour=("forecast_mw", lambda s: int(win.loc[s.idxmax(), "ts"].hour)),
        holiday=("holiday_name", "first"))
    d["alert"] = d["forecast_peak_mw"] >= alert_mw
    return d.reset_index()

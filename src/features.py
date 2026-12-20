"""Feature engineering shared by training and the dashboard.

The forecast horizon is up to 7 days (168 hours) ahead, so the only past-demand inputs
are values at least 168 hours old ("same hour last week"). Everything else is known in
advance: calendar, holidays and the weather forecast. In this project, the recorded weather
stands in for the forecast (a real deployment would plug in a weather forecast API).
"""
import pandas as pd

FEATURES = [
    "hour", "dow", "month", "day_of_year", "is_weekend", "is_holiday", "year",
    "temp_c", "feels_like_c", "humidity", "cloud_pct",
    "temp_24h_mean", "temp_72h_mean", "temp_day_max",
    "cooling_deg", "heating_deg",
    "lag_168", "lag_336", "lag_168_daily_mean",
]
FRIENDLY = {
    "hour": "Hour of day", "dow": "Day of week", "month": "Month", "day_of_year": "Day of year",
    "is_weekend": "Weekend", "is_holiday": "Holiday", "year": "Year", "temp_c": "Temperature now",
    "feels_like_c": "Feels-like temperature", "humidity": "Humidity", "cloud_pct": "Cloud cover",
    "temp_24h_mean": "Avg temperature, last 24h", "temp_72h_mean": "Avg temperature, last 3 days",
    "temp_day_max": "Day's max temperature", "cooling_deg": "Degrees above 15°C",
    "heating_deg": "Degrees below 15°C", "lag_168": "Demand same hour last week",
    "lag_336": "Demand same hour 2 weeks ago", "lag_168_daily_mean": "Avg demand same day last week",
}
TEMP_COLS =["temp_c", "feels_like_c"]
COMFORT_C = 15.0  # temperature with the lowest demand (found in the first-look analysis)


def add_weather_features(df: pd.DataFrame) -> pd.DataFrame:
    """Temperature-derived features. Re-run this after changing temperatures for a what-if."""
    df = df.copy()
    df["temp_24h_mean"] = df["temp_c"].rolling(24, min_periods=1).mean()
    df["temp_72h_mean"] = df["temp_c"].rolling(72, min_periods=1).mean()  # heat builds up in buildings
    df["temp_day_max"] = df.groupby(df["ts"].dt.date)["temp_c"].transform("max")
    df["cooling_deg"] = (df["temp_c"] - COMFORT_C).clip(lower=0)
    df["heating_deg"] = (COMFORT_C - df["temp_c"]).clip(lower=0)
    return df


def build_features(df: pd.DataFrame) -> pd.DataFrame:
    """df: hourly table with ts, demand_mw, weather and calendar columns, sorted by ts, no gaps."""
    df = df.sort_values("ts").reset_index(drop=True)
    df["day_of_year"] = df["ts"].dt.day_of_year
    df["is_weekend"] = df["is_weekend"].astype(int)
    df["is_holiday"] = df["is_holiday"].astype(int)
    df["lag_168"] = df["demand_mw"].shift(168)
    df["lag_336"] = df["demand_mw"].shift(336)
    df["lag_168_daily_mean"] = df["demand_mw"].rolling(24).mean().shift(168)
    return add_weather_features(df)


def apply_temperature_offset(week: pd.DataFrame, offset_c: float) -> pd.DataFrame:
    """What-if: shift the weather of a forecast window by offset_c degrees."""
    w = week.copy()
    for c in TEMP_COLS:
        w[c] = w[c] + offset_c
    return add_weather_features(w)

"""Clean PJM East demand, merge with weather + US holidays, and load into DuckDB.

Output:
  data/processed/energy_hourly.parquet   one clean row per hour
  data/energy.duckdb                     table `energy_hourly` + SQL views for KPIs
  reports/data_quality.md                what was fixed and why
"""
from pathlib import Path

import duckdb
import holidays
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RAW, PROC = ROOT / "data" / "raw", ROOT / "data" / "processed"


def clean_demand():
    df = pd.read_csv(RAW / "PJME_hourly.csv", parse_dates=["Datetime"])
    df = df.rename(columns={"Datetime": "ts", "PJME_MW": "demand_mw"})
    log = {"raw_rows": len(df)}

    df = df.sort_values("ts")
    log["duplicate_timestamps"] = int(df["ts"].duplicated().sum())
    # Duplicates happen on daylight-saving "fall back" nights: average the two readings.
    df = df.groupby("ts", as_index=False)["demand_mw"].mean()

    full = pd.date_range(df["ts"].min(), df["ts"].max(), freq="h")
    log["missing_hours"] = int(len(full) - len(df))
    df = df.set_index("ts").reindex(full)
    df.index.name = "ts"

    # Outliers: readings far below the typical level for that hour (meter glitches).
    rolling_med = df["demand_mw"].rolling(24 * 7, center=True, min_periods=24).median()
    bad = df["demand_mw"] < 0.5 * rolling_med
    log["glitch_readings_removed"] = int(bad.sum())
    df.loc[bad, "demand_mw"] = None

    df["was_filled"] = df["demand_mw"].isna()
    # Fill short gaps by time interpolation (gaps here are 1-2 hours).
    df["demand_mw"] = df["demand_mw"].interpolate(method="time", limit=6)
    log["still_missing_after_fill"] = int(df["demand_mw"].isna().sum())
    return df.reset_index(), log


def add_weather(df):
    w = pd.read_csv(RAW / "weather_pjme_region.csv", parse_dates=["time"])
    w = w.groupby("time", as_index=False).mean().rename(columns={
        "time": "ts", "temperature_2m": "temp_c", "relative_humidity_2m": "humidity",
        "apparent_temperature": "feels_like_c", "cloud_cover": "cloud_pct"})
    return df.merge(w, on="ts", how="left")


def add_calendar(df):
    us_hol = holidays.US(years=range(2002, 2019))
    ts = df["ts"]
    df["date"] = ts.dt.date
    df["hour"] = ts.dt.hour
    df["dow"] = ts.dt.day_of_week         # 0 = Monday
    df["day_name"] = ts.dt.day_name()
    df["month"] = ts.dt.month
    df["year"] = ts.dt.year
    df["is_weekend"] = df["dow"] >= 5
    df["holiday_name"] = df["date"].map(us_hol.get)
    df["is_holiday"] = df["holiday_name"].notna()
    df["season"] = df["month"].map({12: "Winter", 1: "Winter", 2: "Winter",
                                    3: "Spring", 4: "Spring", 5: "Spring",
                                    6: "Summer", 7: "Summer", 8: "Summer",
                                    9: "Autumn", 10: "Autumn", 11: "Autumn"})
    return df


VIEWS = """
CREATE OR REPLACE VIEW daily AS
SELECT date, any_value(year) AS year, any_value(month) AS month, any_value(day_name) AS day_name,
       bool_or(is_weekend) AS is_weekend, any_value(holiday_name) AS holiday_name,
       ROUND(SUM(demand_mw))      AS energy_mwh,
       ROUND(MAX(demand_mw))      AS peak_mw,
       ROUND(AVG(demand_mw))      AS avg_mw,
       ROUND(AVG(temp_c), 1)      AS avg_temp_c,
       ROUND(MAX(temp_c), 1)      AS max_temp_c
FROM energy_hourly GROUP BY date;

CREATE OR REPLACE VIEW monthly AS
SELECT year, month, ROUND(SUM(demand_mw) / 1e6, 2) AS energy_twh,
       ROUND(MAX(demand_mw)) AS peak_mw, ROUND(AVG(temp_c), 1) AS avg_temp_c
FROM energy_hourly GROUP BY year, month;

CREATE OR REPLACE VIEW yearly AS
SELECT year, ROUND(SUM(demand_mw) / 1e6, 1) AS energy_twh, ROUND(MAX(demand_mw)) AS peak_mw,
       COUNT(*) AS hours
FROM energy_hourly GROUP BY year;

CREATE OR REPLACE VIEW hourly_profile AS
SELECT season, is_weekend, hour, ROUND(AVG(demand_mw)) AS avg_mw
FROM energy_hourly GROUP BY season, is_weekend, hour;

CREATE OR REPLACE VIEW top_peaks AS
SELECT date, peak_mw, max_temp_c, day_name FROM daily ORDER BY peak_mw DESC LIMIT 20;
"""


def main():
    df, log = clean_demand()
    df = add_calendar(add_weather(df))
    log["clean_rows"] = len(df)
    log["hours_without_weather"] = int(df["temp_c"].isna().sum())
    PROC.mkdir(parents=True, exist_ok=True)
    df.to_parquet(PROC / "energy_hourly.parquet", index=False)

    con = duckdb.connect(str(ROOT / "data" / "energy.duckdb"))
    con.execute("CREATE OR REPLACE TABLE energy_hourly AS SELECT * FROM df")
    con.execute(VIEWS)
    con.close()

    (ROOT / "reports").mkdir(exist_ok=True)
    lines = ["# Data quality log", "", f"Source: PJM East hourly load ({df.ts.min()} to {df.ts.max()})", ""]
    lines += [f"- **{k.replace('_', ' ')}**: {v:,}" for k, v in log.items()]
    (ROOT / "reports" / "data_quality.md").write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()

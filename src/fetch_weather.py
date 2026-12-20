"""Download hourly historical weather for the PJM East region from Open-Meteo (free, no key).

PJM East (PJME) covers the mid-Atlantic. We take 4 big load centres and average them,
weighted roughly by metro population, to get one "regional temperature" per hour.
"""
from pathlib import Path
import time

import pandas as pd
import requests

RAW = Path(__file__).resolve().parents[1] / "data" / "raw"

CITIES = {
    # name: (lat, lon, weight ~ metro population in millions)
    "philadelphia": (39.95, -75.17, 6.2),
    "newark": (40.74, -74.17, 5.0),  # northern NJ / NYC suburbs served by PJM
    "baltimore": (39.29, -76.61, 2.8),
    "washington": (38.91, -77.04, 6.3),
}
VARS = "temperature_2m,relative_humidity_2m,apparent_temperature,precipitation,cloud_cover"
URL = "https://archive-api.open-meteo.com/v1/archive"


def fetch_city(name, lat, lon, start="2002-01-01", end="2018-08-03"):
    out = RAW / f"weather_{name}.csv"
    if out.exists():
        return pd.read_csv(out, parse_dates=["time"])
    params = dict(latitude=lat, longitude=lon, start_date=start, end_date=end,
                  hourly=VARS, timezone="America/New_York")
    for attempt in range(5):
        r = requests.get(URL, params=params, timeout=180)
        if r.status_code == 200:
            break
        print(f"  {name}: HTTP {r.status_code}, retrying...")
        time.sleep(20 * (attempt + 1))
    r.raise_for_status()
    df = pd.DataFrame(r.json()["hourly"])
    df["time"] = pd.to_datetime(df["time"])
    df.to_csv(out, index=False)
    return df


def main():
    frames = []
    for name, (lat, lon, w) in CITIES.items():
        print(f"Fetching {name}...")
        df = fetch_city(name, lat, lon)
        df["city"], df["weight"] = name, w
        frames.append(df)
        time.sleep(3)
    allw = pd.concat(frames)
    num = [c for c in allw.columns if c not in ("time", "city", "weight")]
    weighted = allw[num].mul(allw["weight"], axis=0)
    weighted["time"], weighted["weight"] = allw["time"], allw["weight"]
    g = weighted.groupby("time").sum()
    region = g[num].div(g["weight"], axis=0).reset_index()
    region.to_csv(RAW / "weather_pjme_region.csv", index=False)
    print(region.describe().round(1))


if __name__ == "__main__":
    main()

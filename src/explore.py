"""First-look analysis: what drives electricity demand in PJM East?

All numbers in reports/first_look.md are computed here with SQL against DuckDB,
so the findings are reproducible. Charts go to reports/figures/.
"""
from pathlib import Path

import duckdb
import matplotlib
import matplotlib.pyplot as plt
import seaborn as sns

matplotlib.use("Agg")
ROOT = Path(__file__).resolve().parents[1]
FIG = ROOT / "reports" / "figures"
FIG.mkdir(parents=True, exist_ok=True)
con = duckdb.connect(str(ROOT / "data" / "energy.duckdb"), read_only=True)
q = lambda sql: con.sql(sql).df()  # noqa: E731

sns.set_theme(style="whitegrid", context="talk")
BLUE, ORANGE, RED = "#2563eb", "#f97316", "#dc2626"
findings = {}

# 1. Long-term trend --------------------------------------------------------
monthly = q("""SELECT make_date(year, month, 1) AS m, energy_twh FROM monthly
               WHERE NOT (year = 2018 AND month = 8) ORDER BY m""")
monthly["rolling_12m"] = monthly["energy_twh"].rolling(12).sum()
fig, ax = plt.subplots(figsize=(14, 6))
ax.plot(monthly["m"], monthly["energy_twh"], color=BLUE, alpha=0.5, lw=1.5, label="Monthly")
ax2 = ax.twinx()
ax2.plot(monthly["m"], monthly["rolling_12m"], color=RED, lw=3, label="Rolling 12 months")
ax.set(title="Monthly electricity use, PJM East (2002-2018)", ylabel="TWh per month")
ax2.set_ylabel("TWh per 12 months", color=RED)
ax2.grid(False)
fig.legend(loc="lower left", bbox_to_anchor=(0.08, 0.12))
fig.tight_layout(); fig.savefig(FIG / "01_trend.png", dpi=120); plt.close(fig)
y = q("SELECT year, energy_twh FROM yearly WHERE year BETWEEN 2003 AND 2017").set_index("year")["energy_twh"]
peak_year = int(y.idxmax())
findings["trend"] = (peak_year, y.max(), y[2017], (y[2017] / y.max() - 1) * 100)

# 2. Daily shape by season ------------------------------------------------------
prof = q("SELECT season, hour, avg_mw FROM hourly_profile WHERE NOT is_weekend")
fig, ax = plt.subplots(figsize=(12, 6))
palette = {"Winter": BLUE, "Spring": "#16a34a", "Summer": RED, "Autumn": ORANGE}
for s in ["Winter", "Spring", "Summer", "Autumn"]:
    d = prof[prof.season == s].sort_values("hour")
    ax.plot(d["hour"], d["avg_mw"] / 1000, lw=3, label=s, color=palette[s])
ax.set(title="A typical weekday: demand by hour", xlabel="Hour of day", ylabel="Average demand (GW)",
       xticks=range(0, 24, 3))
ax.legend()
fig.tight_layout(); fig.savefig(FIG / "02_daily_shape.png", dpi=120); plt.close(fig)
peaks = prof.loc[prof.groupby("season")["avg_mw"].idxmax()].set_index("season")["hour"]
lows = prof.loc[prof.groupby("season")["avg_mw"].idxmin()].set_index("season")
summer = prof[prof.season == "Summer"]
findings["daily"] = (int(peaks["Summer"]), int(peaks["Winter"]), int(lows.loc["Summer", "hour"]),
                     (summer.avg_mw.max() / summer.avg_mw.min() - 1) * 100)

# 3. Temperature: the U-curve ---------------------------------------------------
temp = q("""SELECT ROUND(avg_temp_c) AS t, AVG(avg_mw) AS mw, COUNT(*) AS days
            FROM daily WHERE NOT is_weekend AND holiday_name IS NULL GROUP BY 1 HAVING days >= 15 ORDER BY 1""")
daily = q("SELECT avg_temp_c, avg_mw, is_weekend FROM daily")
fig, ax = plt.subplots(figsize=(12, 7))
ax.scatter(daily["avg_temp_c"], daily["avg_mw"] / 1000, s=6, alpha=0.25, color="grey", label="One day")
ax.plot(temp["t"], temp["mw"] / 1000, color=RED, lw=4, label="Average (weekdays)")
comfort = temp.loc[temp["mw"].idxmin()]
ax.axvline(comfort["t"], ls="--", color=BLUE)
ax.annotate(f"Lowest demand at ~{comfort['t']:.0f}°C", (comfort["t"], comfort["mw"] / 1000),
            xytext=(comfort["t"] - 13, comfort["mw"] / 1000 - 7), fontweight="bold",
            arrowprops=dict(arrowstyle="->", color="black", lw=2))
ax.set(title="Heating in winter, air-conditioning in summer", xlabel="Average daily temperature (°C)",
       ylabel="Average demand (GW)")
ax.legend(loc="upper center")
fig.tight_layout(); fig.savefig(FIG / "03_temperature_u_curve.png", dpi=120); plt.close(fig)
hot = temp[temp.t >= comfort["t"]]
cold = temp[temp.t <= comfort["t"]]
hot_slope = (hot.mw.iloc[-1] - hot.mw.iloc[0]) / (hot.t.iloc[-1] - hot.t.iloc[0])
cold_slope = (cold.mw.iloc[0] - cold.mw.iloc[-1]) / (cold.t.iloc[-1] - cold.t.iloc[0])
findings["temp"] = (comfort["t"], comfort["mw"], hot_slope, cold_slope, hot.mw.iloc[-1], hot.t.iloc[-1])

# 4. Weekends and holidays ------------------------------------------------------
wk = q("""SELECT day_name, AVG(energy_mwh) AS mwh FROM daily
          WHERE holiday_name IS NULL AND date < '2018-08-01' GROUP BY 1""").set_index("day_name")["mwh"]
order = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
wk = wk[order]
fig, ax = plt.subplots(figsize=(11, 6))
ax.bar(range(7), wk.values / 1000, color=[BLUE] * 5 + [ORANGE] * 2)
ax.set_xticks(range(7), [d[:3] for d in order])
ax.set(title="Electricity use by day of week", ylabel="Average daily energy (GWh)",
       ylim=(wk.min() / 1000 * 0.85, wk.max() / 1000 * 1.03))
fig.tight_layout(); fig.savefig(FIG / "04_weekday.png", dpi=120); plt.close(fig)
weekend_drop = (wk[["Saturday", "Sunday"]].mean() / wk[order[:5]].mean() - 1) * 100

# Holiday effect: compare each weekday holiday with the average of the same weekday
# in the 2 weeks before and after (same season, same weather regime).
hol = q("""
WITH d AS (SELECT * FROM daily WHERE date < '2018-08-01')
SELECT h.holiday_name, AVG(h.energy_mwh / ref.ref_mwh - 1) * 100 AS pct
FROM d h
JOIN LATERAL (SELECT AVG(r.energy_mwh) AS ref_mwh FROM d r
              WHERE r.day_name = h.day_name AND r.holiday_name IS NULL
                AND abs(date_diff('day', r.date, h.date)) BETWEEN 7 AND 14) ref ON TRUE
WHERE h.holiday_name IS NOT NULL AND NOT h.is_weekend
GROUP BY 1 ORDER BY pct""")
hol["holiday_name"] = hol["holiday_name"].str.replace(r" \(observed\)", "", regex=True)
hol = hol.groupby("holiday_name", as_index=False)["pct"].mean().sort_values("pct")
fig, ax = plt.subplots(figsize=(12, 7))
ax.barh(hol["holiday_name"], hol["pct"], color=[RED if v < -10 else ORANGE for v in hol["pct"]])
ax.set(title="Holidays vs a normal day (same weekday, nearby weeks)", xlabel="Change in daily energy (%)")
fig.tight_layout(); fig.savefig(FIG / "05_holidays.png", dpi=120); plt.close(fig)
findings["week"] = (weekend_drop, hol.iloc[0]["holiday_name"], hol.iloc[0]["pct"],
                    hol.iloc[-1]["holiday_name"], hol.iloc[-1]["pct"])

# 5. Peaks: how extreme are the worst days? ---------------------------------------
pk = q("""SELECT (SELECT AVG(avg_mw) FROM daily) AS avg_mw,
                 (SELECT MAX(peak_mw) FROM daily) AS max_mw,
                 (SELECT quantile_cont(peak_mw, 0.99) FROM daily) AS p99,
                 (SELECT COUNT(*) FROM daily WHERE peak_mw > 50000) AS days_over_50gw,
                 (SELECT COUNT(*) FROM daily WHERE peak_mw > 50000 AND month IN (6,7,8)) AS summer_days_over_50gw""").iloc[0]
top = q("SELECT date, peak_mw, max_temp_c FROM top_peaks LIMIT 3")
findings["peaks"] = (pk, top)

# Write findings -------------------------------------------------------------------
pyear, pmax, y17, ydiff = findings["trend"]
sp, wp, sl, swing = findings["daily"]
ct, cmw, hs, cs, hmw, ht = findings["temp"]
wdrop, hmin, hminp, hmax_, hmaxp = findings["week"]
top_rows = "\n".join(f"| {str(r.date)[:10]} | {r.peak_mw:,.0f} | {r.max_temp_c:.1f} |" for r in top.itertuples())
md = f"""# First look: what drives electricity demand in PJM East?

Data: {con.execute('SELECT COUNT(*) FROM energy_hourly').fetchall()[0][0]:,} hourly readings (Jan 2002 to Aug 2018), PJM East grid
(mid-Atlantic US: Philadelphia, New Jersey, Baltimore, Washington DC), merged with hourly weather.

## Key findings

1. **Temperature is the #1 driver, and it follows a U-curve.** Demand is lowest around **{ct:.0f}°C**
   (about {cmw/1000:.1f} GW on weekdays). Every 1°C hotter above that adds roughly **{hs:,.0f} MW**
   (air-conditioning); every 1°C colder adds about **{cs:,.0f} MW** (heating). Summer heat pushes demand far
   harder than winter cold.
2. **Summer afternoons are the danger zone.** On summer weekdays demand peaks around **{sp}:00** and bottoms out
   around **{sl}:00**, a swing of **{swing:.0f}%** within one day. Winter has a different shape, peaking around **{wp}:00**.
3. **Weekends are about {abs(wdrop):.0f}% quieter** than weekdays because offices and factories shut down.
4. **Holidays act like extra weekends, but not equally.** The biggest drop is **{hmin}** ({hminp:+.0f}% vs a normal
   day), while **{hmax_}** barely changes it ({hmaxp:+.0f}%).
5. **Demand peaked in {pyear} and has been drifting down.** Yearly use was {pmax:.0f} TWh in {pyear} vs {y17:.0f} TWh in 2017
   ({ydiff:+.1f}%). A likely explanation (to test later) is energy efficiency, such as LED lighting and better
   appliances. Either way, older years overstate today's demand, which matters for forecasting.
6. **Peaks are a summer problem.** The all-time peak was **{findings['peaks'][0].max_mw:,.0f} MW**, almost double the
   average of {findings['peaks'][0].avg_mw:,.0f} MW. Of the {int(findings['peaks'][0].days_over_50gw)} days that
   topped 50 GW, **{int(findings['peaks'][0].summer_days_over_50gw)} were in June-August**.

### Top 3 peak days

| Date | Peak demand (MW) | Max temp (°C) |
|---|---|---|
{top_rows}

## What this means for the forecast

- Temperature (and how it bends at ~{ct:.0f}°C) must be a model input; time of day, weekday and holidays come next.
- The downward trend means the model should weight recent years more.
- Peak days are where forecasting errors cost the most, so they get their own accuracy check.

## Charts

![trend](figures/01_trend.png)
![daily](figures/02_daily_shape.png)
![temp](figures/03_temperature_u_curve.png)
![weekday](figures/04_weekday.png)
![holidays](figures/05_holidays.png)
"""
(ROOT / "reports" / "first_look.md").write_text(md, encoding="utf-8")
print(md)

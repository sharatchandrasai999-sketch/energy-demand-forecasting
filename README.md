# ⚡ Predicting the Grid: Energy Demand Forecasting

[![tests](https://github.com/sharatchandrasai999-sketch/energy-demand-forecasting/actions/workflows/tests.yml/badge.svg)](https://github.com/sharatchandrasai999-sketch/energy-demand-forecasting/actions/workflows/tests.yml)
![Python](https://img.shields.io/badge/Python-3.13-3776AB?logo=python&logoColor=white)
![SQL](https://img.shields.io/badge/SQL-DuckDB-FFF000?logo=duckdb&logoColor=black)
![scikit-learn](https://img.shields.io/badge/ML-scikit--learn-F7931E?logo=scikitlearn&logoColor=white)
![Streamlit](https://img.shields.io/badge/Dashboard-Streamlit-FF4B4B?logo=streamlit&logoColor=white)
![License: MIT](https://img.shields.io/badge/License-MIT-green)
[![Open in Streamlit](https://static.streamlit.io/badges/streamlit_badge_black_white.svg)](https://predicting-the-grid.streamlit.app)

**Can weather and the calendar tell a power grid how much electricity a region will need next week?**

I took **16.6 years of hourly electricity demand** (145,392 hours) from PJM East, the grid behind Philadelphia,
New Jersey, Baltimore and Washington DC, joined it with hourly weather and public holidays, and built a forecast
that is off by **2.3% on average** on data it never saw. That is **79% less error** than the simple
"same hour last week" rule.

| | Link |
|---|---|
| 🌐 **Story website** (start here, 3-minute read) | [energy story site](https://energy-usage-forecasting-from-raw-data-to-a9u4mzn686.openbot.site) |
| 📊 **Live dashboard** (interactive, with the AI analyst tab) | [predicting-the-grid.streamlit.app](https://predicting-the-grid.streamlit.app) |
| 💻 **Code** | this repository |

![Story website](docs/screenshots/story_site.png)

---

## The business question

Grid operators must schedule power plants a day to a week ahead. Too little capacity on a heatwave afternoon
means emergency purchases at spot prices or blackouts; too much means paying for idle plants. Better forecasts,
especially on the **hottest peak days**, save money and keep the lights on.

**Goal:** forecast hourly demand 7 days ahead, flag "grid-stress" days early, and explain what drives demand
in plain English.

## Results (test period Jan 2017 to Aug 2018, never used in training)

| Model | Hourly error (MAPE) | Avg error (MW) | Daily-peak error | Error on hottest 5% of days | Stress days caught | False alarms |
|---|---|---|---|---|---|---|
| Naive (same hour last week) | 11.0% | 3,511 | 11.8% | 17.6% | 4 / 18 | 14 |
| Linear regression | 6.4% | 1,980 | 6.4% | 9.6% | 2 / 18 | 0 |
| **Gradient boosting** | **2.3%** | **722** | **2.3%** | **2.9%** | **15 / 18** | **3** |

- **Robust over time:** an 11-year walk-forward backtest (train on the past, test on the next unseen year)
  averaged **2.3%** error, between 2.1% and 2.7% in every year.
- **Honest uncertainty:** the forecast comes with a likely-range band that aims for 80% of hours and held
  **75%** of real hours in testing.
- **Storm detector:** flagged **34** days where the grid broke from the forecast; **22** match known events
  (Hurricane Sandy, Hurricane Irene, the 2012 derecho, the 2014 polar vortex, holidays).
- **Caveat:** recorded weather stands in for the weather forecast, so real-world error would be somewhat higher.

## Key findings from the analysis

1. **Temperature is the #1 driver, and it follows a U-curve.** Demand is lowest around **15°C**. Each 1°C hotter
   adds about **1,181 MW** (air-conditioning); each 1°C colder adds about **498 MW** (heating).
2. **Summer afternoons are the danger zone.** Summer weekday demand peaks around **17:00**, a **66%** swing within one day.
3. **Weekends are about 10% quieter**; **Christmas Day** is the quietest holiday (**-14%**).
4. **Demand peaked in 2007** (294 TWh) and fell to 268 TWh in 2017 (**-8.8%**), so older years overstate today's demand.
5. **Peaks are a summer problem.** All-time peak **62,009 MW** (2 Aug 2006, 37.3°C); 294 of the 313 days above
   50 GW were in June to August.

Full write-ups: [first look](reports/first_look.md) · [forecast results](reports/forecast_results.md) ·
[data quality](reports/data_quality.md)

| | |
|---|---|
| ![U-curve](reports/figures/03_temperature_u_curve.png) | ![Model comparison](reports/figures/06_model_comparison.png) |
| ![Peak week](reports/figures/07_forecast_peak_week.png) | ![Unusual days](reports/figures/11_unusual_days.png) |

## The dashboard

![7-day forecast tab](docs/screenshots/dashboard_forecast.png)

| Tab | What it shows |
|---|---|
| 📖 Project story | Interactive walk-through: idea, data sources (with links and a map), cleaning (inspect every repaired hour), live SQL questions on DuckDB, features, model race on any test week, testing, solution |
| 🤖 Ask the analyst | Plain-English questions answered by Claude, which writes and runs read-only SQL and shows every query. Free demo mode (no key): preset questions with real SQL and results |
| 🏠 Overview | 16 years of daily peaks, a year-by-week heatmap, key findings |
| ⚡ 7-day forecast | Peak gauge, day cards with stress flags, hourly forecast with likely-range band, heatwave what-if |
| 🔍 What drives demand | Temperature U-curve, MW per °C by season, hour-by-month heatmap, weekday and trend |
| 🎯 Model lab | Model comparison, backtest by year, error analysis, feature importance |
| 🌪️ Storms & surprises | Days the grid broke from the forecast (Hurricane Sandy, Irene, derecho, polar vortex) |
| 💰 Business impact | Mis-forecast energy per year and an illustrative cost slider |
| ℹ️ How it works | Pipeline diagram, method and limitations |

## 🤖 The AI analyst

![Ask the analyst tab](docs/screenshots/dashboard_analyst.png)

- Claude gets 2 tools: `run_sql` (read-only DuckDB) and `forecast_week` (the trained model). Every number in an
  answer comes from a tool call, and every query is shown under the answer so it can be checked.
- **Safety for a public demo:** SELECT-only queries, the database is attached read-only, file and network access
  are switched off, a 10-second timeout, a 50-row cap, and 8 questions per visitor.
- **Free demo mode:** with no API key, the tab shows preset questions with their real SQL and results, plus the
  forecast table the weekly briefing would summarise.
- **To switch the AI on:** in Streamlit Cloud open the app's *Settings > Secrets* and add
  `ANTHROPIC_API_KEY = "..."` (optional: `ANTHROPIC_MODEL = "claude-sonnet-5-5"` for a cheaper model).
  Locally, set the same name as an environment variable. No code change is needed.

## How it works

```mermaid
flowchart LR
    A[PJM hourly load<br/>2002-2018] --> D[Clean + merge<br/>pandas]
    B[Open-Meteo weather<br/>4 cities] --> D
    C[US holidays] --> D
    D --> E[(DuckDB<br/>table + SQL views)]
    E --> F[Analysis<br/>patterns, U-curve, trend]
    E --> G[Features<br/>calendar, weather, last week]
    G --> H[3 models compared<br/>naive, linear, gradient boosting]
    H --> I[Backtest, likely-range band,<br/>storm detector]
    I --> J[Streamlit dashboard<br/>+ AI analyst]
    I --> K[Story website]
```

| Step | What I did | Tools |
|---|---|---|
| 1. Data | Downloaded hourly load and weather, fixed duplicate and missing hours (clock changes), weighted 4 cities by population, added holidays, loaded into DuckDB with SQL views | pandas, requests, DuckDB |
| 2. Analysis | Daily, weekly and yearly patterns, temperature U-curve, holiday effects, long-term trend | SQL, pandas, matplotlib, seaborn |
| 3. Forecasting | 19 features (hour, weekday, holidays, temperature, heat build-up, last week's demand); compared 3 models on an unseen test period | scikit-learn (HistGradientBoosting) |
| 3b. Deeper checks | 11-year walk-forward backtest, quantile models for the likely-range band, residual-based unusual-day detector matched to real events | scikit-learn, pandas |
| 4. Dashboard | 9-tab interactive app with a heatwave simulator and business-impact view | Streamlit, Plotly |
| 4b. Story site | 11-chapter scroll story with hand-built SVG charts, no libraries | HTML, CSS, JavaScript |
| 5. AI analyst | Claude with safe tool use over the same database, plus deployment | Anthropic API, Streamlit Cloud |

## Data sources

- **Electricity demand:** PJM East hourly load in MW, 2002-2018 (published on Kaggle as "Hourly Energy Consumption";
  downloaded from the GitHub mirror `panambY/Hourly_Energy_Consumption`). File: `data/raw/PJME_hourly.csv`.
- **Weather:** [Open-Meteo historical weather API](https://open-meteo.com/) (CC BY 4.0): hourly temperature,
  humidity, feels-like, rain and cloud cover for Philadelphia, Newark, Baltimore and Washington DC, weighted by metro
  population. Files: `data/raw/weather_*.csv`.
- **Holidays:** US federal holidays from the `holidays` Python package.

All data is public. Everything needed to rerun the project is in this repository.

## Project layout

```
data/raw/                downloaded files (not edited): demand CSV + per-city and combined weather
data/processed/          clean hourly table, test and backtest predictions, unusual days (parquet/CSV)
data/energy.duckdb       database: table energy_hourly + views daily, monthly, yearly, hourly_profile, top_peaks
src/fetch_weather.py     download weather from Open-Meteo
src/build_dataset.py     clean + merge + load into DuckDB, writes reports/data_quality.md
src/explore.py           first-look analysis, charts in reports/figures/, findings in reports/first_look.md
src/features.py          model inputs (calendar, weather, last-week demand)
src/train.py             trains + compares 3 models, saves models/ and reports/forecast_results.md
src/advanced.py          walk-forward backtest, likely-range band, unusual days, temperature sensitivity
src/forecast.py          7-day forecast + temperature what-if, used by the dashboard
src/events.py            known storms/heatwaves/holidays used to explain unusual days
src/export_site_data.py  writes the compact JSON the website reads (site/data/)
app/streamlit_app.py     interactive dashboard
app/story.py             the "Project story" tab
app/analyst.py           the AI analyst tab: Claude + 2 tools (read-only SQL, forecast), with safety guards
models/                  trained models (joblib) + metrics
reports/                 written findings + 12 charts
site/                    static story website: index.html, styles.css, charts.js (hand-built SVG), app.js
tests/                   25 tests: forecast, every dashboard tab, SQL safety of the AI analyst
docs/screenshots/        images used in this README
```

## Run it yourself

```bash
git clone https://github.com/sharatchandrasai999-sketch/energy-demand-forecasting.git
cd energy-demand-forecasting
python -m venv .venv
.venv\Scripts\activate              # Windows   (macOS/Linux: source .venv/bin/activate)
pip install -r requirements.txt
streamlit run app/streamlit_app.py  # opens http://localhost:8501, everything needed is included

# optional: rebuild everything from the raw data
python src/fetch_weather.py         # re-download weather (already included)
python src/build_dataset.py
python src/explore.py
cd src && python train.py && python advanced.py && cd ..
python -m pytest tests -q

# story website
python src/export_site_data.py
python -m http.server 8600 --directory site   # opens http://localhost:8600
```

## Example SQL

```sql
-- The 5 highest-demand days and how hot they were
SELECT date, peak_mw, max_temp_c, day_name FROM top_peaks LIMIT 5;

-- Summer weekdays at 17:00: how much more power does a hot hour need than a warm one?
SELECT CASE WHEN temp_c >= 30 THEN 'hot (30°C+)' ELSE 'warm (20-24°C)' END AS weather,
       ROUND(AVG(demand_mw)) AS avg_mw, COUNT(*) AS hours
FROM energy_hourly
WHERE season = 'Summer' AND hour = 17 AND NOT is_weekend AND (temp_c >= 30 OR temp_c BETWEEN 20 AND 24)
GROUP BY 1;
```

## Limitations and next steps

- Uses recorded weather instead of archived weather forecasts, so live accuracy would be lower.
- The data ends in August 2018; newer PJM data (EIA API) would show how the model ages.
- Next: probabilistic peak alerts, solar and EV effects, and retraining on recent years.

## License

Code: [MIT](LICENSE). Data keeps its own terms (PJM public data, Open-Meteo CC BY 4.0).

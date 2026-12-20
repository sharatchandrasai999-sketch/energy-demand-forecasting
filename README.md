# Predicting the Grid: AI-Powered Energy Demand Forecasting

Forecasting hourly electricity demand for the PJM East grid (mid-Atlantic US), explaining what drives it,
and letting anyone explore it through a dashboard and plain-English questions.

## Status

| Stage | What | Status |
|---|---|---|
| 1 | Data: download, clean, merge with weather + holidays, SQL views | ✅ Done |
| 2 | Analysis: patterns, temperature effect, holidays, trend | ✅ First look done ([findings](reports/first_look.md)) |
| 3 | Forecasting: baseline vs machine-learning model, accuracy comparison | ✅ Done ([results](reports/forecast_results.md)) |
| 3b | Deeper checks: 11-year walk-forward backtest, calibrated confidence band (80% target, 75% reached on test), unusual-day (storm) detector | ✅ Done (`src/advanced.py`) |
| 4 | Visual dashboard: interactive project story, 7-day forecast, heatwave simulator, storms, business impact | ✅ Done (`app/streamlit_app.py`) |
| 4b | Story website for recruiters: 11-chapter scroll story, model race, heatwave simulator, storm detector, no dependencies | ✅ Live: [energy story site](https://energy-usage-forecasting-from-raw-data-to-a9u4mzn686.openbot.site) |
| 5 | AI analyst (plain-English Q&A with Claude writing safe SQL, weekly briefing) + deployment to Streamlit Cloud | ✅ Built (`app/analyst.py`), runs in free demo mode until a key is added |

## Results (test period 2017-01 to 2018-08, never seen in training)

| Model | Hourly error (MAPE) | Daily-peak error | Grid-stress days caught |
|---|---|---|---|
| Naive (same hour last week) | 11.0% | 11.8% | 4 / 18 |
| Linear regression | 6.4% | 6.4% | 2 / 18 |
| **Gradient boosting** | **2.3%** | **2.3%** | **15 / 18** (3 false alarms) |

## Data

- **Electricity demand**: PJM East hourly load in MW, 2002-2018 (originally published on Kaggle as
  "Hourly Energy Consumption"; downloaded from the GitHub mirror `panambY/Hourly_Energy_Consumption`).
- **Weather**: [Open-Meteo historical API](https://open-meteo.com/) (free), hourly temperature, humidity, feels-like,
  rain and cloud cover for Philadelphia, Newark, Baltimore and Washington DC, weighted by metro population.
- **Holidays**: US federal holidays from the `holidays` Python package.

## Dashboard tabs

| Tab | What it shows |
|---|---|
| 📖 Project story | Interactive 8-chapter walk-through: idea, data sources (with links and a map), cleaning (inspect every repaired hour), live SQL questions on DuckDB, features, model race on any test week, testing, solution |
| 🤖 Ask the analyst | Plain-English questions answered by Claude, which writes and runs read-only SQL and shows every query. Free demo mode (no key): preset questions with real SQL |
| 🏠 Overview | 16 years of daily peaks, a year-by-week heatmap, key findings |
| ⚡ 7-day forecast | Peak gauge, day cards with stress flags, hourly forecast with confidence band, heatwave what-if |
| 🔍 What drives demand | Temperature U-curve, MW per °C by season, hour-by-month heatmap, weekday and trend |
| 🎯 Model lab | Model comparison, backtest by year, error analysis, feature importance |
| 🌪️ Storms & surprises | Days the grid broke from the forecast (Hurricane Sandy, Irene, derecho, polar vortex) |
| 💰 Business impact | Mis-forecast energy per year and an illustrative cost slider |
| ℹ️ How it works | Pipeline diagram, method and limitations |

## Project layout

```
data/raw/            downloaded files (not edited)
data/processed/      clean hourly table (parquet)
data/energy.duckdb   database: table energy_hourly + views daily, monthly, yearly, hourly_profile, top_peaks
src/fetch_weather.py download weather
src/build_dataset.py clean + merge + load into DuckDB, writes reports/data_quality.md
src/explore.py       first-look analysis, charts in reports/figures/, findings in reports/first_look.md
src/features.py      model inputs (calendar, weather, last-week demand)
src/train.py         trains + compares 3 models, saves models/ and reports/forecast_results.md
src/forecast.py      7-day forecast + temperature what-if, used by the dashboard
src/advanced.py      walk-forward backtest, calibrated confidence band, unusual days, sensitivity
app/streamlit_app.py interactive dashboard
app/analyst.py       the AI analyst tab: Claude + 2 tools (read-only SQL, forecast), with safety guards
app/story.py         the interactive "Project story" tab (sources to solution)
src/events.py        known storms/heatwaves/holidays used to explain unusual days (shared by app + site)
src/export_site_data.py  writes the compact JSON the website reads (site/data/)
site/                static story website: index.html, styles.css, charts.js (hand-built SVG charts), app.js
tests/               smoke tests for the forecast and every dashboard view
```

## Run it

```bash
python -m venv .venv
.venv\Scripts\activate            # Windows  (macOS/Linux: source .venv/bin/activate)
pip install -r requirements.txt
python src/fetch_weather.py       # demand CSV goes in data/raw/PJME_hourly.csv
python src/build_dataset.py
python src/explore.py
cd src && python train.py && python advanced.py && cd ..
python -m pytest tests -q
streamlit run app/streamlit_app.py   # opens http://localhost:8501

# story website
python src/export_site_data.py
python -m http.server 8600 --directory site   # opens http://localhost:8600
```

The website is plain HTML/CSS/JS with no libraries, so it can be hosted on any static host.
After deploying, set `LINKS.app` and `LINKS.github` at the top of `site/app.js` and the
"Open the live dashboard" / "View the code" buttons appear in the last chapter.

## AI analyst: how it works and how to switch it on

- Claude gets 2 tools: `run_sql` (read-only DuckDB, SELECT only, 10 s timeout, 50-row cap, no file or network access)
  and `forecast_week` (the trained model). Every number in an answer comes from a tool call, shown under the answer.
- Each visitor gets 8 questions per session, so a public demo cannot run up a bill.
- **Free demo mode**: with no key, the tab shows preset questions with their real SQL and results.
- **To switch the AI on**: in Streamlit Cloud open the app's *Settings > Secrets* and add
  `ANTHROPIC_API_KEY = "..."` (optional: `ANTHROPIC_MODEL = "claude-sonnet-5-5"` for a cheaper model).
  Locally, set the same name as an environment variable. No code change is needed.

## Example SQL

```sql
-- The 5 highest-demand days and how hot they were
SELECT date, peak_mw, max_temp_c FROM top_peaks LIMIT 5;
```

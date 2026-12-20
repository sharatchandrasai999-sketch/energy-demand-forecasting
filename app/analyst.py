"""🤖 AI analyst tab: plain-English questions answered with real SQL on the project database, plus a
weekly briefing written from the model's forecast.

The analyst is Claude (Anthropic API) with two tools:
  run_sql        read-only SQL on DuckDB (energy data, model scores, test predictions, unusual days)
  forecast_week  re-runs the trained forecasting model for any 7-day window in 2017-2018, with a heat what-if

Every query Claude runs is shown under its answer, so a visitor can check the numbers.
Without an API key the tab still works in "offline mode": preset questions with fixed SQL.

The key is read from Streamlit secrets or the environment: ANTHROPIC_API_KEY (optional: ANTHROPIC_MODEL).
"""
import json
import os
import re
import threading
from pathlib import Path

import duckdb
import pandas as pd
import streamlit as st

from events import label_event
from forecast import daily_summary, forecast_window

ROOT = Path(__file__).resolve().parents[1]
DB_PATH = ROOT / "data" / "energy.duckdb"
DEFAULT_MODEL = "claude-opus-5-5"
MAX_QUESTIONS = 8     # per visitor session, keeps a public demo's API bill small
MAX_TOOL_ROUNDS = 8   # tool calls Claude may chain for one question
MAX_ROWS = 50         # rows returned to Claude (and shown) per query
SQL_TIMEOUT_S = 10
FORECAST_FIRST, FORECAST_LAST = pd.Timestamp("2017-01-08"), pd.Timestamp("2018-07-27")

BLOCKED = re.compile(r"\b(insert|update|delete|drop|create|alter|attach|detach|copy|install|load|pragma|set|reset|"
                     r"export|import|call|checkpoint|vacuum|truncate|grant|use)\b", re.I)


# ---------- credentials -------------------------------------------------------------------
def _secret(name):
    try:
        value = st.secrets.get(name)
    except Exception:  # no secrets file at all
        value = None
    return value or os.environ.get(name)


def get_client():
    key = _secret("ANTHROPIC_API_KEY")
    if not key:
        return None
    import anthropic
    return anthropic.Anthropic(api_key=key)


# ---------- read-only SQL -------------------------------------------------------------------
@st.cache_resource
def sql_engine():
    """One in-memory DuckDB with the project database attached read-only, plus three small helper tables.
    External file and network access is switched off and the configuration locked, so queries can only read."""
    con = duckdb.connect()
    con.execute("ATTACH ? AS grid (READ_ONLY)", [str(DB_PATH)])

    meta = json.loads((ROOT / "models" / "metrics.json").read_text())
    scores = pd.DataFrame([{"model": meta["model_names"][k], **v} for k, v in meta["test"].items()])
    unusual = pd.read_csv(ROOT / "data" / "processed" / "unusual_days.csv", parse_dates=["date"])
    unusual["event"], unusual["explanation"] = zip(*unusual.date.map(label_event))
    unusual = unusual.rename(columns={"temp": "avg_temp_c"})[
        ["date", "actual_gwh", "pred_gwh", "gap_pct", "z", "avg_temp_c", "holiday", "event", "explanation"]]
    preds = pd.read_parquet(ROOT / "data" / "processed" / "test_predictions.parquet")
    preds = preds.rename(columns={"naive_last_week": "naive_mw", "linear": "linear_mw",
                                  "gradient_boosting": "model_mw"})
    for name, frame in [("model_scores", scores), ("unusual_days", unusual), ("test_predictions", preds)]:
        con.register(f"_{name}", frame)
        con.execute(f"CREATE TABLE memory.main.{name} AS SELECT * FROM _{name}")
        con.unregister(f"_{name}")

    con.execute("SET search_path = 'memory.main,grid.main'")
    con.execute("SET memory_limit = '512MB'")
    con.execute("SET enable_external_access = false")
    con.execute("SET lock_configuration = true")
    return con, threading.Lock()


def run_sql(query: str) -> pd.DataFrame:
    """Run one read-only SELECT. Raises ValueError with a readable reason when the query is refused."""
    q = (query or "").strip().rstrip(";").strip()
    if not re.match(r"(?is)^(select|with)\b", q):
        raise ValueError("Only SELECT (or WITH ... SELECT) queries are allowed.")
    if ";" in q:
        raise ValueError("Send one statement at a time.")
    if BLOCKED.search(re.sub(r"'[^']*'", "''", q)):  # ignore words inside string literals
        raise ValueError("The query uses a keyword that is not allowed in read-only mode.")
    con, lock = sql_engine()
    with lock:
        timer = threading.Timer(SQL_TIMEOUT_S, con.interrupt)
        timer.start()
        try:
            return con.sql(q).limit(MAX_ROWS + 1).df()
        except duckdb.InterruptException:
            raise ValueError(f"The query took longer than {SQL_TIMEOUT_S} seconds and was stopped.")
        finally:
            timer.cancel()


def forecast_week(start_date: str, temp_offset_c: float = 0.0, alert_mw: float = 49_400) -> pd.DataFrame:
    start = pd.Timestamp(start_date).normalize()
    if not FORECAST_FIRST <= start <= FORECAST_LAST:
        raise ValueError(f"start_date must be between {FORECAST_FIRST:%Y-%m-%d} and {FORECAST_LAST:%Y-%m-%d} "
                         "(the test period the model never saw).")
    offset = max(-5.0, min(5.0, float(temp_offset_c)))
    days = daily_summary(forecast_window(start, temp_offset_c=offset), alert_mw)
    days["date"] = pd.to_datetime(days["date"]).dt.strftime("%a %Y-%m-%d")
    return days.round({"forecast_peak_mw": 0, "actual_peak_mw": 0, "forecast_gwh": 1, "max_temp_c": 1})


# ---------- what Claude knows -----------------------------------------------------------------
SCHEMA = """
Tables and views (DuckDB SQL). Times are hourly, local time, 2002-01-01 01:00 to 2018-08-03 00:00 (145,392 hours).
Demand is PJM East (mid-Atlantic US grid: Philadelphia, New Jersey, Baltimore, Washington DC area) in megawatts (MW).
Weather is a population-weighted average of Philadelphia, Newark, Baltimore and Washington DC (Open-Meteo archive).

energy_hourly(ts TIMESTAMP, demand_mw DOUBLE, was_filled BOOLEAN -- true for the few hours repaired during cleaning,
  temp_c, humidity, feels_like_c, precipitation, cloud_pct DOUBLE, date DATE, hour INTEGER 0-23,
  dow INTEGER 0=Monday, day_name VARCHAR, month INTEGER, year INTEGER, is_weekend BOOLEAN,
  holiday_name VARCHAR (NULL if none), is_holiday BOOLEAN, season VARCHAR 'Winter'|'Spring'|'Summer'|'Autumn')
daily(date, year, month, day_name, is_weekend, holiday_name, energy_mwh, peak_mw, avg_mw, avg_temp_c, max_temp_c)
monthly(year, month, energy_twh, peak_mw, avg_temp_c)
yearly(year, energy_twh, peak_mw, hours)   -- 2002 starts at 01:00 on 1 Jan and 2018 ends on 3 Aug, so both are partial years
hourly_profile(season, is_weekend, hour, avg_mw)
top_peaks(date, peak_mw, max_temp_c, day_name)   -- the 20 highest daily peaks
model_scores(model, MAE_MW, MAPE_pct, RMSE_MW, daily_peak_MAPE_pct, top5pct_peak_days_MAPE_pct,
  alert_days_actual, alert_days_caught, false_alerts)   -- test period 2017-01-01 to 2018-08-03
test_predictions(ts, actual_mw, naive_mw, linear_mw, model_mw)   -- hourly predictions on the test period;
  model_mw is the gradient-boosting model, naive_mw is "same hour last week"
unusual_days(date, actual_gwh, pred_gwh, gap_pct, z, avg_temp_c, holiday, event, explanation)
  -- 34 days from the 2008-2018 backtest where actual demand broke from the forecast (|z| >= 3);
  event is a known storm/heatwave/holiday, or '❓ Not explained yet'
"""


def system_prompt(meta, adv):
    gb, nv, ln = meta["test"]["gradient_boosting"], meta["test"]["naive_last_week"], meta["test"]["linear"]
    facts = f"""
Key project results (already computed, safe to quote):
- Test period 2017-01-01 to 2018-08-03, never seen in training. Hourly error (MAPE): gradient boosting {gb['MAPE_pct']}%,
  linear regression {ln['MAPE_pct']}%, naive "same hour last week" {nv['MAPE_pct']}%.
- Grid-stress days (daily peak >= {meta['alert_mw']:,} MW): {gb['alert_days_actual']} in the test period; the model caught
  {gb['alert_days_caught']} with {gb['false_alerts']} false alarms (naive caught {nv['alert_days_caught']}).
- Walk-forward backtest 2008-2018: average error {adv['backtest_overall_mape']}%, every year between 2.1% and 2.7%.
- The likely-range band targets 80% but held {adv['interval_coverage_pct']}% of real hours in testing.
- Model sensitivity: +1°C adds about {adv['sensitivity_mw_per_degC']['Summer']:,.0f} MW in summer; in winter, colder adds
  about {-adv['sensitivity_mw_per_degC']['Winter']:,.0f} MW per °C.
- Energy mis-forecast per year: naive {adv['misforecast_twh_per_year']['naive']} TWh, linear
  {adv['misforecast_twh_per_year']['linear']} TWh, gradient boosting {adv['misforecast_twh_per_year']['gradient_boosting']} TWh.
- Model: scikit-learn HistGradientBoostingRegressor with 19 features (calendar, holidays, weather, demand one week earlier),
  trained on data before 2017.
"""
    return f"""You are the AI data analyst inside "Predicting the Grid", an energy demand forecasting project.
Visitors are recruiters, hiring managers and curious non-experts. Answer their questions about electricity demand,
weather, holidays and the forecasting model using the data below.

How to work:
- Get every number from a tool: run_sql for history and model results, forecast_week for a forecast or a heat what-if.
  Never guess or invent numbers. If a query fails, read the error, fix the SQL and try again.
- Prefer the small views (daily, monthly, yearly, top_peaks) over scanning energy_hourly when they answer the question.
- The data covers 2002 to August 2018 only. If asked about later years, other regions or anything the data cannot show,
  say so plainly and offer the closest question the data can answer.
- Correlation is not causation: when you explain a "why", say whether it comes from the data or is a likely reason.

How to answer:
- Plain English, short: a one-line answer with the key number in **bold**, then up to 4 bullets of supporting detail.
  Usually under 150 words. Use GW (1 GW = 1,000 MW) for big numbers, round sensibly, and give dates like 21 Jul 2011.
- No SQL in the answer text; the app shows your queries to the visitor under the answer.
- Be honest about limits (partial years 2002 and 2018, the 75% range, unexplained unusual days).
{SCHEMA}
{facts}"""


TOOLS = [
    {
        "name": "run_sql",
        "description": "Run one read-only DuckDB SELECT query on the project tables and return up to 50 rows as JSON. "
                       "Use it for any question about historical demand, weather, holidays, model scores, test "
                       "predictions or unusual days. Aggregate in SQL rather than fetching raw rows.",
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "A single SELECT or WITH ... SELECT statement."},
                "purpose": {"type": "string", "description": "A short plain-English label shown to the visitor, "
                                                             "e.g. 'Find the 5 hottest days'."},
            },
            "required": ["query", "purpose"],
            "additionalProperties": False,
        },
    },
    {
        "name": "forecast_week",
        "description": "Run the trained gradient-boosting model for 7 days starting on start_date (between 2017-01-08 "
                       "and 2018-07-27, the test period) and return, per day: forecast and actual peak MW, forecast "
                       "energy GWh, max temperature, peak hour, holiday and whether the forecast peak crosses the "
                       "grid-stress level. temp_offset_c shifts every hour's temperature (-5 to +5) for a what-if.",
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": {
                "start_date": {"type": "string", "description": "YYYY-MM-DD"},
                "temp_offset_c": {"type": "number", "description": "Degrees C to add to every hour; 0 for none."},
            },
            "required": ["start_date", "temp_offset_c"],
            "additionalProperties": False,
        },
    },
]


def _call(client, model, **kw):
    """One Messages API call with server-side refusal fallbacks turned on."""
    return client.beta.messages.create(model=model, betas=["server-side-fallback-2026-07-01"], fallbacks="default",
                                       **kw)


def _api_error_text(err):
    import anthropic
    if isinstance(err, anthropic.AuthenticationError):
        return "The Claude API key was rejected. Check the ANTHROPIC_API_KEY secret."
    if isinstance(err, anthropic.PermissionDeniedError):
        return "This API key can't use the selected model."
    if isinstance(err, anthropic.RateLimitError):
        return "The AI analyst is busy (rate limit). Try again in a minute."
    if isinstance(err, anthropic.APIStatusError):
        return f"The Claude API returned an error ({err.status_code}). Try again shortly."
    if isinstance(err, anthropic.APIConnectionError):
        return "Couldn't reach the Claude API. Check the internet connection."
    return f"Something went wrong: {err}"


def _run_tool(name, args, alert_mw):
    """Returns (json_text_for_claude, dataframe_or_None, error_or_None)."""
    try:
        if name == "run_sql":
            frame = run_sql(args.get("query", ""))
        elif name == "forecast_week":
            frame = forecast_week(args.get("start_date", ""), args.get("temp_offset_c", 0.0), alert_mw)
        else:
            raise ValueError(f"Unknown tool {name}")
    except (ValueError, duckdb.Error) as e:
        return f"ERROR: {e}", None, str(e)
    shown = frame.head(MAX_ROWS)
    payload = {"rows": json.loads(shown.to_json(orient="records", date_format="iso")), "row_count": len(shown)}
    if len(frame) > MAX_ROWS:
        payload["note"] = f"Only the first {MAX_ROWS} rows are returned; aggregate or add LIMIT for a smaller result."
    return json.dumps(payload, default=str), shown, None


def ask(client, model, system, api_messages, alert_mw, on_step=None):
    """Agent loop: Claude may call tools several times, then answers. Appends to api_messages in place.
    Returns (answer_markdown, steps)."""
    steps = []
    for _ in range(MAX_TOOL_ROUNDS + 1):
        resp = _call(client, model, max_tokens=16000, system=system, tools=TOOLS, messages=api_messages,
                     output_config={"effort": "medium"}, cache_control={"type": "ephemeral"})
        api_messages.append({"role": "assistant", "content": resp.content})
        if resp.stop_reason == "refusal":
            return "I can't help with that one. Try a question about the grid data or the forecast.", steps
        if resp.stop_reason != "tool_use":
            break
        results = []
        for block in resp.content:
            if block.type != "tool_use":
                continue
            text, frame, error = _run_tool(block.name, block.input, alert_mw)
            step = {"tool": block.name, "input": dict(block.input), "frame": frame, "error": error}
            steps.append(step)
            if on_step:
                on_step(step)
            results.append({"type": "tool_result", "tool_use_id": block.id, "content": text,
                            **({"is_error": True} if error else {})})
        api_messages.append({"role": "user", "content": results})
    else:
        return "That question needed too many steps. Try asking something narrower.", steps
    answer = "\n\n".join(b.text for b in resp.content if b.type == "text").strip()
    if resp.stop_reason == "max_tokens":
        answer += "\n\n_(Answer cut short.)_"
    return answer or "I couldn't put an answer together. Try rephrasing the question.", steps


def weekly_briefing(client, model, start, offset, alert_mw, adv):
    days = forecast_week(f"{start:%Y-%m-%d}", offset, alert_mw)
    what_if = f" with every hour {offset:+.1f}°C warmer than it really was" if offset else ""
    prompt = f"""Write a short weekly briefing for a grid operations manager about the forecast below{what_if}.

Forecast for the week starting {start:%A %d %B %Y} (PJM East, made by the gradient-boosting model; the week is in the
test period, so actual peaks are known and shown for comparison). Grid-stress level: {alert_mw:,.0f} MW.
The model's likely range held {adv['interval_coverage_pct']}% of real hours in testing; typical hourly error is about 2.3%.

{days.to_string(index=False)}

Format (Markdown, under 170 words):
**Headline:** one sentence.
Then 4 bullets with bold labels: Peak (day, hour, GW), Stress days (which, if any, versus the alert level),
What drives it (temperature, weekend or holiday effects you can see in the table), How it turned out (forecast versus
actual peaks; {'note that actuals happened at the real temperatures, so compare with care' if offset else 'how close it was'}).
Use only the numbers in the table. No preamble."""
    resp = _call(client, model, max_tokens=4000, output_config={"effort": "low"},
                 messages=[{"role": "user", "content": prompt}])
    if resp.stop_reason == "refusal":
        return "The briefing couldn't be written for this week.", days
    return "\n\n".join(b.text for b in resp.content if b.type == "text").strip(), days


# ---------- offline mode: preset questions with fixed SQL ----------------------------------------
PRESET_SQL = {
    "What were the 5 highest-demand days ever, and how hot was it?":
        "SELECT date, peak_mw, max_temp_c, day_name FROM top_peaks LIMIT 5",
    "Which full years used the most and the least electricity?":
        "SELECT year, energy_twh, peak_mw FROM yearly WHERE year BETWEEN 2003 AND 2017 ORDER BY energy_twh DESC",
    "How much less electricity is used on weekends?":
        "SELECT CASE WHEN is_weekend THEN 'Weekend' ELSE 'Weekday' END AS day_type, round(avg(energy_mwh)/1000) AS avg_gwh_per_day, "
        "round(avg(peak_mw)) AS avg_peak_mw FROM daily WHERE holiday_name IS NULL GROUP BY 1 ORDER BY 1 DESC",
    "What is the busiest hour on a summer weekday?":
        "SELECT hour, avg_mw FROM hourly_profile WHERE season = 'Summer' AND NOT is_weekend ORDER BY avg_mw DESC LIMIT 5",
    "Which days did the model miss most, and why?":
        "SELECT date, round(gap_pct, 1) AS gap_pct, event FROM unusual_days ORDER BY abs(gap_pct) DESC LIMIT 8",
    "How did each model score on 2017-2018?":
        "SELECT model, MAPE_pct, alert_days_caught, false_alerts FROM model_scores ORDER BY MAPE_pct",
}

EXAMPLES = [
    "What were the 5 hottest days and how much power did the grid need?",
    "Is demand going up or down over the years?",
    "How much does a holiday cut demand compared to a normal weekday?",
    "If July 2018 had been 3°C hotter, how high would the peak have gone?",
    "Which day did the model get most wrong, and why?",
    "Compare summer and winter: which pushes the grid harder?",
]


# ---------- UI --------------------------------------------------------------------------------------
def _show_steps(steps):
    for s in steps:
        label = s["input"].get("purpose") or (
            f"Forecast for week of {s['input'].get('start_date')}"
            + (f", {s['input'].get('temp_offset_c'):+g}°C" if s["input"].get("temp_offset_c") else ""))
        with st.expander(("⚠️ " if s["error"] else "🔎 ") + label):
            if s["tool"] == "run_sql":
                st.code(s["input"].get("query", ""), language="sql")
            else:
                st.caption("Ran the trained forecasting model.")
            if s["error"]:
                st.caption(f"Refused or failed: {s['error']} (the analyst then corrected itself)")
            elif s["frame"] is not None:
                st.dataframe(s["frame"], hide_index=True, width="stretch")


def _tidy_dates(df: pd.DataFrame) -> pd.DataFrame:
    """Show midnight-only timestamps as plain dates (2006-08-02 instead of 2006-08-02 00:00:00)."""
    df = df.copy()
    for c in df.columns:
        if pd.api.types.is_datetime64_any_dtype(df[c]) and (df[c].dropna().dt.normalize() == df[c].dropna()).all():
            df[c] = df[c].dt.date
    return df


def render(ctx):
    meta, adv = ctx["meta"], ctx["adv"]
    client = get_client()
    model = _secret("ANTHROPIC_MODEL") or DEFAULT_MODEL
    ss = st.session_state
    ss.setdefault("ai_chat", [])        # what the visitor sees
    ss.setdefault("ai_api", [])         # what Claude sees (includes tool calls)
    ss.setdefault("ai_used", 0)

    st.markdown(
        '<div class="section">🤖 Ask the analyst</div><div class="sub">Ask a question in plain English. '
        'The AI analyst (Claude) writes SQL against the same database behind this dashboard, runs the forecasting '
        'model when needed, and explains the answer. Every query it ran is shown under the answer, so you can check it.'
        '</div>', unsafe_allow_html=True)

    left, right = st.columns([3, 2], gap="large")

    with left:
        if client is None:
            st.info("**Free demo mode.** Live AI chat is switched off in this public demo, so it costs nothing to "
                    "run. Pick a preset question below: it runs real SQL on the data, just like the analyst does. "
                    "The full AI version (Claude writes and runs the SQL itself, then explains the answer) is in "
                    "`app/analyst.py` and turns on when an `ANTHROPIC_API_KEY` secret is added.")
            q = st.selectbox("Preset question", list(PRESET_SQL), key="ai_preset")
            st.code(PRESET_SQL[q], language="sql")
            st.dataframe(_tidy_dates(run_sql(PRESET_SQL[q])), hide_index=True, width="stretch")
        else:
            for msg in ss.ai_chat:
                with st.chat_message(msg["role"], avatar="🧑" if msg["role"] == "user" else "⚡"):
                    st.markdown(msg["text"])
                    _show_steps(msg.get("steps", []))

            left_q = MAX_QUESTIONS - ss.ai_used
            picked = None
            if not ss.ai_chat:
                st.caption("Try one of these:")
                cols = st.columns(2)
                for i, ex in enumerate(EXAMPLES):
                    if cols[i % 2].button(ex, key=f"ai_ex_{i}", width="stretch", disabled=left_q <= 0):
                        picked = ex
            typed = st.chat_input(f"Ask about the grid ({left_q} questions left)" if left_q > 0
                                  else "Question limit reached for this session", disabled=left_q <= 0,
                                  max_chars=400, key="ai_input")
            question = typed or picked
            if question and left_q > 0:
                ss.ai_used += 1
                ss.ai_chat.append({"role": "user", "text": question})
                with st.chat_message("user", avatar="🧑"):
                    st.markdown(question)
                with st.chat_message("assistant", avatar="⚡"):
                    status = st.status("Thinking...", expanded=False)
                    api_msgs = list(ss.ai_api) + [{"role": "user", "content": question}]
                    try:
                        answer, steps = ask(client, model, [{"type": "text", "text": system_prompt(meta, adv)}],
                                            api_msgs, ctx["alert_mw"],
                                            on_step=lambda s: status.update(
                                                label=f"Ran: {s['input'].get('purpose') or s['tool']}"))
                        ss.ai_api = api_msgs
                        status.update(label=f"Done · {len(steps)} step{'s' if len(steps) != 1 else ''}",
                                      state="complete")
                    except Exception as e:  # API errors: show a readable message, keep the chat usable
                        answer, steps = _api_error_text(e), []
                        status.update(label="Couldn't answer", state="error")
                    st.markdown(answer)
                    _show_steps(steps)
                ss.ai_chat.append({"role": "assistant", "text": answer, "steps": steps})
            if ss.ai_chat and st.button("🧹 Clear the conversation", key="ai_clear"):
                ss.ai_chat, ss.ai_api = [], []
                st.rerun()

    with right:
        start, offset = ctx["start"], ctx["offset"]
        st.markdown(
            f'<div class="card"><h4>📝 Weekly briefing</h4><p>A short plain-English briefing for a grid operations '
            f'manager, written from the model\'s forecast for the week chosen in the sidebar: '
            f'<b>{start:%d %b %Y}</b>{f", {offset:+.1f}°C what-if" if offset else ""}.</p></div>',
            unsafe_allow_html=True)
        st.write("")
        key = f"{start:%Y-%m-%d}|{offset}|{ctx['alert_mw']}"
        if client is None:
            st.caption("Switched off in the free demo (needs a Claude API key). Here is the forecast it would "
                       "summarise:")
            try:
                st.dataframe(forecast_week(f"{start:%Y-%m-%d}", offset, ctx["alert_mw"]), hide_index=True,
                             width="stretch")
            except ValueError as e:
                st.caption(str(e))
        elif st.button("✍️ Write the briefing", key="ai_brief", width="stretch", type="primary"):
            with st.spinner("Writing the briefing..."):
                try:
                    text, days = weekly_briefing(client, model, start, offset, ctx["alert_mw"], adv)
                    ss.ai_brief = {"key": key, "text": text, "days": days}
                except Exception as e:
                    ss.ai_brief = {"key": key, "text": _api_error_text(e), "days": None}
        brief = ss.get("ai_brief")
        if brief and brief["key"] == key:
            st.markdown(brief["text"])
            if brief["days"] is not None:
                with st.expander("🔎 The forecast it was written from"):
                    st.dataframe(brief["days"], hide_index=True, width="stretch")
        st.divider()
        if client is not None:
            st.caption(f"Model: {model} · up to {MAX_QUESTIONS} questions per visit · read-only database access · "
                       "answers can still contain mistakes, so check the queries shown.")
        else:
            st.caption("Safety by design: the analyst's database connection is read-only, file and network access "
                       "are switched off, and each visitor gets a small question budget.")

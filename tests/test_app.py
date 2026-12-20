"""Smoke tests: the forecast functions and every dashboard view run without errors.

Run:  python -m pytest tests -q
"""
import sys
from pathlib import Path

import pandas as pd
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from forecast import daily_summary, forecast_window  # noqa: E402

APP = str(ROOT / "app" / "streamlit_app.py")


def test_forecast_window_shape_and_accuracy():
    w = forecast_window(pd.Timestamp("2018-06-29"))
    assert len(w) == 168
    assert w.forecast_mw.notna().all()
    mape = (abs(w.actual_mw - w.forecast_mw) / w.actual_mw).mean()
    assert mape < 0.08, f"week error unexpectedly high: {mape:.1%}"


def test_confidence_band_wraps_forecast():
    w = forecast_window(pd.Timestamp("2018-03-05"))
    assert (w.low_mw <= w.forecast_mw).all() and (w.forecast_mw <= w.high_mw).all()
    assert (w.high_mw - w.low_mw).mean() > 500


def test_hotter_weather_raises_summer_demand():
    base = forecast_window(pd.Timestamp("2018-07-09"))
    hot = forecast_window(pd.Timestamp("2018-07-09"), temp_offset_c=3)
    assert hot.forecast_mw.sum() > base.forecast_mw.sum()


def test_daily_summary_has_seven_days():
    d = daily_summary(forecast_window(pd.Timestamp("2017-12-22")), alert_mw=49_400)
    assert len(d) == 7 and set(d.columns) >= {"forecast_peak_mw", "alert", "peak_hour"}


def test_dashboard_runs_for_every_preset_and_whatif():
    at = AppTest.from_file(APP, default_timeout=120).run()
    assert not at.exception, at.exception
    presets = at.sidebar.selectbox[0].options
    for p in presets:
        at.sidebar.selectbox[0].set_value(p).run()
        assert not at.exception, (p, at.exception)
    at.sidebar.selectbox[0].set_value(presets[0]).run()
    at.sidebar.slider[0].set_value(3.0).run()
    assert not at.exception, at.exception
    labels = [m.label for m in at.metric]
    assert "Forecast peak" in labels and "Grid-stress days" in labels
    peak = next(m for m in at.metric if m.label == "Forecast peak")
    assert peak.delta and peak.delta.startswith("+"), peak.delta


def test_project_story_every_chapter_and_sql_question():
    at = AppTest.from_file(APP, default_timeout=120).run()
    seen = []
    for _ in range(8):
        assert not at.exception, at.exception
        seen.append(at.session_state["story_step"])
        if seen[-1].endswith("SQL exploration"):
            box = next(s for s in at.selectbox if s.key == "story_sql")
            for q in box.options:
                box.set_value(q).run()
                assert not at.exception, (q, at.exception)
                box = next(s for s in at.selectbox if s.key == "story_sql")
        if len(seen) < 8:
            at.button(key="story_next").click().run()
    assert len(set(seen)) == 8, seen
    assert at.button(key="story_next").disabled
    at.button(key="story_prev").click().run()
    assert at.session_state["story_step"] == seen[-2]

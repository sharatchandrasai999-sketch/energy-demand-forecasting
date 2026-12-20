"""The AI analyst's tools: read-only SQL guard rails, preset questions and the forecast tool (no API key needed).

Run:  python -m pytest tests -q
"""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "app"))
import analyst  # noqa: E402


@pytest.mark.parametrize("q", list(analyst.PRESET_SQL.values()))
def test_every_preset_question_returns_rows(q):
    assert len(analyst.run_sql(q)) > 0


def test_helper_tables_are_queryable():
    assert analyst.run_sql("SELECT count(*) AS n FROM unusual_days").n[0] == 34
    assert analyst.run_sql("SELECT count(*) AS n FROM model_scores").n[0] == 3
    assert analyst.run_sql("SELECT count(*) AS n FROM test_predictions").n[0] > 13_000
    assert analyst.run_sql("SELECT count(*) AS n FROM energy_hourly").n[0] == 145_392


@pytest.mark.parametrize("q", [
    "DROP TABLE energy_hourly",
    "DELETE FROM unusual_days",
    "SELECT 1; DROP TABLE daily",
    "WITH x AS (SELECT 1) DELETE FROM unusual_days",
    "COPY daily TO 'out.csv'",
    "ATTACH 'other.db'",
    "SET enable_external_access = true",
])
def test_writes_and_settings_are_refused(q):
    with pytest.raises(ValueError):
        analyst.run_sql(q)


@pytest.mark.parametrize("q", [
    "SELECT * FROM read_csv('requirements.txt')",
    "SELECT * FROM read_text('README.md')",
])
def test_file_access_is_blocked(q):
    with pytest.raises(Exception):
        analyst.run_sql(q)


def test_large_results_are_capped():
    assert len(analyst.run_sql("SELECT * FROM daily")) == analyst.MAX_ROWS + 1
    text, frame, err = analyst._run_tool("run_sql", {"query": "SELECT * FROM daily", "purpose": "x"}, 49_400)
    assert err is None and len(frame) == analyst.MAX_ROWS and "note" in json.loads(text)


def test_forecast_tool_and_range_check():
    days = analyst.forecast_week("2018-07-02", 3.0)
    assert len(days) == 7 and days.forecast_peak_mw.max() > 40_000
    _, _, err = analyst._run_tool("forecast_week", {"start_date": "2023-01-01", "temp_offset_c": 0}, 49_400)
    assert err and "between" in err


def test_bad_sql_comes_back_as_a_readable_error():
    text, frame, err = analyst._run_tool("run_sql", {"query": "SELECT nope FROM daily", "purpose": "x"}, 49_400)
    assert frame is None and text.startswith("ERROR")

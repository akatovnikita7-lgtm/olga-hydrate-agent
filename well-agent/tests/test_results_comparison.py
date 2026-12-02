import json
import pandas as pd
import pytest
from src.results.comparison import calculate_errors

def test_equal_results():
    absolute, relative = calculate_errors(100, 100)
    assert absolute == 0
    assert relative == 0

def test_different_results():
    absolute, relative = calculate_errors(100, 105)
    assert absolute == 5
    assert relative == 5


def test_zero_reference():
    absolute, relative = calculate_errors(0, 5)
    assert absolute == 5
    assert relative is None


def test_missing_result():
    absolute, relative = calculate_errors(100, None)
    assert absolute is None
    assert relative is None


def test_negative_reference():
    absolute, relative = calculate_errors(-100, -110)
    assert absolute == 10
    assert relative == pytest.approx(10)



def test_comparison_csv_contains_correct_errors(tmp_path, monkeypatch):
    from src.results import comparison
    reference = {
        "event": {
            "event_time_s": 172800,
            "transition_duration_s": 60
        },
        "period_summary": [{
            "branch": "BYPASS",
            "period": "До переключения",
            "PT_mean_MPa": 100.0
        }],
        "transition_summary": []
    }
    reference_path = tmp_path / "metrics.json"
    reference_path.write_text(json.dumps(reference), encoding="utf-8")
    monkeypatch.setattr(comparison, "REFERENCE", reference_path)
    data = pd.DataFrame({
        "time_s": [47 * 3600, 48 * 3600, 50 * 3600, 90 * 3600, 96 * 3600]
    })
    catalog = pd.DataFrame({
        "branch": ["BYPASS", "BYPASS"],
        "variable": ["PT", "QLT"],
        "unit": ["(PA)", "(M3/S)"]
    })
    schedule = {
        "event_time_s": 172800,
        "transition_s": 60,
        "end_time_s": 345600
    }


    def fake_periods(*args):
        return pd.DataFrame([{
            "branch": "BYPASS",
            "period": "До переключения",
            "PT_mean_MPa": 105.0
        }])


    def fake_transition(*args):
        return pd.DataFrame()
    monkeypatch.setattr(comparison, "summarize_periods", fake_periods)
    monkeypatch.setattr(comparison, "summarize_transition", fake_transition)
    path, error = comparison.compare_reference(
        data, catalog, [], schedule, tmp_path
    )
    assert error is None
    assert path.exists()
    result = pd.read_csv(path)
    row = result.iloc[0]
    assert row["manual_value"] == 100.0
    assert row["automatic_value"] == 105.0
    assert row["absolute_error"] == 5.0
    assert row["relative_error_pct"] == 5.0
    assert row["assessment"] == "NOT_ASSESSED"

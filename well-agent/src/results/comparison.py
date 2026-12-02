"""Compare automatic OLGA trends with the team's manual reference."""
import json
from pathlib import Path
import pandas as pd
from .analysis import summarize_interval_volumes, summarize_periods, summarize_transition

REFERENCE = Path(__file__).resolve().parents[2] / "results/manual_case1_obhod/metrics.json"
PERIODS = {
    "До переключения": (47, 48),
    "Переходный процесс": (48, 50),
    "После переключения": (90, 96)
}
VOLUME_PERIODS = {
    "До переключения": (47, 48),
    "Переходный процесс": (48, 52.5),
    "После стабилизации": (52.5, 56)
}


def calculate_errors(manual, automatic):
    """Расчёт абсолютной и относительной погрешности."""

    if manual is None or automatic is None:
        return None, None

    absolute_error = abs(automatic - manual)

    if manual == 0:
        relative_error = None
    else:
        relative_error = absolute_error / abs(manual) * 100

    return absolute_error, relative_error


def compare_reference(data, catalog, pairs, schedule, output):
    """Return a CSV path or an explanation of why comparison was skipped."""
    if not REFERENCE.is_file():
        return None, "Отсутствует отчёт ручного прогона."
    baseline = json.loads(REFERENCE.read_text(encoding="utf-8"))
    event = baseline["event"]
    expected_schedule = (event["event_time_s"], event["transition_duration_s"], 345600)
    actual_schedule = (schedule["event_time_s"], schedule["transition_s"], schedule["end_time_s"])
    if actual_schedule != expected_schedule:
        return None, "Расписание отличается от ручного прогона."
    branches = list(dict.fromkeys(row["branch"] for row in baseline["period_summary"]))
    matched_branches = []
    for branch in branches:
        channels = catalog[catalog.branch == branch]
        units = {}
        for variable in ("PT", "QLT"):
            values = channels.loc[channels.variable == variable, "unit"]
            units[variable] = values.str.strip("() ").str.upper().tolist()
        if units == {"PT": ["PA"], "QLT": ["M3/S"]}:
            matched_branches.append(branch)
    if not matched_branches:
        return None, "Нет сопоставимых каналов давления и расхода."
    data = data.assign(time_h=data.time_s / 3600)
    for start, end in PERIODS.values():
        if not data.time_h.between(start, end, inclusive="left").any():
            return None, "В одном из периодов сравнения нет сохранённых точек."
    groups = [
        ("period_summary", ("branch", "period"), summarize_periods(data, catalog, matched_branches, PERIODS)),
        ("transition_summary", ("branch",), summarize_transition(data, catalog, matched_branches))
    ]
    enough_time = data.time_s.iloc[0] <= 47 * 3600 and data.time_s.iloc[-1] >= 56 * 3600
    if pairs and enough_time:
        volumes = summarize_interval_volumes(data, catalog.loc[pairs], VOLUME_PERIODS)
        groups.append(("interval_volumes", ("branch", "period", "start_h", "end_h"), volumes))
    rows = []
    for group, keys, frame in groups:
        automatic_records = json.loads(frame.to_json(orient="records", double_precision=15))
        automatic = {tuple(record[k] for k in keys): record for record in automatic_records}
        for row in baseline[group]:
            candidate = automatic.get(tuple(row[k] for k in keys), {})
            for metric, manual in row.items():
                if metric in keys or metric == "points" or not isinstance(manual, (int, float)):
                    continue
                calculated = candidate.get(metric)
                absolute_error, relative_error = calculate_errors(manual, calculated)
                if absolute_error is None:
                    reason = "Нет сопоставимого значения"
                else:
                    reason = "Инженерный допуск не задан"
                rows.append({
                    "group": group,
                    "branch": row["branch"],
                    "period": row.get("period"),
                    "metric": metric,
                    "manual_value": manual,
                    "automatic_value": calculated,
                    "absolute_error": absolute_error,
                    "relative_error_pct": relative_error,
                    "assessment": "NOT_ASSESSED",
                    "reason": reason
                })
    path = output / "comparison.csv"
    pd.DataFrame(rows).to_csv(path, encoding="utf-8-sig", index=False)
    return path, None

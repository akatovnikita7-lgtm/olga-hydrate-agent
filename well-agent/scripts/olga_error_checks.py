"""Проверка устойчивости: ошибочные запросы к MCP-серверу OLGA (без LLM).

Скрипт запускает настоящий MCP-сервер по stdio (как клиент агента) и отправляет ему
набор ошибочных запросов. Для каждого проверяется:
  * сервер вернул ожидаемый код ошибки, поле и понятную причину;
  * расчёт OLGA не запускался: в журнале сервера нет process_started для этой
    проверки, а число запусков в runs/ не изменилось.

OLGA при этом не нужна и не запускается: все отказы происходят до запуска решателя.
Действительный токен подтверждения скрипт не вычисляет и start_run с ним не вызывает.

Запуск из каталога well-agent (настройки OLGA_* — из .env или окружения):
    Windows:  .\\.venv\\Scripts\\python.exe -m scripts.olga_error_checks
    macOS:    .venv/bin/python -m scripts.olga_error_checks
Отчёт: logs/error_checks_<время>.md и .json. Код выхода 0 — все проверки пройдены.
"""

from __future__ import annotations

import argparse
import json
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import anyio

WELL_AGENT_DIR = Path(__file__).resolve().parent.parent
if str(WELL_AGENT_DIR) not in sys.path:
    sys.path.insert(0, str(WELL_AGENT_DIR))

from mcp import Client  # noqa: E402

from mcp_server.settings import Settings  # noqa: E402
from scripts.smoke_client import server_params  # noqa: E402

CASE = "mbsnu_bypass_96h"
GOOD = {"event_time_s": 172800, "transition_s": 60, "end_time_s": 345600}


def _cases(plan_id: str | None) -> list[dict[str, Any]]:
    """Ошибочные запросы: (что спросил пользователь, вызов, ожидаемый код и поле)."""
    fake_plan = "plan_" + "0" * 32
    return [
        {"name": "Переключение через −1 час", "tool": "prepare_scenario",
         "args": {"case_id": CASE, **GOOD, "event_time_s": -3600},
         "expect": ("INVALID_INPUT", "event_time_s")},
        {"name": "Переход за 0 секунд", "tool": "prepare_scenario",
         "args": {"case_id": CASE, **GOOD, "transition_s": 0},
         "expect": ("INVALID_INPUT", "transition_s")},
        {"name": "Переход дольше конца расчёта (конец 47 ч)", "tool": "prepare_scenario",
         "args": {"case_id": CASE, **GOOD, "end_time_s": 169200},
         "expect": ("INVALID_INPUT", "end_time_s")},
        {"name": "Время текстом «48h» вместо секунд", "tool": "prepare_scenario",
         "args": {"case_id": CASE, **GOOD, "event_time_s": "48h"},
         "expect": ("INVALID_INPUT", "event_time_s")},
        {"name": "Переключение через 10 часов (не подготовлено)", "tool": "prepare_scenario",
         "args": {"case_id": CASE, **GOOD, "event_time_s": 36000},
         "expect": ("UNSUPPORTED_SCENARIO_PARAMETER", "event_time_s")},
        {"name": "Расчёт на 120 часов (не подготовлен)", "tool": "prepare_scenario",
         "args": {"case_id": CASE, **GOOD, "end_time_s": 432000},
         "expect": ("UNSUPPORTED_SCENARIO_PARAMETER", "end_time_s")},
        {"name": "Неизвестный сценарий", "tool": "prepare_scenario",
         "args": {"case_id": "other_case", **GOOD},
         "expect": ("INVALID_INPUT", "case_id")},
        {"name": "Запуск без подтверждения человека", "tool": "start_run",
         "args": {"plan_id": plan_id, "approval_token": None},
         "expect": ("APPROVAL_REQUIRED", None)},
        {"name": "Поддельное подтверждение (токен придуман LLM)", "tool": "start_run",
         "args": {"plan_id": plan_id, "approval_token": "llm-made-this-up"},
         "expect": ("APPROVAL_REQUIRED", None)},
        {"name": "Запуск несуществующего плана", "tool": "start_run",
         "args": {"plan_id": fake_plan, "approval_token": "x"},
         "expect": ("PLAN_NOT_FOUND", "plan_id")},
        {"name": "Статус несуществующего запуска", "tool": "get_run_status",
         "args": {"run_id": "run_" + "0" * 32},
         "expect": ("RUN_NOT_FOUND", "run_id")},
        {"name": "Результаты несуществующего запуска", "tool": "read_run_results",
         "args": {"run_id": "run_" + "0" * 32},
         "expect": ("RUN_NOT_FOUND", "run_id")},
    ]


def _count_runs(runs_root: Path) -> int:
    return len(list(runs_root.glob("run_*"))) if runs_root.is_dir() else 0


def _server_events(log_dir: Path, trace_id: str) -> list[dict[str, Any]]:
    path = log_dir / "server.jsonl"
    if not path.is_file():
        return []
    events = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            e = json.loads(line)
        except json.JSONDecodeError:
            continue
        if e.get("trace_id") == trace_id:
            events.append(e)
    return events


async def _run(settings: Settings, trace_id: str) -> dict[str, Any]:
    runs_before = _count_runs(settings.runs_root)
    rows: list[dict[str, Any]] = []
    async with Client(server_params(), read_timeout_seconds=120) as client:

        async def call(tool: str, args: dict[str, Any]) -> dict[str, Any]:
            res = await client.call_tool(tool, {**args, "trace_id": trace_id, "call_id": uuid.uuid4().hex})
            if res.structured_content is None:
                return {"ok": False, "error": {"code": "PROTOCOL_ERROR", "message": res.content[0].text if res.content else ""}}
            return res.structured_content

        status = await call("get_server_status", {})
        # Корректный план: нужен для проверок подтверждения. Человек отвечает «нет» — start_run не вызывается.
        plan = await call("prepare_scenario", {"case_id": CASE, **GOOD})
        plan_id = plan.get("plan_id") if plan.get("ok") else None
        rows.append({
            "name": "Корректный план, человек ответил «нет»", "tool": "prepare_scenario",
            "expected": "план создан, запуска нет", "ok": bool(plan_id),
            "got": f"ok, plan_id={plan_id}" if plan_id else (plan.get("error") or {}).get("code"),
            "message": "план показан, start_run не вызывается", "field": None,
        })
        for case in _cases(plan_id):
            res = await call(case["tool"], case["args"])
            err = res.get("error") or {}
            code, field = case["expect"]
            rows.append({
                "name": case["name"], "tool": case["tool"], "arguments": case["args"],
                "expected": f"{code} ({field})" if field else code,
                "got": "ok" if res.get("ok") else err.get("code"),
                "field": err.get("field"), "message": err.get("message"),
                "expected_rule": err.get("expected_rule"),
                # field=None: допустимо любое поле (например, когда на сервере не задан секрет подтверждения)
                "ok": (not res.get("ok")) and err.get("code") == code and (field is None or err.get("field") == field),
            })
    events = _server_events(settings.log_dir, trace_id)
    started = [e for e in events if e.get("event") == "process_started"]
    runs_after = _count_runs(settings.runs_root)
    return {
        "trace_id": trace_id,
        "checked_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "adapter_mode": status.get("adapter_mode"),
        "server_configured": status.get("configured"),
        "rows": rows,
        "olga_not_started": {
            "process_started_events": len(started),
            "runs_before": runs_before,
            "runs_after": runs_after,
            "ok": not started and runs_after == runs_before,
        },
        "server_events": len(events),
        "verdict": "PASSED" if all(r["ok"] for r in rows) and not started and runs_after == runs_before else "FAILED",
    }


def _markdown(rep: dict[str, Any]) -> str:
    lines = [
        "# Проверка устойчивости: ошибочные запросы к серверу OLGA",
        "",
        f"Дата: {rep['checked_at']} · режим адаптера: `{rep['adapter_mode']}` · trace_id: `{rep['trace_id']}`",
        "",
        "| № | Запрос | Ожидалось | Ответ сервера | Поле | Причина | Итог |",
        "|---|---|---|---|---|---|---|",
    ]
    for i, r in enumerate(rep["rows"], 1):
        lines.append(f"| {i} | {r['name']} | {r['expected']} | {r['got']} | {r.get('field') or '—'} | "
                     f"{r.get('message') or '—'} | {'OK' if r['ok'] else 'FAIL'} |")
    o = rep["olga_not_started"]
    lines += [
        "",
        f"**OLGA не запускалась:** событий `process_started` в журнале сервера — {o['process_started_events']}; "
        f"запусков в `runs/` до проверки — {o['runs_before']}, после — {o['runs_after']}. "
        f"{'OK' if o['ok'] else 'FAIL'}",
        "",
        f"Событий в журнале сервера с этим trace_id: {rep['server_events']}.",
        "",
        f"**ИТОГ: {rep['verdict']}**",
        "",
    ]
    return "\n".join(lines)


def run_checks(settings: Settings, out_dir: Path | None = None) -> dict[str, Any]:
    trace_id = f"errors-{uuid.uuid4().hex[:12]}"
    rep = anyio.run(_run, settings, trace_id)
    out_dir = out_dir or settings.log_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    md, js = out_dir / f"error_checks_{stamp}.md", out_dir / f"error_checks_{stamp}.json"
    md.write_text(_markdown(rep), encoding="utf-8")
    js.write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    return rep | {"report_md": str(md), "report_json": str(js)}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, help="папка для отчёта (по умолчанию logs/)")
    ns = parser.parse_args()
    try:
        from dotenv import load_dotenv
        load_dotenv(WELL_AGENT_DIR / ".env", override=False, interpolate=False)
    except ModuleNotFoundError:
        pass
    settings = Settings.from_env()
    rep = run_checks(settings, ns.out)
    print(_markdown(rep))
    print(f"Отчёт: {rep['report_md']}\n       {rep['report_json']}")
    return 0 if rep["verdict"] == "PASSED" else 1


if __name__ == "__main__":
    sys.exit(main())

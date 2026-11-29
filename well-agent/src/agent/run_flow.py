"""Продолжить проверенный запрос через штатный MCP-адаптер OLGA."""

import asyncio
import json
import sys
from collections.abc import Callable
from time import monotonic
from uuid import uuid4

from anyio import fail_after

from mcp_server.approval import make_approval_token

from .config import load_approval_secret
from .journal import Journal
from .schemas import ValidatedRequest
from .tools import McpGatewayError, McpToolSession


async def run_plan(
    session: McpToolSession, request: ValidatedRequest, journal: Journal,
    ask: Callable[[str], str], show: Callable[[str], None],
    poll_interval: float, timeout: float,
) -> str:
    async def call(name, **arguments):
        arguments.update(trace_id=journal.trace_id, call_id=uuid4().hex)
        with journal.call("mcp", name, arguments) as response:
            payload = await session.call_tool(name, arguments, check_schema=True)
            response["result"] = payload
            if payload.get("trace_id") != journal.trace_id:
                raise McpGatewayError("TRACE_MISMATCH", "Ответ относится к другому запросу.")
        return payload

    schedule = request.schedule
    expected = schedule.model_dump()
    plan = await call("prepare_scenario", case_id=request.case_id, **expected)
    normalized = plan.get("normalized_parameters")
    if (plan.get("case_id") != request.case_id
            or plan.get("model_fingerprint") != request.model_fingerprint
            or not isinstance(normalized, dict)
            or any(normalized.get(name) != seconds for name, seconds in expected.items())):
        raise McpGatewayError("PLAN_MISMATCH", "План отличается от проверенного запроса.")
    journal.plan_id = plan["plan_id"]
    show(f"Режим: {plan['adapter_mode'].upper()}. План {journal.plan_id}")
    if plan["adapter_mode"] == "fake":
        show("СИНТЕТИЧЕСКИЙ ТЕСТ: используется тестовый решатель.")
    show(f"Модель {plan['model_id']}, отпечаток {request.model_fingerprint}")
    show(f"Переключение: {schedule.event_time_s / 3600:g} ч, переход: {schedule.transition_s:g} с, "
         f"конец: {schedule.end_time_s / 3600:g} ч.")
    for action in plan["actions"]:
        show(action)
    if not plan.get("ready_to_run"):
        raise McpGatewayError("NOT_CONFIGURED", ", ".join(plan["server_configuration_problems"]))

    journal.write("needs_approval", plan=plan)
    try:
        approved = ask("Запустить этот план? [да/нет] ").strip().casefold() in {"да", "yes"}
    except (EOFError, KeyboardInterrupt):
        approved = False
    journal.write("approval_decision", approved=approved, model_fingerprint=request.model_fingerprint)
    if not approved:
        show("Запуск отклонён.")
        return "refused"

    secret = load_approval_secret()
    if not secret:
        raise McpGatewayError("NOT_CONFIGURED", "Не задан OLGA_APPROVAL_SECRET.")
    journal.secrets.add(secret)
    token = make_approval_token(secret, journal.plan_id, request.model_fingerprint, journal.trace_id)
    journal.secrets.add(token)
    state = await call("start_run", plan_id=journal.plan_id, approval_token=token)
    run_id = state.get("run_id")
    if not isinstance(run_id, str) or not run_id:
        raise McpGatewayError("INVALID_RESPONSE", "Сервер не вернул run_id.")
    journal.run_id = run_id
    started = monotonic()
    deadline = started + timeout
    while True:
        if state.get("run_id") != run_id:
            raise McpGatewayError("RUN_MISMATCH", "Получен статус другого запуска.")
        status = state.get("state")
        show(f"{run_id}: {status}, ожидание {monotonic() - started:.0f} с")
        journal.write("run_status", status=status, error=state.get("error"))
        if status == "SUCCEEDED":
            break
        if status in ("FAILED", "CANCELLED"):
            show(json.dumps(state.get("error"), ensure_ascii=False))
            return status.lower()
        if status not in ("QUEUED", "RUNNING"):
            raise McpGatewayError("INVALID_STATE", f"Неизвестный статус запуска: {status}")
        try:
            with fail_after(max(0.0, deadline - monotonic())):
                await asyncio.sleep(poll_interval)
                state = await call("get_run_status", run_id=run_id)
        except TimeoutError:
            journal.write("wait_timeout", last_status=status)
            show(f"Истёк срок ожидания. run_id={run_id}, последний статус {status}.")
            if sys.platform == "win32":
                show("Закрытие stdio на Windows может остановить решатель. Проверьте состояние по run_id.")
            return "timeout"

    result = await call("read_run_results", run_id=run_id)
    if result.get("run_id") != run_id or result.get("run", {}).get("case_id") != request.case_id:
        raise McpGatewayError("RESULT_MISMATCH", "Получены результаты другого запуска.")
    output = journal.path.with_suffix(".results.json")
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
    show(f"Расчёт завершён. Результаты: {output.resolve()}")
    show("Инженерная оценка: " + json.dumps(result.get("assessment"), ensure_ascii=False))
    for artifact in result.get("artifacts", []):
        show(f"{artifact.get('kind')}: {artifact.get('path')}")
    journal.write("results_read", statuses=result.get("statuses"), artifacts=result.get("artifacts"))
    return "ok"

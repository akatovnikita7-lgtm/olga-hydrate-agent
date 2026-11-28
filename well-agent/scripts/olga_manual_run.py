"""Ручной запуск OLGA ВНЕ MCP и вне LLM (руководство, стр. 11, шаг 3).

Скрипт берёт те же настройки, что и MCP-сервер (``OLGA_*`` из окружения или
``well-agent/.env``), копирует комплект модели в новую папку
``runs/manual_<время>/model``, запускает launcher OLGA из настроек и записывает
отчёт: исполняемый файл, аргументы, рабочий каталог, время, код возврата, какие
файлы появились и завершился ли расчёт нормально.

Оригинал модели не изменяется. Подтверждение запрашивается в консоли.

Запуск из каталога well-agent:
    Windows:  .\\.venv\\Scripts\\python.exe -m scripts.olga_manual_run
    macOS:    .venv/bin/python -m scripts.olga_manual_run

Ключи:
    --yes        не спрашивать подтверждение (для автоматических проверок)
    --timeout S  сколько ждать решатель, с (по умолчанию OLGA_RUN_TIMEOUT_S);
                 при превышении процесс НЕ завершается, скрипт выводит pid
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

WELL_AGENT_DIR = Path(__file__).resolve().parent.parent
if str(WELL_AGENT_DIR) not in sys.path:
    sys.path.insert(0, str(WELL_AGENT_DIR))

from mcp_server import case_kit, launcher  # noqa: E402
from mcp_server.errors import ToolFailure  # noqa: E402
from mcp_server.settings import Settings  # noqa: E402

CASE_ID = "mbsnu_bypass_96h"


def _utc(epoch: float) -> str:
    return datetime.fromtimestamp(epoch, timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _load_env() -> None:
    try:
        from dotenv import load_dotenv
    except ModuleNotFoundError:
        return
    load_dotenv(WELL_AGENT_DIR / ".env", override=False, interpolate=False)


def _out_facts(out_path: Path) -> dict[str, str | None]:
    if not out_path.is_file():
        return {"olga_version": None, "olga_arguments": None, "case_name": None}
    text = out_path.read_text(encoding="utf-8", errors="replace")

    def grab(label: str) -> str | None:
        m = re.search(rf"{label}\s*:\s*(.*)", text)
        return m.group(1).strip() if m else None

    return {"olga_version": grab("VERSION"), "olga_arguments": grab("ARGUMENTS"), "case_name": grab("CASE NAME")}


def run(settings: Settings, assume_yes: bool, timeout_s: float, ask=input) -> dict:
    problems = [p for p in settings.problems() if "APPROVAL_SECRET" not in p]
    if problems:
        raise SystemExit("Настройки не готовы:\n  - " + "\n  - ".join(problems))
    manifest = case_kit.load_manifest(settings.cases_dir, CASE_ID, settings.allowed_case_ids)
    kit_dir = settings.case_kit_dir
    assert kit_dir is not None
    hashes = case_kit.kit_hashes(kit_dir, manifest)
    fingerprint = case_kit.fingerprint(hashes)
    case_kit.read_schedule(kit_dir / manifest["input_file"], manifest)

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    run_dir = settings.runs_root / f"manual_{stamp}"
    model_dir = run_dir / "model"
    print(f"Режим адаптера: {settings.adapter_mode.upper()}")
    print(f"Отпечаток модели: {fingerprint}")
    print(f"Launcher: {settings.launcher}")
    print(f"Аргументы (шаблон): {list(settings.launcher_args)}")
    print(f"Папка запуска: {run_dir}")
    if not assume_yes:
        answer = ask("Запустить OLGA вне MCP для копии модели? Введите 'да': ")  # подтверждение человеком перед ручным запуском решателя
        if answer.strip().lower() not in {"да", "yes", "y"}:
            print("Запуск отменён.")
            return {"status": "cancelled"}

    run_dir.mkdir(parents=True, exist_ok=False)
    copy_hashes = case_kit.copy_kit(kit_dir, model_dir, manifest)
    if case_kit.fingerprint(copy_hashes) != fingerprint:
        raise SystemExit("Копия комплекта не совпала с оригиналом по хешам.")
    case_kit.read_schedule(model_dir / manifest["input_file"], manifest)
    argv = launcher.build_argv(settings, model_dir, run_dir, manifest["input_file"])

    before = {p.name for p in model_dir.iterdir()}
    started = time.time()
    with (run_dir / "launcher_stdout.log").open("wb") as out, (run_dir / "launcher_stderr.log").open("wb") as err:
        proc = subprocess.Popen(  # noqa: S603 - argv из настроек, shell=False
            argv, cwd=str(model_dir), stdout=out, stderr=err, stdin=subprocess.DEVNULL, shell=False
        )
        print(f"Запущен процесс pid={proc.pid}. Ожидание окончания (до {timeout_s:.0f} с)...")
        try:
            exit_code: int | None = proc.wait(timeout=timeout_s)
        except subprocess.TimeoutExpired:
            exit_code = None
    finished = time.time()

    outputs = launcher.evaluate_outputs(model_dir, manifest, started)
    created = sorted(p.name for p in model_dir.iterdir() if p.name not in before)
    complete = outputs["normal_stop"] and outputs["trend_complete"] and outputs["outputs_fresh"]
    if exit_code is None:
        verdict = "TIMEOUT"
    elif exit_code == 0 and complete:
        verdict = "SUCCEEDED"
    else:
        verdict = "FAILED"
    report = {
        "status": verdict,
        "adapter_mode": settings.adapter_mode,
        "model_fingerprint": fingerprint,
        "executable": str(settings.launcher),
        "argv": argv,
        "cwd": str(model_dir),
        "started_at": _utc(started),
        "finished_at": _utc(finished),
        "duration_s": round(finished - started, 1),
        "exit_code": exit_code,
        "pid": proc.pid,
        "files_created": created,
        "outputs_check": outputs,
        **_out_facts(model_dir / manifest["expected_outputs"]["out"]),
    }
    if verdict == "FAILED":
        report["solver_log_tail"] = launcher.diagnostics_text(model_dir, run_dir, manifest)[-1500:]
    if verdict == "TIMEOUT":
        report["instruction"] = (
            f"Решатель ещё работает (pid {proc.pid}). Скрипт его не останавливает. "
            "Проверьте папку запуска позже или остановите процесс вручную."
        )
    (run_dir / "manual_run_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report | {"report_path": str(run_dir / "manual_run_report.json")}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--yes", action="store_true")
    parser.add_argument("--timeout", type=float, default=None)
    ns = parser.parse_args()
    _load_env()
    settings = Settings.from_env()
    try:
        report = run(settings, ns.yes, ns.timeout or settings.run_timeout_s)
    except ToolFailure as failure:
        print(json.dumps(failure.to_dict(), ensure_ascii=False, indent=2))
        return 1
    print(json.dumps({k: v for k, v in report.items() if k != "solver_log_tail"}, ensure_ascii=False, indent=2))
    if report.get("solver_log_tail"):
        print("\n--- хвост журнала решателя ---\n" + report["solver_log_tail"])
    return 0 if report["status"] in ("SUCCEEDED", "cancelled") else 1


if __name__ == "__main__":
    sys.exit(main())

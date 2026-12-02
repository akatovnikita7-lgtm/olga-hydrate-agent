"""Скрипты участника 2: ручной запуск вне MCP и проверка готового прогона (на fake_olga)."""

from __future__ import annotations

import json
from pathlib import Path

from mcp_server.settings import Settings
from scripts import olga_manual_run, verify_run

from .conftest import WELL_AGENT, prepare, token_for, wait_terminal


def test_manual_run_succeeds_on_copy_and_writes_report(make_service, kit: Path) -> None:
    settings = make_service().settings
    original = (kit / "case1_obhod.genkey").read_bytes()
    report = olga_manual_run.run(settings, assume_yes=True, timeout_s=60)
    assert report["status"] == "SUCCEEDED"
    assert report["exit_code"] == 0
    assert report["adapter_mode"] == "fake"
    assert set(report["files_created"]) >= {"case1_obhod.out", "case1_obhod.tpl"}
    assert Path(report["report_path"]).is_file()
    assert Path(report["cwd"]).parent.name.startswith("manual_")
    assert (kit / "case1_obhod.genkey").read_bytes() == original
    assert not (kit / "case1_obhod.out").exists()


def test_manual_run_cancel_creates_nothing(make_service) -> None:
    settings = make_service().settings
    report = olga_manual_run.run(settings, assume_yes=False, timeout_s=60, ask=lambda _prompt: "нет")
    assert report == {"status": "cancelled"}
    assert not settings.runs_root.exists() or not any(settings.runs_root.glob("manual_*"))


def test_manual_run_reports_failure(make_service) -> None:
    settings = make_service("fail").settings
    report = olga_manual_run.run(settings, assume_yes=True, timeout_s=60)
    assert report["status"] == "FAILED" and report["exit_code"] == 1
    assert "solver_log_tail" in report


def test_verify_run_flags_fake_run(make_service) -> None:
    svc = make_service()
    plan = prepare(svc)
    run = svc.start_run(plan["plan_id"], token_for(plan), "trace-1")
    wait_terminal(svc, run["run_id"])
    report = verify_run.verify(svc.registry.run_dir(run["run_id"]))
    by_name = {c["check"]: c["ok"] for c in report["checks"]}
    assert by_name["состояние SUCCEEDED"] and by_name["код возврата 0"] and by_name["тренд до ENDTIME"]
    assert by_name["входные файлы копии не изменены"]
    assert not by_name["режим адаптера real"]  # тестовый прогон не выдаётся за реальный
    assert not by_name["версия OLGA"]
    assert report["verdict"] == "FAILED"


def test_compare_tpl_detects_difference(make_service, tmp_path: Path) -> None:
    svc = make_service()
    plan = prepare(svc)
    run = svc.start_run(plan["plan_id"], token_for(plan), "trace-1")
    wait_terminal(svc, run["run_id"])
    tpl = svc.registry.run_dir(run["run_id"]) / "model" / "case1_obhod.tpl"
    assert verify_run.compare_tpl(tpl, tpl)["ok"] is True
    changed = tmp_path / "changed.tpl"
    lines = tpl.read_text(encoding="utf-8").splitlines()
    lines[-1] = lines[-1].replace("1.000000e+01", "1.100000e+01", 1)
    changed.write_text("\n".join(lines) + "\n", encoding="utf-8")
    result = verify_run.compare_tpl(tpl, changed)
    assert result["ok"] is False and result["max_abs_diff"] > 0


def test_example_config_is_valid_settings(tmp_path: Path) -> None:
    cfg = WELL_AGENT / "mcp_server" / "olga_server.example.json"
    data = json.loads(cfg.read_text(encoding="utf-8"))
    assert data["launcher"].endswith("OlgaExecutables/OLGA-2021.2.0.exe")
    assert data["launcher_args"] == ["{input}"]
    assert "approval_secret" not in data
    settings = Settings.from_env({"OLGA_SERVER_CONFIG": str(cfg)})
    assert settings.adapter_mode == "real"
    assert settings.launcher_args == ("{input}",)

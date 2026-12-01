"""Скрипт проверки устойчивости: все ошибочные запросы отклоняются, OLGA не запускается."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from mcp_server.settings import Settings
from scripts import olga_error_checks

from .conftest import FAKE_OLGA


@pytest.mark.parametrize("secret", ["error-secret", ""])
def test_all_wrong_requests_refused_without_launch(kit: Path, tmp_path: Path, monkeypatch, secret: str) -> None:
    env = {
        "OLGA_ADAPTER_MODE": "fake",
        "OLGA_CASE_KIT_DIR": str(kit),
        "OLGA_LAUNCHER": sys.executable,
        "OLGA_LAUNCHER_ARGS": json.dumps([str(FAKE_OLGA), "{input}"]),
        "OLGA_RUNS_ROOT": str(tmp_path / "runs"),
        "OLGA_LOG_DIR": str(tmp_path / "logs"),
        "OLGA_APPROVAL_SECRET": secret,
    }
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    rep = olga_error_checks.run_checks(Settings.from_env(), tmp_path / "out")
    assert rep["verdict"] == "PASSED", [r for r in rep["rows"] if not r["ok"]]
    assert len(rep["rows"]) == 13
    assert rep["olga_not_started"] == {"process_started_events": 0, "runs_before": 0, "runs_after": 0, "ok": True}
    assert Path(rep["report_md"]).read_text(encoding="utf-8").count("| OK |") == 13

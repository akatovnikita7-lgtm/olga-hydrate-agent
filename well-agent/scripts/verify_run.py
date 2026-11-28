"""Проверка завершённого запуска OLGA по файлам (без OLGA, без MCP, без LLM).

Что проверяется для папки ``runs/run_<id>``:
  * ``run.json``: состояние SUCCEEDED, режим real, код возврата 0;
  * ``.out``: маркер нормальной остановки, версия OLGA, расчёт шёл в папке этого запуска;
  * ``.tpl``: тренд доходит до ENDTIME;
  * входные файлы копии не изменены: отпечаток совпадает с ``run.json``;
  * по желанию: отпечаток оригинала модели (``--kit``) и совпадение тренда
    с эталонным ручным расчётом (``--reference-tpl``).

Запуск из каталога well-agent:
    .venv/bin/python -m scripts.verify_run runs/run_<id> --reference-tpl путь/к/ручному.tpl
    .venv/bin/python -m scripts.verify_run --latest
Код выхода 0 — все обязательные проверки пройдены.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

WELL_AGENT_DIR = Path(__file__).resolve().parent.parent
if str(WELL_AGENT_DIR) not in sys.path:
    sys.path.insert(0, str(WELL_AGENT_DIR))

from mcp_server import case_kit, launcher  # noqa: E402

MANIFEST = WELL_AGENT_DIR / "mcp_server" / "cases" / "mbsnu_bypass_96h.json"


def read_tpl(path: Path):
    """Каталог переменных и массив значений (время + переменные) из .tpl."""
    import numpy as np

    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    idx = next(i for i, line in enumerate(lines) if line.strip() == "CATALOG")
    count = int(lines[idx + 1])
    catalog = [line.strip() for line in lines[idx + 2 : idx + 2 + count]]
    start = next(i for i in range(idx + 2 + count, len(lines)) if lines[i].startswith("TIME SERIES")) + 1
    data = np.array([[float(x) for x in line.split()] for line in lines[start:] if line.strip()])
    return catalog, data


def compare_tpl(run_tpl: Path, reference_tpl: Path) -> dict[str, Any]:
    import numpy as np

    cat_a, a = read_tpl(run_tpl)
    cat_b, b = read_tpl(reference_tpl)
    result: dict[str, Any] = {
        "reference": str(reference_tpl),
        "catalog_equal": cat_a == cat_b,
        "shape_run": list(a.shape),
        "shape_reference": list(b.shape),
    }
    if cat_a == cat_b and a.shape == b.shape:
        diff = np.abs(a - b)
        result["time_equal"] = bool(np.allclose(a[:, 0], b[:, 0]))
        result["max_abs_diff"] = float(diff.max())
        result["share_identical_pct"] = round(float((diff == 0).mean() * 100), 4)
        result["ok"] = result["time_equal"] and result["max_abs_diff"] == 0.0
    else:
        result["ok"] = False
    return result


def verify(run_dir: Path, reference_tpl: Path | None = None, kit_dir: Path | None = None) -> dict[str, Any]:
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    run_dir = run_dir.resolve()
    model_dir = run_dir / "model"
    checks: list[dict[str, Any]] = []

    def check(name: str, ok: bool, detail: Any = None, required: bool = True) -> None:
        checks.append({"check": name, "ok": bool(ok), "detail": detail, "required": required})

    run_json = run_dir / "run.json"
    run: dict[str, Any] = json.loads(run_json.read_text(encoding="utf-8")) if run_json.is_file() else {}
    run_id = run.get("run_id") or run_dir.name
    check("run.json найден", bool(run), str(run_json))
    check("состояние SUCCEEDED", run.get("state") == "SUCCEEDED", run.get("state"))
    check("режим адаптера real", run.get("adapter_mode") == "real", run.get("adapter_mode"))
    check("код возврата 0", run.get("exit_code") == 0, run.get("exit_code"))

    out_path = model_dir / manifest["expected_outputs"]["out"]
    out_text = out_path.read_text(encoding="utf-8", errors="replace") if out_path.is_file() else ""
    check("NORMAL STOP в .out", manifest["normal_stop_marker"] in out_text, out_path.name)
    version = next((ln.split(":", 1)[1].strip() for ln in out_text.splitlines() if ln.strip().startswith("VERSION")), None)
    check("версия OLGA", bool(version) and version.startswith("OLGA"), version)
    case_line = next((ln.split(":", 1)[1].strip() for ln in out_text.splitlines() if ln.strip().startswith("CASE NAME")), "")
    check("расчёт шёл в копии этого запуска", run_id in case_line, case_line)

    tpl_path = model_dir / manifest["expected_outputs"]["trend"]
    last = launcher.tpl_last_time(tpl_path)
    end = float(manifest["schedule"]["end_time_s"])
    check("тренд до ENDTIME", last is not None and last >= end - 20, last)

    try:
        copy_fp = case_kit.fingerprint({n: case_kit.sha256_file(model_dir / n) for n in manifest["kit_files"]})
    except FileNotFoundError as exc:
        copy_fp = f"нет файла: {exc.filename}"
    check("входные файлы копии не изменены", copy_fp == run.get("model_fingerprint"), copy_fp)

    if kit_dir is not None:
        kit_fp = case_kit.fingerprint(case_kit.kit_hashes(kit_dir, manifest))
        check("оригинал модели совпадает с отпечатком запуска", kit_fp == run.get("model_fingerprint"), kit_fp)

    comparison = None
    if reference_tpl is not None:
        comparison = compare_tpl(tpl_path, reference_tpl)
        check("тренд совпадает с эталонным расчётом", comparison["ok"],
              {k: comparison.get(k) for k in ("max_abs_diff", "share_identical_pct", "shape_run")})

    required_ok = all(c["ok"] for c in checks if c["required"])
    return {
        "run_id": run_id,
        "plan_id": run.get("plan_id"),
        "trace_id": run.get("trace_id"),
        "model_fingerprint": run.get("model_fingerprint"),
        "started_at": run.get("started_at"),
        "finished_at": run.get("finished_at"),
        "olga_version": version,
        "verdict": "PASSED" if required_ok else "FAILED",
        "checks": checks,
        "comparison": comparison,
    }


def latest_run(runs_root: Path) -> Path:
    candidates = sorted(runs_root.glob("run_*/run.json"), key=lambda p: p.stat().st_mtime)
    if not candidates:
        raise SystemExit(f"В {runs_root} нет запусков run_*")
    return candidates[-1].parent


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("run_dir", nargs="?", type=Path)
    parser.add_argument("--latest", action="store_true", help="взять последний запуск из runs/")
    parser.add_argument("--runs-root", type=Path, default=WELL_AGENT_DIR / "runs")
    parser.add_argument("--reference-tpl", type=Path)
    parser.add_argument("--kit", type=Path, help="папка оригинального комплекта модели")
    parser.add_argument("--json", type=Path, help="сохранить отчёт в файл")
    ns = parser.parse_args()
    if ns.run_dir is None and not ns.latest:
        parser.error("укажите папку запуска или --latest")
    run_dir = latest_run(ns.runs_root) if ns.latest else ns.run_dir
    report = verify(run_dir, ns.reference_tpl, ns.kit)
    for c in report["checks"]:
        mark = "OK  " if c["ok"] else ("FAIL" if c["required"] else "WARN")
        print(f"[{mark}] {c['check']}: {c['detail']}")
    print(f"\nИТОГ: {report['verdict']}  run_id={report['run_id']}  olga={report['olga_version']}")
    if ns.json:
        ns.json.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Отчёт: {ns.json}")
    return 0 if report["verdict"] == "PASSED" else 1


if __name__ == "__main__":
    sys.exit(main())

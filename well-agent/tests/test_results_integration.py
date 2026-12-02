import json
from pathlib import Path
import pytest
from src.results import analyze_run


def test_sparse_export_warns_and_preserves_signed_flow(tmp_path):
    tpl = tmp_path/'case1_obhod.tpl'
    tpl.write_text("\n".join([
        "'TEST'", 'CATALOG', '1',
        "GT 'BOUNDARY:' 'BRANCH:' 'PUMP TUBE - COPY' 'PIPE:' 'PIPE-1' 'NR:' '2' '(KG/S)' 'Total mass flow'",
        "TIME SERIES '(S)'", '0 -9.989051', '345600 0', '']))
    manifest = json.loads(Path('mcp_server/cases/mbsnu_bypass_96h.json').read_text())
    result = analyze_run(tmp_path, manifest, {})
    initial = next(m for m in result['metrics'] if m['name']=='initial')
    assert initial['value'] == -9.989051
    assert result['assessment']['status']=='NOT_ASSESSED'
    assert result['assessment']['transition_points']==0
    assert any('трёх' in w for w in result['assessment']['warnings'])
    assert (tmp_path/'analysis/channels.csv').exists()


def test_bad_numeric_output_is_rejected(tmp_path):
    tpl = tmp_path/'case1_obhod.tpl'
    tpl.write_text("\n".join([
        "'TEST'", 'CATALOG', '1',
        "GT 'BOUNDARY:' 'BRANCH:' 'BYPASS' 'PIPE:' 'PIPE-1' 'NR:' '2' '(KG/S)' 'flow'",
        "TIME SERIES '(S)'", '0 1', '345600 nan', '']))
    manifest = json.loads(Path('mcp_server/cases/mbsnu_bypass_96h.json').read_text())
    with pytest.raises(ValueError):
        analyze_run(tmp_path, manifest, {})


def test_incomplete_simulation_is_rejected(tmp_path):
    tpl = tmp_path / "case1_obhod.tpl"
    tpl.write_text("\n".join([
        "'TEST'",
        "CATALOG",
        "1",
        "GT 'BOUNDARY:' 'BRANCH:' 'PUMP TUBE - COPY' 'PIPE:' 'PIPE-1' 'NR:' '2' '(KG/S)' 'Total mass flow'",
        "TIME SERIES '(S)'",
        "0 -10",
        "172800 -10",
        "200000 0",
        ""
    ]))
    manifest = json.loads(
        Path(
            "mcp_server/cases/mbsnu_bypass_96h.json"
        ).read_text()
    )

    with pytest.raises(
        ValueError,
        match="Incomplete simulation period"
    ):
        analyze_run(tmp_path, manifest, {})


def test_wrong_channel_unit_is_not_accepted(tmp_path):
    tpl = tmp_path / "case1_obhod.tpl"
    tpl.write_text("\n".join([
        "'TEST'",
        "CATALOG",
        "1",
        "GT 'BOUNDARY:' 'BRANCH:' 'PUMP TUBE - COPY' 'PIPE:' 'PIPE-1' 'NR:' '2' '(PA)' 'Total mass flow'",
        "TIME SERIES '(S)'",
        "0 -10",
        "172800 -10",
        "172830 -5",
        "172860 0",
        "345600 0",
        ""
    ]))

    manifest = json.loads(
        Path(
            "mcp_server/cases/mbsnu_bypass_96h.json"
        ).read_text()
    )

    result = analyze_run(tmp_path, manifest, {})

    warnings = result["assessment"]["warnings"]

    assert any(
        "единица" in warning
        for warning in warnings
    )

    assert not any(
        metric["location_id"].startswith("GT__")
        for metric in result["metrics"]
    )


def test_result_files_and_assessment(tmp_path):
    tpl = tmp_path / "case1_obhod.tpl"

    tpl.write_text("\n".join([
        "'TEST'",
        "CATALOG",
        "1",
        "GT 'BOUNDARY:' 'BRANCH:' 'PUMP TUBE - COPY' 'PIPE:' 'PIPE-1' 'NR:' '2' '(KG/S)' 'Total mass flow'",
        "TIME SERIES '(S)'",
        "0 -10",
        "172800 -10",
        "172830 -5",
        "172860 0",
        "345600 0",
        ""
    ]))

    manifest = json.loads(
        Path(
            "mcp_server/cases/mbsnu_bypass_96h.json"
        ).read_text()
    )

    result = analyze_run(tmp_path, manifest, {})

    output = tmp_path / "analysis"

    assert (output / "series.csv").exists()
    assert (output / "channels.csv").exists()
    assert (output / "overview.png").exists()
    assert (output / "transition.png").exists()
    assert (output / "summary.json").exists()

    assert result["assessment"]["status"] == "NOT_ASSESSED"
    assert result["assessment"]["transition_points"] == 3

    summary = json.loads(
        (output / "summary.json").read_text(
            encoding="utf-8"
        )
    )

    assert summary["assessment"]["status"] == "NOT_ASSESSED"

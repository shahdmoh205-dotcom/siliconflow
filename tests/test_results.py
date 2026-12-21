"""Results-consistency tests: stored metrics must agree with the stored raw tool reports, and flow invariants must hold."""
import gzip
import json
from pathlib import Path

import pytest

from siliconflow import parse, study

ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / "results/runs"
metrics = sorted(RUNS.glob("*/metrics.json"))
pytestmark = pytest.mark.skipif(not metrics, reason="no committed runs")


def load(p):
    return json.loads(p.read_text())


@pytest.mark.parametrize("p", metrics, ids=lambda p: p.parent.name)
def test_checks_consistent_with_numbers(p):
    m = load(p)
    t = m["timing"]
    assert m["checks"]["setup_met"] == (t["setup_worst_slack_ns"] >= 0)
    assert m["checks"]["hold_met"] == (t["hold_worst_slack_ns"] >= 0)
    assert m["checks"]["timing_closed"] == (m["checks"]["setup_met"] and m["checks"]["hold_met"])
    assert t["setup_tns_ns"] <= 0 and t["hold_tns_ns"] <= 0
    assert 0 < m["area"]["utilization_pct"] <= 100


@pytest.mark.parametrize("p", metrics, ids=lambda p: p.parent.name)
def test_synth_stat_matches_metrics(p):
    m = load(p)
    s = parse.parse_synth_stat((p.parent / "synth_stat.rpt").read_text())
    assert abs(s["synth_area_um2"] - m["synth"]["synth_area_um2"]) < 0.5


@pytest.mark.parametrize("p", metrics, ids=lambda p: p.parent.name)
def test_pd_log_reparse_matches(p):
    log = p.parent / "pd.log.gz"
    if not log.exists():
        pytest.skip("log not committed")
    txt = gzip.open(log, "rt", errors="replace").read()
    snaps = parse.parse_snaps(txt)
    m = load(p)
    assert snaps["final"]["wns_setup"] == pytest.approx(m["timing"]["setup_worst_slack_ns"], abs=1e-6)
    assert snaps["final"]["wns_hold"] == pytest.approx(m["timing"]["hold_worst_slack_ns"], abs=1e-6)


def test_table_and_pareto():
    df = study.load_table(RUNS)
    assert len(df) == len(metrics)
    assert df.name.is_unique
    pf = study.pareto_front(df[df.closed], "target_mhz", "design_area_um2", x_min=False, y_min=True)
    assert len(pf) >= 1


def test_summary_references_existing_runs():
    s = json.loads((ROOT / "results/summary.json").read_text())
    names = {p.parent.name for p in metrics}
    assert s["baseline"] in names and s["optimized"] in names
    assert (ROOT / "results/verification.json").exists()


def test_optimized_closes_faster_than_baseline():
    s = json.loads((ROOT / "results/summary.json").read_text())
    b, o = load(RUNS / s["baseline"] / "metrics.json"), load(RUNS / s["optimized"] / "metrics.json")
    assert b["checks"]["timing_closed"] and o["checks"]["timing_closed"]
    assert o["config"]["clk_period"] < b["config"]["clk_period"]


def test_dashboard_smoke():
    st_testing = pytest.importorskip("streamlit.testing.v1")
    at = st_testing.AppTest.from_file(str(ROOT / "streamlit_app.py"), default_timeout=90).run()
    assert not at.exception
    assert len(at.tabs) == 8

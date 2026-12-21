"""RTL verification: self-checking testbenches run under Icarus Verilog (policy, mode, FIFO flavour, depth, seeds)."""
import shutil
from pathlib import Path

import pytest

from siliconflow.config import sim_tool
from siliconflow.rtlsim import run_fifo_tb, run_tb

try:
    sim_tool("iverilog")
    HAVE_IVERILOG = True
except RuntimeError:
    HAVE_IVERILOG = False

pytestmark = pytest.mark.skipif(not HAVE_IVERILOG, reason="iverilog not installed")


@pytest.mark.parametrize("reg_flags", [0, 1])
@pytest.mark.parametrize("mode", [0, 1, 2])
@pytest.mark.parametrize("policy", [0, 1, 2])
def test_scheduler_random_saturation_backpressure(policy, mode, reg_flags):
    r = run_tb(policy=policy, mode=mode, reg_flags=reg_flags, ncyc=10000)
    assert r["passed"], r.get("log", r)
    assert r["errors"] == 0 and r["beats_out"] == r["beats_in"] > 100


@pytest.mark.parametrize("policy", [0, 1, 2])
def test_light_load_exercises_empty_fifos(policy):
    r = run_tb(policy=policy, mode=0, load=10, ncyc=15000)
    assert r["passed"], r.get("log", r)


@pytest.mark.parametrize("seed", [2, 3, 4])
def test_other_seeds(seed):
    assert run_tb(policy=0, mode=0, seed=seed, ncyc=8000)["passed"]
    assert run_tb(policy=2, mode=2, seed=seed, ncyc=8000)["passed"]


@pytest.mark.parametrize("depth", [2, 4, 16])
def test_other_depths(depth):
    assert run_tb(policy=0, mode=0, depth=depth, ncyc=8000)["passed"]
    assert run_tb(policy=0, mode=2, depth=depth, ncyc=8000, reg_flags=1)["passed"]


def test_eight_ports():
    for p in (0, 1):
        r = run_tb(policy=p, mode=1, n=8, ncyc=8000)
        assert r["passed"], r.get("log", r)


@pytest.mark.parametrize("reg_flags", [0, 1])
@pytest.mark.parametrize("depth", [2, 4, 8, 16])
def test_fifo_unit(depth, reg_flags):
    r = run_fifo_tb(depth=depth, reg_flags=reg_flags, ncyc=20000)
    assert r["passed"], r.get("log", r)


def test_round_robin_is_fair():
    r = run_tb(policy=0, mode=1, ncyc=12000)
    p = r["packets_per_port"]
    assert max(p) - min(p) <= 2, p


def test_strict_priority_starves_low_ports():
    p = run_tb(policy=1, mode=1, ncyc=12000)["packets_per_port"]
    assert p[0] > 0 and p[1:] == [0, 0, 0]


def test_wrr_shares_follow_weights():
    p = run_tb(policy=2, mode=1, ncyc=20000)["packets_per_port"]      # weights 4:3:2:1
    tot = sum(p)
    for pk, w in zip(p, (4, 3, 2, 1)):
        assert abs(pk - tot * w / 10) <= 6, p


def test_saturated_throughput_is_one_beat_per_cycle():
    r = run_tb(policy=0, mode=1, ncyc=10000)
    assert 0.99 < r["beats_out"] / 10000 < 1.01          # beats delivered per cycle of the saturated window


def test_unmutated_rtl_is_verilator_lint_clean():
    import subprocess
    try:
        v = sim_tool("verilator")
    except RuntimeError:
        pytest.skip("verilator not installed")
    root = Path(__file__).resolve().parent.parent
    r = subprocess.run([v, "--lint-only", "-Wall", "-Wno-DECLFILENAME", "-Wno-UNUSEDPARAM", "--top-module", "sf_sched", *map(str, sorted((root / "rtl").glob("*.sv")))],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert "%Warning" not in r.stderr, r.stderr

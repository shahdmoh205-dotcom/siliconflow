"""Automated PPA exploration: staged sweeps over clock period, utilisation, synthesis and physical knobs.

Every point is a real RTL-to-routed-layout run (flow.run_config); results are cached by configuration hash so the
whole study is resumable and reproducible.  Stages:

  1. clock   : coarse period sweep, then bisection around the first failing period -> closure limit
  2. util    : core utilisation (and matching placement density) sweep at a fixed, achievable period
  3. synth   : ABC mode x mux techmap at that period
  4. phys    : placement / CTS / router-aware knobs (one factor at a time around the best config)
  5. arch    : arbitration policy and FIFO depth (architecture trade-offs, same constraints)

A configuration is *closed* when post-route setup and hold slack are >= 0 (OpenRCX parasitics), the detailed router
reports 0 violations and global routing has no overflow.
"""
from __future__ import annotations

import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .config import RUNS_DIR, RunConfig
from .flow import run_config

WORKERS = 2


def closed(m: dict) -> bool:
    c = m["checks"]
    return bool(c["timing_closed"] and c["drc_clean"] and c["no_gr_overflow"])


def run_many(cfgs: list[RunConfig], workers: int = WORKERS) -> list[dict]:
    def one(c):
        try:
            return run_config(c)
        except Exception as e:  # keep the sweep alive; the failure is recorded
            print(f"[{c.name}] FAILED: {e}", flush=True)
            return {"name": c.name, "failed": str(e)}
    with ThreadPoolExecutor(workers) as ex:
        return list(ex.map(one, cfgs))


def mk(name: str, **kw) -> RunConfig:
    base = RunConfig(name=name)
    util = kw.get("util", base.util)
    kw.setdefault("place_density", round(min(0.95, util / 100 + 0.10), 2))
    return base.with_(name=name, **kw)


def stage_clock(periods=(5.0, 4.0, 3.5, 3.0, 2.5), refine=3, **kw) -> list[dict]:
    res = run_many([mk(f"clk_{p:.2f}", clk_period=p, **kw) for p in periods])
    res = [r for r in res if "failed" not in r]
    for _ in range(refine):
        ok = sorted([r["config"]["clk_period"] for r in res if closed(r)])
        bad = sorted([r["config"]["clk_period"] for r in res if not closed(r)])
        if not ok:
            break
        lo = min(ok)
        below = [b for b in bad if b < lo]
        if not below:
            nxt = round(lo - 0.25, 2)           # everything passes: push further
        else:
            hi = max(below)
            nxt = round((hi + lo) / 2, 2)
            if lo - hi <= 0.11:
                break
        if any(abs(r["config"]["clk_period"] - nxt) < 1e-6 for r in res):
            break
        res += [r for r in run_many([mk(f"clk_{nxt:.2f}", clk_period=nxt, **kw)]) if "failed" not in r]
    return res


def stage_util(period: float, utils=(30, 40, 50, 60, 70, 80), **kw) -> list[dict]:
    return run_many([mk(f"util_{u}", clk_period=period, util=u, **kw) for u in utils])


def stage_synth(period: float, **kw) -> list[dict]:
    cfgs = []
    for abc in ("speed", "area"):
        for mm in (0, 1):
            cfgs.append(mk(f"synth_{abc}_mux{mm}", clk_period=period, abc_mode=abc, mux_map=mm, **kw))
    return run_many(cfgs)


def stage_phys(period: float, **kw) -> list[dict]:
    cfgs = [
        mk("phys_notd", clk_period=period, timing_driven=0, **kw),
        mk("phys_routability", clk_period=period, routability=1, **kw),
        mk("phys_cts15", clk_period=period, cts_cluster=15, cts_diam=60, **kw),
        mk("phys_cts50", clk_period=period, cts_cluster=50, cts_diam=150, **kw),
        mk("phys_hold0", clk_period=period, hold_margin=0.0, setup_margin=0.0, **kw),
    ]
    return run_many(cfgs)


def stage_arch(period: float, **kw) -> list[dict]:
    cfgs = [
        mk("arch_strict", clk_period=period, POLICY=1, **kw),
        mk("arch_wrr", clk_period=period, POLICY=2, **kw),
        mk("arch_depth4", clk_period=period, DEPTH=4, **kw),
        mk("arch_depth16", clk_period=period, DEPTH=16, **kw),
        mk("arch_regflags", clk_period=period, REG_FLAGS=1, **kw),
    ]
    return run_many(cfgs)


def load_all(base: Path = RUNS_DIR) -> list[dict]:
    out = []
    for p in sorted(base.glob("*/metrics.json")):
        out.append(json.loads(p.read_text()))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("stage", choices=["clock", "util", "synth", "phys", "arch", "rf", "all"])
    ap.add_argument("--period", type=float, default=None, help="reference period for stages 2-5 (ns)")
    a = ap.parse_args(argv)
    if a.stage == "clock":
        stage_clock()
    elif a.stage == "util":
        stage_util(a.period)
    elif a.stage == "synth":
        stage_synth(a.period)
    elif a.stage == "phys":
        stage_phys(a.period)
    elif a.stage == "arch":
        stage_arch(a.period)
    elif a.stage == "rf":   # clock sweep of the registered-flag architecture (the optimised design)
        run_many([mk(f"rf_clk_{p:.2f}", clk_period=p, REG_FLAGS=1) for p in (3.6, 3.5, 3.4, 3.3, 3.2, 3.1, 3.0)])


if __name__ == "__main__":
    main()

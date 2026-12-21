"""Orchestrates one RTL-to-routed-layout run: Yosys -> OpenROAD (floorplan..route, OpenRCX, OpenSTA) -> metrics.json."""
from __future__ import annotations

import gzip
import json
import os
import shutil
import subprocess
import time
from pathlib import Path

from . import parse
from .config import RTL_FILES, ROOT, RUNS_DIR, TOP, RunConfig, flow_hash, pdk_root, tool

IO_FRACTION = 0.2      # input/output external delay as a fraction of the clock period (see flow/pd.tcl)


def _env(cfg: RunConfig, out: Path) -> dict:
    e = dict(os.environ)
    e.update(
        TOP=TOP, OUT_DIR=str(out), FLOW_DIR=str(ROOT / "flow"), PDK_ROOT=str(pdk_root()), TZ="UTC",
        RTL_FILES=" ".join(str(ROOT / f) for f in RTL_FILES), CHPARAMS=cfg.chparams(),
        CLK_PERIOD_NS=str(cfg.clk_period), ABC_MODE=cfg.abc_mode, MUX_MAP=str(cfg.mux_map),
        UTIL=str(cfg.util), PLACE_DENSITY=str(cfg.place_density), ASPECT=str(cfg.aspect),
        TIMING_DRIVEN=str(cfg.timing_driven), ROUTABILITY=str(cfg.routability),
        CTS_CLUSTER=str(cfg.cts_cluster), CTS_DIAM=str(cfg.cts_diam), HOLD_MARGIN=str(cfg.hold_margin), SETUP_MARGIN=str(cfg.setup_margin),
    )
    return e


def run_synth(cfg: RunConfig, out: Path) -> dict:
    t0 = time.time()
    log = out / "synth.log"
    with open(log, "w") as f:
        r = subprocess.run([tool("yosys"), "-c", str(ROOT / "flow/synth.tcl")], env=_env(cfg, out), stdout=f, stderr=subprocess.STDOUT, cwd=ROOT)
    if r.returncode != 0:
        raise RuntimeError(f"yosys failed for {cfg.name}, see {log}")
    stat = parse.parse_synth_stat((out / "synth_stat.rpt").read_text())
    stat["synth_runtime_s"] = round(time.time() - t0, 1)
    return stat


def run_pd(cfg: RunConfig, out: Path) -> float:
    t0 = time.time()
    log = out / "pd.log"
    with open(log, "w") as f:
        r = subprocess.run([tool("openroad"), "-no_init", "-exit", str(ROOT / "flow/pd.tcl")], env=_env(cfg, out), stdout=f, stderr=subprocess.STDOUT, cwd=ROOT)
    text = log.read_text(errors="replace")
    if r.returncode != 0 or "PD_DONE" not in text:
        errs = [l for l in text.splitlines() if "ERROR" in l or l.startswith("Error")][:5]
        raise RuntimeError(f"openroad failed for {cfg.name}: {errs}")
    return time.time() - t0


def _split_reports(out: Path) -> dict[str, str]:
    log = (out / "pd.log").read_text(errors="replace")
    secs = parse.split_sections(log)
    rep = out / "reports"
    rep.mkdir(exist_ok=True)
    for k, v in secs.items():
        (rep / f"{k}.rpt").write_text(v)
    return secs


def collect_metrics(cfg: RunConfig, out: Path, synth: dict, runtime_s: float) -> dict:
    log = (out / "pd.log").read_text(errors="replace")
    secs = _split_reports(out)
    snaps = parse.parse_snaps(log)
    fin = snaps["final"]
    ep_s = parse.parse_endpoints(secs.get("endpoints_setup", ""))
    ep_h = parse.parse_endpoints(secs.get("endpoints_hold", ""))
    T = cfg.clk_period
    s_r2r = parse.worst_slack_from_end(secs.get("r2r_setup", ""))
    s_in = parse.worst_slack_from_end(secs.get("in2reg_setup", ""))
    s_out = parse.worst_slack_from_end(secs.get("reg2out_setup", ""))
    budget = 1.0 - IO_FRACTION
    cands = {"reg2reg": None if s_r2r is None else T - s_r2r,
             "in2reg": None if s_in is None else T - s_in / budget,
             "reg2out": None if s_out is None else T - s_out / budget}
    valid = {k: v for k, v in cands.items() if v is not None}
    limiting = max(valid, key=valid.get) if valid else None
    tmin = valid[limiting] if limiting else None
    die = None
    d = parse.parse_def(out / "results/final.def") if False else None   # (layout parsing is done separately, see layout.py)
    area = parse.parse_area(secs.get("area_final", ""))
    area_fp = parse.parse_area(secs.get("area_floorplan", ""))
    pw = parse.parse_power(secs.get("power", ""))
    drt = parse.parse_droute(log)
    grt = parse.parse_groute(log)
    ant = parse.parse_antenna(log)
    viol = parse.count_violators(secs.get("violations", ""))
    skew = parse.parse_skew(secs.get("skew_final", ""))
    cells = parse.parse_cell_usage(secs.get("cells", ""))
    m = {
        "name": cfg.name, "key": cfg.key(), "flow_hash": flow_hash(), "config": cfg.to_dict(),
        "synth": {k: v for k, v in synth.items() if k != "cell_hist"},
        "stages": {k: v for k, v in snaps.items()},
        "timing": {
            "setup_worst_slack_ns": fin["wns_setup"], "setup_wns_ns": min(0.0, fin["wns_setup"]), "setup_tns_ns": fin["tns_setup"],
            "hold_worst_slack_ns": fin["wns_hold"], "hold_wns_ns": min(0.0, fin["wns_hold"]), "hold_tns_ns": fin["tns_hold"],
            "setup_violating_endpoints": sum(1 for e in ep_s if e["slack"] < 0),
            "hold_violating_endpoints": sum(1 for e in ep_h if e["slack"] < 0),
            "endpoints_listed_setup": len(ep_s), "endpoints_listed_hold": len(ep_h),
            "group_slack_ns": {"reg2reg": s_r2r, "in2reg": s_in, "reg2out": s_out},
            "tmin_est_ns": tmin, "fmax_est_mhz": (1000.0 / tmin) if tmin else None, "limiting_group": limiting,
            "target_mhz": 1000.0 / T,
            **skew,
        },
        "area": {
            "design_area_um2": area[0] if area else None, "utilization_pct": area[1] if area else None,
            "floorplan_area_um2": area_fp[0] if area_fp else None, "floorplan_util_pct": area_fp[1] if area_fp else None,
            "core_area_um2": (area[0] / (area[1] / 100.0)) if area else None,
        },
        "power": pw,
        "route": {**drt, "gr": grt, **ant, **viol},
        "cells": cells,
        "runtime": {"synth_s": synth.get("synth_runtime_s"), "pd_s": round(runtime_s, 1), "stages_s": parse.stage_times(log)},
        "tool_versions": tool_versions(),
    }
    # pass/fail flags the dashboard and the optimiser use
    t = m["timing"]
    m["checks"] = {
        "setup_met": t["setup_worst_slack_ns"] >= 0,
        "hold_met": t["hold_worst_slack_ns"] >= 0,
        "drc_clean": m["route"].get("drc_violations_final_iter", 1) == 0,
        "no_gr_overflow": m["route"]["gr"].get("overflow_total", 1) == 0,
    }
    m["checks"]["timing_closed"] = m["checks"]["setup_met"] and m["checks"]["hold_met"]
    return m


def tool_versions() -> dict:
    v = {}
    try:
        v["yosys"] = subprocess.run([tool("yosys"), "-V"], capture_output=True, text=True).stdout.split("(")[0].strip()
    except Exception:
        pass
    v["openroad"] = "OpenROAD (conda litex-hub build 2.0_3175, 2022-03-17)"
    v["pdk"] = "SkyWater sky130A (open_pdks via litex-hub), sky130_fd_sc_hd, corner tt_025C_1v80"
    return v


def run_config(cfg: RunConfig, base: Path = RUNS_DIR, force: bool = False, keep_heavy: bool = True, verbose: bool = True) -> dict:
    """Run (or load from cache) one configuration; returns its metrics dict."""
    out = base / cfg.name
    mfile = out / "metrics.json"
    if mfile.exists() and not force:
        cached = json.loads(mfile.read_text())
        if cached.get("key") == cfg.key() and cached.get("flow_hash") == flow_hash():
            return cached
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    (out / "config.json").write_text(json.dumps(cfg.to_dict(), indent=2))
    t0 = time.time()
    synth = run_synth(cfg, out)
    if verbose:
        print(f"[{cfg.name}] synth ok: {synth['synth_area_um2']:.0f} um2, {synth['synth_cells']} cells", flush=True)
    rt = run_pd(cfg, out)
    m = collect_metrics(cfg, out, synth, rt)
    mfile.write_text(json.dumps(m, indent=2))
    # compress the big raw artefacts
    for fn in ("pd.log",):
        p = out / fn
        if p.exists():
            with open(p, "rb") as fi, gzip.open(str(p) + ".gz", "wb") as fo:
                shutil.copyfileobj(fi, fo)
            p.unlink()
    if verbose:
        t = m["timing"]
        print(f"[{cfg.name}] done in {time.time()-t0:.0f}s  setup WNS {t['setup_wns_ns']:.3f}  hold {t['hold_worst_slack_ns']:.3f}  "
              f"area {m['area']['design_area_um2']:.0f}  P {m['power'].get('total',{}).get('total_mw',float('nan')):.2f} mW  DRC {m['route'].get('drc_violations_final_iter')}", flush=True)
    return m


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser(description="Run one RTL-to-GDSII flow with the default configuration (override with flags).")
    ap.add_argument("--name", default="default")
    ap.add_argument("--period", type=float, default=4.0, help="clock period in ns")
    ap.add_argument("--util", type=float, default=50.0)
    ap.add_argument("--policy", type=int, default=0, choices=(0, 1, 2))
    ap.add_argument("--depth", type=int, default=8)
    a = ap.parse_args()
    cfg = RunConfig(name=a.name, clk_period=a.period, util=a.util, place_density=round(min(0.95, a.util / 100 + 0.10), 2), POLICY=a.policy, DEPTH=a.depth)
    m = run_config(cfg)
    print(json.dumps(m["checks"], indent=1))

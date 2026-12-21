"""Post-processing of finished runs: standalone re-timing (any corner), critical-path / endpoint extraction,
gate-level simulation of the post-route netlist, layout assets, artefact packaging."""
from __future__ import annotations

import gzip
import json
import os
import shutil
import subprocess
from pathlib import Path

from . import layout, parse
from .config import ROOT, TOP, RunConfig, pdk_root, sim_tool, tool
from .rtlsim import run_tb

CORNERS = {
    "tt_025C_1v80": "typical (nominal)",
    "ss_100C_1v60": "slow: SS, 100 C, 1.60 V (setup-critical)",
    "ff_n40C_1v95": "fast: FF, -40 C, 1.95 V (hold-critical)",
}


def lib_path(corner: str) -> Path:
    return pdk_root() / f"sky130A/libs.ref/sky130_fd_sc_hd/lib/sky130_fd_sc_hd__{corner}.lib"


def retime(run: Path, corner: str = "tt_025C_1v80", paths: bool = True) -> dict:
    """Re-run OpenSTA on final.odb + OpenRCX SPEF in a given liberty corner (parasitics stay nominal)."""
    env = dict(os.environ, LIBFILE=str(lib_path(corner)), OUT_DIR=str(run), FLOW_DIR=str(ROOT / "flow"), STA_PATHS="1" if paths else "0",
               PDK_ROOT=str(pdk_root()), TZ="UTC")
    r = subprocess.run([tool("openroad"), "-no_init", "-exit", str(ROOT / "flow/sta.tcl")], env=env, capture_output=True, text=True, cwd=ROOT)
    log = r.stdout
    if "STA_DONE" not in log:
        raise RuntimeError(f"STA failed for {run.name}/{corner}: {log[-800:]}")
    secs = parse.split_sections(log)
    snap = parse.parse_snaps(log)["final"]
    ep_s = parse.parse_endpoints(secs.get("endpoints_setup", ""))
    ep_h = parse.parse_endpoints(secs.get("endpoints_hold", ""))
    out = {
        "corner": corner, "description": CORNERS.get(corner, corner), "snap": snap,
        "setup_violating_endpoints": sum(1 for e in ep_s if e["slack"] < 0), "hold_violating_endpoints": sum(1 for e in ep_h if e["slack"] < 0),
        "power": parse.parse_power(secs.get("power", "")),
        "setup_slacks": [e["slack"] for e in ep_s], "hold_slacks": [e["slack"] for e in ep_h],
        "group_slack_ns": {"reg2reg": parse.worst_slack_from_end(secs.get("r2r_setup", "")), "in2reg": parse.worst_slack_from_end(secs.get("in2reg_setup", "")),
                           "reg2out": parse.worst_slack_from_end(secs.get("reg2out_setup", ""))},
    }
    if paths:
        out["paths_setup"] = parse.parse_paths(secs.get("paths_setup_clk", ""))
        out["paths_hold"] = parse.parse_paths(secs.get("paths_hold_clk", ""))
        out["path_in2reg"] = parse.parse_paths(secs.get("path_in2reg", ""))
        out["path_reg2out"] = parse.parse_paths(secs.get("path_reg2out", ""))
        out["raw"] = {k: secs[k] for k in ("paths_setup_clk", "paths_hold_clk", "path_in2reg", "path_reg2out") if k in secs}
    return out


def write_timing_artifacts(run: Path) -> dict:
    """tt re-time: critical_path.json + endpoints.json (+ raw path report), and cross-check against the in-flow numbers."""
    t = retime(run, "tt_025C_1v80", paths=True)
    m = json.loads((run / "metrics.json").read_text())
    flow = m["timing"]
    check = {
        "setup_delta_ns": round(t["snap"]["wns_setup"] - flow["setup_worst_slack_ns"], 4),
        "hold_delta_ns": round(t["snap"]["wns_hold"] - flow["hold_worst_slack_ns"], 4),
    }
    cp = {
        "setup": t["paths_setup"][:3], "hold": t["paths_hold"][:3], "in2reg": t["path_in2reg"][:1], "reg2out": t["path_reg2out"][:1],
        "group_slack_ns": t["group_slack_ns"], "retime_check": check,
    }
    (run / "critical_path.json").write_text(json.dumps(cp))
    (run / "endpoints.json").write_text(json.dumps({"setup": [round(x, 3) for x in t["setup_slacks"]], "hold": [round(x, 3) for x in t["hold_slacks"]]}))
    rep = run / "reports"
    rep.mkdir(exist_ok=True)
    for k, v in t["raw"].items():
        (rep / f"{k}.rpt").write_text(v)
    return cp


def corner_table(run: Path) -> dict:
    rows = {}
    for c in CORNERS:
        r = retime(run, c, paths=False)
        rows[c] = {"description": CORNERS[c], "setup_worst_slack_ns": r["snap"]["wns_setup"], "setup_tns_ns": r["snap"]["tns_setup"],
                   "hold_worst_slack_ns": r["snap"]["wns_hold"], "hold_tns_ns": r["snap"]["tns_hold"],
                   "setup_viol_endpoints": r["setup_violating_endpoints"], "hold_viol_endpoints": r["hold_violating_endpoints"],
                   "power_mw": r["power"].get("total", {}).get("total_mw")}
    (run / "corners.json").write_text(json.dumps(rows, indent=1))
    return rows


def gls_postroute(run: Path, cfg: RunConfig) -> dict:
    """Simulate the post-route (placed, CTS, repaired) gate-level netlist with SKY130 cell models; compare the output trace with RTL."""
    run = run.resolve()
    net = run / "results/final_sim.v"
    if not net.exists():
        env = dict(os.environ, OUT_DIR=str(run), TZ="UTC")
        subprocess.run([tool("openroad"), "-no_init", "-exit", str(ROOT / "flow/write_sim.tcl")], env=env, capture_output=True, text=True, cwd=run)
    hd = pdk_root() / "sky130A/libs.ref/sky130_fd_sc_hd/verilog"
    tmp = run / "gls"
    tmp.mkdir(exist_ok=True)
    kw = dict(policy=cfg.POLICY, mode=0, depth=cfg.DEPTH, n=cfg.N, w=cfg.W, reg_flags=cfg.REG_FLAGS, ncyc=20000,
              weights=cfg.WEIGHTS if cfg.POLICY == 2 else None)
    rtl_trace, gls_trace = tmp / "rtl.trace", tmp / "gls.trace"
    r_rtl = run_tb(trace=str(rtl_trace), workdir=tmp / "rtl", **kw) if (tmp / "rtl").mkdir(exist_ok=True) is None else None
    (tmp / "g").mkdir(exist_ok=True)
    r_gls = run_tb(trace=str(gls_trace), workdir=tmp / "g", extra_srcs=[net, hd / "primitives.v", hd / "sky130_fd_sc_hd.v"],
                   defines=["GLS", "FUNCTIONAL", "UNIT_DELAY=#0"], **kw)
    same = rtl_trace.exists() and gls_trace.exists() and rtl_trace.read_bytes() == gls_trace.read_bytes()
    beats = sum(1 for _ in open(rtl_trace)) if rtl_trace.exists() else 0
    out = {"rtl_pass": r_rtl["passed"], "gls_pass": r_gls["passed"], "traces_identical": bool(same), "beats_compared": beats,
           "netlist": "post-route (placed, CTS, hold/setup repaired) netlist final_pnr.v"}
    shutil.rmtree(tmp, ignore_errors=True)
    (run / "gls.json").write_text(json.dumps(out, indent=1))
    return out


def gzip_file(src: Path, dst: Path):
    dst.parent.mkdir(parents=True, exist_ok=True)
    with open(src, "rb") as fi, gzip.open(dst, "wb", compresslevel=9) as fo:
        shutil.copyfileobj(fi, fo)


def layout_assets(run: Path, out_dir: Path, full: bool) -> dict:
    cp = run / "critical_path.json"
    insts = None
    if cp.exists():
        d = json.loads(cp.read_text())
        if d.get("setup"):
            insts = parse.path_instances(d["setup"][0])
    s = layout.asset_set(run, out_dir, critical_path_insts=insts, full=full)
    (out_dir / "layout_summary.json").write_text(json.dumps(s, default=float))
    return s

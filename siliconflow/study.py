"""Aggregation of all runs into one table, Pareto analysis and data-backed explanations (no numbers are invented here)."""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from .config import POLICY_NAMES, RUNS_DIR

GROUPS = {"clk": "Clock-period sweep", "util": "Utilisation sweep", "synth": "Synthesis strategy", "phys": "Placement / CTS / hold knobs",
          "arch": "Architecture", "rf": "Clock sweep, registered FIFO flags", "base": "Baseline vs optimised", "opt": "Baseline vs optimised"}


def group_of(name: str) -> str:
    return GROUPS.get(name.split("_")[0], "Other")


def flatten(m: dict) -> dict:
    c, t, a, p, r, k = m["config"], m["timing"], m["area"], m["power"], m["route"], m["cells"]
    gr = r.get("gr", {})
    cls = k.get("classes", {})
    tot = p.get("total", {})
    row = {
        "name": m["name"], "group": group_of(m["name"]),
        "N": c["N"], "W": c["W"], "DEPTH": c["DEPTH"], "POLICY": c["POLICY"], "policy": POLICY_NAMES.get(c["POLICY"], str(c["POLICY"])),
        "REG_FLAGS": c.get("REG_FLAGS", 0), "clk_period_ns": c["clk_period"], "target_mhz": 1000.0 / c["clk_period"],
        "util_target": c["util"], "place_density": c["place_density"], "abc_mode": c["abc_mode"], "mux_map": c["mux_map"],
        "timing_driven": c["timing_driven"], "routability": c["routability"], "cts_cluster": c["cts_cluster"], "hold_margin": c["hold_margin"],
        "setup_worst_slack_ns": t["setup_worst_slack_ns"], "setup_wns_ns": t["setup_wns_ns"], "setup_tns_ns": t["setup_tns_ns"],
        "hold_worst_slack_ns": t["hold_worst_slack_ns"], "hold_wns_ns": t["hold_wns_ns"], "hold_tns_ns": t["hold_tns_ns"],
        "setup_viol_endpoints": t["setup_violating_endpoints"], "hold_viol_endpoints": t["hold_violating_endpoints"],
        "tmin_est_ns": t["tmin_est_ns"], "fmax_est_mhz": t["fmax_est_mhz"], "limiting_group": t["limiting_group"], "skew_ns": t.get("skew_ns"),
        "synth_area_um2": m["synth"]["synth_area_um2"], "flops": m["synth"]["flops"],
        "design_area_um2": a["design_area_um2"], "utilization_pct": a["utilization_pct"], "core_area_um2": a["core_area_um2"],
        "power_mw": tot.get("total_mw"), "power_internal_mw": tot.get("internal_mw"), "power_switching_mw": tot.get("switching_mw"),
        "power_seq_mw": p.get("sequential", {}).get("total_mw"), "power_comb_mw": p.get("combinational", {}).get("total_mw"),
        "wirelength_um": r.get("wirelength_um"), "vias": r.get("vias"), "gr_usage_pct": gr.get("usage_pct"), "gr_overflow": gr.get("overflow_total"),
        "gr_met1_pct": gr.get("layers", {}).get("met1", {}).get("usage_pct"), "gr_met2_pct": gr.get("layers", {}).get("met2", {}).get("usage_pct"),
        "drc_violations": r.get("drc_violations_final_iter"), "drc_iterations": len(r.get("drc_by_iteration", [])),
        "antenna_net_violations": r.get("antenna_net_violations"),
        "hold_buffers": cls.get("hold_buffer", 0), "clock_buffers": cls.get("clock_tree", 0), "tap_cells": cls.get("tap", 0),
        "instances": k.get("total_instances"),
        "closed": bool(m["checks"]["timing_closed"] and m["checks"]["drc_clean"] and m["checks"]["no_gr_overflow"]),
        "setup_met": bool(m["checks"]["setup_met"]), "hold_met": bool(m["checks"]["hold_met"]),
        "runtime_s": (m["runtime"].get("synth_s") or 0) + (m["runtime"].get("pd_s") or 0),
    }
    f = 1000.0 / c["clk_period"]
    row["throughput_gbps"] = c["W"] * f / 1000.0                 # one W-bit beat per cycle at the target clock
    row["energy_pj_per_beat"] = (row["power_mw"] / f * 1000.0) if row["power_mw"] else None   # mW / MHz = nJ ; x1000 = pJ
    row["area_efficiency_gbps_mm2"] = row["throughput_gbps"] / (row["design_area_um2"] / 1e6) if row["design_area_um2"] else None
    return row


def load_table(base: Path = RUNS_DIR) -> pd.DataFrame:
    rows = []
    for p in sorted(base.glob("*/metrics.json")):
        rows.append(flatten(json.loads(p.read_text())))
    return pd.DataFrame(rows)


def pareto_front(df: pd.DataFrame, x: str, y: str, x_min=False, y_min=True) -> pd.DataFrame:
    """Non-dominated points for two objectives (x: maximise unless x_min, y: minimise unless not y_min)."""
    pts = df.dropna(subset=[x, y]).copy()
    keep = []
    for i, a in pts.iterrows():
        dominated = False
        for j, b in pts.iterrows():
            if i == j:
                continue
            bx = b[x] <= a[x] if x_min else b[x] >= a[x]
            by = b[y] <= a[y] if y_min else b[y] >= a[y]
            sx = b[x] < a[x] if x_min else b[x] > a[x]
            sy = b[y] < a[y] if y_min else b[y] > a[y]
            if bx and by and (sx or sy):
                dominated = True
                break
        if not dominated:
            keep.append(i)
    return pts.loc[keep].sort_values(x)


def pct(a: float, b: float) -> float:
    return (b - a) / a * 100.0 if a else float("nan")


def explain(a: dict, b: dict, ma: dict | None = None, mb: dict | None = None) -> list[str]:
    """Data-backed reasons why run b differs from run a. a and b are flatten() rows; ma/mb the raw metrics (optional)."""
    out = []
    n_a, n_b = a["name"], b["name"]
    if abs(pct(a["design_area_um2"], b["design_area_um2"])) >= 1.0:
        d = b["design_area_um2"] - a["design_area_um2"]
        out.append(f"Area: {n_b} is {pct(a['design_area_um2'], b['design_area_um2']):+.1f} % vs {n_a} ({d:+,.0f} um2 of placed cells).")
    if a["synth_area_um2"] and abs(pct(a["synth_area_um2"], b["synth_area_um2"])) >= 1.0:
        out.append(f"Synthesis netlist area differs {pct(a['synth_area_um2'], b['synth_area_um2']):+.1f} % ({a['synth_area_um2']:,.0f} -> {b['synth_area_um2']:,.0f} um2) - this is set by RTL + ABC mapping before any placement.")
    if a["mux_map"] != b["mux_map"]:
        out.append(f"mux techmap {'on' if b['mux_map'] else 'off'}: forcing 2:1 mux trees {'adds' if b['mux_map'] else 'removes'} cells versus letting ABC use 4:1 mux cells in the FIFO read path.")
    if a["clk_period_ns"] != b["clk_period_ns"]:
        out.append(f"Clock target {a['clk_period_ns']:.2f} -> {b['clk_period_ns']:.2f} ns ({a['target_mhz']:.0f} -> {b['target_mhz']:.0f} MHz): tighter targets make synthesis/resizer upsize cells and insert more buffers (area, power up); slack shrinks accordingly.")
    if abs(a["util_target"] - b["util_target"]) > 0.5:
        out.append(f"Utilisation target {a['util_target']:.0f} % -> {b['util_target']:.0f} %: core area {a['core_area_um2']:,.0f} -> {b['core_area_um2']:,.0f} um2; denser placement shortens wires (wirelength {a['wirelength_um']:,.0f} -> {b['wirelength_um']:,.0f} um) but raises routing demand per track.")
    if a["wirelength_um"] and abs(pct(a["wirelength_um"], b["wirelength_um"])) >= 3:
        out.append(f"Routed wirelength {pct(a['wirelength_um'], b['wirelength_um']):+.1f} % ({a['wirelength_um']:,} -> {b['wirelength_um']:,} um).")
    if abs(pct(a["power_mw"], b["power_mw"])) >= 2:
        out.append(f"Power {pct(a['power_mw'], b['power_mw']):+.1f} % ({a['power_mw']:.2f} -> {b['power_mw']:.2f} mW); switching {a['power_switching_mw']:.2f} -> {b['power_switching_mw']:.2f} mW, internal {a['power_internal_mw']:.2f} -> {b['power_internal_mw']:.2f} mW; power scales with clock frequency (flop clock pins dominate) and wire capacitance.")
    if a["hold_buffers"] != b["hold_buffers"]:
        out.append(f"Hold-fix buffers {a['hold_buffers']} -> {b['hold_buffers']} (hold margin {a['hold_margin']} -> {b['hold_margin']} ns).")
    if a["clock_buffers"] != b["clock_buffers"]:
        out.append(f"Clock-tree cells {a['clock_buffers']} -> {b['clock_buffers']} (CTS cluster {a['cts_cluster']} -> {b['cts_cluster']}); skew {a['skew_ns']} -> {b['skew_ns']} ns.")
    if a["setup_worst_slack_ns"] is not None and abs(a["setup_worst_slack_ns"] - b["setup_worst_slack_ns"]) >= 0.05:
        out.append(f"Setup slack {a['setup_worst_slack_ns']:+.3f} -> {b['setup_worst_slack_ns']:+.3f} ns at their own targets; limiting path group: {a['limiting_group']} -> {b['limiting_group']}.")
    if a["POLICY"] != b["POLICY"]:
        out.append(f"Arbitration policy {a['policy']} -> {b['policy']}: changes the arbiter's selection/state logic that sits in the critical loop.")
    if a["DEPTH"] != b["DEPTH"]:
        out.append(f"FIFO depth {a['DEPTH']} -> {b['DEPTH']}: storage flops {a['flops']} -> {b['flops']} and read-mux depth change; storage dominates area.")
    if a["REG_FLAGS"] != b["REG_FLAGS"]:
        out.append(f"Registered FIFO flags {'on' if b['REG_FLAGS'] else 'off'}: {'adds an occupancy counter and flag flops (+flops) to take the pointer comparator off the arbiter path' if b['REG_FLAGS'] else 'removes the counter/flag flops'}.")
    if a["routability"] != b["routability"] or a["timing_driven"] != b["timing_driven"]:
        out.append("Placement mode changed (timing-driven / routability-driven): trades wirelength and congestion against timing-critical net length.")
    if not out:
        out.append("No parameter-level difference above the reporting thresholds.")
    return out

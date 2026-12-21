"""Engineering reports (Markdown) generated from the stored metrics - used by the dashboard downloads and docs."""
from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path

from .config import POLICY_NAMES

DISCLAIMER = (
    "Scope: implementation-level physical design and checks with open-source tools (Yosys, OpenROAD/OpenSTA/OpenRCX, Magic, Netgen) on the "
    "SKY130A PDK. This is NOT a production signoff: no foundry signoff decks, no EM/IR analysis, no ESD/latch-up signoff, no formal equivalence, "
    "no multi-corner/OCV-closed optimisation, vectorless power estimate only."
)


def fmt(v, f="{:.3f}", na="n/a"):
    return na if v is None else f.format(v)


def run_report(m: dict, signoff: dict | None = None, corners: dict | None = None, gls: dict | None = None, critical_path: dict | None = None) -> str:
    c, t, a, p, r = m["config"], m["timing"], m["area"], m["power"], m["route"]
    tot = p.get("total", {})
    gr = r.get("gr", {})
    L = [f"# SiliconFlow engineering report - `{m['name']}`", "", f"_{DISCLAIMER}_", ""]
    L += ["## 1. Configuration", "", "| parameter | value |", "|---|---|"]
    for k in ("N", "W", "DEPTH", "POLICY", "REG_FLAGS", "clk_period", "abc_mode", "mux_map", "util", "place_density", "timing_driven", "routability",
              "cts_cluster", "cts_diam", "hold_margin", "setup_margin"):
        if k in c:
            v = POLICY_NAMES.get(c[k], c[k]) if k == "POLICY" else c[k]
            L.append(f"| {k} | {v} |")
    L += ["", f"Tool chain: {m['tool_versions'].get('yosys','Yosys')}; {m['tool_versions'].get('openroad','OpenROAD')}; {m['tool_versions'].get('pdk','')}", ""]
    L += ["## 2. Result summary", "", "| metric | value |", "|---|---|",
          f"| Target clock | {c['clk_period']:.2f} ns ({1000/c['clk_period']:.0f} MHz) |",
          f"| Setup worst slack (post-route, OpenRCX SPEF, tt) | {fmt(t['setup_worst_slack_ns'])} ns |",
          f"| Setup WNS / TNS | {fmt(t['setup_wns_ns'])} / {fmt(t['setup_tns_ns'])} ns |",
          f"| Hold worst slack / TNS | {fmt(t['hold_worst_slack_ns'])} / {fmt(t['hold_tns_ns'])} ns |",
          f"| Violating endpoints (setup / hold) | {t['setup_violating_endpoints']} / {t['hold_violating_endpoints']} |",
          f"| Estimated minimum period (limiting group: {t['limiting_group']}) | {fmt(t['tmin_est_ns'])} ns -> {fmt(t['fmax_est_mhz'], '{:.0f}')} MHz |",
          f"| Placed-cell area / utilisation | {fmt(a['design_area_um2'], '{:,.0f}')} um2 / {fmt(a['utilization_pct'], '{:.0f}')} % of core {fmt(a['core_area_um2'], '{:,.0f}')} um2 |",
          f"| Power (vectorless, 10 % input activity) | {fmt(tot.get('total_mw'), '{:.2f}')} mW (internal {fmt(tot.get('internal_mw'), '{:.2f}')}, switching {fmt(tot.get('switching_mw'), '{:.2f}')}) |",
          f"| Routed wirelength / vias | {fmt(r.get('wirelength_um'), '{:,}')} um / {fmt(r.get('vias'), '{:,}')} |",
          f"| Global-route usage / overflow | {fmt(gr.get('usage_pct'), '{:.1f}')} % / {gr.get('overflow_total')} |",
          f"| Detailed-route DRC violations (TritonRoute) | {r.get('drc_violations_final_iter')} |",
          f"| Antenna net violations (not repaired) | {r.get('antenna_net_violations')} |",
          f"| Clock skew | {fmt(t.get('skew_ns'), '{:.2f}')} ns |", ""]
    if signoff:
        L += ["## 3. Layout checks (implementation-level)", "", "| check | result |", "|---|---|",
              f"| GDSII written (Magic, {signoff.get('gds_bytes', 0)/1e6:.1f} MB) | {signoff.get('gds_written')} |",
              f"| Magic DRC errors (sky130A drc(full)) | {signoff.get('magic_drc_errors')} |",
              f"| LVS (Magic extraction vs post-route netlist, Netgen) | {'match' if signoff.get('lvs_match') else 'MISMATCH'} - {signoff.get('lvs_final_line','')} |",
              f"| LVS devices / nets (layout, netlist) | {signoff.get('lvs_devices')} / {signoff.get('lvs_nets')} |", ""]
    if gls:
        L += ["## 4. Post-route gate-level simulation", "",
              f"Testbench PASS on RTL: {gls['rtl_pass']}; on post-route netlist with SKY130 cell models: {gls['gls_pass']}; output traces identical over {gls['beats_compared']:,} beats: {gls['traces_identical']}.", ""]
    if corners:
        L += ["## 5. Re-timing in other liberty corners (same layout, nominal parasitics, no re-optimisation)", "",
              "| corner | setup worst slack (ns) | setup viol. endpoints | hold worst slack (ns) | hold viol. endpoints | power (mW) |", "|---|---:|---:|---:|---:|---:|"]
        for k, v in corners.items():
            L.append(f"| {k} | {v['setup_worst_slack_ns']:.3f} | {v['setup_viol_endpoints']} | {v['hold_worst_slack_ns']:.3f} | {v['hold_viol_endpoints']} | {fmt(v.get('power_mw'), '{:.1f}')} |")
        L.append("")
    if critical_path and critical_path.get("setup"):
        pth = critical_path["setup"][0]
        L += ["## 6. Critical setup path", "", f"`{pth['startpoint']}` -> `{pth['endpoint']}`, slack {pth['slack']:+.3f} ns", "", "| pin | cell | delay (ns) | arrival (ns) | fanout | cap (pF) |", "|---|---|---:|---:|---:|---:|"]
        for s in pth["stages"]:
            if s["pin"].endswith("/CLK") or s["cell"] in ("in",):
                continue
            L.append(f"| {s['pin']} | {s['cell'].replace('sky130_fd_sc_hd__','')} | {s['delay']:.3f} | {s['time']:.3f} | {s['fanout'] or ''} | {s['cap'] if s['cap'] is not None else ''} |")
        L.append("")
    L += ["## Limitations", "", "- " + DISCLAIMER, "- Power is a vectorless estimate (10 % toggle probability at inputs); it is not derived from simulated switching activity.",
          "- Timing closure was optimised at the typical corner only; slow/fast corner numbers above are re-timings of the same layout.", ""]
    return "\n".join(L)


def zip_reports(run_dir: Path) -> bytes:
    """All raw tool reports of a run (STA, power, synthesis stats, SDC, configuration)."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for sub in ("reports",):
            for f in sorted((run_dir / sub).glob("*.rpt")) if (run_dir / sub).exists() else []:
                z.write(f, f"{run_dir.name}/{sub}/{f.name}")
        for fn in ("synth_stat.rpt", "design.sdc", "config.json", "metrics.json", "critical_path.json", "corners.json", "signoff.json", "gls.json"):
            if (run_dir / fn).exists():
                z.write(run_dir / fn, f"{run_dir.name}/{fn}")
    return buf.getvalue()

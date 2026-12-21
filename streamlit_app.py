"""SiliconFlow dashboard - precomputed, verified OpenROAD/Yosys/Magic/Netgen results. No EDA tools are needed to run it."""
from __future__ import annotations

import io
import json
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from siliconflow import report, study

ROOT = Path(__file__).parent
RUNS = ROOT / "results/runs"
FEAT = ROOT / "results/featured"
REPO = "https://github.com/shahdmoh205-dotcom/siliconflow"

st.set_page_config(page_title="SiliconFlow - ASIC physical design & PPA", page_icon=":material/memory:", layout="wide", initial_sidebar_state="collapsed")
st.markdown(
    """<style>
    .block-container{padding-top:1.2rem;padding-bottom:3rem;max-width:1200px}
    div[data-testid="stMetric"]{background:#f1f5f9;border-radius:10px;padding:.5rem .8rem}
    @media (max-width: 640px){.block-container{padding-left:.7rem;padding-right:.7rem} h1{font-size:1.6rem!important}}
    </style>""",
    unsafe_allow_html=True,
)


@st.cache_data(show_spinner=False)
def load_all():
    summ = json.loads((ROOT / "results/summary.json").read_text())
    df = study.load_table(RUNS)
    raw = {}
    for p in RUNS.glob("*/metrics.json"):
        m = json.loads(p.read_text())
        raw[m["name"]] = m
    return summ, df, raw


@st.cache_data(show_spinner=False)
def load_feat(name: str) -> dict:
    d = FEAT / name
    out = {}
    for k in ("critical_path", "corners", "signoff", "gls", "endpoints", "congestion"):
        f = d / f"{k}.json"
        out[k] = json.loads(f.read_text()) if f.exists() else None
    return out


@st.cache_resource(show_spinner=False)
def load_layout(name: str):
    from siliconflow.layout import Layout

    f = FEAT / name / "layout.npz"
    return Layout.load(f) if f.exists() else None


def delta(a, b, fmt="{:+.1f}%"):
    return fmt.format((b - a) / a * 100) if a else ""


try:
    S, DF, RAW = load_all()
except FileNotFoundError:
    st.error("Precomputed results are missing (results/summary.json). Run `python scripts/build_results.py`.")
    st.stop()

BASE, OPT = S["baseline"], S["optimized"]
mb, mo = RAW[BASE], RAW[OPT]
rb, ro = DF[DF.name == BASE].iloc[0], DF[DF.name == OPT].iloc[0]

st.title("SiliconFlow")
st.caption("Automated RTL-to-GDSII and PPA optimisation of a configurable networking packet scheduler - Yosys, OpenROAD, OpenSTA, Magic, Netgen on SKY130A. "
           f"[Source & reproducible flow]({REPO})")

tabs = st.tabs(["Quick demo", "Layout", "PPA before/after", "Timing", "Congestion", "Config explorer", "Reports", "Verification & limits"])

# --------------------------------------------------------------------------- Quick demo
with tabs[0]:
    st.subheader("30-second summary")
    st.markdown(
        f"**What it is.** A 4-port, 32-bit packet scheduler (per-port FIFOs + round-robin / strict-priority / weighted arbiter, packet-atomic) taken "
        f"from SystemVerilog through synthesis, floorplan, power grid, placement, CTS, routing, parasitic extraction, STA, power, GDSII, DRC and LVS - "
        f"then **{S['n_runs']} completed real flow runs** explore clock, utilisation, synthesis and architecture knobs."
    )
    c = st.columns(4)
    c[0].metric("Clock target closed (post-route)", f"{ro.target_mhz:.0f} MHz", f"{ro.target_mhz - rb.target_mhz:+.0f} MHz vs baseline")
    c[1].metric("Placed area", f"{ro.design_area_um2/1e3:.1f} k\u00b5m\u00b2", delta(rb.design_area_um2, ro.design_area_um2) + " vs baseline", delta_color="inverse")
    c[2].metric("Power @ closure", f"{ro.power_mw:.1f} mW", delta(rb.power_mw, ro.power_mw) + " vs baseline", delta_color="inverse")
    c[3].metric("Throughput", f"{ro.throughput_gbps:.1f} Gb/s", f"{ro.energy_pj_per_beat:.0f} pJ/beat", delta_color="off")
    lay = S["featured_quick"]
    left, right = st.columns([3, 2])
    with left:
        png = FEAT / OPT / "cells.png"
        if png.exists():
            st.image(str(png), caption=f"Placed and routed layout of '{OPT}' (rendered from the final DEF written by OpenROAD).", use_container_width=True)
    with right:
        sg = load_feat(OPT)["signoff"] or {}
        gl = load_feat(OPT)["gls"] or {}
        st.markdown("**Verified on the optimised run**")
        st.markdown(
            f"- Setup slack **{ro.setup_worst_slack_ns:+.3f} ns**, hold **{ro.hold_worst_slack_ns:+.3f} ns** (OpenRCX SPEF, tt corner)\n"
            f"- TritonRoute DRC violations: **{int(ro.drc_violations)}**; global-route overflow: **{int(ro.gr_overflow)}**\n"
            f"- Magic DRC: **{sg.get('magic_drc_errors', 'n/a')}** errors; Netgen LVS: **{'match' if sg.get('lvs_match') else 'see report'}**\n"
            f"- Post-route gate-level sim vs RTL: **{'identical' if gl.get('traces_identical') else 'n/a'}** ({gl.get('beats_compared', 0):,} beats)\n"
            f"- RTL: {S['tests']['pytest']} pytest checks, mutation check {S['tests']['mutants_caught']}/{S['tests']['mutants']} killed"
        )
        st.info("Implementation-level flow with open tools. **Not** a foundry signoff: no EM/IR, ESD or production signoff decks.")

# --------------------------------------------------------------------------- Layout
with tabs[1]:
    st.subheader("Physical layout from the actual DEF")
    names = [n for n in (BASE, OPT) if (FEAT / n).exists()]
    pick = st.radio("Run", names, horizontal=True, format_func=lambda n: f"{n} ({'baseline' if n == BASE else 'optimised'})")
    mode = st.selectbox("View", ["cells", "routing", "clock", "path", "congestion"], format_func=lambda x: {"cells": "Placed cells by class", "routing": "Detailed routing by layer",
                        "clock": "Clock tree", "path": "Critical path overlay", "congestion": "Routing congestion"}[x])
    lay = load_layout(pick)
    zoom = st.toggle("Zoom into a window (interactive crop)", value=False)
    if lay is not None and zoom:
        from siliconflow.layout import render

        w, h = lay.die[2], lay.die[3]
        cols = st.columns(2)
        x0 = cols[0].slider("x range (um)", 0, int(w), (int(w * .3), int(w * .7)))
        y0 = cols[1].slider("y range (um)", 0, int(h), (int(h * .3), int(h * .7)))
        ci = load_feat(pick)["critical_path"]
        from siliconflow import parse

        insts = parse.path_instances(ci["setup"][0]) if (ci and ci.get("setup") and mode == "path") else None
        fig = render(lay, mode, window=(x0[0], y0[0], x0[1], y0[1]), path_insts=insts, figsize=(6.5, 6.5), dpi=110)
        st.pyplot(fig, clear_figure=True)
    else:
        f = FEAT / pick / f"{mode}.png"
        if f.exists():
            st.image(str(f), use_container_width=True)
    m = RAW[pick]
    st.caption(f"Die {lay.die[2]-lay.die[0]:.0f} x {lay.die[3]-lay.die[1]:.0f} um, {m['cells']['total_instances']:,} instances (incl. taps), {m['area']['utilization_pct']:.0f} % utilisation. "
               "Every shape is parsed from the routed DEF; nothing is drawn by hand.")

# --------------------------------------------------------------------------- PPA before/after
with tabs[2]:
    st.subheader("Baseline vs optimised")
    st.markdown(f"**Baseline** `{BASE}`: {S['baseline_desc']}  \n**Optimised** `{OPT}`: {S['optimized_desc']}")
    rows = [
        ("Target clock (MHz)", rb.target_mhz, ro.target_mhz, "{:.0f}"),
        ("Setup worst slack (ns)", rb.setup_worst_slack_ns, ro.setup_worst_slack_ns, "{:+.3f}"),
        ("Hold worst slack (ns)", rb.hold_worst_slack_ns, ro.hold_worst_slack_ns, "{:+.3f}"),
        ("Placed cell area (um2)", rb.design_area_um2, ro.design_area_um2, "{:,.0f}"),
        ("Core utilisation (%)", rb.utilization_pct, ro.utilization_pct, "{:.0f}"),
        ("Power (mW)", rb.power_mw, ro.power_mw, "{:.2f}"),
        ("Energy per beat (pJ)", rb.energy_pj_per_beat, ro.energy_pj_per_beat, "{:.0f}"),
        ("Routed wirelength (um)", rb.wirelength_um, ro.wirelength_um, "{:,.0f}"),
        ("GR usage (%)", rb.gr_usage_pct, ro.gr_usage_pct, "{:.1f}"),
        ("Throughput (Gb/s)", rb.throughput_gbps, ro.throughput_gbps, "{:.1f}"),
        ("Throughput per area (Gb/s/mm2)", rb.area_efficiency_gbps_mm2, ro.area_efficiency_gbps_mm2, "{:.0f}"),
    ]
    tbl = pd.DataFrame([{"metric": n, "baseline": f.format(a), "optimised": f.format(b), "change": (f"{(b-a)/abs(a)*100:+.1f} %" if a else "")} for n, a, b, f in rows])
    st.dataframe(tbl, hide_index=True, use_container_width=True)
    st.markdown("**Why they differ (computed from the two runs' reports):**")
    for line in study.explain(rb.to_dict(), ro.to_dict(), mb, mo):
        st.markdown(f"- {line}")
    for t in S.get("trade_off_notes", []):
        st.markdown(f"- {t}")

# --------------------------------------------------------------------------- Timing
with tabs[3]:
    st.subheader("Timing closure and critical path")
    fig = go.Figure()
    for grp, label, col in (("Clock-period sweep", "baseline RTL", "#1f6f8b"), ("Clock sweep, registered FIFO flags", "registered flags", "#2a9d5c")):
        c_ = DF[DF.group == grp].sort_values("clk_period_ns")
        if len(c_):
            fig.add_scatter(x=c_.clk_period_ns, y=c_.setup_worst_slack_ns, name=f"setup slack, {label}", mode="lines+markers", line=dict(color=col),
                            marker=dict(symbol=["circle" if k else "x" for k in c_.closed], size=9))
    fig.add_hline(y=0, line_dash="dash", line_color="#888")
    fig.update_layout(title="Post-route setup slack vs clock target (x = not closed)", xaxis_title="clock period (ns)", yaxis_title="slack (ns)", height=360,
                      margin=dict(l=10, r=10, t=50, b=10), legend=dict(orientation="h", y=-0.25))
    st.plotly_chart(fig, use_container_width=True)
    cl = DF[DF.group.isin(["Clock-period sweep", "Clock sweep, registered FIFO flags"])]
    st.caption("A target either closes or it doesn't: the repair step stops once slack is met, so negative slack means the flow could not close that target. "
               f"Smallest closed period: baseline RTL **{cl[(cl.group=='Clock-period sweep') & cl.closed].clk_period_ns.min():.2f} ns**, registered flags **{cl[(cl.group!='Clock-period sweep') & cl.closed].clk_period_ns.min():.2f} ns** "
               "(that 3.2 ns point closed with only 7 ps of slack while 3.3 and 3.4 ns failed - the heuristic flow is not monotonic, so treat 3.5 ns as the robust figure).")
    pick = st.radio("Run", [BASE, OPT], horizontal=True, key="tp", format_func=lambda n: f"{n} ({'baseline' if n == BASE else 'optimised'})")
    ft = load_feat(pick)
    cp = ft["critical_path"]
    if cp and cp.get("setup"):
        p = cp["setup"][0]
        st.markdown(f"**Critical setup path** `{p['startpoint']}` -> `{p['endpoint']}`, slack **{p['slack']:+.3f} ns**, {len(p['stages'])} pins")
        stg = [s for s in p["stages"] if s["delay"] is not None]
        wf = go.Figure(go.Waterfall(x=[s["pin"].split("/")[-2] if "/" in s["pin"] else s["pin"] for s in stg], y=[s["delay"] for s in stg],
                                    text=[s["cell"].replace("sky130_fd_sc_hd__", "") for s in stg], measure=["relative"] * len(stg)))
        wf.update_layout(title="Delay accumulated along the path (ns)", height=340, margin=dict(l=10, r=10, t=50, b=10), showlegend=False)
        st.plotly_chart(wf, use_container_width=True)
        with st.expander("Path table"):
            st.dataframe(pd.DataFrame([{k: s[k] for k in ("pin", "cell", "delay", "time", "fanout", "cap")} for s in p["stages"]]), hide_index=True, use_container_width=True)
        g = cp.get("group_slack_ns", {})
        st.markdown("Worst slack by path group: " + ", ".join(f"**{k}** {v:+.3f} ns" for k, v in g.items()))
    ep = ft["endpoints"]
    if ep:
        h = go.Figure()
        h.add_histogram(x=ep["setup"], name="setup", marker_color="#1f6f8b", opacity=.8, nbinsx=60)
        h.add_histogram(x=ep["hold"], name="hold", marker_color="#e08e0b", opacity=.7, nbinsx=60)
        h.update_layout(barmode="overlay", title="Endpoint slack distribution", xaxis_title="slack (ns)", height=320, margin=dict(l=10, r=10, t=50, b=10), legend=dict(orientation="h", y=-0.3))
        st.plotly_chart(h, use_container_width=True)
    if ft["corners"]:
        cd = pd.DataFrame(ft["corners"]).T.reset_index().rename(columns={"index": "corner"})
        st.markdown("**Same layout re-timed in other liberty corners** (no re-optimisation, nominal parasitics) - shows how much margin the typical-corner closure really has:")
        st.dataframe(cd[["corner", "setup_worst_slack_ns", "setup_viol_endpoints", "hold_worst_slack_ns", "hold_viol_endpoints", "power_mw"]], hide_index=True, use_container_width=True)

# --------------------------------------------------------------------------- Congestion
with tabs[4]:
    st.subheader("Routing congestion")
    pick = st.radio("Run", [BASE, OPT], horizontal=True, key="cg", format_func=lambda n: f"{n} ({'baseline' if n == BASE else 'optimised'})")
    cg = load_feat(pick)["congestion"]
    if cg:
        layers = list(cg["layers"])
        sel = st.selectbox("Layer", ["worst layer"] + layers)
        arr = np.max([np.array(v) for v in cg["layers"].values()], axis=0) if sel == "worst layer" else np.array(cg["layers"][sel])
        fig = px.imshow(arr, origin="lower", color_continuous_scale="YlOrRd", zmin=0, zmax=1, aspect="equal", labels=dict(color="track use"))
        fig.update_layout(height=480, margin=dict(l=0, r=0, t=10, b=0))
        st.plotly_chart(fig, use_container_width=True)
        st.caption(f"Routed wire length per {cg['bin_um']:.0f} um bin divided by nominal track capacity (derived from the final DEF). Values near/above 1 indicate hot spots.")
    m = RAW[pick]
    r = m["route"]
    c1, c2, c3 = st.columns(3)
    c1.metric("Global-route usage", f"{r['gr']['usage_pct']:.1f} %")
    c2.metric("GR overflow", r["gr"]["overflow_total"])
    c3.metric("Detailed-route DRC (final)", r.get("drc_violations_final_iter"))
    d = r.get("drc_by_iteration")
    if d:
        st.plotly_chart(px.line(x=list(range(len(d))), y=d, markers=True, labels=dict(x="TritonRoute iteration", y="DRC violations"), title="Detailed-route DRC convergence").update_layout(height=280, margin=dict(l=10, r=10, t=50, b=10)), use_container_width=True)
    ucl = DF[DF.group == "Utilisation sweep"].sort_values("util_target")
    if len(ucl):
        st.plotly_chart(px.line(ucl, x="util_target", y=["gr_met2_pct", "gr_usage_pct"], markers=True, title="Utilisation vs routing resource use (global route)", labels=dict(util_target="target utilisation (%)", value="%")).update_layout(height=300, margin=dict(l=10, r=10, t=50, b=10)), use_container_width=True)

# --------------------------------------------------------------------------- Explorer
with tabs[5]:
    st.subheader("Design configuration explorer")
    st.caption("Every point is a real, completed flow run (no interpolation).")
    grp = st.multiselect("Experiment groups", sorted(DF.group.unique()), default=sorted(DF.group.unique()))
    sub = DF[DF.group.isin(grp)]
    xs = {"Target clock (MHz)": "target_mhz", "Area (um2)": "design_area_um2", "Power (mW)": "power_mw", "Setup slack (ns)": "setup_worst_slack_ns", "Utilisation target (%)": "util_target"}
    c = st.columns(2)
    xl = c[0].selectbox("X", list(xs), index=1)
    yl = c[1].selectbox("Y", list(xs), index=2)
    fig = px.scatter(sub, x=xs[xl], y=xs[yl], color="group", symbol="closed", hover_name="name", hover_data=["policy", "DEPTH", "util_target", "setup_worst_slack_ns"], height=420)
    st.plotly_chart(fig, use_container_width=True)
    show = ["name", "group", "policy", "DEPTH", "REG_FLAGS", "target_mhz", "util_target", "abc_mode", "mux_map", "setup_worst_slack_ns", "hold_worst_slack_ns", "closed", "design_area_um2", "power_mw", "fmax_est_mhz", "gr_usage_pct", "drc_violations"]
    st.dataframe(sub[show], hide_index=True, use_container_width=True)
    st.markdown("**Compare two runs**")
    c = st.columns(2)
    a = c[0].selectbox("Run A", DF.name, index=list(DF.name).index(BASE))
    b = c[1].selectbox("Run B", DF.name, index=list(DF.name).index(OPT))
    for line in study.explain(DF[DF.name == a].iloc[0].to_dict(), DF[DF.name == b].iloc[0].to_dict()):
        st.markdown(f"- {line}")

# --------------------------------------------------------------------------- Reports
with tabs[6]:
    st.subheader("Downloadable engineering reports")
    pick = st.selectbox("Run", [OPT, BASE] + [n for n in DF.name if n not in (OPT, BASE)])
    ft = load_feat(pick)
    md = report.run_report(RAW[pick], ft["signoff"], ft["corners"], ft["gls"], ft["critical_path"])
    c = st.columns(3)
    c[0].download_button("Run report (.md)", md, file_name=f"siliconflow_{pick}.md", mime="text/markdown", use_container_width=True)
    c[1].download_button("All runs (.csv)", DF.to_csv(index=False), file_name="siliconflow_runs.csv", mime="text/csv", use_container_width=True)
    c[2].download_button("Run metrics (.json)", json.dumps(RAW[pick], indent=1), file_name=f"{pick}_metrics.json", mime="application/json", use_container_width=True)
    rd = RUNS / pick
    if rd.exists():
        st.download_button("Raw tool reports (.zip)", report.zip_reports(rd), file_name=f"{pick}_raw_reports.zip", mime="application/zip")
    with st.expander("Preview report", expanded=False):
        st.markdown(md)

# --------------------------------------------------------------------------- Verification
with tabs[7]:
    st.subheader("What was verified - and what was not")
    v = json.loads((ROOT / "results/verification.json").read_text())
    st.dataframe(pd.DataFrame(v["checks"]), hide_index=True, use_container_width=True)
    st.markdown("**Limitations**")
    for l in S["limitations"]:
        st.markdown(f"- {l}")

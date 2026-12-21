#!/usr/bin/env python3
"""Draw docs/figures/architecture.png and docs/figures/pd_flow.png (matplotlib only)."""
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch

OUT = Path(__file__).resolve().parent.parent / "docs/figures"
OUT.mkdir(parents=True, exist_ok=True)
NAVY, BLUE, TEAL, AMBER, GREY, RED = "#17324d", "#2f6fb0", "#1f8a8a", "#d9962b", "#eef2f6", "#b5473a"


def box(ax, x, y, w, h, text, fc=BLUE, tc="white", fs=9, ec=None, weight="bold"):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.02,rounding_size=0.08", fc=fc, ec=ec or fc, lw=1.2))
    ax.text(x + w / 2, y + h / 2, text, ha="center", va="center", color=tc, fontsize=fs, fontweight=weight, linespacing=1.25)


def arrow(ax, p, q, color=NAVY, style="-|>", lw=1.4, rad=0.0, ls="-"):
    ax.add_patch(FancyArrowPatch(p, q, arrowstyle=style, mutation_scale=11, color=color, lw=lw, connectionstyle=f"arc3,rad={rad}", linestyle=ls))


def architecture():
    fig, ax = plt.subplots(figsize=(11.5, 5.6), dpi=150)
    ax.set_xlim(0, 12); ax.set_ylim(0, 6); ax.axis("off")
    ax.text(0.1, 5.75, "SiliconFlow packet scheduler  -  sf_sched (N = 4 ports, W = 32-bit beats, FIFO depth 8)", fontsize=11, fontweight="bold", color=NAVY)
    ys = [4.1, 3.0, 1.9, 0.8]
    for i, y in enumerate(ys):
        box(ax, 0.2, y, 1.5, 0.75, f"port {i}\nin_valid / data / eop", fc=GREY, tc=NAVY, fs=8)
        box(ax, 2.3, y, 2.1, 0.75, f"sf_fifo {i}\n8 x 33 b flop array\nptr / flags", fc=TEAL, fs=8)
        arrow(ax, (1.7, y + 0.37), (2.3, y + 0.37))
        arrow(ax, (4.4, y + 0.37), (5.55, 3.15 + (0.37 - 0.18 * (i - 1.5))), color=NAVY)
        arrow(ax, (2.3, y + 0.12), (1.7, y + 0.12), color=AMBER, ls="--", lw=1.1)
    ax.text(1.95, 0.35, "in_ready = !full  (back-pressure to the source)", fontsize=7.5, color=AMBER, ha="center")
    box(ax, 5.55, 2.0, 1.25, 2.3, "4 : 1\nbeat mux\nsel = gnt_idx", fc=BLUE, fs=8.5)
    box(ax, 5.0, 4.75, 2.4, 0.85, "sf_arbiter\nPOLICY: RR | strict | WRR\nlock-until-EOP", fc=NAVY, fs=8.5)
    for y in ys:
        arrow(ax, (4.0, y + 0.75), (5.0, 5.1), color=AMBER, lw=0.8, rad=-0.08)
    ax.text(3.55, 5.45, "req[i] = !empty[i]", fontsize=7.5, color=AMBER)
    arrow(ax, (6.2, 4.75), (6.2, 4.3), color=NAVY)
    ax.text(6.3, 4.45, "gnt_idx", fontsize=7.5, color=NAVY)
    box(ax, 7.6, 2.55, 1.5, 1.2, "egress\nregister\n(data, eop,\nport id)", fc=TEAL, fs=8)
    arrow(ax, (6.8, 3.15), (7.6, 3.15))
    box(ax, 9.7, 2.55, 1.9, 1.2, "out_valid / out_data\nout_eop / out_port\nout_ready", fc=GREY, tc=NAVY, fs=8)
    arrow(ax, (9.1, 3.15), (9.7, 3.15))
    arrow(ax, (10.65, 2.55), (10.65, 1.55), color=AMBER, ls="--", lw=1.1)
    box(ax, 8.2, 0.75, 3.4, 0.8, "advance = gnt_valid & (!out_valid | out_ready)\n-> pop selected FIFO, update arbiter state", fc="white", tc=NAVY, ec=AMBER, fs=7.8, weight="normal")
    arrow(ax, (8.2, 1.15), (4.9, 4.6), color=AMBER, ls="--", lw=0.9, rad=0.25)
    ax.text(7.75, 4.1, "critical loop:\nptr -> empty -> arbitrate -> advance -> pop/update", fontsize=7.5, color=RED, ha="left")
    fig.savefig(OUT / "architecture.png", bbox_inches="tight"); plt.close(fig)


def pd_flow():
    fig, ax = plt.subplots(figsize=(11.5, 5.2), dpi=150)
    ax.set_xlim(0, 12); ax.set_ylim(0, 5.4); ax.axis("off")
    ax.text(0.1, 5.15, "RTL-to-GDSII flow (all stages executed with open-source tools; SKY130A sky130_fd_sc_hd, tt_025C_1v80)", fontsize=11, fontweight="bold", color=NAVY)
    row1 = [("RTL\nSystemVerilog", GREY, NAVY), ("Verilator lint\nIcarus sim\nmutation check", TEAL, "white"), ("Yosys\nsynthesis + ABC", BLUE, "white"),
            ("Gate-level sim\nvs RTL trace", TEAL, "white")]
    row2 = [("Floorplan\nIO pins, taps\nPDN (met1/4/5)", BLUE, "white"), ("Global place\n+ repair_design\n+ legalise", BLUE, "white"), ("CTS\n+ repair_timing\n(setup, hold)", BLUE, "white"),
            ("Global route\n+ detailed route\n(TritonRoute)", BLUE, "white")]
    row3 = [("OpenRCX\nSPEF extraction", AMBER, "white"), ("OpenSTA\nWNS/TNS, paths\nmulti-corner", AMBER, "white"), ("Power\nvectorless", AMBER, "white"), ("Fill + GDSII\n(Magic)", BLUE, "white")]
    row4 = [("Magic DRC", RED, "white"), ("Magic extract\n+ Netgen LVS", RED, "white"), ("Python analysis\nPPA sweeps", NAVY, "white"), ("Streamlit\ndashboard + reports", NAVY, "white")]
    def draw(row, y, label):
        xs = [0.25 + i * 2.95 for i in range(4)]
        for (t, fc, tc), x in zip(row, xs):
            box(ax, x, y, 2.45, 0.95, t, fc=fc, tc=tc, fs=8.5)
        for a, b in zip(xs, xs[1:]):
            arrow(ax, (a + 2.45, y + 0.47), (b, y + 0.47))
        ax.text(0.05, y + 1.02, label, fontsize=7.5, color=GREY if False else "#667", style="italic")
        return xs
    x1 = draw(row1, 3.95, "1  design + verification")
    x2 = draw(row2, 2.65, "2  physical design (OpenROAD)")
    x3 = draw(row3, 1.35, "3  parasitics, timing, power, layout")
    x4 = draw(row4, 0.05, "4  checks + analysis")
    for ya, yb in ((3.95, 3.6), (2.65, 2.3), (1.35, 1.0)):
        arrow(ax, (x1[3] + 1.2, ya), (x1[3] + 1.2, yb + 0.0), rad=0.0)
    fig.savefig(OUT / "pd_flow.png", bbox_inches="tight"); plt.close(fig)


if __name__ == "__main__":
    architecture(); pd_flow()
    print("wrote", OUT)

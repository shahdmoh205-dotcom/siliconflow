"""Physical-layout views rendered from the real routed DEF (cells, wires, clock tree, congestion, critical path)."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.collections import LineCollection, PatchCollection
from matplotlib.patches import Rectangle

from . import parse
from .config import pdk_root

# nominal track pitch (um) and preferred direction per routing layer (sky130 tech LEF)
LAYER_PITCH = {"li1": 0.46, "met1": 0.34, "met2": 0.46, "met3": 0.68, "met4": 0.92, "met5": 3.40}
LAYER_DIR = {"li1": "V", "met1": "H", "met2": "V", "met3": "H", "met4": "V", "met5": "H"}
LAYER_COLOR = {"li1": "#9467bd", "met1": "#1f77b4", "met2": "#d62728", "met3": "#2ca02c", "met4": "#ff7f0e", "met5": "#8c564b"}
CLASS_COLOR = {"flop": "#3b6fb6", "clock_tree": "#e0a100", "hold_buffer": "#d62728", "buffer": "#2ca02c",
               "logic": "#9aa5b1", "tap": "#e6e6e6", "mux": "#7b5ea7", "io_buffer": "#17becf"}
CLASS_LABEL = {"flop": "Flip-flops", "clock_tree": "Clock-tree buffers", "hold_buffer": "Hold-fix buffers", "buffer": "Timing/design buffers",
               "logic": "Combinational logic", "tap": "Tap cells", "mux": "Multiplexers"}


@lru_cache(maxsize=1)
def macro_sizes() -> dict[str, tuple[float, float]]:
    lef = (pdk_root() / "sky130A/libs.ref/sky130_fd_sc_hd/lef/sky130_fd_sc_hd.lef").read_text()
    out = {}
    for m in re.finditer(r"MACRO (\S+)(.*?)END \1", lef, re.S):
        s = re.search(r"SIZE ([\d.]+) BY ([\d.]+)", m.group(2))
        if s:
            out[m.group(1)] = (float(s.group(1)), float(s.group(2)))
    return out


def cell_class(name: str, master: str) -> str:
    if "tapvpwrvgnd" in master or name.startswith("TAP"):
        return "tap"
    if re.match(r"(clkbuf|clkload|clkinv)", name):
        return "clock_tree"
    if name.startswith("hold"):
        return "hold_buffer"
    if re.search(r"__(df|edf|sdf)", master):
        return "flop"
    if re.match(r"(wire|rebuffer|split|max_cap|max_length|load_slew|fanout|input|output)", name) or re.search(r"__(buf|clkbuf)_", master):
        return "buffer"
    if "__mux" in master:
        return "mux"
    return "logic"


@dataclass
class Layout:
    die: tuple[float, float, float, float]
    names: list[str]
    masters: list[str]
    x: np.ndarray
    y: np.ndarray
    w: np.ndarray
    h: np.ndarray
    cls: list[str]
    segs: dict[str, np.ndarray] = field(default_factory=dict)       # layer -> (n,4) x1,y1,x2,y2
    clock_segs: np.ndarray | None = None
    pins: list[tuple[str, str, float, float]] = field(default_factory=list)

    @classmethod
    def from_def(cls, path: str | Path) -> "Layout":
        d = parse.parse_def(path)
        sizes = macro_sizes()
        names, masters, xs, ys, ws, hs, cl = [], [], [], [], [], [], []
        for name, master, x, y, orient, status in d["components"]:
            w, h = sizes.get(master, (0.46, 2.72))
            names.append(name); masters.append(master); xs.append(x); ys.append(y); ws.append(w); hs.append(h)
            cl.append(cell_class(name, master))
        segs: dict[str, list] = {}
        clk = []
        for layer, x1, y1, x2, y2, kind in d["segments"]:
            if kind == "power":
                continue
            segs.setdefault(layer, []).append((x1, y1, x2, y2))
            if kind == "clock":
                clk.append((x1, y1, x2, y2))
        return cls(tuple(d["die"]), names, masters, np.array(xs), np.array(ys), np.array(ws), np.array(hs), cl,
                   {k: np.array(v, dtype=np.float32) for k, v in segs.items()}, np.array(clk, dtype=np.float32) if clk else None, d["pins"])

    # -------- compact persistence (for the dashboard) --------
    def save(self, path: str | Path):
        arrs = {"die": np.array(self.die), "x": self.x.astype(np.float32), "y": self.y.astype(np.float32), "w": self.w.astype(np.float32),
                "h": self.h.astype(np.float32), "cls": np.array(self.cls), "names": np.array(self.names), "masters": np.array(self.masters)}
        for k, v in self.segs.items():
            arrs[f"seg_{k}"] = v
        if self.clock_segs is not None:
            arrs["clock_segs"] = self.clock_segs
        arrs["pin_names"] = np.array([p[0] for p in self.pins]); arrs["pin_dir"] = np.array([p[1] for p in self.pins])
        arrs["pin_xy"] = np.array([[p[2], p[3]] for p in self.pins], dtype=np.float32)
        np.savez_compressed(path, **arrs)

    @classmethod
    def load(cls, path: str | Path) -> "Layout":
        z = np.load(path, allow_pickle=False)
        segs = {k[4:]: z[k] for k in z.files if k.startswith("seg_")}
        pins = [(str(n), str(d), float(xy[0]), float(xy[1])) for n, d, xy in zip(z["pin_names"], z["pin_dir"], z["pin_xy"])]
        return cls(tuple(float(v) for v in z["die"]), [str(s) for s in z["names"]], [str(s) for s in z["masters"]], z["x"], z["y"], z["w"], z["h"],
                   [str(s) for s in z["cls"]], segs, z["clock_segs"] if "clock_segs" in z.files else None, pins)

    # -------- analysis --------
    def congestion(self, bin_um: float = 10.0) -> dict:
        """Routed wire length per bin / nominal track capacity per bin, per layer (preferred direction), 0..>1."""
        x0, y0, x1, y1 = self.die
        nx, ny = int(np.ceil((x1 - x0) / bin_um)), int(np.ceil((y1 - y0) / bin_um))
        out = {}
        for layer, s in self.segs.items():
            g = np.zeros((ny, nx))
            horiz = np.abs(s[:, 2] - s[:, 0]) >= np.abs(s[:, 3] - s[:, 1])
            for h_sel in (True, False):
                sel = s[horiz == h_sel]
                if not len(sel):
                    continue
                # split each segment into bin-sized pieces (sample every 0.5 bin along the segment)
                lens = np.abs(sel[:, 2] - sel[:, 0]) + np.abs(sel[:, 3] - sel[:, 1])
                n = np.maximum(1, np.ceil(lens / (bin_um / 2)).astype(int))
                for seg, ln, k in zip(sel, lens, n):
                    t = (np.arange(k) + 0.5) / k
                    px = seg[0] + (seg[2] - seg[0]) * t
                    py = seg[1] + (seg[3] - seg[1]) * t
                    ix = np.clip(((px - x0) / bin_um).astype(int), 0, nx - 1)
                    iy = np.clip(((py - y0) / bin_um).astype(int), 0, ny - 1)
                    np.add.at(g, (iy, ix), ln / k)
            cap = (bin_um * bin_um) / LAYER_PITCH[layer]          # um of wire per bin if every track were used
            out[layer] = g / cap
        total = sum(out.values()) if out else np.zeros((ny, nx))
        return {"bin_um": bin_um, "layers": out, "total": total, "origin": (x0, y0)}

    def congestion_summary(self, bin_um: float = 10.0) -> dict:
        c = self.congestion(bin_um)
        d = {}
        for layer, g in c["layers"].items():
            d[layer] = {"peak": float(g.max()), "p95": float(np.percentile(g, 95)), "mean": float(g.mean())}
        core = np.array([v.mean() for v in [c["total"]]])
        # single congestion figure: worst-layer 95th-percentile bin usage and share of bins above 60 % on any layer
        stack = np.stack(list(c["layers"].values())) if c["layers"] else np.zeros((1, 1, 1))
        mx = stack.max(axis=0)
        return {"by_layer": d, "peak_any_layer": float(mx.max()), "p95_any_layer": float(np.percentile(mx, 95)),
                "bins_over_60pct": float((mx > 0.6).mean()), "bins_over_80pct": float((mx > 0.8).mean()), "bin_um": bin_um}


# ------------------------------------------------------------------------------ rendering
def _setup(ax, lay: Layout, window=None, title=None):
    x0, y0, x1, y1 = lay.die
    wx0, wy0, wx1, wy1 = window or (x0, y0, x1, y1)
    ax.set_xlim(wx0, wx1); ax.set_ylim(wy0, wy1); ax.set_aspect("equal")
    ax.add_patch(Rectangle((x0, y0), x1 - x0, y1 - y0, fill=False, ec="#222", lw=1.2))
    ax.tick_params(labelsize=7)
    ax.set_xlabel("x (um)", fontsize=8); ax.set_ylabel("y (um)", fontsize=8)
    if title:
        ax.set_title(title, fontsize=10)


def _in_window(lay, window):
    if not window:
        return np.ones(len(lay.x), bool)
    wx0, wy0, wx1, wy1 = window
    return (lay.x + lay.w >= wx0) & (lay.x <= wx1) & (lay.y + lay.h >= wy0) & (lay.y <= wy1)


def draw_cells(ax, lay: Layout, window=None, classes=None, alpha=0.9):
    sel = _in_window(lay, window)
    for c in CLASS_COLOR:
        if classes is not None and c not in classes:
            continue
        idx = np.where(sel & (np.array(lay.cls) == c))[0]
        if not len(idx):
            continue
        rects = [Rectangle((lay.x[i], lay.y[i]), lay.w[i], lay.h[i]) for i in idx]
        ax.add_collection(PatchCollection(rects, fc=CLASS_COLOR[c], ec="none" if len(idx) > 2000 else "#00000022", lw=0.2, alpha=alpha, label=CLASS_LABEL.get(c, c)))


def draw_routes(ax, lay: Layout, layers=None, window=None, lw=0.35, alpha=0.8):
    for layer, s in lay.segs.items():
        if layers is not None and layer not in layers:
            continue
        if window:
            wx0, wy0, wx1, wy1 = window
            m = (np.maximum(s[:, 0], s[:, 2]) >= wx0) & (np.minimum(s[:, 0], s[:, 2]) <= wx1) & (np.maximum(s[:, 1], s[:, 3]) >= wy0) & (np.minimum(s[:, 1], s[:, 3]) <= wy1)
            s = s[m]
        ax.add_collection(LineCollection(s.reshape(-1, 2, 2)[:, :, :] if False else [((a, b), (c, d)) for a, b, c, d in s], colors=LAYER_COLOR[layer], linewidths=lw, alpha=alpha, label=layer))


def draw_pins(ax, lay: Layout):
    for name, d, x, y in lay.pins:
        ax.plot(x, y, marker="s", ms=2.0, color="#111" if d == "INPUT" else "#c00", lw=0)


def render(lay: Layout, mode: str = "cells", window=None, path_insts: list[str] | None = None, figsize=(7, 7), dpi=130, title=None, bin_um=10.0):
    """mode: cells | routing | cells+routing | clock | congestion | path"""
    fig, ax = plt.subplots(figsize=figsize, dpi=dpi)
    _setup(ax, lay, window, title)
    if mode == "cells":
        draw_cells(ax, lay, window)
        draw_pins(ax, lay)
        ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.1), ncol=3, fontsize=7, frameon=False)
    elif mode == "routing":
        draw_cells(ax, lay, window, classes=["flop", "logic", "mux", "buffer", "clock_tree", "hold_buffer"], alpha=0.12)
        draw_routes(ax, lay, window=window)
        ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.1), ncol=5, fontsize=7, frameon=False, handles=[plt.Line2D([], [], color=LAYER_COLOR[k], lw=2, label=k) for k in LAYER_COLOR if k in lay.segs])
    elif mode == "clock":
        draw_cells(ax, lay, window, classes=["flop", "logic", "mux"], alpha=0.10)
        draw_cells(ax, lay, window, classes=["clock_tree"], alpha=1.0)
        if lay.clock_segs is not None:
            ax.add_collection(LineCollection([((a, b), (c, d)) for a, b, c, d in lay.clock_segs], colors="#e0a100", linewidths=0.6, alpha=0.9))
        fl = np.array(lay.cls) == "flop"
        ax.plot(lay.x[fl] + lay.w[fl] / 2, lay.y[fl] + lay.h[fl] / 2, ".", ms=1.5, color="#3b6fb6")
    elif mode == "congestion":
        c = lay.congestion(bin_um)
        stack = np.stack(list(c["layers"].values()))
        g = stack.max(axis=0)
        x0, y0, x1, y1 = lay.die
        im = ax.imshow(g, origin="lower", extent=(x0, x0 + g.shape[1] * bin_um, y0, y0 + g.shape[0] * bin_um), cmap="inferno", vmin=0, vmax=max(1.0, float(g.max())), interpolation="nearest")
        cb = fig.colorbar(im, ax=ax, fraction=0.046, pad=0.04)
        cb.set_label("worst-layer track usage (routed wire / nominal capacity)", fontsize=7); cb.ax.tick_params(labelsize=7)
    elif mode == "path":
        draw_cells(ax, lay, window, alpha=0.20)
        if path_insts:
            idx = {n: i for i, n in enumerate(lay.names)}
            pts = [(lay.x[idx[n]] + lay.w[idx[n]] / 2, lay.y[idx[n]] + lay.h[idx[n]] / 2) for n in path_insts if n in idx]
            if len(pts) > 1:
                xs, ys = zip(*pts)
                ax.plot(xs, ys, "-", color="#d62728", lw=1.6, alpha=0.95)
                ax.plot(xs, ys, "o", color="#d62728", ms=3.5)
                ax.plot(xs[0], ys[0], "o", color="#2ca02c", ms=7, label="launch")
                ax.plot(xs[-1], ys[-1], "*", color="#9467bd", ms=11, label="capture")
                ax.legend(loc="upper right", fontsize=7)
    return fig


def save_png(fig, path):
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)


def asset_set(run_dir: Path, out_dir: Path, critical_path_insts: list[str] | None = None, full: bool = True) -> dict:
    """Render the standard picture set for one run from its final DEF; returns summary + paths."""
    out_dir.mkdir(parents=True, exist_ok=True)
    lay = Layout.from_def(run_dir / "results/final.def")
    summ = lay.congestion_summary()
    cong = lay.congestion()
    (out_dir / "congestion.json").write_text(json.dumps({
        "bin_um": cong["bin_um"], "die": lay.die,
        "layers": {k: np.round(v, 3).tolist() for k, v in cong["layers"].items()},
    }))
    save_png(render(lay, "congestion", title="Routing congestion (post detailed route)"), out_dir / "congestion.png")
    if full:
        save_png(render(lay, "cells", title="Placed cells by class"), out_dir / "cells.png")
        save_png(render(lay, "routing", title="Detailed routing by layer"), out_dir / "routing.png")
        save_png(render(lay, "clock", title="Clock tree"), out_dir / "clock.png")
        if critical_path_insts:
            save_png(render(lay, "path", path_insts=critical_path_insts, title="Critical path overlay"), out_dir / "path.png")
        lay.save(out_dir / "layout.npz")
    return {"congestion": summ, "die": lay.die, "n_cells": len(lay.names)}

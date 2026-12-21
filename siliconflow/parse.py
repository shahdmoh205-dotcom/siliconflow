"""Parsers for the raw tool outputs (Yosys stat, OpenROAD/OpenSTA log sections, DEF).

Every number in results/ comes from these parsers reading unmodified tool output that is stored next to it,
so tests can re-parse the stored reports and compare with the stored metrics.
"""
from __future__ import annotations

import re
from pathlib import Path

FLOAT = r"[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?"


# ----------------------------------------------------------------------------- log sectioning
def split_sections(log: str) -> dict[str, str]:
    return {m.group(1): m.group(2) for m in re.finditer(r"@@BEGIN (\S+)\n(.*?)@@END \1", log, re.S)}


def parse_snaps(log: str) -> dict[str, dict[str, float]]:
    out = {}
    for m in re.finditer(r"@@SNAP (\w+) wns_setup=(\S+) tns_setup=(\S+) wns_hold=(\S+) tns_hold=(\S+)", log):
        out[m.group(1)] = dict(zip(("wns_setup", "tns_setup", "wns_hold", "tns_hold"), map(float, m.groups()[1:])))
    return out


def stage_times(log: str) -> dict[str, int]:
    """seconds spent in each STAGE (needs '@@T <epoch>' markers)."""
    marks = [(m.group(1), int(m.group(2))) for m in re.finditer(r"#### STAGE (\S+) @@T (\d+)", log)]
    end = re.search(r"PD_DONE @@T (\d+)", log)
    if end:
        marks.append(("end", int(end.group(1))))
    return {marks[i][0]: marks[i + 1][1] - marks[i][1] for i in range(len(marks) - 1)}


# ----------------------------------------------------------------------------- yosys
def parse_synth_stat(text: str) -> dict:
    area = re.search(r"Chip area for module '[^']+': (%s)" % FLOAT, text)
    seq = re.search(r"of which used for sequential elements: (%s) \((%s)%%\)" % (FLOAT, FLOAT), text)
    cells = re.search(r"Number of cells:\s+(\d+)", text)
    hist = {m.group(1): int(m.group(2)) for m in re.finditer(r"^\s+(sky130_fd_sc_hd__\w+)\s+(\d+)\s*$", text, re.M)}
    flops = sum(v for k, v in hist.items() if re.search(r"__(df|edf|sdf)", k))
    return {
        "synth_area_um2": float(area.group(1)) if area else None,
        "synth_seq_area_um2": float(seq.group(1)) if seq else None,
        "synth_cells": int(cells.group(1)) if cells else None,
        "flops": flops,
        "cell_hist": hist,
    }


# ----------------------------------------------------------------------------- STA reports
def parse_area(text: str) -> tuple[float, float] | None:
    m = re.search(r"Design area (%s) u\^2 (%s)%% utilization" % (FLOAT, FLOAT), text)
    return (float(m.group(1)), float(m.group(2))) if m else None


_END_RE = re.compile(r"^(\S+)\s+\((\S+)\)\s+(%s)\s+(%s)\s+(%s) \((MET|VIOLATED)\)" % (FLOAT, FLOAT, FLOAT), re.M)


def parse_endpoints(text: str) -> list[dict]:
    return [
        {"endpoint": m.group(1), "cell": m.group(2), "required": float(m.group(3)), "actual": float(m.group(4)), "slack": float(m.group(5))}
        for m in _END_RE.finditer(text)
    ]


def worst_slack_from_end(text: str) -> float | None:
    e = parse_endpoints(text)
    return min(x["slack"] for x in e) if e else None


def parse_power(text: str) -> dict:
    out = {}
    for name in ("Sequential", "Combinational", "Macro", "Pad", "Total"):
        m = re.search(r"^%s\s+(%s)\s+(%s)\s+(%s)\s+(%s)" % (name, FLOAT, FLOAT, FLOAT, FLOAT), text, re.M)
        if m:
            i, s, l, t = (float(x) for x in m.groups())
            out[name.lower()] = {"internal_mw": i * 1e3, "switching_mw": s * 1e3, "leakage_mw": l * 1e3, "total_mw": t * 1e3}
    return out


def parse_skew(text: str) -> dict:
    nums = re.findall(r"^\s*(%s)\s+(%s)\s+(%s)\s*$" % (FLOAT, FLOAT, FLOAT), text, re.M)
    lat = re.findall(r"^\s+(%s)\s*$" % FLOAT, text, re.M)
    d = {}
    if nums:
        d["skew_ns"] = float(nums[-1][2])
    if len(lat) >= 2:
        d["latency_max_ns"], d["latency_min_ns"] = float(lat[0]), float(lat[1])
    return d


def parse_cell_usage(text: str) -> dict:
    """Instance census printed by flow/sta_reports.tcl: 'CLASS <name> <n>' and 'MASTER <cell> <n>' lines."""
    classes = {m.group(1): int(m.group(2)) for m in re.finditer(r"^CLASS (\S+) (\d+)", text, re.M)}
    masters = {m.group(1): int(m.group(2)) for m in re.finditer(r"^MASTER (\S+) (\d+)", text, re.M)}
    return {"classes": classes, "total_instances": sum(classes.values()), "masters": masters}


# ----------------------------------------------------------------------------- global / detailed route
def parse_groute(log: str) -> dict:
    sec = log.split("Final congestion report:")[-1]
    layers = {}
    for m in re.finditer(r"^(li1|met\d)\s+(\d+)\s+(\d+)\s+(%s)%%\s+(\d+) /\s*(\d+) /\s*(\d+)" % FLOAT, sec, re.M):
        layers[m.group(1)] = {"resource": int(m.group(2)), "demand": int(m.group(3)), "usage_pct": float(m.group(4)),
                              "overflow_h": int(m.group(5)), "overflow_v": int(m.group(6)), "overflow_total": int(m.group(7))}
    tot = re.search(r"^Total\s+(\d+)\s+(\d+)\s+(%s)%%\s+(\d+) /\s*(\d+) /\s*(\d+)" % FLOAT, sec, re.M)
    d = {"layers": layers}
    if tot:
        d.update(resource=int(tot.group(1)), demand=int(tot.group(2)), usage_pct=float(tot.group(3)),
                 overflow_total=int(tot.group(6)))
    m = re.search(r"GRT-0018\] Total wirelength: (\d+) um", log)
    if m:
        d["gr_wirelength_um"] = int(m.group(1))
    m = re.search(r"GRT-0014\] Routed nets: (\d+)", log)
    if m:
        d["routed_nets"] = int(m.group(1))
    return d


def parse_droute(log: str) -> dict:
    d = {}
    viol = [int(x) for x in re.findall(r"Number of violations = (\d+)", log)]
    if viol:
        d["drc_violations_final_iter"] = viol[-1]
        d["drc_by_iteration"] = viol
    wl = re.findall(r"Total wire length = (\d+) um", log)
    if wl:
        d["wirelength_um"] = int(wl[-1])
    last = log.rfind("Total wire length = ")
    tail = log[last:] if last >= 0 else ""
    d["wl_by_layer_um"] = {m.group(1): int(m.group(2)) for m in re.finditer(r"Total wire length on LAYER (\w+) = (\d+) um", tail)}
    m = re.search(r"Total number of vias = (\d+)", tail)
    if m:
        d["vias"] = int(m.group(1))
    return d


def parse_antenna(log: str) -> dict:
    d = {}
    m = re.search(r"ANT-0002\] Found (\d+) net violations in (\d+) nets", log)
    if m:
        d["antenna_net_violations"], d["antenna_nets_checked"] = int(m.group(1)), int(m.group(2))
    m = re.search(r"ANT-0001\] Found (\d+) pin violations", log)
    if m:
        d["antenna_pin_violations"] = int(m.group(1))
    return d


def count_violators(text: str) -> dict:
    """max_slew / max_capacitance / max_fanout violators from report_check_types -violators (empty = none)."""
    return {
        "max_slew_violations": len(re.findall(r"\(VIOLATED\)", _section(text, "max slew"))),
        "max_cap_violations": len(re.findall(r"\(VIOLATED\)", _section(text, "max capacitance"))),
        "max_fanout_violations": len(re.findall(r"\(VIOLATED\)", _section(text, "max fanout"))),
    }


def _section(text: str, title: str) -> str:
    m = re.search(r"^%s\n(.*?)(?=^max |\Z)" % re.escape(title), text, re.M | re.S)
    return m.group(1) if m else ""


# ----------------------------------------------------------------------------- DEF (layout)
def parse_def(path: str | Path) -> dict:
    """Minimal DEF reader: die area, placed components, routed wire segments by layer, pins, via counts."""
    txt = Path(path).read_text()
    units = int(re.search(r"UNITS DISTANCE MICRONS (\d+)", txt).group(1))
    die = [int(v) / units for v in re.search(r"DIEAREA \( (-?\d+) (-?\d+) \) \( (-?\d+) (-?\d+) \)", txt).groups()]
    comps = []
    cs = re.search(r"COMPONENTS \d+ ;(.*?)END COMPONENTS", txt, re.S)
    for m in re.finditer(r"- (\S+) (\S+)(?: \+ SOURCE \w+)? \+ (PLACED|FIXED) \( (-?\d+) (-?\d+) \) (\w+)", cs.group(1) if cs else ""):
        comps.append((m.group(1), m.group(2), int(m.group(4)) / units, int(m.group(5)) / units, m.group(6), m.group(3)))
    pins = []
    ps = re.search(r"PINS \d+ ;(.*?)END PINS", txt, re.S)
    for m in re.finditer(r"- (\S+) \+ NET \S+ \+ DIRECTION (\w+).*?\+ (?:PLACED|FIXED) \( (-?\d+) (-?\d+) \)", ps.group(1) if ps else "", re.S):
        pins.append((m.group(1), m.group(2), int(m.group(3)) / units, int(m.group(4)) / units))
    segs = []   # (layer, x1, y1, x2, y2, net_kind)
    ns = re.search(r"\nNETS \d+ ;(.*?)END NETS", txt, re.S)
    if ns:
        for net in re.split(r"\n\s*- ", ns.group(1))[1:]:
            name = net.split(None, 1)[0]
            kind = "clock" if re.search(r"USE CLOCK", net) else ("power" if name in ("VPWR", "VGND") else "signal")
            for m in re.finditer(r"(?:ROUTED|NEW) (met\d|li1)(?: \( (?:\*|-?\d+) (?:\*|-?\d+)(?: \d+)? \))+", net):
                layer = m.group(1)
                pts = re.findall(r"\( (\*|-?\d+) (\*|-?\d+)(?: \d+)? \)", m.group(0))
                cx = cy = None
                path = []
                for sx, sy in pts:
                    cx = cx if sx == "*" else int(sx)
                    cy = cy if sy == "*" else int(sy)
                    path.append((cx / units, cy / units))
                for a, b in zip(path, path[1:]):
                    if a != b:
                        segs.append((layer, a[0], a[1], b[0], b[1], kind))
    return {"units": units, "die": die, "components": comps, "pins": pins, "segments": segs}


# ----------------------------------------------------------------------------- timing paths
_PATH_LINE = re.compile(
    r"^\s*(?:(?P<fanout>\d+)\s+)?(?:(?P<cap>%s)\s+)?(?:(?P<slew>%s)\s+)?(?P<delay>%s)\s+(?P<time>%s)\s+(?P<edge>[\^v])\s+(?P<pin>\S+)\s+\((?P<cell>[^)]+)\)" % (FLOAT, FLOAT, FLOAT, FLOAT))


def parse_paths(text: str) -> list[dict]:
    """Parse OpenSTA report_checks output into path dicts with launch/capture details (first N paths)."""
    paths = []
    for blk in re.split(r"(?=^Startpoint:)", text, flags=re.M):
        if not blk.startswith("Startpoint:"):
            continue
        sp = re.search(r"Startpoint: (\S+) \(([^)]*)\)", blk)
        ep = re.search(r"Endpoint: (\S+) \(([^)]*)\)", blk)
        grp = re.search(r"Path Group: (\S+)", blk)
        typ = re.search(r"Path Type: (\w+)", blk)
        slack = re.search(r"(%s)\s+slack \((MET|VIOLATED)\)" % FLOAT, blk)
        # data path = lines up to 'data arrival time'
        arr = blk.split("data arrival time")[0]
        stages = []
        for line in arr.splitlines():
            m = _PATH_LINE.match(line)
            if m:
                d = m.groupdict()
                stages.append({"pin": d["pin"], "cell": d["cell"], "edge": d["edge"], "delay": float(d["delay"]), "time": float(d["time"]),
                               "slew": float(d["slew"]) if d["slew"] else None, "cap": float(d["cap"]) if d["cap"] else None,
                               "fanout": int(d["fanout"]) if d["fanout"] else None})
        # clock-path part: everything up to and including the launching flop CLK pin
        cap_part = blk.split("data arrival time", 1)[1] if "data arrival time" in blk else ""
        cap_stages = [m.groupdict() for m in (_PATH_LINE.match(l) for l in cap_part.splitlines()) if m]
        period = re.findall(r"^\s+(%s)\s+(%s)\s+clock \w+ \((rise|fall) edge\)" % (FLOAT, FLOAT), blk, re.M)
        paths.append({
            "startpoint": sp.group(1) if sp else None, "start_kind": sp.group(2) if sp else None,
            "endpoint": ep.group(1) if ep else None, "end_kind": ep.group(2) if ep else None,
            "group": grp.group(1) if grp else None, "type": typ.group(1) if typ else None,
            "slack": float(slack.group(1)) if slack else None, "stages": stages,
            "capture_clock_pins": [{"pin": c["pin"], "time": float(c["time"])} for c in cap_stages],
        })
    return paths


def path_instances(path: dict) -> list[str]:
    """Instance names along the data path (pins like _4244_/X -> _4244_), preserving order, without duplicates."""
    seen, out = set(), []
    for s in path["stages"]:
        pin = s["pin"]
        if "/" in pin:
            inst = pin.rsplit("/", 1)[0]
            if inst not in seen:
                seen.add(inst)
                out.append(inst)
    return out

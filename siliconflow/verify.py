"""Layout verification helpers: Magic (GDS, DRC, extraction) and Netgen (LVS) wrappers + netlist preparation."""
from __future__ import annotations

import json
import os
import re
import subprocess
import time
from pathlib import Path

from .config import ROOT, TOP, pdk_root, tool

POWER_PINS = {"VPWR", "VGND", "VPB", "VNB"}
POWER_RAIL = {"VPWR": "VPWR", "VGND": "VGND", "VPB": "VPWR", "VNB": "VGND"}   # body pins sit on the tap-cell rails


def cell_pin_lists() -> dict[str, list[str]]:
    sp = (pdk_root() / "sky130A/libs.ref/sky130_fd_sc_hd/spice/sky130_fd_sc_hd.spice").read_text()
    return {m.group(1): m.group(2).split() for m in re.finditer(r"^\.subckt (\S+) (.*)$", sp, re.M)}


def lvs_reference_netlist(verilog_in: Path, verilog_out: Path) -> dict:
    """Powered post-route Verilog -> LVS reference: unused signal pins get dangling nets (as in the extracted layout)
    and body pins VPB/VNB are tied to the rails the tap cells connect them to."""
    pins = cell_pin_lists()
    txt = verilog_in.read_text()
    n_nc = 0
    wires = []

    def fix(m):
        nonlocal n_nc
        cell, inst, body = m.group(1), m.group(2), m.group(3)
        have = set(re.findall(r"\.(\w+)\s*\(", body))
        add = []
        for p in pins.get(cell, []):
            if p in have:
                continue
            if p in POWER_RAIL:
                add.append(f".{p}({POWER_RAIL[p]})")      # cells added after the PDN step have no logical power connection
            elif p not in POWER_PINS:
                n_nc += 1
                w = f"_nc_{n_nc}_"
                wires.append(w)
                add.append(f".{p}({w})")
        body2 = body.rstrip()
        if add:
            body2 = body2 + (",\n    " if body2 else "") + ",\n    ".join(add)
        return f"{cell} {inst} ({body2});"

    out = re.sub(r"^\s*(sky130_fd_sc_hd__\w+)\s+(\S+)\s*\((.*?)\);", fix, txt, flags=re.S | re.M)
    out = out.replace("endmodule", "".join(f" wire {w};\n" for w in wires) + "endmodule")
    verilog_out.write_text(out)
    return {"dangling_pins": n_nc}


def _run(cmd, env, log: Path, cwd: Path, stdin: Path | None = None, timeout=3600):
    with open(log, "w") as f:
        fin = open(stdin) if stdin else None
        try:
            return subprocess.run(cmd, env=env, stdin=fin, stdout=f, stderr=subprocess.STDOUT, cwd=cwd, timeout=timeout)
        finally:
            if fin:
                fin.close()


def _env(run: Path) -> dict:
    e = dict(os.environ)
    e.update(PDK_ROOT=str(pdk_root()), PDK="sky130A", TZ="UTC", TOP=TOP, OUT_DIR=str(run), FLOW_DIR=str(ROOT / "flow"),
             DEF_FILE=str(run / "results/final_fill.def"), GDS_FILE=str(run / "results/final.gds"))
    return e


def run_signoff_checks(run: Path, do_lvs: bool = True) -> dict:
    """GDSII generation + Magic DRC + Magic extraction + Netgen LVS for one finished run directory."""
    run = run.resolve()
    res = run / "results"
    rep = run / "reports"
    scratch = run / "magic_scratch"
    scratch.mkdir(exist_ok=True)
    env = _env(run)
    rc = str(pdk_root() / "sky130A/libs.tech/magic/sky130A.magicrc")
    out = {}
    t0 = time.time()
    if not (res / "final_pnr_pwr.v").exists():
        _run([tool("openroad"), "-no_init", "-exit", str(ROOT / "flow/write_pwr.tcl")], env, run / "write_pwr.log", run)
    _run([tool("magic"), "-dnull", "-noconsole", "-rcfile", rc], env, run / "magic_gds.log", scratch, ROOT / "flow/magic_gds.tcl")
    log = (run / "magic_gds.log").read_text(errors="replace")
    m = re.search(r"Total DRC errors found: (\d+)", log)
    out["magic_drc_errors"] = int(m.group(1)) if m else None
    out["gds_written"] = "@@GDS_WRITTEN" in log
    out["gds_bytes"] = (res / "final.gds").stat().st_size if (res / "final.gds").exists() else 0
    out["gds_seconds"] = round(time.time() - t0, 1)
    if do_lvs and out["gds_written"]:
        t0 = time.time()
        _run([tool("magic"), "-dnull", "-noconsole", "-rcfile", rc], env, run / "magic_extract.log", scratch, ROOT / "flow/magic_extract.tcl")
        info = lvs_reference_netlist(res / "final_pnr_pwr.v", res / "final_pnr_lvs.v")
        env["REF_NETLIST"] = str(res / "final_pnr_lvs.v")
        _run([tool("netgen"), "-batch", "source", str(ROOT / "flow/lvs.tcl")], env, run / "lvs.log", scratch)
        lv = (run / "lvs.log").read_text(errors="replace")
        out["lvs_dangling_pins_normalised"] = info["dangling_pins"]
        out["lvs_match"] = bool(re.search(r"Circuits match uniquely|Circuits match with", lv)) and "do not match" not in lv
        out["lvs_final_line"] = next((l.strip() for l in lv.splitlines() if "Circuits match" in l or "do not match" in l), "")
        d = re.search(r"Circuit 1 contains (\d+) devices, Circuit 2 contains (\d+) devices", lv)
        n = re.search(r"Circuit 1 contains (\d+) nets,\s+Circuit 2 contains (\d+) nets", lv)
        out["lvs_devices"] = [int(d.group(1)), int(d.group(2))] if d else None
        out["lvs_nets"] = [int(n.group(1)), int(n.group(2))] if n else None
        out["lvs_seconds"] = round(time.time() - t0, 1)
    return out

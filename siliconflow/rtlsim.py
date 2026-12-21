"""Helpers to compile and run the self-checking testbench with Icarus Verilog."""
from __future__ import annotations

import re
import subprocess
import tempfile
from pathlib import Path

from .config import ROOT, RTL_FILES, sim_tool


def run_tb(policy=0, mode=0, depth=8, n=4, w=32, reg_flags=0, seed=1, ncyc=20000, rtl_dir: Path | None = None,
           trace: str | None = None, extra_srcs=(), defines=(), weights: str | None = None, workdir: Path | None = None,
           load: int | None = None, rdy: int | None = None) -> dict:
    rtl_dir = rtl_dir or ROOT / "rtl"
    srcs = [str(rtl_dir / Path(f).name) for f in RTL_FILES] if not extra_srcs else []
    cmd = [sim_tool("iverilog"), "-g2012", "-o"]
    tmp = workdir or Path(tempfile.mkdtemp(prefix="sfsim_"))
    out = tmp / "sim.vvp"
    cmd += [str(out), f"-Ptb.POLICY={policy}", f"-Ptb.MODE={mode}", f"-Ptb.DEPTH={depth}", f"-Ptb.N={n}", f"-Ptb.W={w}",
            f"-Ptb.REG_FLAGS={reg_flags}", f"-Ptb.SEED={seed}", f"-Ptb.NCYC={ncyc}"]
    if load is not None:
        cmd.append(f"-Ptb.LOAD={load}")
    if rdy is not None:
        cmd.append(f"-Ptb.RDY={rdy}")
    if weights:
        cmd.append(f"-Ptb.WEIGHTS={weights}")
    if trace:
        cmd.append(f'-Ptb.TRACE="{trace}"')
    cmd += [f"-D{d}" for d in defines]
    cmd += [str(ROOT / "tb/tb_sched.sv")] + srcs + [str(s) for s in extra_srcs]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        return {"compile_error": r.stderr[:2000], "passed": False, "errors": -1}
    r = subprocess.run([sim_tool("vvp"), "-n", str(out)], capture_output=True, text=True, timeout=600)
    txt = r.stdout
    m = re.search(r"SUMMARY policy=(\d+) mode=(\d+) seed=(\d+) cycles=(\d+) beats_in=(\d+) beats_out=(\d+) full_cycles=(\d+) stall_cycles=(\d+) errors=(\d+)", txt)
    fair = re.search(r"FAIRNESS policy=\d+ packets per port: (\d+) (\d+) (\d+) (\d+) \(total (\d+)\)", txt)
    res = {"passed": "RESULT: PASS" in txt, "log": txt}
    if m:
        res.update(cycles=int(m.group(4)), beats_in=int(m.group(5)), beats_out=int(m.group(6)), full_cycles=int(m.group(7)),
                   stall_cycles=int(m.group(8)), errors=int(m.group(9)))
    if fair:
        res["packets_per_port"] = [int(fair.group(i)) for i in range(1, 5)]
    return res


def run_fifo_tb(depth=8, reg_flags=0, seed=3, rtl_dir: Path | None = None, ncyc=30000) -> dict:
    rtl_dir = rtl_dir or ROOT / "rtl"
    tmp = Path(tempfile.mkdtemp(prefix="sffifo_"))
    out = tmp / "fifo.vvp"
    cmd = [sim_tool("iverilog"), "-g2012", "-o", str(out), "-Ptb_fifo.DEPTH=%d" % depth, "-Ptb_fifo.REG_FLAGS=%d" % reg_flags,
           "-Ptb_fifo.SEED=%d" % seed, "-Ptb_fifo.NCYC=%d" % ncyc, str(ROOT / "tb/tb_fifo.sv"), str(rtl_dir / "sf_fifo.sv")]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        return {"compile_error": r.stderr[:2000], "passed": False}
    txt = subprocess.run([sim_tool("vvp"), "-n", str(out)], capture_output=True, text=True, timeout=300).stdout
    return {"passed": "RESULT: PASS" in txt, "log": txt}

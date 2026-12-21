"""Run configuration, paths and tool discovery."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RTL_FILES = ["rtl/sf_fifo.sv", "rtl/sf_arbiter.sv", "rtl/sf_sched.sv"]
TOP = "sf_sched"
RUNS_DIR = ROOT / "results" / "runs"

FLOW_FILES = RTL_FILES + ["flow/synth.tcl", "flow/pd.tcl", "flow/sta_reports.tcl"]


def flow_hash() -> str:
    """Fingerprint of the RTL and the flow scripts: a cached result is only valid for the same fingerprint."""
    h = hashlib.sha1()
    for f in FLOW_FILES:
        h.update((ROOT / f).read_bytes())
    return h.hexdigest()[:10]


POLICY_NAMES = {0: "round-robin", 1: "strict-priority", 2: "weighted-RR"}


@dataclass(frozen=True)
class RunConfig:
    """Everything that defines one RTL-to-routed-layout run (all knobs are real tool inputs)."""

    name: str
    # architecture (RTL parameters)
    N: int = 4
    W: int = 32
    DEPTH: int = 8
    POLICY: int = 0
    REG_FLAGS: int = 0                 # 1 = registered FIFO empty/full flags (RTL micro-architecture option)
    WEIGHTS: str = "16'h1234"          # WRR packets-per-turn, port0 = lowest nibble (4,3,2,1)
    # constraint
    clk_period: float = 4.0            # ns
    # synthesis
    abc_mode: str = "speed"            # speed (timing-driven ABC mapping) | area
    mux_map: int = 0                   # 1 = force OpenLane mux2/mux4 techmap before ABC
    # physical design
    util: float = 50.0                 # core utilisation target, %
    place_density: float = 0.60        # global-placement target density
    aspect: float = 1.0
    timing_driven: int = 1
    routability: int = 0
    cts_cluster: int = 30              # sink clustering size
    cts_diam: int = 100                # sink clustering max diameter (um)
    hold_margin: float = 0.25          # ns, post-CTS hold repair slack margin (guard-band for the estimate -> RCX shift)
    setup_margin: float = 0.10         # ns, post-CTS setup repair slack margin (same reason)
    note: str = ""

    def chparams(self) -> str:
        p = f"N={self.N} W={self.W} DEPTH={self.DEPTH} POLICY={self.POLICY}"
        if self.REG_FLAGS:
            p += f" REG_FLAGS={self.REG_FLAGS}"
        if self.POLICY == 2:
            p += f" WEIGHTS={self.WEIGHTS}"
        return p

    def key(self) -> str:
        d = asdict(self)
        d.pop("name"), d.pop("note")
        if not d.get("REG_FLAGS"):
            d.pop("REG_FLAGS", None)            # keep cache keys of pre-REG_FLAGS runs valid
        return hashlib.sha1(json.dumps(d, sort_keys=True).encode()).hexdigest()[:10]

    def to_dict(self) -> dict:
        return asdict(self)

    def with_(self, **kw) -> "RunConfig":
        return replace(self, **kw)


def eda_prefix() -> Path:
    """Directory holding bin/{yosys,openroad,magic,netgen} and share/pdk/sky130A (micromamba env or system)."""
    env = os.environ.get("SILICONFLOW_EDA")
    if env:
        return Path(env)
    for cand in (ROOT / ".eda", Path.home() / "mamba/envs/eda", Path("/home/claude/mamba/envs/eda")):
        if (cand / "bin/openroad").exists():
            return cand
    y = shutil.which("openroad")
    if y:
        return Path(y).resolve().parent.parent
    raise RuntimeError("EDA tools not found: set SILICONFLOW_EDA to the prefix with bin/openroad and share/pdk")


def tool(name: str) -> str:
    p = eda_prefix() / "bin" / name
    if p.exists():
        return str(p)
    w = shutil.which(name)
    if w:
        return w
    raise RuntimeError(f"tool {name} not found")


def pdk_root() -> Path:
    return Path(os.environ.get("PDK_ROOT", eda_prefix() / "share/pdk"))


def sim_tool(name: str) -> str:
    """iverilog/vvp/verilator: PATH first, then the micromamba 'sim' env used while developing."""
    w = shutil.which(name)
    if w:
        return w
    for cand in (Path("/home/claude/mamba/envs/sim/bin") / name, Path.home() / "mamba/envs/sim/bin" / name):
        if cand.exists():
            return str(cand)
    raise RuntimeError(f"{name} not found")

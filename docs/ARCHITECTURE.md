# Architecture

![architecture](figures/architecture.png)

## RTL (`rtl/`)
* `sf_fifo.sv` - flop-array FIFO, `WIDTH=33` ({eop, 32-bit data}), `DEPTH` 2..16. `REG_FLAGS=0`: empty/full from pointer comparison (combinational). `REG_FLAGS=1`: occupancy counter with registered empty/full.
* `sf_arbiter.sv` - `POLICY` 0 round-robin, 1 strict priority, 2 weighted round-robin (`WEIGHTS` nibbles). The grant is **locked until the EOP beat is popped**, so packets are never interleaved.
* `sf_sched.sv` - N ports, per-port FIFOs, arbiter, one egress register. `advance = gnt_valid && (!out_valid || out_ready)` is the central control signal (and the start of the critical loop).

## Physical flow (`flow/`, `siliconflow/flow.py`)
![flow](figures/pd_flow.png)

`synth.tcl` (Yosys, ABC with dont_use list excluding lpflow/dly/probe cells) -> `pd.tcl` (OpenROAD: floorplan at target utilisation, tapcell distance 13, pdngen, global placement, repair_design, CTS, setup repair, hold repair with margin, global/detailed route, OpenRCX SPEF, final STA via `sta_reports.tcl`, filler) -> Magic (DEF to GDS, DRC) -> Magic extract + Netgen LVS.

SDC assumptions: clock uncertainty 0.1 ns, clock transition 0.15 ns, input/output delay 0.2 T, input driver `inv_2`, output load 33.4 fF.

## Automation (`siliconflow/`)
`config.py` (`RunConfig`, cache key = config + hash of RTL and flow scripts), `flow.py` (run + collect metrics), `parse.py` (tool report parsers), `optimize.py` (staged sweeps: clock bisection, utilisation, synthesis, placement/CTS, architecture), `study.py` (table, Pareto, data-backed explanations), `layout.py` (DEF parser, renders, congestion), `analyze.py` (re-timing in corners, critical paths, post-route GLS), `verify.py` (GDS/DRC/LVS), `report.py` (downloadable reports).

## Dashboard
`streamlit_app.py` reads only committed JSON/PNG/NPZ files in `results/`; no EDA tool is needed.

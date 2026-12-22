# SiliconFlow - automated ASIC physical design and PPA optimisation

[![ci](https://github.com/shahdmoh205-dotcom/siliconflow/actions/workflows/ci.yml/badge.svg)](https://github.com/shahdmoh205-dotcom/siliconflow/actions/workflows/ci.yml)

**Live dashboard:** <https://siliconflow-ppa.streamlit.app> (precomputed, verified results - no EDA tools needed)

A reproducible **RTL-to-GDSII flow** for an original, configurable networking circuit - a packet-atomic **scheduler** (per-port FIFOs + round-robin / strict-priority / weighted arbiter) - built only from free tools: **Yosys, OpenROAD (OpenSTA, OpenRCX, TritonRoute), Magic, Netgen, iverilog/Verilator, Python**, on the open **SKY130A** PDK. An automated study ran **35 real flow runs (32 completed, 3 failed inside OpenROAD)** and a dashboard presents them.

> **Scope, stated plainly.** This is an implementation-level physical-design project, **not a production signoff**. Not done: foundry signoff decks, EM/IR, ESD/latch-up signoff, formal equivalence, multi-corner/OCV-closed optimisation, SI/crosstalk analysis, simulated-activity power. Magic DRC still reports small met3 minimum-area errors (see Findings). The OpenROAD build is from March 2022 (the newest installable in the build sandbox). Numbers below are from the committed runs and nothing else.

## What was built and verified

| Stage | Tool | Evidence in repo |
|---|---|---|
| RTL + functional verification (3 policies x 3 traffic modes, FIFO flag variants, depths, fairness, atomicity, throughput) | iverilog, Verilator `-Wall` | `tests/test_rtl.py` (41 tests), `tb/` |
| Test-suite quality | seeded-bug mutation check | `scripts/mutation_check.py`: **13/13 mutants caught** |
| Synthesis | Yosys + ABC (sky130_fd_sc_hd) | `results/runs/*/synth_stat.rpt` |
| Floorplan, tapcells, power grid, placement, CTS, repair, global + detailed route, fillers | OpenROAD | `flow/pd.tcl`, `results/runs/*/pd.log.gz` |
| Parasitic extraction | OpenRCX (SKY130A rules, nominal) | `final.spef` (not committed; regenerable) |
| STA, power | OpenSTA (vectorless power) | `results/runs/*/reports/` |
| GDSII, layout DRC | Magic (`drc(full)`) | `results/featured/*/final.gds.gz`, `magic_drc.rpt` |
| LVS | Netgen (layout extraction vs post-route netlist, std-cell level) | `results/featured/*/lvs.rpt` |
| Post-route gate-level simulation | iverilog + SKY130 cell models | `results/featured/*/gls.json` |

## Headline results (all from real runs)

Design: 4 ports x 32 bit, FIFO depth 8, round-robin; SKY130A HD, 50 % utilisation target, typical corner, post-route with OpenRCX parasitics.

| | Baseline (`clk_4.00`) | Optimised (`rf_clk_3.50`) |
|---|---:|---:|
| Change | default RTL, T = 4.0 ns | **registered FIFO flags**, T = 3.5 ns |
| Clock target met | 250 MHz | **285.7 MHz (+14 %)** |
| Setup / hold worst slack | +0.127 / +0.083 ns | +0.081 / +0.101 ns |
| Placed cell area | 55,208 um2 | 58,726 um2 (+6.4 %) |
| Power (vectorless) | 23.9 mW | 26.9 mW (+12.6 %) |
| Energy per 32-bit beat | 95.6 pJ | 94.1 pJ |
| Throughput | 8.0 Gb/s | 9.1 Gb/s |
| TritonRoute DRC / GR overflow | 0 / 0 | 0 / 0 |
| Magic DRC | 152 (met3.6 only) | 191 (met3.6 only) |
| Netgen LVS | match (3,969 devices) | match (4,969 devices) |
| Post-route gate-level sim vs RTL | identical (20,046 beats) | identical (20,046 beats) |

**The gain is frequency, not efficiency:** energy per beat is about the same because power scales with clock. The same design at iso-frequency (3.94 ns): registered flags give +0.47 ns slack instead of +0.07 ns, -2.9 % power, +0.4 % area.

## Findings from the PPA study (32 completed runs, 16 of them closed timing; 3 further runs failed in placement)

- **Clock sweep** (baseline RTL): closes at 4.0 and 3.94 ns, fails at 3.88 ns and below. The critical path is reg-to-reg through the FIFO-flag comparators into the arbiter (~11 logic levels).
- **Architecture beats tool knobs.** Registering FIFO flags (an occupancy counter) shortens that loop: closes at 3.5 and 3.6 ns, once even at 3.2 ns (7 ps margin) while 3.3 and 3.4 ns failed - **the heuristic flow is not monotonic**, so 3.5 ns is the figure to trust.
- **Utilisation:** 50 % is the sweet spot. 30-40 % costs 6-10 % more area and 14-25 % more wire; 60 % and above fail timing (-0.29 ns at 60 %, -1.5 ns at 70 %); 80 % cannot be placed (detailed placement fails).
- **Synthesis:** letting ABC use mux4 cells is ~12 % smaller than forced 2:1 mux trees; the forced-mux netlists made global placement diverge in this OpenROAD build (recorded as failures, not hidden). Area-mode ABC: +1 % area, less slack.
- **Placement / CTS knobs:** timing-driven placement matters (off: -0.21 ns). Routability-driven mode gave an identical result. CTS cluster size 15 costs +11.6 % power, 50 gives -3 %. Hold margin 0 leaves hold violated (-0.098 ns).
- **Architecture trade-offs** (functionally different designs, shown for PPA only): FIFO depth 4 halves area and power; depth 16 doubles area and fails timing; strict priority closes with more slack but **starves ports 1-3** in the saturation test; weighted RR fails timing at 3.94 ns.
- **Corners:** the same layouts closed at tt fail at ss_100C_1v60 (-3.5 ns) and pass at ff - closure here is typical-corner only.
- **Magic DRC:** both runs checked (baseline and optimised) show only met3.6 (metal-3 minimum area) errors, in small via-landing stubs, which this TritonRoute build does not report. Not fixed.

The dashboard (`streamlit run streamlit_app.py`) shows all of this with the actual layout, critical path, congestion maps and a config explorer.

## Reproduce

```bash
pip install -r requirements.txt pytest && make test && make mutation     # RTL tests, no EDA tools needed
streamlit run streamlit_app.py                                           # dashboard from committed results
```
Re-running the flow needs the EDA tools and takes ~7 min/run on 2 cores - see [docs/REPRODUCE.md](docs/REPRODUCE.md) (`make flow`, `make sweep`, `make results`).

## Documentation
[Architecture](docs/ARCHITECTURE.md) - [Verification](docs/VERIFICATION.md) - [Findings and limitations](docs/FINDINGS.md) - [Reproduce](docs/REPRODUCE.md) - [Interview notes](docs/INTERVIEW_NOTES.md) - [CV description](docs/CV_DESCRIPTION.md) - [Learning exercises](docs/LEARNING_EXERCISES.md) (kept separate, none done) - [AI usage](AI_USAGE.md)

![architecture](docs/figures/architecture.png)
![flow](docs/figures/pd_flow.png)

MIT licensed. Built with AI assistance - see AI_USAGE.md.

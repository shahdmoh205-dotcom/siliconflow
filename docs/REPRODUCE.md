# Reproduce

Tools used: Yosys 0.38, OpenROAD 2.0 (build 2022-03-17), Magic 8.3.464, Netgen 1.5.272, SKY130A open_pdks, iverilog 13, Verilator 5.05.

```bash
# 1. environment (conda-forge + litex-hub channels)
micromamba create -n eda -c litex-hub -c conda-forge yosys openroad magic netgen open_pdks.sky130a
micromamba create -n sim -c conda-forge iverilog verilator python=3.12
export MAMBA_ROOT_PREFIX=...   # paths are resolved in siliconflow/config.py (eda_prefix, sim_tool)
# 2. verify RTL
make test mutation
# 3. one flow run (about 7 min on 2 cores)
make flow
# 4. the study (about 4 h on 2 cores), then the featured results
make sweep PERIOD=3.94
python -m siliconflow.optimize rf          # registered-flags clock sweep (the optimised design)
make results BASE=clk_4.00 OPT=rf_clk_3.50
```
Runs are cached by configuration + hash of the RTL and flow scripts; editing either re-runs everything.

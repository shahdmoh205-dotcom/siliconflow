# SiliconFlow. Dashboard only needs: pip install -r requirements.txt
# Re-running the flow needs: micromamba env with yosys, openroad, magic, netgen + SKY130A PDK (see docs/REPRODUCE.md), iverilog, verilator.
#   make test       RTL + parser + consistency + dashboard tests
#   make mutation   13 seeded RTL bugs must be caught by the tests
#   make flow       one full RTL-to-GDSII run with default configuration (about 7 min)
#   make sweep      the whole PPA study (about 3 h on 2 cores)
#   make results    rebuild committed artefacts (corners, GDS/DRC/LVS, GLS, layout images)
#   make diagrams   redraw docs/figures
#   make app        start the Streamlit dashboard
PY ?= python3

test:
	$(PY) -m pytest -q -p no:cacheprovider tests

mutation:
	$(PY) scripts/mutation_check.py

flow:
	$(PY) -m siliconflow.flow --name default

sweep:
	$(PY) -m siliconflow.optimize clock
	$(PY) -m siliconflow.optimize util --period $(PERIOD)
	$(PY) -m siliconflow.optimize synth --period $(PERIOD)
	$(PY) -m siliconflow.optimize phys --period $(PERIOD)
	$(PY) -m siliconflow.optimize arch --period $(PERIOD)
	$(PY) -m siliconflow.optimize rf

results:
	$(PY) scripts/build_results.py --baseline $(BASE) --optimized $(OPT)

diagrams:
	$(PY) scripts/make_diagrams.py

app:
	streamlit run streamlit_app.py

PERIOD ?= 3.94
.PHONY: test mutation flow sweep results diagrams app

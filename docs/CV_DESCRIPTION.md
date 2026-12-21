# CV / LinkedIn description

**SiliconFlow - automated ASIC physical design and PPA exploration** (personal project, open-source tools, SKY130)
- Designed a configurable packet-atomic scheduler (SystemVerilog) and verified it with self-checking testbenches, a reference arbitration model, 41 automated tests and a 13-mutant mutation check.
- Built a reproducible RTL-to-GDSII flow (Yosys, OpenROAD/OpenSTA/OpenRCX/TritonRoute, Magic, Netgen) with Python automation; ran 32 configurations to study clock target, utilisation, synthesis and architecture trade-offs.
- Improved closed clock from 250 to 285.7 MHz (+14 %) by registering FIFO flags after path analysis, at +6 % area; documented non-monotonic closure behaviour, failed flows, and Magic DRC findings instead of hiding them.
- Post-route gate-level simulation matched RTL; LVS clean at standard-cell level; interactive Streamlit dashboard (layout, timing, congestion, config explorer, reports). Implementation-level flow, not a production signoff.

Short version: *Built and analysed an open-source RTL-to-GDSII flow with automated PPA exploration; +14 % closed frequency from a path-driven RTL change; honest verification with limitations documented.*

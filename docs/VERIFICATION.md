# Verification

## What was checked, with what
| Check | Result | Notes |
|---|---|---|
| RTL tests (`make test`) | 41 + results-consistency tests pass | scoreboard, atomicity, stability, reference arbitration model, fairness, throughput, FIFO unit test, Verilator lint |
| Mutation check (`make mutation`) | 13/13 seeded bugs caught | two mutants initially survived; tests were added (FIFO unit test, light-load scenario) |
| Gate-level sim, post-route netlist | identical output trace to RTL, 20,046 beats | zero-delay with SKY130 functional models - proves netlist function, **not timing** |
| STA | OpenSTA with OpenRCX SPEF | re-timing of the same layout reproduces the in-flow numbers exactly (delta 0.000 ns) |
| TritonRoute DRC | 0 violations all runs | |
| Magic DRC (open sky130A deck) | **152 / 191 met3.6 errors** on the two featured runs | small metal-3 min-area stubs; not fixed |
| Netgen LVS | match uniquely | standard cells as black boxes; tap/fill cells ignored; power pins tied for cells added after PDN |

## What was NOT verified
Foundry signoff decks, EM/IR, ESD/latch-up signoff, antenna repair (violations are reported only), formal equivalence, SDF-annotated simulation, multi-corner closure, crosstalk, activity-based power.

## Known measurement caveats
* Power is vectorless (10 % input activity).
* Closure judged at tt with one SDC; ss/ff numbers are re-timings of the same layout without re-optimisation (ss fails badly).
* Heuristic non-monotonicity: nearby clock targets can close or fail unpredictably (3.2 ns closed; 3.3 and 3.4 ns did not).
* `parse`/consistency tests re-derive stored numbers from the stored raw logs (`tests/test_results.py`).

# AI-assisted development disclosure

SiliconFlow was built in one extended session by the project owner working with Claude (Anthropic) acting as an AI coding agent.

## What the AI did
* Designed the RTL (packet scheduler with FIFOs and three arbitration policies), the testbenches, the scoreboard and reference arbitration model, and the 13-mutant mutation check.
* Wrote the Yosys / OpenROAD / OpenSTA / Magic / Netgen flow scripts, the Python automation (flow runner, report parsers, sweep optimiser, layout renderer, study/explanation logic), the Streamlit dashboard, tests, CI, diagrams and all documentation.
* Installed the open-source tools, ran every flow, simulation, test and check, and reported the raw results (tool reports are committed under `results/`).
* Found and fixed its own bugs from tool evidence, for example: a Yosys `chparam` rename that hid the top module; ABC mapping to low-power `lpflow` cells; unsupported OpenROAD 2022 commands in post-route reporting; hold violations caused by I/O delay vs clock insertion delay; Magic nwell/latch-up DRC errors fixed by filler cells and tap-cell spacing; LVS mismatches fixed by ignoring tap/fill classes and tying power pins; a parser variable-reuse bug; two mutants that first survived the tests (new tests were added); and a stale-cache risk after an RTL refactor (flow hash added to the cache key).
* Created, pushed and deployed the repository and the Streamlit app using the owner's accounts at the owner's request (same workflow as PowerLens, ModemLab and AnalogScope).

## What the human did
* Defined the goal, scope and constraints: free/open tools only, reproducible flow, honest claims, no fabricated results, no claim of foundry signoff, learning exercises kept separate and unchecked.
* Owns and is responsible for the repository. **Before using it in an application or interview the owner should read the code, re-run the commands in the README and be able to explain every number.** `docs/LEARNING_EXERCISES.md` exists for that.

## Learning exercises
Listed in `docs/LEARNING_EXERCISES.md`. **None are marked completed.**

## Verification policy
Only numbers produced by the committed flow (`results/runs/*`, `results/featured/*`), `make test` and `make mutation` are quoted in the README, docs and CV text. Nothing here claims silicon, foundry signoff, EM/IR, ESD, or production quality. The tool build used (OpenROAD March 2022) is old; see "Limitations" in the README.

## Reproducing the verification
See "Reproduce" in README.md and docs/REPRODUCE.md.

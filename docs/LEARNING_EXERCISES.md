# Learning exercises (for you, not part of the verified project)

None of these have been done. They exist so you can work through them later and be able to defend this project in an interview. `AI_USAGE.md` will only say you completed one after you edit it yourself or tell the AI. Nothing in the project depends on them.

Status key: `[ ]` not done.

## RTL and verification
- [ ] **E1 - Explain the grant-hold.** Why must the arbiter keep the grant until the EOP beat is popped? Remove the lock in `sf_arbiter.sv`, run `make test`, and read which checks fail (mutant M-lock in `scripts/mutation_check.py` does this for you).
- [ ] **E2 - Write a new policy.** Add deficit-round-robin (bytes, not packets) as `POLICY=3`. Extend the reference model in `tb/tb_sched.sv`. What fairness number do you expect with 1-beat vs 16-beat packets?
- [ ] **E3 - Break your own tests.** Invent a bug that survives all 41 tests. Then add the test that kills it. (The two surviving mutants of the first draft are described in `docs/VERIFICATION.md`.)
- [ ] **E4 - Gate-level vs RTL.** Why does a zero-delay gate-level simulation of the post-route netlist prove only functional equivalence of the netlist, not timing? What would an SDF back-annotated simulation add?

## Synthesis and timing
- [ ] **E5 - Hand timing.** Take the critical path in the dashboard (Timing tab). Add up cell and wire delay yourself from `reports/setup_paths.rpt` and compare with the slack. Where does clock uncertainty enter?
- [ ] **E6 - Why does 4:1 mux mapping help?** Compare `mux_map=0/1` synthesis reports. Count cell types. Explain the ~12 % area difference.
- [ ] **E7 - Input hold.** Why is input hold hard here (I/O delay 0.2 T vs ~1 ns clock insertion delay)? Change the SDC `set_input_delay -min` and predict the number of hold buffers.
- [ ] **E8 - Corners.** The layout closes at tt but fails at ss. List what a real flow does about this (multi-corner repair, derates, signoff margins).

## Physical design
- [ ] **E9 - Utilisation trade-off.** From the util sweep, explain the wirelength / area / timing trend. At which utilisation would you stop and why?
- [ ] **E10 - Congestion by hand.** Re-derive the congestion bin for one hot bin from `results/featured/*/congestion.json` and the DEF. What does "track use" over 1.0 mean physically?
- [ ] **E11 - Antennas.** Read `check_antennas` output and explain what a diode insertion or layer jump changes. Add `repair_antennas` to `flow/pd.tcl` (note: invalidates cached runs).
- [ ] **E12 - Power.** Why is vectorless power at 10 % input activity not a good estimate? Feed activity from the RTL simulation (SAIF/VCD) instead.
- [ ] **E13 - Tapcells and wells.** Why did Magic report nwell/hvi/LU errors before filler cells were added? What does a tap-cell distance rule protect against?

## Verification flow
- [ ] **E14 - LVS limits.** Explain why LVS with standard cells as black boxes cannot catch a wrong cell internals. What would transistor-level LVS need?
- [ ] **E15 - met3.6 DRC.** Magic flags small met3 area errors that TritonRoute does not. Find one in `magic_drc.rpt`, look at it in Magic (`gds read`, `box`), and explain whether it would matter for a foundry.
- [ ] **E16 - What is missing for tape-out?** Write a checklist of the signoff steps this project does not do (EM/IR, ESD, DFM, fill/density, formal equivalence, multi-corner signoff STA, SI/crosstalk).

## Tooling
- [ ] **E17 - Upgrade the tools.** Re-run `make flow` on a current OpenROAD (ORFS) and compare the PPA with the 2022 build used here.
- [ ] **E18 - Port the flow.** Run the same RTL on another open PDK (GF180MCU or IHP SG13G2) and compare area per bit.

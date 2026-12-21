# Findings and limitations

See the README for the headline table. Details per question:

**Why does registered-flag RTL win?** The baseline critical path starts at a FIFO pointer flop, goes through the empty/full comparator, the arbiter selection and the `advance` fan-out into the pop and egress logic (~11 levels, mux4/nor4/aoi cells). Registered flags remove the comparator from that loop (estimated minimum period 3.47 ns vs 3.87 ns from slack extrapolation) at the cost of an occupancy counter per FIFO (+2 % synthesised cells).

**Why is power higher at 3.5 ns?** Dynamic power scales with frequency, and the tighter target needs more repair: hold buffers rose from 141 to 1,057 (the CTS insertion delay of ~1 ns exceeds the 0.2 T input delay, so input hold is repaired with buffers).

**Why 50 % utilisation?** Below it, wires lengthen (+14-25 %) and area grows; above it, congestion and tighter placement slow the critical path until timing fails.

**Limitations**
1. Not a production signoff (see README scope box).
2. Magic met3.6 minimum-area errors remain (152 and 191 stubs); TritonRoute does not report them.
3. Old OpenROAD build (March 2022).
4. Single design and PDK; one seed per configuration, so small differences (a few percent, a few tens of ps) are within heuristic noise.
5. Hold repair depends on the assumed I/O delays.
6. Fmax is the smallest period that closed; it is not a guaranteed maximum.

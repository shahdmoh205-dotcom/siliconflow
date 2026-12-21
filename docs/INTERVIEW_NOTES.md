# Interview notes (physical design)

**30-second pitch.** I built a reproducible RTL-to-GDSII flow on open tools for a packet scheduler I designed, ran 32 configurations through it, and used the results to improve the design: registering the FIFO flags moved the clock I could close from 250 to 285.7 MHz at +6 % area. I was explicit about what is not signoff.

**Questions to be ready for**
1. *Why did registering flags help?* The critical loop was FIFO pointer comparator -> arbiter -> advance -> pop/egress. A registered flag turns a combinational compare into a flop output. Trade: an occupancy counter per FIFO.
2. *Setup vs hold here.* Input hold was the hard one: external input delay (0.2 T) is smaller than clock insertion delay (~1 ns), so hold buffers are required; I added a repair margin (0.25 ns) because the estimate-parasitics to OpenRCX shift made post-route hold fail by 0.13 ns in an early run.
3. *Why estimate vs extracted parasitics matter.* Early runs reported numbers before the SPEF was loaded; the final numbers use `read_spef`; re-timing reproduces them exactly.
4. *Why is the flow non-monotonic?* Placement and repair are heuristics; 3.2 ns closed with 7 ps while 3.3 and 3.4 failed. One seed per point, so I quote 3.5 ns.
5. *Utilisation trade-off.* 50 % best here; 70-80 % fails timing or cannot be placed.
6. *What does Magic DRC say?* met3.6 min-area stubs not seen by TritonRoute. I did not fix it; I would check the router's min-area handling or add a post-route cleanup step.
7. *What would you do for real signoff?* Multi-corner STA with OCV/derates, SI, EM/IR, antenna repair, foundry DRC/LVS decks, formal equivalence, activity-based power.
8. *What does the gate-level simulation prove?* Netlist functional equivalence to RTL for the test stimulus, zero delay. Not timing.
9. *Why did the ss corner fail so badly?* Closure was optimised at tt only; same layout re-timed at 1.60 V / 100 C is ~2x slower. A real flow repairs multi-corner.
10. *Honest weaknesses.* One design, one PDK, old OpenROAD, vectorless power, no signoff.

# signal-only gate-level netlist of the final (pre-filler) design for simulation
read_db $::env(OUT_DIR)/results/final.odb
write_verilog $::env(OUT_DIR)/results/final_sim.v
exit

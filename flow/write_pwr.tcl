# powered gate-level netlist (with VPWR/VGND pins) of the filled design, for LVS
read_db $::env(OUT_DIR)/results/final_fill.odb
write_verilog -include_pwr_gnd $::env(OUT_DIR)/results/final_pnr_pwr.v
exit

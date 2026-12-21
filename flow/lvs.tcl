# SiliconFlow - Netgen LVS: Magic-extracted layout netlist vs post-route Verilog netlist (with power pins).
# env: PDK_ROOT TOP OUT_DIR   (run:  netgen -batch source flow/lvs.tcl)
set out $::env(OUT_DIR)
set top $::env(TOP)
set setup $::env(FLOW_DIR)/lvs_setup.tcl
lvs "$out/results/layout_extracted.spice $top" "$::env(REF_NETLIST) $top" $setup $out/reports/lvs.rpt -json

# Standalone STA on a finished run:  LIBFILE=<liberty> OUT_DIR=<run dir> openroad -no_init -exit flow/sta.tcl
# Re-times the routed design (final.odb + OpenRCX SPEF) in any liberty corner; reports go to stdout between markers.
set out $::env(OUT_DIR)
read_liberty $::env(LIBFILE)
read_db $out/results/final.odb
read_sdc $out/design.sdc
set_propagated_clock [all_clocks]
read_spef $out/results/final.spef
source $::env(FLOW_DIR)/sta_reports.tcl
if {[info exists ::env(STA_PATHS)] && $::env(STA_PATHS) == 1} { source $::env(FLOW_DIR)/sta_paths.tcl }
puts "STA_DONE"
exit

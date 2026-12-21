# SiliconFlow - OpenROAD physical design: floorplan -> PDN -> placement -> CTS -> routing -> RCX -> STA/power
# Run:  openroad -no_init -exit flow/pd.tcl      (all inputs through environment variables, see siliconflow/flow.py)
set top    $::env(TOP)
set out    $::env(OUT_DIR)
set period $::env(CLK_PERIOD_NS)
set hold_margin $::env(HOLD_MARGIN)
set setup_margin $::env(SETUP_MARGIN)
set util   $::env(UTIL)
set pdens  $::env(PLACE_DENSITY)
set pdk    $::env(PDK_ROOT)/sky130A
set libdir $pdk/libs.ref/sky130_fd_sc_hd
set ol     $pdk/libs.tech/openlane
file mkdir $out/reports $out/results

# ---- reporting helpers: everything is printed to the log between markers and split into report files by siliconflow/flow.py
proc rpt {name cmd} { puts "@@BEGIN $name"; uplevel 1 $cmd; puts "@@END $name" }
proc stage {name} { puts "
#### STAGE $name @@T [clock seconds]" }
# one-line timing/area snapshot after a stage (setup/hold WNS and TNS in ns)
proc snap {tag} {
    set wmax [expr {[sta::worst_slack_cmd max] * 1e9}]
    set wmin [expr {[sta::worst_slack_cmd min] * 1e9}]
    set tmax [expr {[sta::total_negative_slack_cmd max] * 1e9}]
    set tmin [expr {[sta::total_negative_slack_cmd min] * 1e9}]
    puts [format "@@SNAP %s wns_setup=%.4f tns_setup=%.4f wns_hold=%.4f tns_hold=%.4f" $tag $wmax $tmax $wmin $tmin]
    rpt area_$tag {report_design_area}
}

set dont_use {sky130_fd_sc_hd__lpflow_* sky130_fd_sc_hd__probe_p_* sky130_fd_sc_hd__probec_p_* sky130_fd_sc_hd__dlygate* sky130_fd_sc_hd__dlymetal* sky130_fd_sc_hd__clkdlybuf*}

# ---------------------------------------------------------------- read
stage read
read_liberty $libdir/lib/sky130_fd_sc_hd__tt_025C_1v80.lib
read_lef $libdir/techlef/sky130_fd_sc_hd__nom.tlef
read_lef $libdir/lef/sky130_fd_sc_hd.lef
read_verilog $out/netlist.v
link_design $top
set_dont_use $dont_use

# constraints (project-defined: 20 % I/O budget, 0.1 ns uncertainty, inv_2 drivers, 33 fF loads)
set sdc [open $out/design.sdc w]
puts $sdc "create_clock -name clk -period $period \[get_ports clk\]"
puts $sdc "set_clock_uncertainty 0.1 \[get_clocks clk\]"
puts $sdc "set_clock_transition 0.15 \[get_clocks clk\]"
puts $sdc "set_input_delay [expr {0.2*$period}] -clock clk \[all_inputs\]"
puts $sdc "set_input_delay 0 -clock clk \[get_ports clk\]"
puts $sdc "set_output_delay [expr {0.2*$period}] -clock clk \[all_outputs\]"
puts $sdc "set_driving_cell -lib_cell sky130_fd_sc_hd__inv_2 -pin Y \[all_inputs\]"
puts $sdc "set_load 0.033442 \[all_outputs\]"
close $sdc
read_sdc $out/design.sdc
# wire RC for pre-route estimation from the tech LEF layer data
set_wire_rc -signal -layer met2
set_wire_rc -clock  -layer met5

# ---------------------------------------------------------------- floorplan
stage floorplan
initialize_floorplan -utilization $util -aspect_ratio $::env(ASPECT) -core_space 10 -site unithd
make_tracks li1  -x_offset 0.23 -x_pitch 0.46 -y_offset 0.17 -y_pitch 0.34
make_tracks met1 -x_offset 0.17 -x_pitch 0.34 -y_offset 0.17 -y_pitch 0.34
make_tracks met2 -x_offset 0.23 -x_pitch 0.46 -y_offset 0.23 -y_pitch 0.46
make_tracks met3 -x_offset 0.34 -x_pitch 0.68 -y_offset 0.34 -y_pitch 0.68
make_tracks met4 -x_offset 0.46 -x_pitch 0.92 -y_offset 0.46 -y_pitch 0.92
make_tracks met5 -x_offset 1.70 -x_pitch 3.40 -y_offset 1.70 -y_pitch 3.40
place_pins -random -hor_layers met3 -ver_layers met2
tapcell -distance 13 -tapcell_master sky130_fd_sc_hd__tapvpwrvgnd_1
write_def $out/results/01_floorplan.def
rpt area_floorplan {report_design_area}

# ---------------------------------------------------------------- power distribution
stage pdn
add_global_connection -net VPWR -pin_pattern {^VPWR$} -power
add_global_connection -net VPWR -pin_pattern {^VPB$}  -power
add_global_connection -net VGND -pin_pattern {^VGND$} -ground
add_global_connection -net VGND -pin_pattern {^VNB$}  -ground
set_voltage_domain -name CORE -power VPWR -ground VGND
define_pdn_grid -name stdcell_grid -starts_with POWER -voltage_domains CORE -pins {met4 met5}
add_pdn_stripe -grid stdcell_grid -layer met1 -width 0.48 -followpins
add_pdn_stripe -grid stdcell_grid -layer met4 -width 1.6 -pitch 40.0 -offset 15.0 -starts_with POWER
add_pdn_stripe -grid stdcell_grid -layer met5 -width 1.6 -pitch 40.0 -offset 15.0 -starts_with POWER
add_pdn_connect -grid stdcell_grid -layers {met1 met4}
add_pdn_connect -grid stdcell_grid -layers {met4 met5}
pdngen -verbose

# ---------------------------------------------------------------- placement
stage global_placement
set gpl_args [list -density $pdens]
if {$::env(TIMING_DRIVEN) == 1} { lappend gpl_args -timing_driven }
if {$::env(ROUTABILITY) == 1}   { lappend gpl_args -routability_driven }
global_placement -skip_io {*}[lreplace $gpl_args 0 -1]
place_pins -hor_layers met3 -ver_layers met2
global_placement {*}$gpl_args
estimate_parasitics -placement
stage repair_design
repair_design
stage detailed_placement
detailed_placement
check_placement -verbose
estimate_parasitics -placement
write_def $out/results/02_place.def
snap place

# ---------------------------------------------------------------- clock tree
stage cts
set cts_args [list -root_buf sky130_fd_sc_hd__clkbuf_16 -buf_list {sky130_fd_sc_hd__clkbuf_8 sky130_fd_sc_hd__clkbuf_4} \
              -sink_clustering_enable -sink_clustering_size $::env(CTS_CLUSTER) -sink_clustering_max_diameter $::env(CTS_DIAM)]
clock_tree_synthesis {*}$cts_args
set_propagated_clock [all_clocks]
estimate_parasitics -placement
detailed_placement
check_placement -verbose
stage repair_timing_postcts
estimate_parasitics -placement
repair_timing -setup -slack_margin $setup_margin -max_buffer_percent 30
repair_timing -hold -slack_margin $hold_margin -max_buffer_percent 50
detailed_placement
check_placement -verbose
estimate_parasitics -placement
write_def $out/results/03_cts.def
rpt skew_cts {report_clock_skew}
snap cts

# ---------------------------------------------------------------- routing
stage global_route
set_routing_layers -signal met1-met5 -clock met1-met5
global_route -guide_file $out/results/route.guide -congestion_iterations 30 -verbose
estimate_parasitics -global_routing
write_def $out/results/04_groute.def
snap groute

stage detailed_route
detailed_route -guide $out/results/route.guide -output_drc $out/reports/route_drc.rpt -output_cmap $out/results/route.cmap \
               -bottom_routing_layer met1 -top_routing_layer met5 -verbose 1
write_def $out/results/final.def
write_db  $out/results/final.odb
write_verilog $out/results/final_pnr.v
rpt antenna {check_antennas -report_file $out/antenna_full.rpt}

# ---------------------------------------------------------------- parasitics, STA, power
stage rcx
define_process_corner -ext_model_index 0 X
extract_parasitics -ext_model_file $ol/rules.openrcx.sky130A.nom.calibre
write_spef $out/results/final.spef

# final numbers must use the extracted parasitics: load the SPEF into the timer (extract_parasitics alone does not)
stage sta
read_spef $out/results/final.spef
source $::env(FLOW_DIR)/sta_reports.tcl

# fill the row gaps (continuous N-wells, required for DRC); done after timing so reported area/utilisation exclude fill
stage filler
filler_placement sky130_fd_sc_hd__fill_*
check_placement -verbose
write_def $out/results/final_fill.def
write_db  $out/results/final_fill.odb
puts "PD_DONE @@T [clock seconds]"
exit

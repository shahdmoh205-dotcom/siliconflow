# SiliconFlow - Yosys logic synthesis (Tcl mode: yosys -c flow/synth.tcl)
# Inputs (environment): TOP, RTL_FILES, OUT_DIR, CLK_PERIOD_NS, ABC_MODE (speed|area), MUX_MAP (0|1),
#                       CHPARAMS ("N=4 W=32 ..."), PDK_ROOT
set top       $::env(TOP)
set out       $::env(OUT_DIR)
set period_ps [expr {int($::env(CLK_PERIOD_NS) * 1000)}]
set pdk       $::env(PDK_ROOT)/sky130A
set lib       $pdk/libs.ref/sky130_fd_sc_hd/lib/sky130_fd_sc_hd__tt_025C_1v80.lib
set ol        $pdk/libs.tech/openlane/sky130_fd_sc_hd
file mkdir $out

# ABC constraints (same convention as the OpenLane flow: driving cell + output load)
set f [open $out/abc.constr w]
puts $f "set_driving_cell sky130_fd_sc_hd__inv_2"
puts $f "set_load 0.033442"
close $f

# cells never used by synthesis or the resizer (low-power-flow isolation/level cells, probes, delay cells)
set dont_use {sky130_fd_sc_hd__lpflow_* sky130_fd_sc_hd__probe_p_* sky130_fd_sc_hd__probec_p_* sky130_fd_sc_hd__dlygate* sky130_fd_sc_hd__dlymetal* sky130_fd_sc_hd__clkdlybuf*}
set du ""
foreach c $dont_use { append du " -dont_use $c" }

foreach f $::env(RTL_FILES) { yosys read_verilog -sv $f }
foreach kv $::env(CHPARAMS) {
    lassign [split $kv =] k v
    yosys chparam -set $k $v $top
}
yosys hierarchy -check -top $top
yosys rename -top $top
yosys synth -flatten -top $top
yosys opt -purge
if {$::env(MUX_MAP) == 1} {
    yosys techmap -map $ol/mux4_map.v
    yosys techmap -map $ol/mux2_map.v
}
eval yosys dfflibmap -liberty $lib $du
yosys opt
if {$::env(ABC_MODE) eq "speed"} {
    eval yosys abc -D $period_ps -constr $out/abc.constr -liberty $lib $du
} else {
    eval yosys abc -constr $out/abc.constr -liberty $lib $du
}
yosys setundef -zero
yosys splitnets
yosys opt_clean -purge
yosys hilomap -singleton -hicell sky130_fd_sc_hd__conb_1 HI -locell sky130_fd_sc_hd__conb_1 LO
yosys insbuf -buf sky130_fd_sc_hd__buf_2 A X
yosys tee -o $out/synth_stat.rpt stat -liberty $lib
yosys check
yosys write_verilog -noattr -noexpr -nohex -nodec $out/netlist.v

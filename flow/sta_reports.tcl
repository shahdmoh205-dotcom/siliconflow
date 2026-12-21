# SiliconFlow - timing / power / cell reports on a routed design (OpenSTA inside OpenROAD).
# Sourced at the end of flow/pd.tcl; also usable standalone through flow/sta.tcl (any liberty corner).
# Needs: $out (run directory) and an OpenROAD session with the routed design, SDC, propagated clocks and SPEF loaded.
proc rpt {name cmd} { puts "@@BEGIN $name"; uplevel 1 $cmd; puts "@@END $name" }
proc snap {tag} {
    set wmax [expr {[sta::worst_slack_cmd max] * 1e9}]
    set wmin [expr {[sta::worst_slack_cmd min] * 1e9}]
    set tmax [expr {[sta::total_negative_slack_cmd max] * 1e9}]
    set tmin [expr {[sta::total_negative_slack_cmd min] * 1e9}]
    puts [format "@@SNAP %s wns_setup=%.4f tns_setup=%.4f wns_hold=%.4f tns_hold=%.4f" $tag $wmax $tmax $wmin $tmin]
    rpt area_$tag {report_design_area}
}
# instance census: by liberty master and by instance-name class (what the flow inserted)
proc cell_census {} {
    set block [ord::get_db_block]
    foreach inst [$block getInsts] {
        set m [[$inst getMaster] getName]
        set n [$inst getName]
        if {[info exists mc($m)]} {incr mc($m)} else {set mc($m) 1}
        if {[string match "TAP_*" $n] || [string match "*tapvpwrvgnd*" $m]} { set cls tap
        } elseif {[regexp {^(clkbuf|clkload|clkinv)} $n]} { set cls clock_tree
        } elseif {[regexp {^hold} $n]} { set cls hold_buffer
        } elseif {[regexp {^(input|output)[0-9]+$} $n]} { set cls io_buffer
        } elseif {[regexp {^(wire|rebuffer|split|max_cap|max_length|load_slew|fanout)} $n]} { set cls repair_buffer
        } elseif {[regexp {__df|__edf} $m]} { set cls flop
        } else { set cls logic }
        if {[info exists ic($cls)]} {incr ic($cls)} else {set ic($cls) 1}
    }
    foreach m [lsort [array names mc]] { puts "MASTER $m $mc($m)" }
    foreach c [lsort [array names ic]] { puts "CLASS $c $ic($c)" }
}
snap final
rpt setup_paths   {report_checks -path_delay max -format full_clock_expanded -fields {slew cap fanout} -digits 3 -group_count 3}
rpt hold_paths    {report_checks -path_delay min -format full_clock_expanded -digits 3 -group_count 3}
rpt skew_final    {report_clock_skew}
rpt violations    {report_check_types -max_slew -max_capacitance -max_fanout -violators}
rpt cells         {cell_census}
rpt endpoints_setup {report_checks -path_delay max -group_count 2000 -endpoint_count 1 -format end -digits 3}
rpt endpoints_hold  {report_checks -path_delay min -group_count 2000 -endpoint_count 1 -format end -digits 3}
# per-path-group worst setup slack (used for the Fmax estimate)
rpt r2r_setup    {report_checks -path_delay max -from [all_registers -clock_pins] -to [all_registers -data_pins] -format end -digits 3 -group_count 1}
rpt in2reg_setup {report_checks -path_delay max -from [all_inputs] -to [all_registers -data_pins] -format end -digits 3 -group_count 1}
rpt reg2out_setup {report_checks -path_delay max -from [all_registers -clock_pins] -to [all_outputs] -format end -digits 3 -group_count 1}
# vectorless power: 10 % toggle probability on data inputs, propagated through the logic (assumption, see README)
set_power_activity -input -activity 0.1
set_power_activity -input_port rst_n -activity 0
rpt power {report_power}

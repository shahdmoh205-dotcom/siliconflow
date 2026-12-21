# SiliconFlow - detailed path reports for the dashboard (sourced by flow/sta.tcl after sta_reports.tcl)
rpt paths_setup_clk {report_checks -path_delay max -path_group clk -format full_clock_expanded -fields {slew cap fanout} -digits 3 -group_count 3}
rpt paths_hold_clk  {report_checks -path_delay min -path_group clk -format full_clock_expanded -fields {slew cap fanout} -digits 3 -group_count 3}
rpt path_in2reg  {report_checks -path_delay max -from [all_inputs] -to [all_registers -data_pins] -format full_clock_expanded -fields {slew cap fanout} -digits 3 -group_count 1}
rpt path_reg2out {report_checks -path_delay max -from [all_registers -clock_pins] -to [all_outputs] -format full_clock_expanded -fields {slew cap fanout} -digits 3 -group_count 1}
rpt clock_paths  {report_clock_skew -setup}

# SiliconFlow - GDSII generation from the routed DEF with Magic (sky130A tech), then a Magic DRC pass on the stream-out.
# env: PDK_ROOT TOP DEF_FILE OUT_DIR
set pdk  $::env(PDK_ROOT)/sky130A
set top  $::env(TOP)
set out  $::env(OUT_DIR)
set hd   $pdk/libs.ref/sky130_fd_sc_hd
cd $::env(OUT_DIR)/magic_scratch
gds readonly true
gds rescale false
gds read $hd/gds/sky130_fd_sc_hd.gds
lef read $hd/techlef/sky130_fd_sc_hd__nom.tlef
lef read $hd/lef/sky130_fd_sc_hd.lef
def read $::env(DEF_FILE)
load $top
select top cell
expand
puts "@@CELLS [llength [cellname list allcells]]"
gds write $out/results/final.gds
puts "@@GDS_WRITTEN"
# ---- DRC on the written stream (sky130A full rule deck as shipped with open_pdks)
drc style drc(full)
drc on
select top cell
drc check
drc catchup
drc count total
# violations by rule (first 100 distinct reasons)
set f [open $out/reports/magic_drc.rpt w]
puts $f "Magic DRC (sky130A drc(full)) error categories:"
foreach {why boxes} [drc listall why] {
    puts $f "$why : [llength $boxes] error areas"
    set i 0
    foreach b $boxes { if {$i<12} {puts $f "    box $b"}; incr i }
}
close $f
quit -noprompt

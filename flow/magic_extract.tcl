# SiliconFlow - layout extraction for LVS (Magic): GDS -> hierarchical SPICE (devices + connectivity, no parasitics).
# env: PDK_ROOT TOP GDS_FILE OUT_DIR
cd $::env(OUT_DIR)/magic_scratch
gds read $::env(GDS_FILE)
load $::env(TOP)
select top cell
extract do local
extract no capacitance
extract no coupling
extract no resistance
extract no adjust
extract unique
extract
ext2spice lvs
ext2spice -o $::env(OUT_DIR)/results/layout_extracted.spice
quit -noprompt

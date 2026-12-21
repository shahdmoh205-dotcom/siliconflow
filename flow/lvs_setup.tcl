# SiliconFlow - Netgen setup: stock sky130A rules + ignore physical-only cells (tap/fill/decap) which carry no logic.
source $::env(PDK_ROOT)/sky130A/libs.tech/netgen/sky130A_setup.tcl
foreach c [cells list -all -circuit1] {
    if {[regexp {sky130_(fd|ef)_sc_hd__(tapvpwrvgnd|fill|decap|diode)} $c]} { ignore class "-circuit1 $c" }
}
foreach c [cells list -all -circuit2] {
    if {[regexp {sky130_(fd|ef)_sc_hd__(tapvpwrvgnd|fill|decap|diode)} $c]} { ignore class "-circuit2 $c" }
}

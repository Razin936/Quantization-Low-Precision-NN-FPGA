# build_app.tcl -- Vitis (xsct) : platform from XSA + bare-metal app (finn_test_main.c)
# Usage: xsct build_app.tcl <tag>        e.g.  xsct build_app.tcl tfc_qat_w2a2
set tag  [lindex $argv 0]
set home $::env(HOME)
set xsa  $home/genesys_sys/$tag/$tag.xsa
set ws   $home/genesys_sys/vitis_$tag
if {![file exists $xsa]} { error "XSA not found: $xsa" }
file delete -force $ws
setws $ws

platform create -name plat -hw $xsa -proc psu_cortexa53_0 -os standalone
platform generate
puts "=== PLATFORM OK ==="
domain list

app create -name finn_test -platform plat -domain standalone_domain -template {Empty Application(C)}
importsources -name finn_test -path $home/finn_builds/finn_test_main.c
app build -name finn_test
puts "=== APP BUILD DONE ==="

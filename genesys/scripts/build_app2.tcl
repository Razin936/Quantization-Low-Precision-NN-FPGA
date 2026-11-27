# build_app2.tcl -- reuse the existing platform, only create + build the app
# Usage: xsct build_app2.tcl <tag>
set tag  [lindex $argv 0]
set home $::env(HOME)
set ws   $home/genesys_sys/vitis_$tag
set xpfm $ws/plat/export/plat/plat.xpfm
if {![file exists $xpfm]} { error "platform not found: $xpfm" }
setws $ws
file delete -force $ws/finn_test

set used ""
foreach d {standalone_domain standalone_psu_cortexa53_0 standalone_a53 standalone_psu_cortexa53_0_domain} {
  if {![catch {app create -name finn_test -platform $xpfm -domain $d -template {Empty Application(C)}} err]} {
    set used $d; puts "=== DOMAIN USED: $d ==="; break
  } else { puts "tried $d -> [string range $err 0 90]"; file delete -force $ws/finn_test }
}
if {$used eq ""} { puts "=== NO DOMAIN WORKED ==="; puts "dirs: [glob -nocomplain -tails -directory $ws/plat *]"; exit 1 }

importsources -name finn_test -path $home/finn_builds/finn_test_main.c
app build -name finn_test
puts "=== APP BUILD DONE ==="

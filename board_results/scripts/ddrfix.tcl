set xpr [lindex [glob ~/genesys_sys/ddrfix_qat/*.xpr] 0]
open_project $xpr
set bd [lindex [get_files *.bd] 0]
open_bd_design $bd
set ps [get_bd_cells -hierarchical -filter {VLNV =~ "*zynq_ultra_ps_e*"}]
puts "PS cell: $ps"
set_property -dict [list \
  CONFIG.PSU__DDRC__DRAM_WIDTH {16 Bits} \
  CONFIG.PSU__DDRC__DEVICE_CAPACITY {8192 MBits} \
  CONFIG.PSU__DDRC__BG_ADDR_COUNT {1} \
  CONFIG.PSU__DDRC__ROW_ADDR_COUNT {16} ] $ps
foreach p {DRAM_WIDTH DEVICE_CAPACITY BG_ADDR_COUNT ROW_ADDR_COUNT COL_ADDR_COUNT BANK_ADDR_COUNT SPEED_BIN} {
  puts "$p = [get_property CONFIG.PSU__DDRC__$p $ps]"
}
save_bd_design
generate_target all $bd
write_hw_platform -fixed -force -file ~/genesys_sys/ddrfix_qat/ddrfix.xsa
close_project

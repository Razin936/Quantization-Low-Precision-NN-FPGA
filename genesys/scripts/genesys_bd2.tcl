# genesys_bd.tcl  --  Genesys ZU-5EV system: Zynq PS + AXI DMA + FINN accelerator
# Usage (batch):  vivado -mode batch -source genesys_bd.tcl -tclargs <tag>
#   <tag> = folder prefix of the FINN build, e.g. tfc_qat_w2a2 or tfc_ptq-minmax_w4a4
# Needs:  ~/finn_builds/<tag>_genesyszu5ev_fps100000/stitched_ip/ip   (FINN stitched IP)
#         ~/vivado-boards/new/board_files                             (Digilent board files)
# Output: ~/genesys_sys/<tag>/  ->  <tag>.xsa  (+ bitstream inside)

set tag     [lindex $argv 0]
set home    $::env(HOME)
set ip_dir  $home/finn_builds/${tag}_genesyszu5ev_fps100000/stitched_ip/ip
set out_dir $home/genesys_sys/$tag
set pname   sys_$tag
set board   digilentinc.com:gzu_5ev:part0:1.1
set part    xczu5ev-sfvc784-1-e

if {![file exists $ip_dir/component.xml]} { error "FINN IP not found: $ip_dir" }
file mkdir $out_dir

set_param board.repoPaths [list $home/vivado-boards/new/board_files]
create_project $pname $out_dir/$pname -part $part -force
set_property board_part $board [current_project]
set_property ip_repo_paths [list $ip_dir] [current_project]
update_ip_catalog -rebuild

# ---------------- block design ----------------
create_bd_design design_1

# Processing system (ARM) with the Genesys ZU board preset (DDR4, SD, UART ...)
set ps [create_bd_cell -type ip -vlnv [lindex [get_ipdefs xilinx.com:ip:zynq_ultra_ps_e:*] end] zynq_ps]
apply_bd_automation -rule xilinx.com:bd_rule:zynq_ultra_ps_e -config {apply_board_preset "1"} $ps
set_property -dict [list \
  CONFIG.PSU__CRL_APB__PL0_REF_CTRL__FREQMHZ {100} \
  CONFIG.PSU__USE__M_AXI_GP0 {1} \
  CONFIG.PSU__USE__M_AXI_GP1 {0} \
  CONFIG.PSU__USE__M_AXI_GP2 {0} \
  CONFIG.PSU__USE__S_AXI_GP0 {0} \
  CONFIG.PSU__USE__S_AXI_GP1 {0} \
  CONFIG.PSU__USE__S_AXI_GP2 {1} \
] $ps

# AXI DMA (simple mode, 8-bit streams, long transfers, unaligned/DRE)
set dma [create_bd_cell -type ip -vlnv xilinx.com:ip:axi_dma axi_dma_0]
set_property -dict [list \
  CONFIG.c_include_sg {0} \
  CONFIG.c_include_mm2s {1} \
  CONFIG.c_include_s2mm {1} \
  CONFIG.c_m_axis_mm2s_tdata_width {8} \
  CONFIG.c_s_axis_s2mm_tdata_width {8} \
  CONFIG.c_m_axi_mm2s_data_width {32} \
  CONFIG.c_m_axi_s2mm_data_width {32} \
  CONFIG.c_include_mm2s_dre {1} \
  CONFIG.c_include_s2mm_dre {1} \
  CONFIG.c_sg_length_width {26} \
  CONFIG.c_mm2s_burst_size {16} \
  CONFIG.c_s2mm_burst_size {16} \
] $dma

# FINN accelerator
set finn_vlnv [lindex [get_ipdefs -all *finn_design*] 0]
puts "FINN IP VLNV: $finn_vlnv"
set finn [create_bd_cell -type ip -vlnv $finn_vlnv finn_accel]

# Interconnects: PS -> DMA control, DMA -> PS memory
set sc_ctrl [create_bd_cell -type ip -vlnv xilinx.com:ip:smartconnect sc_ctrl]
set_property -dict [list CONFIG.NUM_SI {1} CONFIG.NUM_MI {1} CONFIG.NUM_CLKS {1}] $sc_ctrl
set sc_data [create_bd_cell -type ip -vlnv xilinx.com:ip:smartconnect sc_data]
set_property -dict [list CONFIG.NUM_SI {2} CONFIG.NUM_MI {1} CONFIG.NUM_CLKS {1}] $sc_data

# Reset + constant for the simulation-only port
set rst [create_bd_cell -type ip -vlnv xilinx.com:ip:proc_sys_reset rst_0]
set zero [create_bd_cell -type ip -vlnv xilinx.com:ip:xlconstant const_0]
set_property -dict [list CONFIG.CONST_VAL {0} CONFIG.CONST_WIDTH {1}] $zero

# ---- data streams
connect_bd_intf_net [get_bd_intf_pins axi_dma_0/M_AXIS_MM2S] [get_bd_intf_pins finn_accel/s_axis_0]
connect_bd_intf_net [get_bd_intf_pins finn_accel/m_axis_0]   [get_bd_intf_pins axi_dma_0/S_AXIS_S2MM]
# ---- memory-mapped
connect_bd_intf_net [get_bd_intf_pins zynq_ps/M_AXI_HPM0_FPD] [get_bd_intf_pins sc_ctrl/S00_AXI]
connect_bd_intf_net [get_bd_intf_pins sc_ctrl/M00_AXI]        [get_bd_intf_pins axi_dma_0/S_AXI_LITE]
connect_bd_intf_net [get_bd_intf_pins axi_dma_0/M_AXI_MM2S]   [get_bd_intf_pins sc_data/S00_AXI]
connect_bd_intf_net [get_bd_intf_pins axi_dma_0/M_AXI_S2MM]   [get_bd_intf_pins sc_data/S01_AXI]
connect_bd_intf_net [get_bd_intf_pins sc_data/M00_AXI]        [get_bd_intf_pins zynq_ps/S_AXI_HP0_FPD]

# ---- clock (100 MHz pl_clk0) and reset
connect_bd_net [get_bd_pins zynq_ps/pl_clk0] \
  [get_bd_pins zynq_ps/maxihpm0_fpd_aclk] [get_bd_pins zynq_ps/saxihp0_fpd_aclk] \
  [get_bd_pins axi_dma_0/s_axi_lite_aclk] [get_bd_pins axi_dma_0/m_axi_mm2s_aclk] [get_bd_pins axi_dma_0/m_axi_s2mm_aclk] \
  [get_bd_pins finn_accel/ap_clk] [get_bd_pins sc_ctrl/aclk] [get_bd_pins sc_data/aclk] [get_bd_pins rst_0/slowest_sync_clk]
connect_bd_net [get_bd_pins zynq_ps/pl_resetn0] [get_bd_pins rst_0/ext_reset_in]
connect_bd_net [get_bd_pins rst_0/peripheral_aresetn] \
  [get_bd_pins axi_dma_0/axi_resetn] [get_bd_pins finn_accel/ap_rst_n] \
  [get_bd_pins sc_ctrl/aresetn] [get_bd_pins sc_data/aresetn]
if {[llength [get_bd_pins -quiet finn_accel/sim_finish]]} {
  connect_bd_net [get_bd_pins const_0/dout] [get_bd_pins finn_accel/sim_finish]
}

assign_bd_address
validate_bd_design
save_bd_design
puts "=== BLOCK DESIGN VALIDATE OK ==="

# ---------------- wrapper, implementation, XSA ----------------
make_wrapper -files [get_files design_1.bd] -top
set wrap [lindex [glob -nocomplain $out_dir/$pname/$pname.*/sources_1/bd/design_1/hdl/design_1_wrapper.v] 0]
if {$wrap eq ""} { error "wrapper file not found" }
add_files -norecurse $wrap
set_property top design_1_wrapper [current_fileset]
update_compile_order -fileset sources_1
puts "=== WRAPPER OK: $wrap ==="
if {[lindex $argv 1] eq "check"} { puts "=== CHECK OK (stopping before implementation) ==="; exit 0 }

launch_runs impl_1 -to_step write_bitstream -jobs 4
wait_on_run impl_1
if {[get_property PROGRESS [get_runs impl_1]] ne "100%"} { error "implementation failed" }

open_run impl_1
report_utilization -file $out_dir/utilization_system.txt
report_timing_summary -file $out_dir/timing_system.txt
write_hw_platform -fixed -include_bit -force -file $out_dir/$tag.xsa
puts "=== DONE: $out_dir/$tag.xsa ==="

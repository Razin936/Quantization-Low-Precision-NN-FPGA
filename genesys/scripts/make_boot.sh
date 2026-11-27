#!/bin/bash
# make_boot.sh <tag> : create BOOT.BIN (FSBL + PMUFW + bitstream + app) for SD-card boot
set -e
tag=$1
base=$HOME/genesys_sys
ws=$base/vitis_$tag
out=$base/boot_$tag
mkdir -p $out
unzip -o -j $base/$tag/$tag.xsa '*.bit' -d $out > /dev/null
bit=$(ls $out/*.bit | head -n 1)
fsbl=$(find $ws/plat -name fsbl.elf  | head -n 1)
pmu=$(find  $ws/plat -name pmufw.elf | head -n 1)
app=$(find  $ws/finn_test -name finn_test.elf | head -n 1)
echo "bit : $bit"; echo "fsbl: $fsbl"; echo "pmu : $pmu"; echo "app : $app"
for f in "$bit" "$fsbl" "$pmu" "$app"; do [ -f "$f" ] || { echo "MISSING FILE"; exit 1; }; done
cat > $out/boot.bif <<BIF
the_ROM_image:
{
  [bootloader, destination_cpu=a53-0] $fsbl
  [pmufw_image] $pmu
  [destination_device=pl] $bit
  [destination_cpu=a53-0, exception_level=el-3, trustzone] $app
}
BIF
/tools/Xilinx/Vitis/2024.2/bin/bootgen -arch zynqmp -image $out/boot.bif -w -o $out/BOOT.BIN
ls -l $out/BOOT.BIN
echo "=== BOOT.BIN READY: $out/BOOT.BIN ==="

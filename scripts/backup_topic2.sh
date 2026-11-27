#!/bin/bash
# Collects all Topic 2 data into E:\AHE_Topic2 (safe to run again any time)
DEST=/mnt/e/AHE_Topic2
B=~/finn_builds
mkdir -p $DEST/{scripts,models,builds,estimates,accuracy,logs}
# scripts + setup
cp $B/*.py $DEST/scripts/ 2>/dev/null
cp ~/backup_topic2.sh $DEST/scripts/
cp ~/finn/setup-local.sh $DEST/scripts/setup-local_patched.sh
cp ~/.bashrc $DEST/scripts/bashrc_copy.txt
# exported models
cp $B/*_export.onnx $DEST/models/ 2>/dev/null
# full builds: reports, bitstreams, configs
for d in $B/*_aupzu3_*/; do
  n=$(basename $d); mkdir -p $DEST/builds/$n
  cp -r $d/report $DEST/builds/$n/ 2>/dev/null
  cp -r $d/bitfile $DEST/builds/$n/ 2>/dev/null
  cp $d/build_dataflow.log $d/time_per_step.json $d/auto_folding_config.json $DEST/builds/$n/ 2>/dev/null
done
# estimate-only builds
for d in $B/*_builder/; do n=$(basename $d); mkdir -p $DEST/estimates/$n; cp -r $d/report $DEST/estimates/$n/ 2>/dev/null; done
# logs + accuracy
cp $B/*.log $DEST/logs/ 2>/dev/null
cp $B/*.json $DEST/accuracy/ 2>/dev/null
# one summary table of all builds (opens in Excel)
python3 - << 'PY' > $DEST/results_summary.csv
import json, glob, os
print("build,LUT,FF,BRAM36,BRAM18,DSP,WNS_ns,Fmax_MHz,Power_W,Top_LUT,Top_FF")
for d in sorted(glob.glob(os.path.expanduser("~/finn_builds/*_aupzu3_*"))):
    try:
        o = json.load(open(f"{d}/report/ooc_synth_and_timing.json"))
        t = json.load(open(f"{d}/report/post_synth_resources.json"))["(top)"]
        print(f"{os.path.basename(d)},{o['LUT']},{o['FF']},{o['BRAM_36K']},{o['BRAM_18K']},{o['DSP']},{o['WNS']},{o['fmax_mhz']:.1f},{o['total_power_W']},{t['LUT']},{t['FF']}")
    except Exception as e:
        pass
PY
cp -r $B/rq1 $DEST/ 2>/dev/null
# versions
{ echo "Saved: $(date)"; echo "FINN commit: $(cd ~/finn && git rev-parse --short HEAD)"; /tools/Xilinx/Vivado/2024.2/bin/vivado -version 2>/dev/null | head -1; python3 --version; } > $DEST/versions.txt
echo "Saved to E:\\AHE_Topic2  ($(du -sh $DEST | cut -f1))"
ls $DEST

# Quantization and Low-Precision Neural Networks on FPGAs

Post-training quantization (PTQ) vs. quantization-aware training (QAT), measured on real FPGA hardware cost.
Networks are trained and quantized with **Brevitas**, compiled to dataflow accelerators with **FINN**, and synthesized with **Vivado 2024.2** (AMD Zynq UltraScale+).

## Hardware

- **Board:** Digilent Genesys ZU-5EV (Zynq UltraScale+ XCZU5EV-1SFVC784E, Rev D)
- **Second target (resource comparison):** AUP-ZU3 (ZU3EG)
- **Tools:** FINN, Brevitas, Vivado/Vitis 2024.2

## Results on the Genesys ZU-5EV

Full system (ARM + AXI DMA + FINN accelerator), post-route, 100 MHz clock, Vivado 2024.2:

| | QAT W2A2 | PTQ W4A4 |
|---|---|---|
| CLB LUTs | 9,655 | 12,529 (+30%) |
| CLB registers | 17,805 | 19,257 |
| Block RAM tiles | 7.5 | 10.5 (+40%) |
| DSPs | 0 | 1 |
| Worst setup slack (WNS) | +3.863 ns | +2.878 ns |
| Worst hold slack (WHS) | +0.011 ns | +0.012 ns |

All timing constraints are met for both designs. Text reports: [`genesys/reports_qat`](genesys/reports_qat), [`genesys/reports_ptq`](genesys/reports_ptq).

## Screenshots

**System block design** (Zynq PS, AXI DMA, FINN accelerator):

![Block design](images/vivado_vitis/01_block_design_qat.png)

**Address map** (DMA control registers at 0xA000_0000):

![Address editor](images/vivado_vitis/02c_address_editor_qat.png)

**Placed design on the chip** (QAT W2A2 left, PTQ W4A4 right):

<img src="images/vivado_vitis/05_device_view_qat.png" width="48%"> <img src="images/vivado_vitis/05_device_view_ptq.png" width="48%">

**Utilization and timing:**

![Utilization QAT](images/vivado_vitis/03_utilization_qat.png)
![Timing QAT](images/vivado_vitis/04_timing_summary_qat.png)
![Utilization PTQ](images/vivado_vitis/03_utilization_ptq.png)
![Timing PTQ](images/vivado_vitis/04_timing_summary_ptq.png)

More: [`images/vivado_vitis`](images/vivado_vitis) · On-board results (after the lab test): [`images/hardware`](images/hardware)

## Questions

1. **RQ1 (PTQ vs. QAT at equal accuracy):** how many bits does each method need to stay within 1 point of the FP32 baseline, and what does that cost on the FPGA (LUT, BRAM, DSP, Fmax, power)?
2. **RQ2 (do BOPs predict hardware cost?):** BOPs (bit operations = MACs x weight bits x activation bits) are a common cost proxy. Do they match synthesized FPGA cost? FINN builds a k-bit activation from 2^k - 1 thresholds per channel, which BOPs ignore.

## Key results

**RQ1, TFC network on MNIST (FP32 baseline 97.51%, target >= 96.51%)**

| Config | PTQ min-max | PTQ GPTQ | QAT |
|---|---|---|---|
| W8A8 | 97.52 | 97.51 | 97.55 |
| W4A4 | 97.27 | 97.17 | 97.49 |
| W2A2 | 15.47 | 54.46 | 97.09 |

**RQ1, CNV network on CIFAR-10 (FP32 baseline 90.70%, target >= 89.70%)**

| Config | PTQ min-max | PTQ GPTQ | QAT |
|---|---|---|---|
| W8A8 | 90.65 | 90.69 | 90.39 |
| W4A4 | 85.99 | 79.96 | 90.51 |
| W2A2 | 10.00 | 10.27 | 87.46 (per-channel learned scale) |

At equal accuracy, QAT needs 2 to 4 fewer bits than PTQ (MNIST: 2 vs. 4 bits; CIFAR-10: 4 vs. 8 bits).

**Hardware cost of the equal-accuracy TFC designs** (post-synthesis, accelerator only, 100 MHz target)

| Design | Chip | LUT | BRAM18 | DSP | Fmax (MHz) | Power (W) |
|---|---|---|---|---|---|---|
| QAT W2A2 (97.09%) | AUP-ZU3 (ZU3EG) | 5,427 | 11 | 0 | 183 | 0.295 |
| PTQ W4A4 (97.27%) | AUP-ZU3 (ZU3EG) | 7,765 | 17 | 1 | 152 | 0.339 |
| QAT W2A2 | Genesys ZU-5EV | 5,693 | 11 | 0 | 152 | 0.398 |
| PTQ W4A4 | Genesys ZU-5EV | 8,567 | 17 | 1 | 131 | 0.428 |

PTQ at 4 bits costs +43% LUT and +55% BRAM compared with QAT at 2 bits, and the ranking is the same on both chips. The PTQ W8A8 design (97.52%) does not fit the AUP-ZU3 as a full system. On CIFAR-10, only the QAT designs with 2-bit weights fit the ZU3EG (25,219 LUT, 254 BRAM18, 156 MHz).

**RQ2, BOPs as a cost predictor (14 synthesized designs)**

- BOPs rank designs well: Spearman rho = 0.95 (LUT) and 1.00 (BRAM).
- They size them poorly: a BRAM model based on memory bits (weights + thresholds) has a median error of about 22%, versus about 60% for a BOPs-proportional model.
- Measured on CNV, going from W4A4 to W8A8 multiplies BOPs by 4 but threshold memory by 15 (BRAM18: 40 to 604), because thresholds grow as 2^k - 1.
- The same W4A4 network costs either 68k LUT + 1 DSP or 34k LUT + 310 DSP depending on the MVAU implementation, at identical BOPs.

**Board test (Genesys ZU-5EV):** the full system (ARM + AXI DMA + FINN accelerator, timing met at 100 MHz) and a bare-metal C test program are built; on-board accuracy, FPS and latency are measured in the lab and will be added here.

## Repository layout

```
scripts/      training (Brevitas), FINN builds, analysis
models/       exported ONNX networks
rq1/          PTQ/QAT results and exports
builds/       synthesis reports (no bitstreams)
estimates/    FINN estimates
accuracy/     accuracy results
logs/         build and training logs
genesys/      Vivado/Vitis scripts, C test program, synthesis and implementation reports for the Genesys ZU-5EV
images/       Vivado/Vitis screenshots and on-board results
results_summary.csv   all designs in one table
versions.txt          tool versions
```

Large files (`*.bit`, `*.xsa`, `BOOT.BIN`) are not stored in git; rebuild them with the scripts below.

## Reproduce

Tools: Python 3.12, Brevitas 0.13.4, FINN (commit `2985f58fa`, local venv), Vivado/Vitis HLS 2024.2 (Linux, WSL2 Ubuntu 22.04). Details in `versions.txt`.

```bash
python rq1_tfc.py all                          # TFC: FP32, PTQ, QAT on MNIST
python rq1_cnv.py all                          # CNV: FP32, PTQ, QAT on CIFAR-10
python build_bitfile.py tfc AUP-ZU3_8GB 100000 # FINN build + bitstream (AUP-ZU3)
python build_genesys.py <model>.onnx 100000    # FINN accelerator for the Genesys ZU-5EV
vivado -mode batch -source genesys_bd2.tcl -tclargs <tag>   # system: ARM + DMA + accelerator
xsct build_app.tcl <tag> && ./make_boot.sh <tag>            # C test program and BOOT.BIN
python collect_results.py                      # all_designs.csv (measured vs. estimated)
```

## Limitations

Small networks (TFC on MNIST, CNV on CIFAR-10), single training runs, and resource numbers from synthesis (not place-and-route of the full system for every design). GPTQ at 4 bits underperformed min-max on CNV, probably because batch-norm layers were not folded before quantization.
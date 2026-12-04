# Board results: Genesys ZU-5EV (measured 03.12.2026)

Both FINN accelerators (TFC network, MNIST) were measured on a Digilent Genesys ZU-5EV (Zynq UltraScale+ `xczu5ev-sfvc784-1-e`) at 100 MHz, with a bare-metal C program on the Cortex-A53 driving an AXI DMA.

## Results

| Measurement | QAT W2A2 | PTQ W4A4 |
|---|---|---|
| Accuracy, 10,000 MNIST test images (board) | **97.11 %** (9,711) | **97.27 %** (9,727) |
| Accuracy in software | 97.09 % | 97.27 % |
| Throughput, batch of 10,000, 5 repeats | **111,574 FPS** (89,626 µs) | **111,574 FPS** (89,626 µs) |
| Single-image latency incl. DMA setup, 1,000 runs | **35 µs** (min 35, max 35) | **35 µs** (min 35, max 36) |
| Correct in the first 1,000 images | 965 | 971 |
| Accelerator LUTs (out-of-context synthesis) | 5,693 | 8,567 |

![Summary](figures/fig5_summary_table.png)

## Findings

1. **Hardware accuracy matches software:** PTQ exactly, QAT within 0.02 percentage points.
2. **Both designs reach the same system throughput.** 8.96 µs per image is about 896 clock cycles for 784 pixels, so the 8-bit input stream and the DMA limit the system, not the accelerator (I/O limit at 100 MHz: 127,551 FPS; measured: 87 % of it).
3. **QAT W2A2 needs about a third fewer LUTs for the same speed** (19,598 vs 13,024 FPS per 1,000 LUTs).
4. **Latency is dominated by overhead:** streaming 784 pixels takes about 7.8 µs (computed, not measured) of the measured 35 µs; the rest is DMA setup and cache maintenance.

| | |
|---|---|
| ![Accuracy](figures/fig1_accuracy.png) | ![Throughput](figures/fig2_throughput.png) |
| ![Cost vs speed](figures/fig3_cost_vs_speed.png) | ![Latency](figures/fig4_latency.png) |

## Method

- System: ARM Cortex-A53 → AXI DMA (MM2S, `0xA0000000`) → FINN accelerator → AXI DMA (S2MM) → DDR. Clock 100 MHz. Vivado/Vitis 2024.2 (build), XSDB 2025.2 (loading).
- Test program: `src/finn_test_main.c`. The 10,000 test images are embedded in the program; results are printed over UART (115200 baud).
- Loading: over JTAG with XSDB (bitstream, processor setup with `psu_init`, program download).

## Problems found on the board and how we fixed them

| Problem | Symptom | Cause | Fix |
|---|---|---|---|
| SD boot | No UART output, ERR LED on; BootROM error register `0x80004B00` | Error 0x4B: "no image found in SD/eMMC" on the lab's 128 GB SDXC card | Loaded over JTAG instead |
| DDR memory | Program crashed at its first instruction; writing `0x4000` also changed `0x0` | Board preset assumes x8 / 4 Gbit DDR4 chips; the lab board has a Kingston CBD26D4S9S1KC-4 module (1Rx16, 8 Gbit x16 chips) | DDR settings changed to 16-bit width, 8192 Mbit, 1 bank-group bit, 16 row bits (`scripts/ddrfix.tcl`) |
| DMA without TLAST | Second transfer failed (`S2MM_SR = 0x11` / `0x5011`, DMAIntErr) | Accelerator output has no TLAST; the S2MM error flag is sticky | DMA soft reset before every transfer; wait only for the IOC flag (5 s timeout) |

## Files

| Path | Content |
|---|---|
| `logs/qat_w2a2_uart.txt` | UART log, QAT W2A2 (two failed runs before the DMA fix, then the result) |
| `logs/ptq_w4a4_uart.txt` | UART log, PTQ W4A4; the last block is a QAT re-run with the final program |
| `logs/README_results.txt` | Notes on the logs |
| `screenshots/` | Terminal screenshots of both runs |
| `photos/` | Board photos (Genesys ZU-5EV with the DDR4 module) |
| `figures/` | Result charts (PNG 300 dpi, PDF) |
| `src/finn_test_main.c` | Final test program (with the DMA fix) |
| `scripts/ddrfix.tcl` | Vivado script that sets the DDR parameters for the Kingston x16 module |

## Limits

- One board, one run per design (5 repeats for throughput, 1,000 for latency).
- Latency includes DMA setup and cache operations; it is an upper bound for the accelerator alone.
- SD-card boot is not solved; all results come from JTAG loading.

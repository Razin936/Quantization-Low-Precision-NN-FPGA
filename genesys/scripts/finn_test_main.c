/* finn_test_main.c
 * Bare-metal test of a FINN TFC accelerator on the Digilent Genesys ZU-5EV.
 * Path: ARM DDR -> AXI DMA (MM2S) -> FINN accelerator -> AXI DMA (S2MM) -> ARM DDR
 * Measures: accuracy on the 10,000 MNIST test images, throughput (FPS), single-image latency.
 * The DMA is driven by direct register access (no driver version dependence).
 */
#include <stdint.h>
#include <string.h>
#include "xil_printf.h"
#include "xil_io.h"
#include "xil_cache.h"
#include "xtime_l.h"

#define DMA_BASE        0xA0000000UL   /* from the XSA address map */
#define MM2S_DMACR      0x00
#define MM2S_DMASR      0x04
#define MM2S_SA         0x18
#define MM2S_LENGTH     0x28
#define S2MM_DMACR      0x30
#define S2MM_DMASR      0x34
#define S2MM_DA         0x48
#define S2MM_LENGTH     0x58
#define SR_IOC          (1u << 12)
#define SR_ERR_MASK     ((1u << 4) | (1u << 5) | (1u << 6))   /* DMAIntErr, DMASlvErr, DMADecErr */

#define N_IMG           10000
#define IMG_BYTES       784
#define OUT_PAD         10048          /* multiple of 64 (cache line) */
#define LAT_N           1000           /* single-image latency runs */
#define N_REPEAT        5              /* throughput repetitions */

/* embed raw test data (built by make_mnist_bins.py) */
__asm__(".section .rodata\n"
        ".balign 64\n"
        ".global mnist_images\n"
        "mnist_images:\n"
        ".incbin \"/home/shale/genesys_sys/data/mnist_images.bin\"\n"
        ".balign 64\n"
        ".global mnist_labels\n"
        "mnist_labels:\n"
        ".incbin \"/home/shale/genesys_sys/data/mnist_labels.bin\"\n"
        ".text\n");
extern const uint8_t mnist_images[];
extern const uint8_t mnist_labels[];

static uint8_t out_buf[OUT_PAD] __attribute__((aligned(64)));

static inline void     wr(uint32_t off, uint32_t v) { Xil_Out32(DMA_BASE + off, v); }
static inline uint32_t rd(uint32_t off)             { return Xil_In32(DMA_BASE + off); }

static void dump_status(const char *why)
{
    xil_printf("DMA %s: MM2S_SR=0x%08x S2MM_SR=0x%08x\r\n", why, rd(MM2S_DMASR), rd(S2MM_DMASR));
}

static int dma_init(void)
{
    wr(MM2S_DMACR, 4);                 /* soft reset */
    wr(S2MM_DMACR, 4);
    for (int t = 1000000; t > 0; t--)
        if (!(rd(MM2S_DMACR) & 4) && !(rd(S2MM_DMACR) & 4)) break;
    wr(MM2S_DMACR, 1);                 /* run */
    wr(S2MM_DMACR, 1);
    return 0;
}

/* send n images, receive n result bytes. returns 0 ok, <0 error. ticks = time of the transfer */
static int run_batch(const uint8_t *in, uint32_t n, uint64_t *ticks)
{
    XTime t0, t1;
    uint32_t in_len = n * IMG_BYTES;

    Xil_DCacheFlushRange((UINTPTR)in, in_len);
    memset(out_buf, 0xFF, OUT_PAD);
    Xil_DCacheFlushRange((UINTPTR)out_buf, OUT_PAD);

    wr(S2MM_DMASR, SR_IOC | (1u << 13) | (1u << 14));   /* clear old flags */
    wr(MM2S_DMASR, SR_IOC | (1u << 13) | (1u << 14));

    wr(S2MM_DA, (uint32_t)(UINTPTR)out_buf);            /* arm the receiver first */
    wr(S2MM_LENGTH, n);

    XTime_GetTime(&t0);
    wr(MM2S_SA, (uint32_t)(UINTPTR)in);
    wr(MM2S_LENGTH, in_len);

    uint32_t sr;
    XTime limit = t0 + 5ULL * COUNTS_PER_SECOND;        /* 5 s timeout */
    for (;;) {
        sr = rd(S2MM_DMASR);
        if (sr & SR_IOC) break;
        if ((sr & SR_ERR_MASK) || (rd(MM2S_DMASR) & SR_ERR_MASK)) { dump_status("ERROR"); return -2; }
        XTime now; XTime_GetTime(&now);
        if (now > limit) { dump_status("TIMEOUT"); return -1; }
    }
    XTime_GetTime(&t1);
    *ticks = t1 - t0;
    Xil_DCacheInvalidateRange((UINTPTR)out_buf, OUT_PAD);
    return 0;
}

static uint32_t to_us(uint64_t ticks) { return (uint32_t)((ticks * 1000000ULL) / COUNTS_PER_SECOND); }

int main(void)
{
    uint64_t ticks;
    xil_printf("\r\n==== FINN TFC on Genesys ZU-5EV: bare-metal test ====\r\n");
    xil_printf("timer: %d counts/s\r\n", (int)COUNTS_PER_SECOND);
    dma_init();

    /* 1) sanity: first 10 images */
    if (run_batch(mnist_images, 10, &ticks) != 0) { xil_printf("sanity run failed\r\n"); return -1; }
    xil_printf("first 10: pred  = "); for (int i = 0; i < 10; i++) xil_printf("%d ", out_buf[i]);
    xil_printf("\r\nfirst 10: label = "); for (int i = 0; i < 10; i++) xil_printf("%d ", mnist_labels[i]);
    xil_printf("\r\n");

    /* 2) accuracy + throughput: all 10,000 images in one transfer, repeated */
    uint32_t best_us = 0xFFFFFFFFu, sum_us = 0;
    uint32_t correct = 0;
    for (int r = 0; r < N_REPEAT; r++) {
        if (run_batch(mnist_images, N_IMG, &ticks) != 0) { xil_printf("batch run failed\r\n"); return -1; }
        uint32_t us = to_us(ticks);
        sum_us += us; if (us < best_us) best_us = us;
        if (r == 0) { correct = 0; for (int i = 0; i < N_IMG; i++) if (out_buf[i] == mnist_labels[i]) correct++; }
    }
    uint32_t avg_us = sum_us / N_REPEAT;
    xil_printf("\r\n--- accuracy (10,000 MNIST test images) ---\r\n");
    xil_printf("correct: %d / %d  = %d.%02d %%\r\n", correct, N_IMG, correct / 100, correct % 100);
    xil_printf("\r\n--- throughput (batch of %d images, %d repeats) ---\r\n", N_IMG, N_REPEAT);
    xil_printf("avg time: %d us   best: %d us\r\n", avg_us, best_us);
    xil_printf("FPS (avg):  %d\r\n", (uint32_t)(((uint64_t)N_IMG * 1000000ULL) / avg_us));
    xil_printf("FPS (best): %d\r\n", (uint32_t)(((uint64_t)N_IMG * 1000000ULL) / best_us));

    /* 3) latency: one image per DMA transfer (includes DMA setup + cache ops) */
    uint32_t lat_sum = 0, lat_min = 0xFFFFFFFFu, lat_max = 0, lat_ok = 0;
    for (int i = 0; i < LAT_N; i++) {
        if (run_batch(mnist_images + (uint32_t)i * IMG_BYTES, 1, &ticks) != 0) { xil_printf("latency run failed\r\n"); return -1; }
        uint32_t us = to_us(ticks);
        lat_sum += us; if (us < lat_min) lat_min = us; if (us > lat_max) lat_max = us;
        if (out_buf[0] == mnist_labels[i]) lat_ok++;
    }
    xil_printf("\r\n--- single-image latency (%d runs, incl. DMA setup) ---\r\n", LAT_N);
    xil_printf("avg: %d us   min: %d us   max: %d us   (correct %d/%d)\r\n", lat_sum / LAT_N, lat_min, lat_max, lat_ok, LAT_N);
    xil_printf("\r\n==== DONE ====\r\n");
    return 0;
}

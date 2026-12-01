/*
 * qram_loader.c -- host-side workload for the gem5 runs (gem5_host/)
 *
 *   qram_loader <n_words> load   copy n 32-bit words from host DRAM into the
 *                                QRAM leaf memory (the Stage 5 data load)
 *   qram_loader <n_words> scan   read all n words back from the leaf memory
 *                                one by one (a classical sequential read)
 *
 * The leaf memory is a separate physical region that the gem5 configuration
 * maps, uncacheable, at virtual address LEAF_VADDR. Only the copy or scan loop
 * is measured: gem5 statistics are reset before it and dumped after it with
 * gem5's x86 pseudo-instructions (opcode 0F 04 followed by the function code).
 * The dataset lives in a zero-initialised global array, so no setup writes
 * reach DRAM before the measured loop.
 */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define MAX_WORDS  (1u << 20)
#define LEAF_VADDR 0x200000000UL

uint32_t dataset[MAX_WORDS];          /* host copy of the data, in DRAM */

static inline void m5_reset_stats(void)
{
    __asm__ volatile("xor %%edi, %%edi\n\txor %%esi, %%esi\n\t"
                     ".byte 0x0F, 0x04\n\t.word 0x40"
                     ::: "rax", "rdi", "rsi", "memory");
}

static inline void m5_dump_stats(void)
{
    __asm__ volatile("xor %%edi, %%edi\n\txor %%esi, %%esi\n\t"
                     ".byte 0x0F, 0x04\n\t.word 0x41"
                     ::: "rax", "rdi", "rsi", "memory");
}

int main(int argc, char **argv)
{
    if (argc != 3) {
        fprintf(stderr, "usage: %s <n_words> load|scan\n", argv[0]);
        return 1;
    }
    unsigned long n = strtoul(argv[1], NULL, 0);
    if (n == 0 || n > MAX_WORDS) {
        fprintf(stderr, "n_words must be 1 .. %u\n", MAX_WORDS);
        return 1;
    }
    volatile uint32_t *leaf = (volatile uint32_t *)LEAF_VADDR;
    uint64_t sum = 0;

    if (strcmp(argv[2], "load") == 0) {
        m5_reset_stats();
        for (unsigned long i = 0; i < n; i++)
            leaf[i] = dataset[i];
        m5_dump_stats();
    } else if (strcmp(argv[2], "scan") == 0) {
        m5_reset_stats();
        for (unsigned long i = 0; i < n; i++)
            sum += leaf[i];
        m5_dump_stats();
    } else {
        fprintf(stderr, "mode must be load or scan\n");
        return 1;
    }
    printf("mode=%s n=%lu checksum=%lu\n", argv[2], n, (unsigned long)sum);
    return 0;
}

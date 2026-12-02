#include <am.h>
#include <klib.h>
#include <stdint.h>
#include <gem5/asm/generic/m5ops.h>

// Generated declarations, guest buffer bounds and run_cases().
#include "cases.h"

static inline uint64_t cycles(void)
{
    uint64_t value;
    asm volatile("rdcycle %0" : "=r"(value) :: "memory");
    return value;
}

// Same encoding and argument registers as util/m5/src/abi/riscv/m5op.S.
#define STATS_OP(op) asm volatile("li a0, 0\n li a1, 0\n .word (0x7b | (%0 << 25))" \
                                 :: "i"(op) : "a0", "a1", "memory")

static void result(unsigned id, uint64_t elapsed, uint64_t ones)
{
    printf("CNC_ROW %u %lu %lu\n", id, elapsed, ones);
}

#ifdef HAS_CHAIN
static void chain(unsigned id, void (*kernel)(uint64_t), unsigned warm, unsigned reps)
{
    kernel(warm);
    STATS_OP(M5OP_RESET_STATS);
    uint64_t start = cycles();
    kernel(reps);
    uint64_t end = cycles();
    STATS_OP(M5OP_DUMP_STATS);
    result(id, end - start, 0);
}
#endif

#ifdef HAS_PATTERN
#include "pattern.h"

static void pattern(unsigned id, history_fn kernel, unsigned sites, unsigned length,
                    enum input_mode mode, unsigned seed, unsigned warm, unsigned reps)
{
    prepare_pattern(sites, length, mode, seed);
    kernel(warm, streams, length);
    STATS_OP(M5OP_RESET_STATS);
    uint64_t start = cycles();
    uint64_t ones = kernel(reps, streams, length);
    uint64_t end = cycles();
    STATS_OP(M5OP_DUMP_STATS);
    // Each stream was initialized with an exact 50:50 mix before shuffling.
    uint64_t expected = mode == ZERO ? 0 : (uint64_t)sites * reps / 2;
    if (ones != expected) {
        printf("CNC_BAD %u expected %lu got %lu\n", id, expected, ones);
        _halt(1);
    }
    result(id, end - start, ones);
}
#endif

#ifdef HAS_INDIRECT
#include "indirect.h"

static void indirect(unsigned id, indirect_fn kernel, unsigned sites, unsigned targets,
                     unsigned length, int shuffled, unsigned seed, unsigned warm, unsigned reps)
{
    prepare_indirect(sites, targets, length, shuffled, seed);
    const uint8_t *limit = sequence + sites * length;
    init_trace(sites * reps);
    kernel(warm, sequence, limit, warm_trace);
    STATS_OP(M5OP_RESET_STATS);
    uint64_t start = cycles();
    uint32_t *end = kernel(reps, sequence, limit, trace);
    uint64_t stop = cycles();
    STATS_OP(M5OP_DUMP_STATS);
    result(id, stop - start, 0);
    if (!check_indirect(id, end, sites, targets, length, reps)) {
        printf("CNC_BAD indirect %u\n", id);
        _halt(1);
    }
}
#endif

#include "run_cases.inc"

int main(const char *args)
{
    run_cases();
    printf("CNC_DONE\n");
    return 0;
}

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
static uint32_t data[MAX_SITES][MAX_LENGTH];
static uint32_t *streams[MAX_SITES];

static uint32_t next_random(uint32_t *state)
{
    uint32_t x = *state;
    x ^= x << 13;
    x ^= x >> 17;
    x ^= x << 5;
    return *state = x;
}

enum input_mode { ZERO, ALTERNATING, SHUFFLED };
typedef uint64_t (*history_fn)(uint64_t, uint32_t **, uint32_t);

static void pattern(unsigned id, history_fn kernel, unsigned sites, unsigned length,
                    enum input_mode mode, unsigned seed, unsigned warm, unsigned reps)
{
    for (unsigned pc = 0; pc < sites; pc++) {
        streams[pc] = data[pc];
        for (unsigned i = 0; i < length; i++)
            data[pc][i] = mode == ZERO ? 0 : ((i + pc) & 1);
        if (mode == SHUFFLED) {
            for (unsigned i = length - 1; i > 0; i--) {
                unsigned j = next_random(&seed) % (i + 1);
                uint32_t tmp = data[pc][i];
                data[pc][i] = data[pc][j];
                data[pc][j] = tmp;
            }
        }
    }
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

#include "run_cases.inc"

int main(const char *args)
{
    run_cases();
    printf("CNC_DONE\n");
    return 0;
}

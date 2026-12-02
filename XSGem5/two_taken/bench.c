#include <stdint.h>
#include "case.h"

extern uint64_t tt_kernel(uint64_t laps, const uint8_t *input, uint64_t offset);

#ifdef TT_NATIVE
#include "timing.h"
int main(void)
{
    init_timer();
    before_warmup();
    tt_kernel(warm, input, 0);
    uint64_t start = start_timer();
    uint64_t sum = tt_kernel(laps, input, offset);
    finish(0, start, sum);
    return sum != expected;
}
#else
#include <am.h>
#include <klib.h>
#include <gem5/asm/generic/m5ops.h>
#define STATS(op) asm volatile("li a0,0\n li a1,0\n .word (0x7b | (%0 << 25))" \
                               :: "i"(op) : "a0", "a1", "memory")
static inline uint64_t cycle(void)
{
    uint64_t n;
    asm volatile("rdcycle %0" : "=r"(n) :: "memory");
    return n;
}

int main(const char *args)
{
    if (warm)
        tt_kernel(warm, input, 0);
    STATS(M5OP_RESET_STATS);
    uint64_t start = cycle();
    uint64_t sum = tt_kernel(laps, input, offset);
    uint64_t elapsed = cycle() - start;
    STATS(M5OP_DUMP_STATS);
    printf("TT_ROW %lu %lu\n", elapsed, sum);
    if (sum != expected)
        _halt(1);
    printf("TT_DONE\n");
    return 0;
}
#endif

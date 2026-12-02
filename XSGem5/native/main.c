#include "timing.h"
#include "cases.h"

#ifdef HAS_CHAIN
static void chain(unsigned id, void (*kernel)(uint64_t), unsigned warm, unsigned reps)
{
    before_warmup();
    kernel(warm);
    uint64_t start = start_timer();
    kernel(reps);
    finish(id, start, 0);
}
#endif

#ifdef HAS_PATTERN
#include "pattern.h"

static void pattern(unsigned id, history_fn kernel, unsigned sites, unsigned length,
                    enum input_mode mode, unsigned seed, unsigned warm, unsigned reps)
{
    prepare_pattern(sites, length, mode, seed);
    before_warmup();
    kernel(warm, streams, length);
    uint64_t start = start_timer();
    uint64_t ones = kernel(reps, streams, length);
    finish(id, start, ones);
    if (ones != (mode == ZERO ? 0 : (uint64_t)sites * reps / 2)) {
        fprintf(stderr, "Incorrect number of ones at point %u\n", id);
        exit(1);
    }
}
#endif

#include "run_cases.inc"

int main(void)
{
    init_timer();
    run_cases();
    return 0;
}

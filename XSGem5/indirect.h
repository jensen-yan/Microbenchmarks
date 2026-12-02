// Input is interleaved by lap then static site. Each landing records its own
// immediate ID, independent of the byte used to calculate the jump address.
typedef uint32_t *(*indirect_fn)(uint64_t, const uint8_t *, const uint8_t *, uint32_t *);
static uint8_t sequence[INPUT_SIZE];
static uint32_t trace[TRACE_SIZE], histogram[HIST_SIZE];

static void prepare_indirect(unsigned sites, unsigned targets, unsigned length,
                             int shuffled, uint32_t seed)
{
    for (unsigned s = 0; s < sites; s++) {
        for (unsigned i = 0; i < length; i++)
            sequence[i * sites + s] = (i + s) % targets;
        if (shuffled) {
            for (unsigned i = length - 1; i; i--) {
                seed ^= seed << 13;
                seed ^= seed >> 17;
                seed ^= seed << 5;
                unsigned j = seed % (i + 1);
                uint8_t tmp = sequence[i * sites + s];
                sequence[i * sites + s] = sequence[j * sites + s];
                sequence[j * sites + s] = tmp;
            }
        }
    }
}

static int check_indirect(unsigned id, const uint32_t *end, unsigned sites, unsigned targets,
                          unsigned length, unsigned reps)
{
    if (end != trace + (uint64_t)sites * reps)
        return 0;
    unsigned bins = sites * targets;
    for (unsigned i = 0; i < bins; i++)
        histogram[i] = 0;
    uint32_t hash = 2166136261u;
    const uint32_t *p = trace;
    for (unsigned lap = 0; lap < reps; lap++) {
        const uint8_t *row = sequence + (lap % length) * sites;
        for (unsigned s = 0; s < sites; s++, p++) {
            if (*p != s * targets + row[s] || *p >= bins)
                return 0;
            histogram[*p]++;
            if (lap < length)
                hash = (hash ^ *p) * 16777619u;
        }
    }
    unsigned low = histogram[0], high = low;
    for (unsigned i = 1; i < bins; i++) {
        if (histogram[i] < low) low = histogram[i];
        if (histogram[i] > high) high = histogram[i];
    }
    printf("CNC_IND %u %u %u %u %u\n", id, (unsigned)(end - trace), low, high, hash);
    return low == high && low == reps / targets;
}

// Poison the measured buffer before warmup so omitted stores cannot be supplied by warmup.
// Use a separate warmup buffer to leave the actual predictor warm at ROI entry.
static uint32_t warm_trace[TRACE_SIZE];
static void init_trace(unsigned ops)
{
    for (unsigned i = 0; i < ops; i++)
        trace[i] = UINT32_MAX;
}

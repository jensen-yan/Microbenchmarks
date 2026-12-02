/* Define MAX_SITES and MAX_LENGTH before including this file. */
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

static void prepare_pattern(unsigned sites, unsigned length, enum input_mode mode, unsigned seed)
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
}

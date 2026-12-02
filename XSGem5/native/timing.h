#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>

static uint64_t now_ns(void)
{
    struct timespec ts;
    if (clock_gettime(CLOCK_MONOTONIC_RAW, &ts)) {
        perror("clock_gettime");
        exit(1);
    }
    return (uint64_t)ts.tv_sec * 1000000000 + ts.tv_nsec;
}

/* One register-to-register dependency chain; amortize the loop branch over 128 adds. */
extern uint64_t dependent_adds(uint64_t blocks);

#ifdef __APPLE__
#include <pthread.h>
#include <pthread/qos.h>
static double ghz_before;

static double calibrate(void)
{
    const uint64_t blocks = 16384;
    uint64_t start = now_ns();
    dependent_adds(blocks);
    return (double)(128 * blocks) / (now_ns() - start);
}

static void init_timer(void)
{
    if (pthread_set_qos_class_self_np(QOS_CLASS_USER_INTERACTIVE, 0)) {
        fprintf(stderr, "Unable to request interactive QoS\n");
        exit(1);
    }
    dependent_adds(1048576);
}

static void before_warmup(void) { ghz_before = calibrate(); }
static uint64_t start_timer(void) { return now_ns(); }

static void finish(unsigned id, uint64_t start, uint64_t ones)
{
    uint64_t ns = now_ns() - start;
    double ghz_after = calibrate();
    uint64_t cycles = (uint64_t)(ns * (ghz_before + ghz_after) / 2 + 0.5);
    printf("ROW,%u,%" PRIu64 ",%" PRIu64 ",%" PRIu64 ",,%.6f,%.6f\n",
           id, cycles, ones, ns, ghz_before, ghz_after);
}
#else
#include <linux/perf_event.h>
#include <sys/ioctl.h>
#include <sys/syscall.h>
#include <unistd.h>

static int leader, misses;
struct group_counts { uint64_t nr, enabled, running, cycles, misses; };

static int counter(uint64_t event, int group)
{
    struct perf_event_attr attr = { .size = sizeof(attr), .type = PERF_TYPE_HARDWARE,
        .config = event, .disabled = group == -1, .pinned = group == -1,
        .exclude_kernel = 1, .exclude_hv = 1, .read_format = PERF_FORMAT_GROUP |
            PERF_FORMAT_TOTAL_TIME_ENABLED | PERF_FORMAT_TOTAL_TIME_RUNNING };
    int fd = syscall(SYS_perf_event_open, &attr, 0, -1, group, 0);
    if (fd < 0) { perror("perf_event_open (per-thread user cycles and branch misses)"); exit(1); }
    return fd;
}

static void control(unsigned long op)
{
    if (ioctl(leader, op, PERF_IOC_FLAG_GROUP) < 0) { perror("perf ioctl"); exit(1); }
}

static struct group_counts read_group(void)
{
    struct group_counts c;
    if (read(leader, &c, sizeof(c)) != sizeof(c) || c.nr != 2 ||
        !c.running || c.running != c.enabled || !c.cycles) {
        fprintf(stderr, "Missing or multiplexed pinned perf group\n");
        exit(1);
    }
    return c;
}

static void before_warmup(void) {}
static uint64_t start_timer(void)
{
    control(PERF_EVENT_IOC_RESET);
    uint64_t ns = now_ns();
    control(PERF_EVENT_IOC_ENABLE);
    return ns;
}

static void finish(unsigned id, uint64_t start, uint64_t ones)
{
    control(PERF_EVENT_IOC_DISABLE);
    uint64_t ns = now_ns() - start;
    struct group_counts c = read_group();
    printf("ROW,%u,%" PRIu64 ",%" PRIu64 ",%" PRIu64 ",%" PRIu64 ",,\n",
           id, c.cycles, ones, ns, c.misses);
}

#if defined(__x86_64__)
static uint64_t tsc(void)
{
    unsigned lo, hi;
    __asm__ volatile("lfence; rdtsc; lfence" : "=a"(lo), "=d"(hi) :: "memory");
    return ((uint64_t)hi << 32) | lo;
}
#endif

static void init_timer(void)
{
    leader = counter(PERF_COUNT_HW_CPU_CYCLES, -1);
    misses = counter(PERF_COUNT_HW_BRANCH_MISSES, leader);
    dependent_adds(262144);
#if defined(__x86_64__)
    uint64_t t0 = tsc();
#endif
    uint64_t ns = start_timer();
    dependent_adds(1048576);
    control(PERF_EVENT_IOC_DISABLE);
    ns = now_ns() - ns;
    struct group_counts c = read_group();
#if defined(__x86_64__)
    uint64_t ticks = tsc() - t0;
#else
    uint64_t ticks = 0;
#endif
    printf("CLOCK,%" PRIu64 ",%" PRIu64 ",%" PRIu64 "\n", ns, c.cycles, ticks);
}
#endif

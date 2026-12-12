/*
 * Os.c - the timetable loop. Sleeps until an ABSOLUTE wake-up time, so small
 * delays never add up over hours (the same trick as virtual-ecu's sim_clock).
 */
#define _GNU_SOURCE
#include "Os.h"

#include <stdio.h>
#include <time.h>

static uint64_t Os_NowUs(void)
{
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (uint64_t)ts.tv_sec * 1000000u + (uint64_t)ts.tv_nsec / 1000u;
}

void Os_Run(Os_TaskType *tasks, uint32 count, volatile sig_atomic_t *keep_running)
{
    struct timespec next;
    clock_gettime(CLOCK_MONOTONIC, &next);
    uint32 tick = 0u;
    while (*keep_running) {
        for (uint32 i = 0u; i < count; i++) {
            if ((tick * OS_TICK_MS) % tasks[i].period_ms != 0u) { continue; }
            uint64_t t0 = Os_NowUs();
            tasks[i].body();
            uint32 took = (uint32)(Os_NowUs() - t0);
            if (took > tasks[i].max_us) { tasks[i].max_us = took; }
            tasks[i].runs++;
        }
        tick++;
        next.tv_nsec += (long)OS_TICK_MS * 1000000L;                /* the next bell */
        if (next.tv_nsec >= 1000000000L) { next.tv_nsec -= 1000000000L; next.tv_sec++; }
        clock_nanosleep(CLOCK_MONOTONIC, TIMER_ABSTIME, &next, NULL);
    }
    printf("[os] task report\n");
    for (uint32 i = 0u; i < count; i++) {
        printf("[os]   %-12s every %4u ms  ran %6u times  longest run %u us\n", tasks[i].name,
               tasks[i].period_ms, tasks[i].runs, tasks[i].max_us);
    }
}

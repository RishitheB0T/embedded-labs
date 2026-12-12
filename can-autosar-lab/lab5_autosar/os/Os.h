/*
 * Os.h - a tiny stand-in for the AUTOSAR OS (which is based on OSEK).
 *
 * Plain idea: the OS is a timetable. Every 10 ms a "bell" rings; each task
 * whose period has come round runs once, start to finish, then the ECU
 * waits for the next bell. It also measures each task's longest run, because
 * a 10 ms task that ever takes more than 10 ms breaks the timetable.
 *
 * Java analogy: a ScheduledExecutorService with fixed-rate tasks, minus the
 * threads: everything runs one after another on one core.
 */
#ifndef OS_H
#define OS_H

#include <signal.h>

#include "Std_Types.h"

#define OS_TICK_MS 10u

typedef struct {
    const char *name;
    uint32      period_ms;     /* a multiple of OS_TICK_MS */
    void      (*body)(void);
    uint32      runs;          /* filled in by Os_Run */
    uint32      max_us;        /* longest run so far: a rough WCET measurement */
} Os_TaskType;

/* Run the timetable until *keep_running becomes 0 (Ctrl+C). */
void Os_Run(Os_TaskType *tasks, uint32 count, volatile sig_atomic_t *keep_running);

#endif

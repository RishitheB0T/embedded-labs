/*
 * Os_Cfg.c - the task bodies. Look at the ORDER inside Task_10ms: read the
 * bus, update the signals, run the application, then send. Read, compute,
 * write: the heartbeat of nearly every ECU.
 */
#include "Os_Cfg.h"

#include <stdio.h>

#include "Can.h"
#include "Com.h"
#include "Rte_Main.h"

void Task_10ms(void)
{
    Can_MainFunction_Read();   /* MCAL: collect received frames -> CanIf -> PduR -> Com */
    Com_MainFunctionRx();      /* Com:  deadline monitoring (has the speed gone silent?) */
    Rte_Task_10ms();           /* RTE:  run SpeedMonitor_Run10ms(), the application */
    Com_MainFunctionTx();      /* Com:  send I-PDUs whose period is due -> PduR -> CanIf -> Can */
}

void Task_1000ms(void)         /* debug trace only: real ECUs have no printf */
{
    uint32 speed = Com_DebugGetRaw(ComConf_ComSignal_DisplaySpeed);
    static const char *icons[] = { "off", "ACTIVE", "fault", "unknown" };
    if (speed == 0xFFFFu) { printf("[cluster] speed ---    "); }
    else                  { printf("[cluster] speed %3u km/h", (unsigned)speed); }
    printf("  overspeed %-3s  speed signal %-4s  cruise %s\n",
           Com_DebugGetRaw(ComConf_ComSignal_OverspeedWarning) ? "ON" : "off",
           Com_DebugGetRaw(ComConf_ComSignal_SpeedSignalLost) ? "LOST" : "ok",
           icons[Com_DebugGetRaw(ComConf_ComSignal_CruiseIcon) & 3u]);
    fflush(stdout);
}

Os_TaskType Os_Tasks[OS_NUM_TASKS] = {
    { "Task_10ms",   10u,   Task_10ms,   0u, 0u },
    { "Task_1000ms", 1000u, Task_1000ms, 0u, 0u },
};

/*
 * main.c - Lab 5: a virtual instrument-cluster ECU built from a mini AUTOSAR
 * Classic stack. It joins the virtual-ecu car's CAN bus, reads VEHICLE_SPEED
 * (0x100) and CRUISE_STATUS (0x210), and sends CLUSTER_STATUS (0x400) every 100 ms.
 *
 *   ./build/cluster_ecu vcan0                  (VCAN_BACKEND=udp for the fallback bus)
 *
 * Layers, top to bottom (one folder each):
 *   swc/   SpeedMonitor   the application: overspeed warning, display speed
 *   gen/   RTE            generated glue: Rte_Read_..., Rte_Write_...
 *   bsw/   Com, PduR, CanIf   signals <-> PDUs <-> CAN IDs
 *   mcal/  Can            the CAN driver, on top of the "hardware" (vcan0)
 *   os/    Os             the 10 ms timetable
 */
#include <signal.h>
#include <stdio.h>

#include "EcuM.h"
#include "Os_Cfg.h"

void CanHw_SetInterface(const char *ifname);
const char *CanHw_BackendName(void);

static volatile sig_atomic_t g_running = 1;
static void on_signal(int s) { (void)s; g_running = 0; }

int main(int argc, char **argv)
{
    const char *ifname = argc > 1 ? argv[1] : "vcan0";
    signal(SIGINT, on_signal);
    signal(SIGTERM, on_signal);

    CanHw_SetInterface(ifname);
    EcuM_Init();
    printf("[cluster] mini AUTOSAR cluster ECU on %s (%s). Ctrl+C to stop.\n", ifname, CanHw_BackendName());
    fflush(stdout);
    Os_Run(Os_Tasks, OS_NUM_TASKS, &g_running);
    return 0;
}

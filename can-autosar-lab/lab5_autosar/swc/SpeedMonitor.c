/*
 * SpeedMonitor.c - Lab 5: the application software component (SWC).
 *
 * This is the only file in the stack that does "car logic", and it is the
 * only file a function developer would normally write. Notice what is NOT
 * here: no CAN IDs, no bytes, no bits, no sockets, no timers. Only ports:
 *     Rte_Read_<port>_<element>(&value)    read an input
 *     Rte_Write_<port>_<element>(value)    write an output
 * The RTE (generated from SpeedMonitor.arxml) connects those ports to CAN
 * signals. So this same file could run on another ECU, on another bus, or
 * in a test, without one change. That is the whole point of AUTOSAR.
 *
 * Java analogy: a service class whose dependencies are injected interfaces.
 * The runnables are its @Scheduled methods.
 */
#include "Rte_SpeedMonitor.h"

#define OVERSPEED_ON_KPH   120u   /* warning lamp on at 120 km/h ...                         */
#define OVERSPEED_OFF_KPH  115u   /* ... and off only below 115, so it doesn't flicker at 120 */
#define SPEED_INVALID      0xFFFFu
#define ICON_UNKNOWN       3u

static boolean s_overspeed;       /* state kept between runs ("static" = private to this file) */

/* Runs once at start-up (InitEvent in the ARXML). */
void SpeedMonitor_Init(void)
{
    s_overspeed = FALSE;
}

/* Runs every 10 ms (TimingEvent, PERIOD 0.01 in the ARXML). */
void SpeedMonitor_Run10ms(void)
{
    uint16 speed_raw;             /* 0.01 km/h per bit, straight from the signal */
    uint8 cruise;

    if (Rte_Read_VehicleSpeed_Speed(&speed_raw) == RTE_E_OK) {
        uint16 kph = (uint16)((speed_raw + 50u) / 100u);          /* round to whole km/h */
        if (!s_overspeed && kph >= OVERSPEED_ON_KPH) { s_overspeed = TRUE; }
        if (s_overspeed && kph < OVERSPEED_OFF_KPH)  { s_overspeed = FALSE; }
        (void)Rte_Write_Display_DisplaySpeed(kph);
        (void)Rte_Write_Display_SpeedSignalLost(FALSE);
    } else {
        /* RTE_E_NEVER_RECEIVED or RTE_E_MAX_AGE_EXCEEDED: never show a stale speed */
        s_overspeed = FALSE;
        (void)Rte_Write_Display_DisplaySpeed(SPEED_INVALID);      /* the display shows --- */
        (void)Rte_Write_Display_SpeedSignalLost(TRUE);
    }
    (void)Rte_Write_Display_OverspeedWarning(s_overspeed);

    if (Rte_Read_CruiseState_State(&cruise) == RTE_E_OK) {
        (void)Rte_Write_Display_CruiseIcon(cruise);              /* 0 off, 1 active, 2 fault */
    } else {
        (void)Rte_Write_Display_CruiseIcon(ICON_UNKNOWN);
    }
}

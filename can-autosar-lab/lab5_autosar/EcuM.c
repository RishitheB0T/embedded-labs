/*
 * EcuM.c - power-on, bottom to top. Each layer may only be started after the
 * layer below it, exactly like a building: foundations, then floors.
 * (In real AUTOSAR, EcuM hands part of this job to BswM, the mode manager.)
 */
#include "EcuM.h"

#include "Can.h"
#include "CanIf.h"
#include "Com.h"
#include "PduR.h"
#include "Rte_Main.h"

void EcuM_Init(void)
{
    Can_Init();     /* MCAL: CAN driver and its "hardware"  */
    CanIf_Init();   /* ECU abstraction: CAN IDs <-> PDUs     */
    PduR_Init();    /* services: the router                  */
    Com_Init();     /* services: signals <-> PDUs, init values */
    Rte_Start();    /* RTE: runs the components' init runnables */
}

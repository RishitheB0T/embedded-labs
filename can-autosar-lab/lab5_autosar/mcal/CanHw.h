/*
 * CanHw.h - the "hardware" under the CAN driver. Two implementations:
 *   mcal/CanHw_Bus.c   real program: common/can_bus.c (vcan0, or the UDP fallback)
 *   test/CanHw_Fake.c  SIL test: queues in memory, no bus at all
 */
#ifndef CANHW_H
#define CANHW_H

#include "Std_Types.h"

int CanHw_Init(void);                                          /* 0 = ok */
int CanHw_Send(uint32 id, uint8 len, const uint8 *data);       /* 0 = ok */
int CanHw_Receive(uint32 *id, uint8 *len, uint8 *data);        /* 1 = got a frame, 0 = none waiting */

#endif

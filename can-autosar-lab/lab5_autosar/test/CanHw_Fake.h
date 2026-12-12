/*
 * CanHw_Fake.h - a pretend CAN controller for the SIL test: frames we "receive"
 * are pushed in by the test, frames the stack sends are recorded for checking.
 */
#ifndef CANHW_FAKE_H
#define CANHW_FAKE_H

#include "Std_Types.h"

void   CanHwFake_InjectRx(uint32 id, uint8 len, const uint8 *data);
uint32 CanHwFake_TxCount(uint32 id);                          /* how many frames with this ID were sent */
int    CanHwFake_LastTx(uint32 id, uint8 *len, uint8 *data);  /* 1 if one was sent */
void   CanHwFake_Reset(void);

#endif

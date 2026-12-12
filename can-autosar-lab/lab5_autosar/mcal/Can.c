/*
 * Can.c - the CAN driver. Its "hardware" is whatever CanHw.h is linked to.
 */
#include "Can.h"

#include "CanHw.h"
#include "CanIf.h"

void Can_Init(void)
{
    (void)CanHw_Init();
}

Std_ReturnType Can_Write(Can_HwHandleType Hth, const Can_PduType *PduInfo)
{
    (void)Hth;
    if (CanHw_Send(PduInfo->id, PduInfo->length, PduInfo->sdu) != 0) {
        return CAN_BUSY;
    }
    /* A real driver confirms from the "transmit complete" interrupt. We confirm at once. */
    CanIf_TxConfirmation(PduInfo->swPduHandle);
    return E_OK;
}

void Can_MainFunction_Read(void)
{
    uint32 id;
    uint8 len;
    uint8 data[8];
    while (CanHw_Receive(&id, &len, data) == 1) {     /* empty the receive queue */
        Can_HwType mailbox = { id, 0u, 0u };
        PduInfoType info = { data, len };
        CanIf_RxIndication(&mailbox, &info);
    }
}

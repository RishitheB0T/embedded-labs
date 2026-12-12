/*
 * CanIf.c - CAN ID <-> PDU translation, using gen/CanIf_Cfg.c.
 */
#include "CanIf.h"

#include "PduR.h"

void CanIf_Init(void)
{
    /* a real CanIf would set controller modes here (started, stopped, sleep) */
}

void CanIf_RxIndication(const Can_HwType *Mailbox, const PduInfoType *PduInfoPtr)
{
    for (uint16 i = 0u; i < CANIF_NUM_RX_PDUS; i++) {
        const CanIf_PduConfigType *c = &CanIf_RxPduConfig[i];
        if (c->can_id != Mailbox->CanId) { continue; }
        if (PduInfoPtr->SduLength < c->dlc) { return; }   /* DLC check: too short, drop it */
        PduR_CanIfRxIndication(c->pdu, PduInfoPtr);
        return;
    }
    /* unknown ID: not for this ECU (a real CAN controller filters most of these in hardware) */
}

Std_ReturnType CanIf_Transmit(PduIdType TxPduId, const PduInfoType *PduInfoPtr)
{
    for (uint16 i = 0u; i < CANIF_NUM_TX_PDUS; i++) {
        const CanIf_PduConfigType *c = &CanIf_TxPduConfig[i];
        if (c->pdu != TxPduId) { continue; }
        Can_PduType frame = { TxPduId, (uint8)PduInfoPtr->SduLength, c->can_id, PduInfoPtr->SduDataPtr };
        return Can_Write(0u, &frame);                     /* hardware transmit object 0 */
    }
    return E_NOT_OK;
}

void CanIf_TxConfirmation(PduIdType CanTxPduId)
{
    PduR_CanIfTxConfirmation(CanTxPduId, E_OK);
}

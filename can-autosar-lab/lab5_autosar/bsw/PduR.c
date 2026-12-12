/*
 * PduR.c - routes PDUs using the generated tables in gen/PduR_Cfg.c.
 */
#include "PduR.h"

#include "CanIf.h"
#include "Com.h"

void PduR_Init(void)
{
    /* nothing to prepare: the routing tables are constant */
}

void PduR_CanIfRxIndication(PduIdType RxPduId, const PduInfoType *PduInfoPtr)
{
    for (uint16 i = 0u; i < PDUR_NUM_RX_ROUTES; i++) {
        if (PduR_RxRoutes[i].src_pdu == RxPduId && PduR_RxRoutes[i].dest == PDUR_COM) {
            Com_RxIndication(PduR_RxRoutes[i].dest_pdu, PduInfoPtr);
        }
        /* a route with dest PDUR_CANTP would call CanTp_RxIndication() for diagnostics */
    }
}

Std_ReturnType PduR_ComTransmit(PduIdType TxPduId, const PduInfoType *PduInfoPtr)
{
    for (uint16 i = 0u; i < PDUR_NUM_TX_ROUTES; i++) {
        if (PduR_TxRoutes[i].src_pdu == TxPduId && PduR_TxRoutes[i].dest == PDUR_CANIF) {
            return CanIf_Transmit(PduR_TxRoutes[i].dest_pdu, PduInfoPtr);
        }
    }
    return E_NOT_OK;   /* no route: configuration error */
}

void PduR_CanIfTxConfirmation(PduIdType TxPduId, Std_ReturnType result)
{
    Com_TxConfirmation(TxPduId, result);
}

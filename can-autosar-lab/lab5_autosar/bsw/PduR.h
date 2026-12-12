/*
 * PduR.h - AUTOSAR PDU Router: the switchboard between upper and lower layers.
 *
 * Plain idea: a PDU arriving from CanIf could be meant for Com (normal
 * signals) or for CanTp (diagnostics, lab 4). PduR looks it up in its routing
 * table and passes it on. It never looks inside the bytes.
 *
 * Java analogy: a dispatcher servlet that forwards each request to the right
 * controller, based on a routing table.
 */
#ifndef PDUR_H
#define PDUR_H

#include "ComStack_Types.h"
#include "PduR_Cfg.h"

void           PduR_Init(void);
void           PduR_CanIfRxIndication(PduIdType RxPduId, const PduInfoType *PduInfoPtr);  /* from CanIf, going up */
Std_ReturnType PduR_ComTransmit(PduIdType TxPduId, const PduInfoType *PduInfoPtr);        /* from Com, going down */
void           PduR_CanIfTxConfirmation(PduIdType TxPduId, Std_ReturnType result);        /* "it was sent" */

#endif

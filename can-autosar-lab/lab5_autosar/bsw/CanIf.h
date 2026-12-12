/*
 * CanIf.h - AUTOSAR CAN Interface: the one layer that knows CAN IDs.
 *
 * Plain idea: above CanIf, everything is "PDU number 0, 1, 2". Below it,
 * everything is "CAN ID 0x100". CanIf translates between the two, checks that
 * a received frame is long enough (DLC check) and drops IDs nobody configured.
 *
 * Java analogy: a repository class: the rest of the program asks for
 * "customer 42" and only the repository knows the SQL table and column names.
 */
#ifndef CANIF_H
#define CANIF_H

#include "Can.h"
#include "CanIf_Cfg.h"
#include "ComStack_Types.h"

void           CanIf_Init(void);
Std_ReturnType CanIf_Transmit(PduIdType TxPduId, const PduInfoType *PduInfoPtr);       /* from PduR */
void           CanIf_RxIndication(const Can_HwType *Mailbox, const PduInfoType *PduInfoPtr); /* from Can driver */
void           CanIf_TxConfirmation(PduIdType CanTxPduId);                             /* from Can driver */

#endif

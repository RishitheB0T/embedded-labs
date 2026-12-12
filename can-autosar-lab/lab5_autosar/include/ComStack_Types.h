/*
 * ComStack_Types.h - the types every layer of the communication stack shares.
 *
 * PDU = protocol data unit: "a packet of bytes, as one layer sees it".
 * Each layer refers to a PDU by a small number (PduIdType), never by CAN ID.
 * Only CanIf knows which CAN ID belongs to which PDU. That is what lets the
 * same Com configuration run over CAN, LIN or Ethernet.
 *
 * Java analogy: PduInfoType is a ByteBuffer slice: a pointer to bytes plus a length.
 */
#ifndef COMSTACK_TYPES_H
#define COMSTACK_TYPES_H

#include "Std_Types.h"

typedef uint16 PduIdType;
typedef uint16 PduLengthType;

typedef struct {
    uint8        *SduDataPtr;   /* the bytes (SDU = service data unit, the payload) */
    PduLengthType SduLength;    /* how many */
} PduInfoType;                  /* real AUTOSAR also has a MetaDataPtr, unused here */

#endif

/*
 * Can.h - AUTOSAR CAN driver (part of the MCAL, the Microcontroller
 * Abstraction Layer): the lowest software layer, the only one that touches
 * the CAN controller's registers.
 *
 * Plain idea: on a real chip, Can_Write() copies the frame into a hardware
 * "mailbox" register and the controller sends it by itself. Here the
 * "hardware" is behind CanHw.h: vcan0 / UDP in the real program, a fake in
 * memory in the test. Swapping it at link time is how embedded teams test
 * driver-independent code on a PC.
 *
 * Java analogy: an interface with two implementations, chosen not by
 * dependency injection but by which .c file the linker is given.
 */
#ifndef CAN_H
#define CAN_H

#include "ComStack_Types.h"

typedef uint32 Can_IdType;
typedef uint16 Can_HwHandleType;

typedef struct {                 /* a frame to send */
    PduIdType  swPduHandle;      /* so the TX confirmation can say which PDU went out */
    uint8      length;
    Can_IdType id;
    uint8     *sdu;
} Can_PduType;

typedef struct {                 /* where a received frame came from */
    Can_IdType       CanId;
    Can_HwHandleType Hoh;        /* hardware object (mailbox) number */
    uint8            ControllerId;
} Can_HwType;

#define CAN_BUSY ((Std_ReturnType)2u)   /* all transmit mailboxes are full, try later */

void           Can_Init(void);
Std_ReturnType Can_Write(Can_HwHandleType Hth, const Can_PduType *PduInfo);
void           Can_MainFunction_Read(void);   /* polling mode: collect received frames every 10 ms */

#endif

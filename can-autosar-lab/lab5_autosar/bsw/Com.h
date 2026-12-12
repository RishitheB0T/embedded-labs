/*
 * Com.h - AUTOSAR Com: turns signals into PDUs and back.
 *
 * Plain idea: the application talks in signals ("speed = 87.65"). The bus
 * talks in PDUs (8 bytes with ID 0x100). Com is the translator in the middle:
 *   - sending:   Com_SendSignal() packs a value into the bits of a byte buffer
 *                (the "I-PDU"), and Com_MainFunctionTx() sends that buffer on time
 *   - receiving: Com_RxIndication() stores an arriving buffer, and
 *                Com_ReceiveSignal() unpacks one value from it
 *   - watching:  Com_MainFunctionRx() notices when a PDU stops arriving
 *                ("deadline monitoring") and tells the RTE
 * All of it is driven by tables in gen/Com_Cfg.c, generated from the DBC file.
 *
 * Java analogy: an ObjectMapper whose mapping rules come from a schema file,
 * plus a scheduled job that publishes the serialized objects every 100 ms.
 */
#ifndef COM_H
#define COM_H

#include "ComStack_Types.h"
#include "Com_Cfg.h"

typedef uint16 Com_SignalIdType;

typedef enum { COM_RX, COM_TX } Com_DirectionType;
typedef enum { COM_LITTLE_ENDIAN, COM_BIG_ENDIAN } Com_EndiannessType;   /* Intel, Motorola */
typedef enum { COM_BOOLEAN, COM_UINT8, COM_SINT8, COM_UINT16, COM_SINT16, COM_UINT32, COM_SINT32 } Com_SignalTypeType;

typedef struct {
    const char       *name;          /* for debug output only */
    Com_DirectionType direction;
    PduLengthType     length;        /* bytes */
    uint16            period_ms;     /* TX: send every period_ms. RX: how often it should come */
    uint16            timeout_ms;    /* RX: deadline monitoring, 0 = off */
} Com_IPduConfigType;

typedef struct {
    const char        *name;
    PduIdType          pdu;          /* which I-PDU the signal lives in */
    uint8              bit_position; /* DBC start bit */
    uint8              bit_size;
    Com_EndiannessType endianness;
    Com_SignalTypeType type;         /* the C type the application uses */
    uint32             init_value;   /* raw value before anything is sent or received */
    void             (*rx_notification)(void);      /* "a new value arrived"   -> RTE */
    void             (*timeout_notification)(void); /* "no value for too long" -> RTE */
} Com_SignalConfigType;

extern const Com_IPduConfigType   Com_IPduConfig[COM_NUM_IPDUS];
extern const Com_SignalConfigType Com_SignalConfig[COM_NUM_SIGNALS];

/* Return values besides E_OK (values as in the AUTOSAR Com specification) */
#define COM_SERVICE_NOT_AVAILABLE ((uint8)0x80u)

void  Com_Init(void);
uint8 Com_SendSignal(Com_SignalIdType SignalId, const void *SignalDataPtr);
uint8 Com_ReceiveSignal(Com_SignalIdType SignalId, void *SignalDataPtr);
void  Com_RxIndication(PduIdType RxPduId, const PduInfoType *PduInfoPtr);   /* called by PduR */
void  Com_TxConfirmation(PduIdType TxPduId, Std_ReturnType result);        /* called by PduR */
void  Com_MainFunctionRx(void);                                            /* every 10 ms */
void  Com_MainFunctionTx(void);                                            /* every 10 ms */

/* Not AUTOSAR: lets the debug print and the test peek at a signal's raw value. */
uint32 Com_DebugGetRaw(Com_SignalIdType SignalId);

#endif

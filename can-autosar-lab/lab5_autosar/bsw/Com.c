/*
 * Com.c - the Com engine. It contains no message names: everything it knows
 * comes from the generated tables Com_IPduConfig[] and Com_SignalConfig[].
 * Read Com.h first.
 */
#include "Com.h"

#include <string.h>

#include "PduR.h"

static uint8   Com_PduBuffer[COM_NUM_IPDUS][8];   /* the I-PDU images: one byte buffer per PDU */
static uint16  Com_Timer[COM_NUM_IPDUS];          /* TX: ticks until the next send. RX: ticks left before timeout */
static boolean Com_TimedOut[COM_NUM_IPDUS];
static boolean Com_Started = FALSE;

/* The same bit walk as lab 3's signals.c: where is the i-th bit (from the lowest) of a signal? */
static uint16 Com_BitPos(const Com_SignalConfigType *s, uint8 i)
{
    if (s->endianness == COM_LITTLE_ENDIAN) {
        return (uint16)(s->bit_position + i);                          /* Intel: walk upward */
    }
    uint16 pos = s->bit_position;                                      /* Motorola: MSB first, sawtooth */
    for (uint8 step = 0u; step < (uint8)(s->bit_size - 1u - i); step++) {
        pos = (pos % 8u == 0u) ? (uint16)(pos + 15u) : (uint16)(pos - 1u);
    }
    return pos;
}

static uint32 Com_Unpack(const uint8 *pdu, const Com_SignalConfigType *s)
{
    uint32 raw = 0u;
    for (uint8 i = 0u; i < s->bit_size; i++) {
        uint16 pos = Com_BitPos(s, i);
        raw |= (uint32)((pdu[pos / 8u] >> (pos % 8u)) & 1u) << i;
    }
    return raw;
}

static void Com_Pack(uint8 *pdu, const Com_SignalConfigType *s, uint32 raw)
{
    for (uint8 i = 0u; i < s->bit_size; i++) {
        uint16 pos = Com_BitPos(s, i);
        uint8 mask = (uint8)(1u << (pos % 8u));
        if ((raw >> i) & 1u) { pdu[pos / 8u] |= mask; }
        else                 { pdu[pos / 8u] &= (uint8)~mask; }
    }
}

void Com_Init(void)
{
    memset(Com_PduBuffer, 0, sizeof Com_PduBuffer);
    for (Com_SignalIdType id = 0u; id < COM_NUM_SIGNALS; id++) {       /* start from the init values */
        const Com_SignalConfigType *s = &Com_SignalConfig[id];
        Com_Pack(Com_PduBuffer[s->pdu], s, s->init_value);
    }
    for (PduIdType p = 0u; p < COM_NUM_IPDUS; p++) {
        const Com_IPduConfigType *c = &Com_IPduConfig[p];
        Com_TimedOut[p] = FALSE;
        Com_Timer[p] = (c->direction == COM_TX) ? 1u                   /* first send on the first tick */
                                                : (uint16)(c->timeout_ms / COM_MAIN_PERIOD_MS);
    }
    Com_Started = TRUE;
}

uint8 Com_SendSignal(Com_SignalIdType SignalId, const void *SignalDataPtr)
{
    if (!Com_Started || SignalId >= COM_NUM_SIGNALS) { return COM_SERVICE_NOT_AVAILABLE; }
    const Com_SignalConfigType *s = &Com_SignalConfig[SignalId];
    uint32 raw;
    switch (s->type) {                      /* read the application's variable with its real C type */
    case COM_BOOLEAN: raw = (*(const boolean *)SignalDataPtr) ? 1u : 0u; break;
    case COM_UINT8:   raw = *(const uint8 *)SignalDataPtr; break;
    case COM_SINT8:   raw = (uint32)(sint32)*(const sint8 *)SignalDataPtr; break;
    case COM_UINT16:  raw = *(const uint16 *)SignalDataPtr; break;
    case COM_SINT16:  raw = (uint32)(sint32)*(const sint16 *)SignalDataPtr; break;
    case COM_UINT32:  raw = *(const uint32 *)SignalDataPtr; break;
    default:          raw = (uint32)*(const sint32 *)SignalDataPtr; break;
    }
    Com_Pack(Com_PduBuffer[s->pdu], s, raw);     /* sent later by Com_MainFunctionTx, on its period */
    return E_OK;
}

uint8 Com_ReceiveSignal(Com_SignalIdType SignalId, void *SignalDataPtr)
{
    if (!Com_Started || SignalId >= COM_NUM_SIGNALS) { return COM_SERVICE_NOT_AVAILABLE; }
    const Com_SignalConfigType *s = &Com_SignalConfig[SignalId];
    uint32 raw = Com_Unpack(Com_PduBuffer[s->pdu], s);
    uint32 sign = (s->bit_size < 32u) ? (1uL << (s->bit_size - 1u)) : 0u;
    switch (s->type) {                      /* write back in the application's C type */
    case COM_BOOLEAN: *(boolean *)SignalDataPtr = (raw != 0u) ? TRUE : FALSE; break;
    case COM_UINT8:   *(uint8 *)SignalDataPtr = (uint8)raw; break;
    case COM_UINT16:  *(uint16 *)SignalDataPtr = (uint16)raw; break;
    case COM_UINT32:  *(uint32 *)SignalDataPtr = raw; break;
    case COM_SINT8:   *(sint8 *)SignalDataPtr = (sint8)((raw ^ sign) - sign); break;    /* sign-extend */
    case COM_SINT16:  *(sint16 *)SignalDataPtr = (sint16)((raw ^ sign) - sign); break;
    default:          *(sint32 *)SignalDataPtr = (sint32)((raw ^ sign) - sign); break;
    }
    return E_OK;
}

void Com_RxIndication(PduIdType RxPduId, const PduInfoType *PduInfoPtr)
{
    if (!Com_Started || RxPduId >= COM_NUM_IPDUS) { return; }
    const Com_IPduConfigType *c = &Com_IPduConfig[RxPduId];
    PduLengthType n = (PduInfoPtr->SduLength < c->length) ? PduInfoPtr->SduLength : c->length;
    memcpy(Com_PduBuffer[RxPduId], PduInfoPtr->SduDataPtr, n);
    Com_Timer[RxPduId] = (uint16)(c->timeout_ms / COM_MAIN_PERIOD_MS);   /* restart the deadline */
    Com_TimedOut[RxPduId] = FALSE;
    for (Com_SignalIdType id = 0u; id < COM_NUM_SIGNALS; id++) {         /* tell the RTE: fresh data */
        const Com_SignalConfigType *s = &Com_SignalConfig[id];
        if (s->pdu == RxPduId && s->rx_notification != NULL_PTR) { s->rx_notification(); }
    }
}

void Com_TxConfirmation(PduIdType TxPduId, Std_ReturnType result)
{
    (void)TxPduId;   /* a real Com could restart a "transmission deadline" here */
    (void)result;
}

void Com_MainFunctionRx(void)
{
    for (PduIdType p = 0u; p < COM_NUM_IPDUS; p++) {
        const Com_IPduConfigType *c = &Com_IPduConfig[p];
        if (c->direction != COM_RX || c->timeout_ms == 0u || Com_TimedOut[p]) { continue; }
        if (Com_Timer[p] > 0u) { Com_Timer[p]--; }
        if (Com_Timer[p] == 0u) {                                         /* deadline missed */
            Com_TimedOut[p] = TRUE;
            for (Com_SignalIdType id = 0u; id < COM_NUM_SIGNALS; id++) {
                const Com_SignalConfigType *s = &Com_SignalConfig[id];
                if (s->pdu == p && s->timeout_notification != NULL_PTR) { s->timeout_notification(); }
            }
        }
    }
}

void Com_MainFunctionTx(void)
{
    for (PduIdType p = 0u; p < COM_NUM_IPDUS; p++) {
        const Com_IPduConfigType *c = &Com_IPduConfig[p];
        if (c->direction != COM_TX || c->period_ms == 0u) { continue; }
        if (--Com_Timer[p] == 0u) {                                       /* period elapsed: send */
            Com_Timer[p] = (uint16)(c->period_ms / COM_MAIN_PERIOD_MS);
            PduInfoType info = { Com_PduBuffer[p], c->length };
            (void)PduR_ComTransmit(p, &info);
        }
    }
}

uint32 Com_DebugGetRaw(Com_SignalIdType SignalId)
{
    const Com_SignalConfigType *s = &Com_SignalConfig[SignalId];
    return Com_Unpack(Com_PduBuffer[s->pdu], s);
}

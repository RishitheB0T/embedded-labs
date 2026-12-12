/*
 * CanHw_Fake.c - implements CanHw.h with arrays instead of a bus.
 * Linked into test_stack instead of mcal/CanHw_Bus.c ("link-time substitution").
 */
#include <string.h>

#include "CanHw.h"
#include "CanHw_Fake.h"

#define QUEUE_LEN 64
typedef struct { uint32 id; uint8 len; uint8 data[8]; } frame_t;

static frame_t s_rx[QUEUE_LEN];
static int     s_rx_head, s_rx_tail;
static frame_t s_last_tx[8];      /* last frame sent, per distinct ID (tiny table) */
static uint32  s_tx_count[8];
static int     s_tx_ids;

int CanHw_Init(void) { CanHwFake_Reset(); return 0; }

int CanHw_Send(uint32 id, uint8 len, const uint8 *data)
{
    int i;
    for (i = 0; i < s_tx_ids && s_last_tx[i].id != id; i++) { }
    if (i == s_tx_ids) { if (s_tx_ids == 8) { return -1; } s_tx_ids++; }
    s_last_tx[i].id = id;
    s_last_tx[i].len = len;
    memcpy(s_last_tx[i].data, data, len);
    s_tx_count[i]++;
    return 0;
}

int CanHw_Receive(uint32 *id, uint8 *len, uint8 *data)
{
    if (s_rx_head == s_rx_tail) { return 0; }
    frame_t *f = &s_rx[s_rx_tail];
    s_rx_tail = (s_rx_tail + 1) % QUEUE_LEN;
    *id = f->id;
    *len = f->len;
    memcpy(data, f->data, 8);
    return 1;
}

void CanHwFake_InjectRx(uint32 id, uint8 len, const uint8 *data)
{
    frame_t *f = &s_rx[s_rx_head];
    f->id = id;
    f->len = len;
    memset(f->data, 0, 8);
    memcpy(f->data, data, len);
    s_rx_head = (s_rx_head + 1) % QUEUE_LEN;
}

uint32 CanHwFake_TxCount(uint32 id)
{
    for (int i = 0; i < s_tx_ids; i++) { if (s_last_tx[i].id == id) { return s_tx_count[i]; } }
    return 0;
}

int CanHwFake_LastTx(uint32 id, uint8 *len, uint8 *data)
{
    for (int i = 0; i < s_tx_ids; i++) {
        if (s_last_tx[i].id == id) { *len = s_last_tx[i].len; memcpy(data, s_last_tx[i].data, 8); return 1; }
    }
    return 0;
}

void CanHwFake_Reset(void)
{
    s_rx_head = s_rx_tail = 0;
    s_tx_ids = 0;
    memset(s_tx_count, 0, sizeof s_tx_count);
}

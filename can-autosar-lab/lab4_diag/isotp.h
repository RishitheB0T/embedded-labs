/*
 * isotp.h - Lab 4: ISO-TP (ISO 15765-2), the "parcel service" that carries
 * messages longer than 8 bytes over CAN, written from scratch so you can read it.
 *
 * Plain idea: a CAN frame holds 8 bytes, but a diagnostic answer like a VIN is
 * 20 bytes. So the sender cuts it into numbered pieces, and the receiver says
 * how fast it can take them. The first data byte of every frame (the PCI,
 * protocol control information) says which kind of piece it is:
 *
 *   Single frame      0L dd dd dd dd dd dd dd   L = length 1..7, whole message fits
 *   First frame       1L LL dd dd dd dd dd dd   12-bit length, first 6 bytes
 *   Consecutive frame 2N dd dd dd dd dd dd dd   N = sequence number 1,2..15,0,1..
 *   Flow control      3S BS ST                  sent back by the RECEIVER:
 *                                               S = 0 go ahead, 1 wait, 2 overflow
 *                                               BS = frames before the next flow control (0 = all)
 *                                               ST = minimum gap between frames (STmin, ms)
 *
 * Example, a 20-byte answer (VIN read):
 *   ECU    -> 10 14 62 F1 90 4D 41 54    first frame: 0x014 = 20 bytes in total
 *   tester -> 30 00 00 CC CC CC CC CC    flow control: send everything, no gap
 *   ECU    -> 21 31 56 45 43 55 32 30    consecutive frame 1
 *   ECU    -> 22 32 36 4C 41 42 30 31    consecutive frame 2 (done: 6 + 7 + 7 = 20)
 *
 * Java analogy: like TCP splitting a large write into segments, with the
 * receiver's window (block size) controlling how much may be in flight.
 * In AUTOSAR this module is called CanTp.
 *
 * Limits of this teaching version: classic CAN (8-byte frames), normal 11-bit
 * addressing, messages up to 4095 bytes, one transfer at a time.
 */
#ifndef ISOTP_H
#define ISOTP_H

#include <stdint.h>

#include "can_bus.h"

typedef struct {
    can_bus_t *bus;
    uint32_t   tx_id;          /* we send on this CAN ID (tester 0x7E0, ECU 0x7E8) */
    uint32_t   rx_id;          /* we listen on this CAN ID */
    uint8_t    block_size;     /* asked of a sender in our flow control: 0 = no limit */
    uint8_t    st_min;         /* asked of a sender: minimum gap in ms */
    uint8_t    padding;        /* unused bytes of a frame are filled with this, e.g. 0xCC */
    int        timeout_ms;     /* how long to wait for the other side, e.g. 1000 */
    int        trace;          /* 1 = print every frame we send or take */
    /* Frames that are not ISO-TP frames for us (for example the 0x100 speed
     * frame) are handed to this function, so the ECU keeps hearing the bus. */
    void     (*other_frame)(const can_frame_t *f, void *ctx);
    void      *ctx;
} isotp_link_t;

/* Send a whole message (1..4095 bytes). Returns 0 on success, -1 on timeout or abort. */
int isotp_send(isotp_link_t *l, const uint8_t *data, int len);

/* Wait up to wait_ms for the start of a message, then receive all of it.
 * Returns its length, 0 if nothing started, -1 on error (timeout mid-way, too long). */
int isotp_recv(isotp_link_t *l, uint8_t *buf, int cap, int wait_ms);

/* Print a frame the way candump does, with a short ISO-TP explanation. */
void isotp_print_frame(const char *dir, const can_frame_t *f);

#endif

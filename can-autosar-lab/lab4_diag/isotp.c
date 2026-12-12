/*
 * isotp.c - Lab 4: ISO-TP sender and receiver. Read isotp.h first.
 */
#define _DEFAULT_SOURCE
#include "isotp.h"

#include <stdio.h>
#include <string.h>
#include <time.h>

static long long now_ms(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (long long)ts.tv_sec * 1000 + ts.tv_nsec / 1000000;
}

static void sleep_us(long us) {
    struct timespec ts = { us / 1000000, (us % 1000000) * 1000 };
    nanosleep(&ts, NULL);
}

void isotp_print_frame(const char *dir, const can_frame_t *f) {
    printf("    %s %03X [%d] ", dir, f->id, f->dlc);
    for (int i = 0; i < 8; i++) {
        if (i < f->dlc) printf(" %02X", f->data[i]);
        else printf("   ");
    }
    switch (f->data[0] >> 4) {
    case 0: printf("   single frame, %d byte%s\n", f->data[0] & 0x0F, (f->data[0] & 0x0F) == 1 ? "" : "s"); break;
    case 1: printf("   first frame, %d bytes in total\n", ((f->data[0] & 0x0F) << 8) | f->data[1]); break;
    case 2: printf("   consecutive frame #%d\n", f->data[0] & 0x0F); break;
    case 3: printf("   flow control: %s, block size %d, STmin %d\n",
                   (f->data[0] & 0x0F) == 0 ? "continue" : (f->data[0] & 0x0F) == 1 ? "wait" : "overflow",
                   f->data[1], f->data[2]); break;
    default: printf("   (not ISO-TP)\n");
    }
}

static int send_frame(isotp_link_t *l, const uint8_t *bytes, int n) {
    can_frame_t f = { .id = l->tx_id, .dlc = 8 };
    memset(f.data, l->padding, 8);                 /* padding: always send all 8 bytes */
    memcpy(f.data, bytes, (size_t)n);
    if (l->trace) isotp_print_frame("->", &f);
    return can_bus_send(l->bus, &f);
}

/* Wait until a frame with our rx_id arrives (other frames go to other_frame).
 * Returns 1 with the frame in *f, or 0 when the deadline passes. */
static int wait_frame(isotp_link_t *l, can_frame_t *f, long long deadline) {
    for (;;) {
        long long left = deadline - now_ms();
        if (left < 0) left = 0;
        int r = can_bus_recv(l->bus, f, (int)left);
        if (r <= 0) return 0;
        if (f->id == l->rx_id) {
            if (l->trace) isotp_print_frame("<-", f);
            return 1;
        }
        if (l->other_frame) l->other_frame(f, l->ctx);
        if (left == 0) return 0;
    }
}

/* STmin byte -> microseconds: 0x00-0x7F are milliseconds, 0xF1-0xF9 are 100-900 us. */
static long st_min_us(uint8_t st) {
    if (st <= 0x7F) return st * 1000L;
    if (st >= 0xF1 && st <= 0xF9) return (st - 0xF0) * 100L;
    return 127000L;                                /* reserved values: use the maximum */
}

int isotp_send(isotp_link_t *l, const uint8_t *data, int len) {
    if (len < 1 || len > 4095) return -1;
    uint8_t b[8];

    if (len <= 7) {                                /* fits: one single frame */
        b[0] = (uint8_t)len;
        memcpy(b + 1, data, (size_t)len);
        return send_frame(l, b, len + 1);
    }

    b[0] = (uint8_t)(0x10 | (len >> 8));           /* first frame: 12-bit length + 6 bytes */
    b[1] = (uint8_t)(len & 0xFF);
    memcpy(b + 2, data, 6);
    if (send_frame(l, b, 8) != 0) return -1;
    int sent = 6;
    uint8_t sn = 1;                                /* consecutive frames count 1,2..15,0,1.. */

    while (sent < len) {
        /* Wait for the receiver's flow control frame. */
        can_frame_t fc;
        uint8_t bs = 0, st = 0;
        for (;;) {
            if (!wait_frame(l, &fc, now_ms() + l->timeout_ms)) return -1;   /* N_Bs timeout */
            if ((fc.data[0] >> 4) != 3) continue;    /* not flow control: ignore */
            uint8_t status = fc.data[0] & 0x0F;
            if (status == 1) continue;               /* wait: the receiver is busy */
            if (status != 0) return -1;              /* overflow: message too big for it */
            bs = fc.data[1];
            st = fc.data[2];
            break;
        }
        /* Send up to bs consecutive frames (all of them if bs is 0). */
        for (int n = 0; sent < len && (bs == 0 || n < bs); n++) {
            if (n > 0) sleep_us(st_min_us(st));    /* STmin: the gap between consecutive frames */
            int chunk = len - sent < 7 ? len - sent : 7;
            b[0] = (uint8_t)(0x20 | sn);
            memcpy(b + 1, data + sent, (size_t)chunk);
            if (send_frame(l, b, chunk + 1) != 0) return -1;
            sent += chunk;
            sn = (uint8_t)((sn + 1) & 0x0F);
        }
    }
    return 0;
}

int isotp_recv(isotp_link_t *l, uint8_t *buf, int cap, int wait_ms) {
    can_frame_t f;
    long long deadline = now_ms() + wait_ms;
    for (;;) {
        if (!wait_frame(l, &f, deadline)) return 0;    /* nothing started */
        uint8_t type = f.data[0] >> 4;

        if (type == 0) {                               /* single frame */
            int len = f.data[0] & 0x0F;
            if (len < 1 || len > 7 || len > cap || len > f.dlc - 1) continue;
            memcpy(buf, f.data + 1, (size_t)len);
            return len;
        }
        if (type != 1) continue;                        /* a stray CF or FC: ignore */

        int len = ((f.data[0] & 0x0F) << 8) | f.data[1];   /* first frame */
        if (len < 8) continue;                             /* invalid: should have been a single frame */
        if (len > cap) {
            uint8_t ovf[3] = { 0x32, 0, 0 };               /* flow control: overflow */
            send_frame(l, ovf, 3);
            return -1;
        }
        memcpy(buf, f.data + 2, 6);
        int got = 6;
        uint8_t expect_sn = 1;

        while (got < len) {
            uint8_t fcb[3] = { 0x30, l->block_size, l->st_min };  /* continue to send */
            send_frame(l, fcb, 3);
            for (int n = 0; got < len && (l->block_size == 0 || n < l->block_size); n++) {
                if (!wait_frame(l, &f, now_ms() + l->timeout_ms)) return -1;  /* N_Cr timeout */
                if ((f.data[0] >> 4) != 2) { n--; continue; }                  /* not a CF */
                if ((f.data[0] & 0x0F) != expect_sn) return -1;               /* lost a frame */
                int chunk = len - got < 7 ? len - got : 7;
                memcpy(buf + got, f.data + 1, (size_t)chunk);
                got += chunk;
                expect_sn = (uint8_t)((expect_sn + 1) & 0x0F);
            }
        }
        return len;
    }
}

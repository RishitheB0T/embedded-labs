/*
 * can_bus.h - A tiny "virtual CAN bus" that our programs use to talk.
 *
 * Plain idea: every ECU in a car is plugged into one shared wire (the CAN bus).
 * Anyone can shout a short message onto the wire, and everyone else hears it.
 *
 * This file hides HOW the shouting happens. Two ways are supported:
 *   1. "socketcan" - Linux's real CAN system, using a virtual interface such as
 *      vcan0. This is exactly what you would use with a real CAN adapter.
 *   2. "udp"       - A fallback that fakes the shared wire with UDP multicast on
 *      your own machine. Works on any Linux/WSL/macOS box, no root needed.
 *
 * Java analogy: this is an interface (CanBus) with two implementations
 * (SocketCanBus, UdpBus). C has no interfaces, so we keep a "kind" field
 * inside the struct and switch on it.
 */
#ifndef CAN_BUS_H
#define CAN_BUS_H

#include <stdint.h>
#include <stdbool.h>

/* One CAN frame: an ID (who/what the message is about) + up to 8 data bytes. */
typedef struct {
    uint32_t id;      /* 11-bit identifier, e.g. 0x100. Lower ID = higher priority. */
    uint8_t  dlc;     /* Data Length Code: how many of data[] bytes are used (0..8). */
    uint8_t  data[8]; /* The payload. Signals are packed into these bytes. */
} can_frame_t;

typedef enum { CAN_BACKEND_SOCKETCAN, CAN_BACKEND_UDP } can_backend_t;

typedef struct {
    can_backend_t backend;
    int           fd;        /* the OS socket ("file descriptor") we read/write */
    uint32_t      node_id;   /* random id so UDP mode can ignore our own echoes */
} can_bus_t;

/*
 * Open the bus.
 *   ifname: e.g. "vcan0". If the env var VCAN_BACKEND is "udp", or SocketCAN
 *   is not available, the UDP fallback is used instead.
 * Returns 0 on success, -1 on error.
 */
int  can_bus_open(can_bus_t *bus, const char *ifname);

/* Send one frame. Returns 0 on success. */
int  can_bus_send(can_bus_t *bus, const can_frame_t *frame);

/*
 * Wait up to timeout_ms for one frame.
 * Returns 1 if a frame was received, 0 on timeout, -1 on error.
 * timeout_ms = 0 means "just check, don't wait" (non-blocking).
 */
int  can_bus_recv(can_bus_t *bus, can_frame_t *frame, int timeout_ms);

void can_bus_close(can_bus_t *bus);

const char *can_bus_backend_name(const can_bus_t *bus);

#endif /* CAN_BUS_H */

/*
 * can_send.c - Lab 1: send ONE frame on a Linux CAN interface, like `cansend`.
 *
 *   ./build/can_send vcan0 123#DEADBEEF        ID 0x123, 4 data bytes
 *   ./build/can_send vcan0 100#1027000000000000 ID 0x100, 8 bytes (100.00 km/h!)
 *
 * Plain idea: a CAN interface is used through a socket, just like a network
 * card. Open the socket, say which interface (vcan0), fill in one
 * `struct can_frame` and write() it. Every other program on vcan0 hears it.
 *
 * Java analogy:
 *     DatagramSocket s = new DatagramSocket();    -> socket(PF_CAN, SOCK_RAW, CAN_RAW)
 *     s.bind(...)                                  -> bind() to the interface "vcan0"
 *     s.send(new DatagramPacket(bytes, ...))       -> write(s, &frame, sizeof frame)
 * The big difference: a CAN frame has no destination address. Only an ID that
 * says WHAT the data is. Everyone on the bus receives it.
 *
 * Needs Linux with SocketCAN. Create vcan0 first: sudo ../scripts/setup_vcan.sh
 */
#include <ctype.h>
#include <linux/can.h>
#include <linux/can/raw.h>
#include <net/if.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <unistd.h>

/* Turn "123#DEADBEEF" into a struct can_frame. Returns 0 if the text is valid. */
static int parse_frame(const char *text, struct can_frame *f) {
    const char *hash = strchr(text, '#');
    if (hash == NULL || hash == text) return -1;

    memset(f, 0, sizeof *f);
    for (const char *p = text; p < hash; p++)
        if (!isxdigit((unsigned char)*p)) return -1;
    f->can_id = (canid_t)strtoul(text, NULL, 16);
    if (hash - text > 3) {
        f->can_id |= CAN_EFF_FLAG;          /* more than 3 hex digits: a 29-bit "extended" ID */
    } else if (f->can_id > CAN_SFF_MASK) {
        return -1;                          /* standard IDs are 11 bits: 0x000 to 0x7FF */
    }

    const char *p = hash + 1;
    while (*p) {
        if (*p == '.') { p++; continue; }   /* "11.22.33" is allowed, like cansend */
        if (!isxdigit((unsigned char)p[0]) || !isxdigit((unsigned char)p[1])) return -1;
        if (f->can_dlc == 8) return -1;     /* classic CAN carries at most 8 data bytes */
        char byte[3] = { p[0], p[1], 0 };
        f->data[f->can_dlc++] = (__u8)strtoul(byte, NULL, 16);
        p += 2;
    }
    return 0;  /* note: newer kernel headers also call can_dlc "len" */
}

int main(int argc, char **argv) {
    if (argc != 3) {
        fprintf(stderr, "usage: %s <interface> <id>#<hex data>   e.g. %s vcan0 123#DEADBEEF\n", argv[0], argv[0]);
        return 2;
    }
    struct can_frame frame;
    if (parse_frame(argv[2], &frame) != 0) {
        fprintf(stderr, "bad frame '%s': use ID#DATA, e.g. 123#DEADBEEF (max 8 bytes)\n", argv[2]);
        return 2;
    }

    /* 1. Open a raw CAN socket: "give me whole frames, exactly as on the wire". */
    int s = socket(PF_CAN, SOCK_RAW, CAN_RAW);
    if (s < 0) { perror("socket(PF_CAN)"); return 1; }

    /* 2. Find the interface number for the name "vcan0" and bind to it. */
    struct sockaddr_can addr;
    memset(&addr, 0, sizeof addr);
    addr.can_family = AF_CAN;
    addr.can_ifindex = (int)if_nametoindex(argv[1]);
    if (addr.can_ifindex == 0) { perror(argv[1]); close(s); return 1; }
    if (bind(s, (struct sockaddr *)&addr, sizeof addr) < 0) { perror("bind"); close(s); return 1; }

    /* 3. Send. One write() = one frame on the bus. */
    if (write(s, &frame, sizeof frame) != (ssize_t)sizeof frame) { perror("write"); close(s); return 1; }

    printf("sent %s on %s: ID 0x%X, %d data byte%s\n", argv[2], argv[1],
           frame.can_id & CAN_EFF_MASK, frame.can_dlc, frame.can_dlc == 1 ? "" : "s");
    close(s);
    return 0;
}

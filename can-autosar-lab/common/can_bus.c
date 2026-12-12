/*
 * can_bus.c - Implementation of the virtual CAN bus (see can_bus.h).
 */
#define _GNU_SOURCE
#include "can_bus.h"

#include <arpa/inet.h>
#include <errno.h>
#include <net/if.h>
#include <netinet/in.h>
#include <poll.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/socket.h>
#include <time.h>
#include <unistd.h>

#ifdef __linux__
#include <linux/can.h>
#include <linux/can/raw.h>
#define HAVE_SOCKETCAN 1
#else
#define HAVE_SOCKETCAN 0
#endif

/* ---- UDP fallback settings ------------------------------------------------
 * Multicast = "send one packet, every listener in the group gets a copy".
 * That is exactly how a CAN wire behaves, so it is a good stand-in.          */
#define UDP_GROUP "239.255.0.1"
#define UDP_PORT  47000
#define UDP_MAGIC 0x5643414Eu /* "VCAN" - lets us ignore unrelated packets */

/* Wire layout of one UDP packet (little-endian, 24 bytes):
 *   [0..3]   magic
 *   [4..7]   sender node id
 *   [8..11]  CAN id
 *   [12]     dlc
 *   [13..15] padding (zero)
 *   [16..23] data[8]
 * We write the bytes by hand instead of sending the struct, because the
 * compiler may add hidden padding to structs ("struct padding"), and the
 * Python gateway must agree on the exact byte layout.                       */
#define UDP_WIRE_SIZE 24

static void put_u32le(uint8_t *p, uint32_t v) {
    p[0] = (uint8_t)(v);
    p[1] = (uint8_t)(v >> 8);
    p[2] = (uint8_t)(v >> 16);
    p[3] = (uint8_t)(v >> 24);
}

static uint32_t get_u32le(const uint8_t *p) {
    return (uint32_t)p[0] | ((uint32_t)p[1] << 8) | ((uint32_t)p[2] << 16) |
           ((uint32_t)p[3] << 24);
}

static int open_udp(can_bus_t *bus) {
    int fd = socket(AF_INET, SOCK_DGRAM, 0);
    if (fd < 0) { perror("socket(udp)"); return -1; }

    /* Several programs on the same machine must listen on the same port. */
    int yes = 1;
    setsockopt(fd, SOL_SOCKET, SO_REUSEADDR, &yes, sizeof yes);
#ifdef SO_REUSEPORT
    setsockopt(fd, SOL_SOCKET, SO_REUSEPORT, &yes, sizeof yes);
#endif

    struct sockaddr_in addr = {0};
    addr.sin_family = AF_INET;
    addr.sin_port = htons(UDP_PORT);
    addr.sin_addr.s_addr = htonl(INADDR_ANY);
    if (bind(fd, (struct sockaddr *)&addr, sizeof addr) < 0) {
        perror("bind(udp)"); close(fd); return -1;
    }

    /* Join the multicast group on the loopback interface (this machine only). */
    struct ip_mreq mreq;
    mreq.imr_multiaddr.s_addr = inet_addr(UDP_GROUP);
    mreq.imr_interface.s_addr = htonl(INADDR_LOOPBACK);
    if (setsockopt(fd, IPPROTO_IP, IP_ADD_MEMBERSHIP, &mreq, sizeof mreq) < 0) {
        perror("IP_ADD_MEMBERSHIP"); close(fd); return -1;
    }
    struct in_addr ifaddr = { .s_addr = htonl(INADDR_LOOPBACK) };
    setsockopt(fd, IPPROTO_IP, IP_MULTICAST_IF, &ifaddr, sizeof ifaddr);
    unsigned char loop = 1; /* deliver to other programs on this same machine */
    setsockopt(fd, IPPROTO_IP, IP_MULTICAST_LOOP, &loop, sizeof loop);

    bus->fd = fd;
    bus->backend = CAN_BACKEND_UDP;
    return 0;
}

#if HAVE_SOCKETCAN
static int open_socketcan(can_bus_t *bus, const char *ifname) {
    int fd = socket(PF_CAN, SOCK_RAW, CAN_RAW);
    if (fd < 0) return -1;

    struct ifreq ifr;
    memset(&ifr, 0, sizeof ifr);
    strncpy(ifr.ifr_name, ifname, IFNAMSIZ - 1);
    if (ioctl(fd, SIOCGIFINDEX, &ifr) < 0) { close(fd); return -1; } /* no such interface */

    struct sockaddr_can addr;
    memset(&addr, 0, sizeof addr);
    addr.can_family = AF_CAN;
    addr.can_ifindex = ifr.ifr_ifindex;
    if (bind(fd, (struct sockaddr *)&addr, sizeof addr) < 0) { close(fd); return -1; }

    bus->fd = fd;
    bus->backend = CAN_BACKEND_SOCKETCAN;
    return 0;
}
#endif

int can_bus_open(can_bus_t *bus, const char *ifname) {
    memset(bus, 0, sizeof *bus);
    srand((unsigned)time(NULL) ^ (unsigned)getpid());
    bus->node_id = ((uint32_t)rand() << 1) ^ (uint32_t)getpid();

    const char *want = getenv("VCAN_BACKEND");
    bool force_udp = want && strcmp(want, "udp") == 0;

#if HAVE_SOCKETCAN
    if (!force_udp) {
        if (open_socketcan(bus, ifname) == 0) return 0;
        fprintf(stderr, "[can_bus] SocketCAN '%s' not available, falling back to UDP\n", ifname);
    }
#else
    (void)ifname; (void)force_udp;
#endif
    return open_udp(bus);
}

int can_bus_send(can_bus_t *bus, const can_frame_t *f) {
    if (f->dlc > 8) return -1;
#if HAVE_SOCKETCAN
    if (bus->backend == CAN_BACKEND_SOCKETCAN) {
        struct can_frame cf;
        memset(&cf, 0, sizeof cf);
        cf.can_id = f->id;
        cf.can_dlc = f->dlc;
        memcpy(cf.data, f->data, f->dlc);
        return write(bus->fd, &cf, sizeof cf) == (ssize_t)sizeof cf ? 0 : -1;
    }
#endif
    uint8_t pkt[UDP_WIRE_SIZE] = {0};
    put_u32le(pkt + 0, UDP_MAGIC);
    put_u32le(pkt + 4, bus->node_id);
    put_u32le(pkt + 8, f->id);
    pkt[12] = f->dlc;
    memcpy(pkt + 16, f->data, f->dlc);

    struct sockaddr_in dst = {0};
    dst.sin_family = AF_INET;
    dst.sin_port = htons(UDP_PORT);
    dst.sin_addr.s_addr = inet_addr(UDP_GROUP);
    ssize_t n = sendto(bus->fd, pkt, sizeof pkt, 0, (struct sockaddr *)&dst, sizeof dst);
    return n == (ssize_t)sizeof pkt ? 0 : -1;
}

static long long now_ms(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (long long)ts.tv_sec * 1000 + ts.tv_nsec / 1000000;
}

int can_bus_recv(can_bus_t *bus, can_frame_t *f, int timeout_ms) {
    long long deadline = now_ms() + timeout_ms;
    for (;;) {
        long long left = deadline - now_ms();
        timeout_ms = left > 0 ? (int)left : 0;
        /* poll() = "sleep until the socket has data, or the timeout passes". */
        struct pollfd pfd = { .fd = bus->fd, .events = POLLIN };
        int r = poll(&pfd, 1, timeout_ms);
        if (r == 0) return 0;
        if (r < 0) { if (errno == EINTR) return 0; return -1; }

#if HAVE_SOCKETCAN
        if (bus->backend == CAN_BACKEND_SOCKETCAN) {
            struct can_frame cf;
            ssize_t n = read(bus->fd, &cf, sizeof cf);
            if (n != (ssize_t)sizeof cf) return -1;
            f->id = cf.can_id & CAN_SFF_MASK;
            f->dlc = cf.can_dlc > 8 ? 8 : cf.can_dlc;
            memset(f->data, 0, 8);
            memcpy(f->data, cf.data, f->dlc);
            return 1;
        }
#endif
        uint8_t pkt[64];
        ssize_t n = recv(bus->fd, pkt, sizeof pkt, 0);
        if (n != UDP_WIRE_SIZE || get_u32le(pkt) != UDP_MAGIC) continue; /* not ours */
        if (get_u32le(pkt + 4) == bus->node_id) continue;          /* our own echo */
        f->id = get_u32le(pkt + 8);
        f->dlc = pkt[12] > 8 ? 8 : pkt[12];
        memcpy(f->data, pkt + 16, 8);
        return 1;
    }
}

void can_bus_close(can_bus_t *bus) {
    if (bus->fd > 0) close(bus->fd);
    bus->fd = -1;
}

const char *can_bus_backend_name(const can_bus_t *bus) {
    return bus->backend == CAN_BACKEND_SOCKETCAN ? "socketcan" : "udp-multicast";
}

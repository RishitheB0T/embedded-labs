/*
 * can_dump.c - Lab 1: print every frame on a Linux CAN interface, like `candump`.
 *
 *   ./build/can_dump vcan0              print everything
 *   ./build/can_dump vcan0 100:7FF      only ID 0x100 (filter "id:mask")
 *   ./build/can_dump vcan0 200:700      IDs 0x200 to 0x2FF (only the top 3 bits must match)
 *
 * The output uses candump's own layout, so you can pipe it into cantools:
 *   ./build/can_dump vcan0 | python3 -m cantools decode lab3_dbc/lab.dbc
 *
 * Plain idea: open a CAN socket, then read() in a loop. Each read() returns
 * exactly one frame. Optionally ask the kernel to drop frames we don't want.
 *
 * The filter rule (this is how real CAN controllers filter too):
 *     a frame passes when  (frame_id & mask) == (filter_id & mask)
 * A 1 in the mask means "this bit must match", a 0 means "don't care".
 *
 * Java analogy: a while(true) { socket.receive(packet); print(packet); }
 * loop, where the filter is like a message selector on a JMS topic.
 */
#include <errno.h>
#include <linux/can.h>
#include <linux/can/raw.h>
#include <net/if.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <unistd.h>

static volatile sig_atomic_t g_stop = 0;   /* set by Ctrl+C; volatile = "may change behind your back" */
static void on_sigint(int sig) { (void)sig; g_stop = 1; }

int main(int argc, char **argv) {
    if (argc < 2 || argc > 3) {
        fprintf(stderr, "usage: %s <interface> [id:mask]   e.g. %s vcan0 100:7FF\n", argv[0], argv[0]);
        return 2;
    }
    const char *ifname = argv[1];

    int s = socket(PF_CAN, SOCK_RAW, CAN_RAW);
    if (s < 0) { perror("socket(PF_CAN)"); return 1; }

    if (argc == 3) {
        struct can_filter filter;
        char *colon = strchr(argv[2], ':');
        if (colon == NULL) { fprintf(stderr, "filter must look like id:mask, e.g. 100:7FF\n"); return 2; }
        filter.can_id = (canid_t)strtoul(argv[2], NULL, 16);
        filter.can_mask = (canid_t)strtoul(colon + 1, NULL, 16);
        /* The kernel now drops non-matching frames before they reach us. */
        if (setsockopt(s, SOL_CAN_RAW, CAN_RAW_FILTER, &filter, sizeof filter) < 0) {
            perror("setsockopt(CAN_RAW_FILTER)"); return 1;
        }
        fprintf(stderr, "[can_dump] filter: (id & 0x%03X) == 0x%03X\n", filter.can_mask, filter.can_id & filter.can_mask);
    }

    struct sockaddr_can addr;
    memset(&addr, 0, sizeof addr);
    addr.can_family = AF_CAN;
    addr.can_ifindex = (int)if_nametoindex(ifname);
    if (addr.can_ifindex == 0) { perror(ifname); return 1; }
    if (bind(s, (struct sockaddr *)&addr, sizeof addr) < 0) { perror("bind"); return 1; }

    /* No SA_RESTART: Ctrl+C makes read() return early, so the loop can end cleanly. */
    struct sigaction sa;
    memset(&sa, 0, sizeof sa);
    sa.sa_handler = on_sigint;
    sigaction(SIGINT, &sa, NULL);
    sigaction(SIGTERM, &sa, NULL);

    unsigned long count = 0;
    while (!g_stop) {
        struct can_frame f;
        ssize_t n = read(s, &f, sizeof f);          /* blocks until a frame arrives */
        if (n < 0) {
            if (errno == EINTR) break;               /* Ctrl+C */
            perror("read"); break;
        }
        if (n != (ssize_t)sizeof f) continue;        /* not a classic CAN frame */

        count++;
        if (f.can_id & CAN_EFF_FLAG)                 /* 29-bit ID: print 8 hex digits */
            printf("  %s  %08X   [%d] ", ifname, f.can_id & CAN_EFF_MASK, f.can_dlc);
        else                                          /* 11-bit ID: print 3 hex digits */
            printf("  %s  %03X   [%d] ", ifname, f.can_id & CAN_SFF_MASK, f.can_dlc);
        if (f.can_id & CAN_RTR_FLAG) {
            printf(" remote request");
        } else {
            for (int i = 0; i < f.can_dlc && i < 8; i++) printf(" %02X", f.data[i]);
        }
        printf("\n");
        fflush(stdout);                               /* so a pipe sees each line at once */
    }
    fprintf(stderr, "[can_dump] %lu frames\n", count);
    close(s);
    return 0;
}

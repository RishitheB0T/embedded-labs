/*
 * arbitration.c - Lab 2: watch CAN arbitration happen bit by bit.
 *
 *   ./build/arbitration 65A 659 6FF       three ECUs start talking at the same moment
 *   ./build/arbitration 100 200           the speed frame vs the actuator frame of virtual-ecu
 *
 * Plain idea: when several ECUs start a frame at the same moment, they all
 * send their ID one bit at a time, from the highest bit down, and listen to
 * the wire while they do it. A 0 on the wire always beats a 1. The moment an
 * ECU sends a 1 but hears a 0, it knows someone more important is talking,
 * so it goes quiet and listens. The lowest ID is left talking, and its frame
 * was never damaged, so no time is wasted.
 *
 * Proper names:
 *   dominant  = logic 0. Any transmitter pulling the wire to 0 wins.
 *   recessive = logic 1. The wire is only 1 when EVERY transmitter sends 1.
 *   wired-AND = the wire behaves like AND over all transmitters' bits.
 *   CSMA/CR   = "carrier sense, multiple access, collision resolution":
 *               the name of this scheme. Unlike Ethernet's collisions,
 *               nothing is destroyed and nobody has to resend.
 *
 * Java analogy: bus = node[0].bit & node[1].bit & ...; a node whose bit was 1
 * while the bus read 0 sets lost = true and leaves the loop.
 */
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>

#define MAX_NODES 6

int main(int argc, char **argv) {
    int n = argc - 1;
    if (n < 2 || n > MAX_NODES) {
        fprintf(stderr, "usage: %s <id> <id> [more ids...]   (2 to %d hex IDs, 000 to 7FF)\n", argv[0], MAX_NODES);
        return 2;
    }
    unsigned id[MAX_NODES];
    bool active[MAX_NODES];
    for (int i = 0; i < n; i++) {
        char *end;
        id[i] = (unsigned)strtoul(argv[i + 1], &end, 16);
        if (*end != '\0' || id[i] > 0x7FF) { fprintf(stderr, "'%s' is not an 11-bit hex ID\n", argv[i + 1]); return 2; }
        active[i] = true;
        for (int j = 0; j < i; j++)
            if (id[j] == id[i]) {
                fprintf(stderr, "two nodes with ID %03X: CAN forbids this. Both would win arbitration and then\n"
                                "collide in the data bytes, causing error frames. Every ID has exactly one sender.\n", id[i]);
                return 2;
            }
    }

    printf("%d ECUs start a frame at the same instant. 0 = dominant (wins), 1 = recessive.\n\n", n);
    printf("bit    ");
    for (int i = 0; i < n; i++) printf("  %c:%03X", 'A' + i, id[i]);
    printf("   bus   what happens\n");

    /* Start of Frame: everyone sends a dominant 0 to say "a frame starts". */
    printf("SOF    ");
    for (int i = 0; i < n; i++) printf("      0");
    printf("     0   everyone sends start-of-frame\n");

    for (int bit = 10; bit >= 0; bit--) {
        unsigned bus = 1;                                    /* recessive unless someone pulls it to 0 */
        for (int i = 0; i < n; i++)
            if (active[i]) bus &= (id[i] >> bit) & 1u;       /* wired-AND */

        printf("ID%-2d   ", bit);
        for (int i = 0; i < n; i++) {
            if (active[i]) printf("      %u", (id[i] >> bit) & 1u);
            else           printf("      .");                /* already listening */
        }
        printf("     %u  ", bus);

        bool first = true;
        for (int i = 0; i < n; i++) {
            unsigned mine = (id[i] >> bit) & 1u;
            if (active[i] && mine == 1 && bus == 0) {        /* sent 1, heard 0: lost */
                active[i] = false;
                printf("%s%c sent 1 but hears 0, so it stops and listens", first ? " " : "; ", 'A' + i);
                first = false;
            }
        }
        printf("\n");
    }

    for (int i = 0; i < n; i++) {
        if (active[i]) {
            printf("\nWinner: %c (ID 0x%03X), the lowest ID. It never noticed the contest: its frame\n"
                   "goes on without a single damaged bit. The losers retry automatically as soon\n"
                   "as the bus is free again, again in ID order.\n", 'A' + i, id[i]);
        }
    }
    return 0;
}

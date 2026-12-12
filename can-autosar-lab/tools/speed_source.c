/*
 * speed_source.c - a stand-in for the virtual-ecu plant: it sends the
 * VEHICLE_SPEED frame (ID 0x100) every 10 ms, exactly as virtual-ecu does,
 * with an alive counter and a checksum.
 *
 *   ./build/speed_source vcan0                 speed ramps 0 -> 140 -> 0 km/h, forever
 *   ./build/speed_source vcan0 --speed 80      constant 80 km/h
 *   ./build/speed_source vcan0 --seconds 5     stop after 5 s (the message then goes missing)
 *   ./build/speed_source vcan0 --bad-checksum  every frame has a wrong checksum (fault injection)
 *
 * If the virtual-ecu project is running, you don't need this: its plant sends
 * the real thing. This tool exists so every lab works on its own.
 *
 * Byte layout (same as vehicle.dbc and lab3_dbc/lab.dbc):
 *   bytes 0-1 speed x100, little-endian | 2-3 accel x100 | 4-5 grade x10
 *   byte 6 low nibble: alive counter 0..15 | byte 7: XOR checksum of bytes 0-6, seeded with 0xA5
 */
#define _DEFAULT_SOURCE
#include <signal.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#include "can_bus.h"

static volatile sig_atomic_t g_stop = 0;
static void on_signal(int s) { (void)s; g_stop = 1; }

static double now_s(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (double)ts.tv_sec + ts.tv_nsec / 1e9;
}

int main(int argc, char **argv) {
    const char *ifname = "vcan0";
    double fixed_speed = -1.0, seconds = 0.0;
    bool bad_checksum = false;
    for (int i = 1; i < argc; i++) {
        if (strcmp(argv[i], "--speed") == 0 && i + 1 < argc) fixed_speed = atof(argv[++i]);
        else if (strcmp(argv[i], "--seconds") == 0 && i + 1 < argc) seconds = atof(argv[++i]);
        else if (strcmp(argv[i], "--bad-checksum") == 0) bad_checksum = true;
        else if (argv[i][0] != '-') ifname = argv[i];
        else { fprintf(stderr, "usage: %s [ifname] [--speed kph] [--seconds s] [--bad-checksum]\n", argv[0]); return 2; }
    }
    signal(SIGINT, on_signal);
    signal(SIGTERM, on_signal);

    can_bus_t bus;
    if (can_bus_open(&bus, ifname) != 0) return 1;
    printf("[speed_source] sending 0x100 every 10 ms on %s (%s)%s\n", ifname, can_bus_backend_name(&bus),
           bad_checksum ? ", with WRONG checksums" : "");
    fflush(stdout);

    double t0 = now_s(), next = t0;
    uint8_t counter = 0;
    while (!g_stop) {
        double t = now_s() - t0;
        if (seconds > 0 && t >= seconds) break;

        double kph;
        if (fixed_speed >= 0) kph = fixed_speed;
        else {                                       /* triangle: up 5 km/h per s to 140, then down */
            double phase = t - 56.0 * (int)(t / 56.0);
            kph = phase < 28.0 ? phase * 5.0 : (56.0 - phase) * 5.0;
        }
        uint16_t raw = (uint16_t)(kph * 100.0 + 0.5);

        can_frame_t f = { .id = 0x100, .dlc = 8, .data = { 0 } };
        f.data[0] = (uint8_t)raw;
        f.data[1] = (uint8_t)(raw >> 8);
        f.data[6] = counter & 0x0F;
        uint8_t c = 0xA5;
        for (int i = 0; i < 7; i++) c ^= f.data[i];
        f.data[7] = bad_checksum ? (uint8_t)~c : c;
        can_bus_send(&bus, &f);
        counter = (uint8_t)((counter + 1) & 0x0F);

        next += 0.010;                               /* absolute schedule: no drift */
        double wait = next - now_s();
        if (wait > 0) {
            struct timespec ts = { 0, (long)(wait * 1e9) };
            nanosleep(&ts, NULL);
        }
    }
    printf("[speed_source] stopped\n");
    can_bus_close(&bus);
    return 0;
}

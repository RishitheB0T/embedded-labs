/*
 * test_stack.c - Lab 5: a software-in-the-loop (SIL) test of the WHOLE mini
 * AUTOSAR stack, from CAN frames in to CAN frames out, with no bus and no
 * real time: the test plays the role of the other ECUs and of the clock.
 *
 *   make test_stack && ./build/test_stack
 *
 * Each check prints PASS or FAIL. This is how vECU tests are built: feed
 * bus traffic in, step the tasks, check the bus traffic that comes out.
 */
#include <stdio.h>
#include <string.h>

#include "CanHw_Fake.h"
#include "EcuM.h"
#include "Os_Cfg.h"

static int s_fail, s_pass;
static uint8 s_counter;

static void check(int ok, const char *what)
{
    printf("%s  %s\n", ok ? "PASS" : "FAIL", what);
    if (ok) { s_pass++; } else { s_fail++; }
}

/* One VEHICLE_SPEED frame exactly as the virtual-ecu plant sends it. */
static void send_speed(double kph)
{
    uint8 d[8] = { 0 };
    uint16 raw = (uint16)(kph * 100.0 + 0.5);
    d[0] = (uint8)raw;
    d[1] = (uint8)(raw >> 8);
    d[6] = s_counter++ & 0x0Fu;
    uint8 c = 0xA5u;
    for (int i = 0; i < 7; i++) { c ^= d[i]; }
    d[7] = c;
    CanHwFake_InjectRx(0x100u, 8u, d);
}

static void send_cruise(uint8 state)
{
    uint8 d[4] = { state, 0x40, 0x1F, 0x00 };      /* state, set speed 80.00 km/h, no faults */
    CanHwFake_InjectRx(0x210u, 4u, d);
}

/* Run the 10 ms task for ms milliseconds; feed a speed frame every 10 ms if kph >= 0. */
static void run(int ms, double kph)
{
    for (int t = 0; t < ms; t += 10) {
        if (kph >= 0) { send_speed(kph); }
        Task_10ms();
    }
}

/* Decode the last CLUSTER_STATUS (0x400) frame the stack sent. */
typedef struct { unsigned speed, overspeed, lost, icon; } cluster_t;
static cluster_t last_cluster(void)
{
    uint8 len = 0, d[8] = { 0 };
    cluster_t c = { 0, 0, 0, 0 };
    if (!CanHwFake_LastTx(0x400u, &len, d)) { c.speed = 0xDEAD; return c; }
    c.speed = (unsigned)(d[0] | (d[1] << 8));       /* DisplaySpeed: bits 0-15, Intel */
    c.overspeed = (d[2] >> 0) & 1u;                 /* bit 16 */
    c.lost = (d[2] >> 1) & 1u;                      /* bit 17 */
    c.icon = (d[2] >> 2) & 3u;                      /* bits 18-19 */
    return c;
}

int main(void)
{
    EcuM_Init();
    cluster_t c;

    run(100, -1);                                   /* nobody else on the bus yet */
    c = last_cluster();
    check(c.speed == 0xFFFF && c.lost == 1, "no speed frame yet: display shows --- and 'signal lost'");
    check(c.icon == 3, "no cruise status yet: cruise icon 'unknown'");

    run(200, 87.65);
    c = last_cluster();
    check(c.speed == 88 && c.lost == 0 && c.overspeed == 0, "87.65 km/h on the bus: display 88, no warning");

    run(200, 125.0);
    check(last_cluster().overspeed == 1, "125 km/h: overspeed warning ON");
    run(200, 118.0);
    check(last_cluster().overspeed == 1, "118 km/h: still ON (hysteresis, switches off below 115)");
    run(200, 114.0);
    check(last_cluster().overspeed == 0, "114 km/h: warning OFF");

    send_cruise(1);
    run(200, 80.0);
    check(last_cluster().icon == 1, "CRUISE_STATUS says ACTIVE: cruise icon ACTIVE");

    run(50, -1);                                    /* speed goes quiet, but only for 50 ms */
    check(last_cluster().lost == 0, "speed silent 50 ms: still within the 100 ms timeout");
    run(200, -1);                                   /* now well past the timeout */
    c = last_cluster();
    check(c.lost == 1 && c.speed == 0xFFFF, "speed silent 250 ms: timeout, display --- (never a stale speed)");

    run(200, 60.0);
    c = last_cluster();
    check(c.lost == 0 && c.speed == 60, "speed comes back: display 60 again");

    uint8 short_frame[4] = { 0x10, 0x27, 0x00, 0x00 };   /* only 4 bytes, the DBC says 8 */
    for (int i = 0; i < 25; i++) { CanHwFake_InjectRx(0x100u, 4u, short_frame); Task_10ms(); }
    check(last_cluster().lost == 1, "too-short 0x100 frames are dropped by CanIf's DLC check");

    uint8 junk[8] = { 1, 2, 3, 4, 5, 6, 7, 8 };
    CanHwFake_InjectRx(0x123u, 8u, junk);
    run(100, 50.0);
    check(last_cluster().speed == 50, "an unknown ID (0x123) is ignored, the stack carries on");

    uint32 before = CanHwFake_TxCount(0x400u);
    run(1000, 50.0);
    uint32 sent = CanHwFake_TxCount(0x400u) - before;
    printf("      (0x400 frames sent in 1000 ms: %u)\n", (unsigned)sent);
    check(sent == 10, "CLUSTER_STATUS goes out every 100 ms (10 per second)");

    printf("\n%d passed, %d failed\n", s_pass, s_fail);
    return s_fail ? 1 : 0;
}

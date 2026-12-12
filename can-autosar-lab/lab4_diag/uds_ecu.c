/*
 * uds_ecu.c - Lab 4: a tiny diagnostic server, the part of an ECU that a
 * garage tester or a test bench talks to. It speaks UDS (ISO 14229) over
 * ISO-TP: requests arrive on CAN ID 0x7E0, answers go out on 0x7E8.
 *
 *   ./build/uds_ecu vcan0          then, in another terminal: ./build/uds_tester demo
 *
 * Plain idea: UDS is a question-and-answer language. The first byte of every
 * request is a service number (SID) that says what you want; the ECU answers
 * with SID + 0x40 if all went well, or with 7F <SID> <reason> if not.
 *     22 F1 90         "read data item F190"  ->  62 F1 90 <17 VIN bytes>
 *     2E 02 00 64      "write 100 into 0200"  ->  7F 2E 7F  (not allowed in this session)
 *
 * Java analogy: a tiny REST controller. The SID is the HTTP method (0x22 is
 * GET, 0x2E is PUT), the 2-byte data identifier (DID) is the URL path, and the
 * negative response code (NRC) is the HTTP error status.
 *
 * This ECU also listens to the bus: it reads VEHICLE_SPEED (0x100, from the
 * virtual-ecu plant or tools/speed_source) and stores fault codes (DTCs) when
 * that message goes missing or arrives damaged. That is the everyday link
 * between a car network and diagnostics.
 *
 * In AUTOSAR the same job is split into modules: CanTp (isotp.c), Dcm (the
 * service handlers below) and Dem (the fault memory).
 *
 * The security algorithm below is a toy. Real ones are secret and use proper
 * cryptography. The VIN and serial number are made up.
 */
#define _DEFAULT_SOURCE
#include <signal.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>
#include <time.h>

#include "can_bus.h"
#include "isotp.h"

#define REQ_ID  0x7E0u
#define RESP_ID 0x7E8u
#define SPEED_ID 0x100u

/* ---- Service IDs (SID) and negative response codes (NRC) ------------------ */
enum {
    SID_SESSION = 0x10, SID_RESET = 0x11, SID_CLEAR_DTC = 0x14, SID_READ_DTC = 0x19,
    SID_READ_DID = 0x22, SID_SECURITY = 0x27, SID_WRITE_DID = 0x2E, SID_ROUTINE = 0x31,
    SID_TESTER_PRESENT = 0x3E
};
enum {
    NRC_SERVICE_NOT_SUPPORTED = 0x11, NRC_SUBFUNCTION_NOT_SUPPORTED = 0x12,
    NRC_WRONG_LENGTH = 0x13, NRC_CONDITIONS_NOT_CORRECT = 0x22, NRC_SEQUENCE_ERROR = 0x24,
    NRC_OUT_OF_RANGE = 0x31, NRC_SECURITY_DENIED = 0x33, NRC_INVALID_KEY = 0x35,
    NRC_EXCEEDED_ATTEMPTS = 0x36, NRC_DELAY_NOT_EXPIRED = 0x37, NRC_RESPONSE_PENDING = 0x78,
    NRC_NOT_IN_THIS_SESSION = 0x7F
};

#define S3_TIMEOUT_MS   5000   /* no request for 5 s in a non-default session: fall back */
#define SPEED_TIMEOUT_MS 1000  /* no speed frame for 1 s: "lost communication" fault */

/* ---- The ECU's state --------------------------------------------------- */
static uint8_t   s_session = 0x01;          /* 0x01 default, 0x03 extended */
static bool      s_unlocked = false;        /* SecurityAccess passed? */
static uint16_t  s_seed = 0;                /* seed handed out, waiting for its key */
static int       s_bad_keys = 0;
static long long s_lockout_until = 0;
static long long s_last_request = 0;
static uint8_t   s_overspeed_kph = 120;     /* DID 0x0200: writable setting */

static long long s_speed_rx = 0;            /* when the last good speed frame came */
static uint16_t  s_speed_raw = 0xFFFF;      /* 0xFFFF = not known yet */
static bool      s_checksum_bad = false;

/* ---- Fault memory: diagnostic trouble codes (DTCs) ----------------------
 * A DTC is 3 bytes: two for the code (U0121 = 0xC121) and one "failure type".
 * Its status byte has one bit per fact; this ECU supports the lowest four:  */
#define ST_TEST_FAILED        0x01   /* failing right now */
#define ST_FAILED_THIS_CYCLE  0x02   /* failed at least once since power-on */
#define ST_PENDING            0x04   /* failed in this or the last cycle */
#define ST_CONFIRMED          0x08   /* stored for good, until a tester clears it */
#define STATUS_AVAILABILITY   0x0F   /* which status bits this ECU supports */

typedef struct { uint32_t code; uint8_t status; const char *meaning; } dtc_t;
static dtc_t s_dtcs[] = {
    { 0xC12187, 0, "U0121-87 lost communication with ABS module (speed sender): missing message" },
    { 0xC41581, 0, "U0415-81 invalid data received from ABS module: wrong checksum" },
};
#define NUM_DTCS (int)(sizeof s_dtcs / sizeof s_dtcs[0])

static long long now_ms(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (long long)ts.tv_sec * 1000 + ts.tv_nsec / 1000000;
}

static void report_fault(int i, bool failing) {
    if (failing) {
        if (!(s_dtcs[i].status & ST_TEST_FAILED))
            printf("[uds_ecu] DTC set:     %s\n", s_dtcs[i].meaning);
        s_dtcs[i].status |= ST_TEST_FAILED | ST_FAILED_THIS_CYCLE | ST_PENDING | ST_CONFIRMED;
    } else {
        s_dtcs[i].status &= (uint8_t)~ST_TEST_FAILED;   /* healed, but stays stored */
    }
}

/* Called for every frame on the bus that is not a diagnostic request. */
static void on_bus_frame(const can_frame_t *f, void *ctx) {
    (void)ctx;
    if (f->id != SPEED_ID || f->dlc != 8) return;
    uint8_t c = 0xA5;                                   /* same checksum as virtual-ecu */
    for (int i = 0; i < 7; i++) c ^= f->data[i];
    s_checksum_bad = (c != f->data[7]);
    report_fault(1, s_checksum_bad);
    if (s_checksum_bad) return;                         /* never use damaged data */
    s_speed_raw = (uint16_t)(f->data[0] | (f->data[1] << 8));
    s_speed_rx = now_ms();
}

static void monitor(long long now) {
    bool missing = now - s_speed_rx > SPEED_TIMEOUT_MS;
    if (missing) s_speed_raw = 0xFFFF;
    report_fault(0, missing);

    if (s_session != 0x01 && now - s_last_request > S3_TIMEOUT_MS) {
        printf("[uds_ecu] no tester for %d s: back to the default session, locked\n", S3_TIMEOUT_MS / 1000);
        s_session = 0x01;
        s_unlocked = false;
    }
}

/* ---- Building answers ---------------------------------------------------- */
static int negative(uint8_t *resp, uint8_t sid, uint8_t nrc) {
    resp[0] = 0x7F; resp[1] = sid; resp[2] = nrc;
    return 3;
}

static int session_response(uint8_t *resp, uint8_t session) {
    resp[0] = 0x50; resp[1] = session;
    resp[2] = 0x00; resp[3] = 0x32;     /* P2: answers within 50 ms (1 ms units) */
    resp[4] = 0x01; resp[5] = 0xF4;     /* P2*: within 5000 ms after a "pending" (10 ms units) */
    return 6;
}

static uint16_t key_for(uint16_t seed) { return (uint16_t)((seed ^ 0x5A3C) + 0x1234); } /* toy */

/* Read one data identifier into out[]. Returns its length, or -1 if unknown. */
static int read_did(uint16_t did, uint8_t *out) {
    static const char vin[] = "MAT1VECU2026LAB01";      /* 17 characters, made up */
    static const char serial[] = "VECU-0042";
    switch (did) {
    case 0xF190: memcpy(out, vin, 17); return 17;
    case 0xF18C: memcpy(out, serial, 9); return 9;
    case 0xF186: out[0] = s_session; return 1;
    case 0x0100: out[0] = (uint8_t)(s_speed_raw >> 8); out[1] = (uint8_t)s_speed_raw; return 2; /* 0.01 km/h */
    case 0x0200: out[0] = s_overspeed_kph; return 1;
    default: return -1;
    }
}

/* Handle one request; fill resp[] and return its length (0 = stay silent). */
static int handle(const uint8_t *req, int len, uint8_t *resp, isotp_link_t *link) {
    uint8_t sid = req[0];
    bool suppress = len >= 2 && (req[1] & 0x80);   /* sub-function bit 7: "no positive answer, please" */
    uint8_t sub = len >= 2 ? (uint8_t)(req[1] & 0x7F) : 0;

    switch (sid) {
    case SID_SESSION:
        if (len != 2) return negative(resp, sid, NRC_WRONG_LENGTH);
        if (sub != 0x01 && sub != 0x03) return negative(resp, sid, NRC_SUBFUNCTION_NOT_SUPPORTED);
        s_session = sub;
        s_unlocked = false;                         /* every session change locks again */
        s_seed = 0;
        printf("[uds_ecu] session -> %s\n", sub == 0x03 ? "extended (0x03)" : "default (0x01)");
        return suppress ? 0 : session_response(resp, sub);

    case SID_TESTER_PRESENT:                         /* "I'm still here": keeps the session alive */
        if (len != 2) return negative(resp, sid, NRC_WRONG_LENGTH);
        if (sub != 0x00) return negative(resp, sid, NRC_SUBFUNCTION_NOT_SUPPORTED);
        if (suppress) return 0;
        resp[0] = 0x7E; resp[1] = 0x00;
        return 2;

    case SID_RESET:
        if (len != 2) return negative(resp, sid, NRC_WRONG_LENGTH);
        if (sub != 0x01) return negative(resp, sid, NRC_SUBFUNCTION_NOT_SUPPORTED);
        printf("[uds_ecu] hard reset: default session, locked, new operation cycle\n");
        s_session = 0x01; s_unlocked = false; s_seed = 0;
        for (int i = 0; i < NUM_DTCS; i++)          /* confirmed DTCs survive a reset */
            s_dtcs[i].status &= (uint8_t)~(ST_FAILED_THIS_CYCLE | ST_TEST_FAILED);
        if (suppress) return 0;
        resp[0] = 0x51; resp[1] = 0x01;
        return 2;

    case SID_READ_DID: {                             /* 22 DID [DID ...] */
        if (len < 3 || (len - 1) % 2 != 0) return negative(resp, sid, NRC_WRONG_LENGTH);
        int n = 0;
        resp[n++] = 0x62;
        for (int i = 1; i < len; i += 2) {
            uint16_t did = (uint16_t)(req[i] << 8 | req[i + 1]);
            resp[n++] = req[i]; resp[n++] = req[i + 1];
            int got = read_did(did, resp + n);
            if (got < 0) return negative(resp, sid, NRC_OUT_OF_RANGE);
            n += got;
        }
        return n;
    }

    case SID_SECURITY: {                             /* 27 01 = give me a seed, 27 02 KK KK = my key */
        if (s_session != 0x03) return negative(resp, sid, NRC_NOT_IN_THIS_SESSION);
        if (sub == 0x01) {
            if (len != 2) return negative(resp, sid, NRC_WRONG_LENGTH);
            if (now_ms() < s_lockout_until) return negative(resp, sid, NRC_DELAY_NOT_EXPIRED);
            s_seed = s_unlocked ? 0 : (uint16_t)(now_ms() * 2654435761u >> 16 | 1); /* never 0 */
            resp[0] = 0x67; resp[1] = 0x01;
            resp[2] = (uint8_t)(s_seed >> 8); resp[3] = (uint8_t)s_seed;   /* 00 00 = already unlocked */
            return 4;
        }
        if (sub == 0x02) {
            if (len != 4) return negative(resp, sid, NRC_WRONG_LENGTH);
            if (s_seed == 0) return negative(resp, sid, NRC_SEQUENCE_ERROR);  /* ask for a seed first */
            uint16_t key = (uint16_t)(req[2] << 8 | req[3]);
            if (key != key_for(s_seed)) {
                s_seed = 0;
                if (++s_bad_keys >= 3) {
                    s_bad_keys = 0;
                    s_lockout_until = now_ms() + 10000;     /* 10 s penalty */
                    return negative(resp, sid, NRC_EXCEEDED_ATTEMPTS);
                }
                return negative(resp, sid, NRC_INVALID_KEY);
            }
            s_unlocked = true; s_seed = 0; s_bad_keys = 0;
            printf("[uds_ecu] security access granted\n");
            resp[0] = 0x67; resp[1] = 0x02;
            return 2;
        }
        return negative(resp, sid, NRC_SUBFUNCTION_NOT_SUPPORTED);
    }

    case SID_WRITE_DID: {                            /* 2E 02 00 <km/h> */
        /* The order of these checks follows the usual NRC priority:
         * session, then length, then "is this DID known", then security, then the value. */
        if (s_session != 0x03) return negative(resp, sid, NRC_NOT_IN_THIS_SESSION);
        if (len < 4) return negative(resp, sid, NRC_WRONG_LENGTH);
        uint16_t did = (uint16_t)(req[1] << 8 | req[2]);
        if (did != 0x0200) return negative(resp, sid, NRC_OUT_OF_RANGE);
        if (len != 4) return negative(resp, sid, NRC_WRONG_LENGTH);
        if (!s_unlocked) return negative(resp, sid, NRC_SECURITY_DENIED);
        if (req[3] < 30 || req[3] > 250) return negative(resp, sid, NRC_OUT_OF_RANGE);
        s_overspeed_kph = req[3];
        printf("[uds_ecu] overspeed limit set to %d km/h\n", s_overspeed_kph);
        resp[0] = 0x6E; resp[1] = req[1]; resp[2] = req[2];
        return 3;
    }

    case SID_READ_DTC: {                             /* 19 01 mask = count, 19 02 mask = list */
        if (len != 3) return negative(resp, sid, NRC_WRONG_LENGTH);
        uint8_t mask = req[2];
        int count = 0, n = 3;
        resp[0] = 0x59; resp[1] = sub; resp[2] = STATUS_AVAILABILITY;
        for (int i = 0; i < NUM_DTCS; i++) {
            if (!(s_dtcs[i].status & mask & STATUS_AVAILABILITY)) continue;
            count++;
            if (sub == 0x02) {
                resp[n++] = (uint8_t)(s_dtcs[i].code >> 16);
                resp[n++] = (uint8_t)(s_dtcs[i].code >> 8);
                resp[n++] = (uint8_t)s_dtcs[i].code;
                resp[n++] = s_dtcs[i].status;
            }
        }
        if (sub == 0x01) {
            resp[3] = 0x01;                          /* DTC format: ISO 14229-1 */
            resp[4] = (uint8_t)(count >> 8); resp[5] = (uint8_t)count;
            return 6;
        }
        if (sub == 0x02) return n;
        return negative(resp, sid, NRC_SUBFUNCTION_NOT_SUPPORTED);
    }

    case SID_CLEAR_DTC:                              /* 14 FF FF FF = clear all groups */
        if (len != 4) return negative(resp, sid, NRC_WRONG_LENGTH);
        if (req[1] != 0xFF || req[2] != 0xFF || req[3] != 0xFF) return negative(resp, sid, NRC_OUT_OF_RANGE);
        for (int i = 0; i < NUM_DTCS; i++) s_dtcs[i].status = 0;
        printf("[uds_ecu] fault memory cleared\n");
        resp[0] = 0x54;
        return 1;

    case SID_ROUTINE: {                              /* 31 01 FF 00 = start the self-test routine */
        if (s_session != 0x03) return negative(resp, sid, NRC_NOT_IN_THIS_SESSION);
        if (len != 4) return negative(resp, sid, NRC_WRONG_LENGTH);
        if (sub != 0x01) return negative(resp, sid, NRC_SUBFUNCTION_NOT_SUPPORTED);
        if (req[2] != 0xFF || req[3] != 0x00) return negative(resp, sid, NRC_OUT_OF_RANGE);
        /* The self-test takes 1.5 s, far longer than P2 (50 ms). So first say
         * "request received, answer pending" (NRC 0x78), then the real answer. */
        uint8_t pending[3];
        negative(pending, sid, NRC_RESPONSE_PENDING);
        isotp_send(link, pending, 3);
        long long end = now_ms() + 1500;
        can_frame_t f;
        while (now_ms() < end)                       /* keep listening to the bus meanwhile */
            if (can_bus_recv(link->bus, &f, 20) == 1 && f.id != REQ_ID) on_bus_frame(&f, NULL);
        bool passed = !(s_dtcs[0].status & ST_TEST_FAILED) && !(s_dtcs[1].status & ST_TEST_FAILED);
        resp[0] = 0x71; resp[1] = 0x01; resp[2] = 0xFF; resp[3] = 0x00;
        resp[4] = passed ? 0x00 : 0x01;              /* routine result: 00 passed, 01 failed */
        return 5;
    }

    default:
        return negative(resp, sid, NRC_SERVICE_NOT_SUPPORTED);
    }
}

static volatile sig_atomic_t g_stop = 0;
static void on_signal(int s) { (void)s; g_stop = 1; }

int main(int argc, char **argv) {
    const char *ifname = argc > 1 ? argv[1] : "vcan0";
    signal(SIGINT, on_signal);
    signal(SIGTERM, on_signal);

    can_bus_t bus;
    if (can_bus_open(&bus, ifname) != 0) return 1;
    isotp_link_t link = { .bus = &bus, .tx_id = RESP_ID, .rx_id = REQ_ID, .block_size = 0, .st_min = 0,
                          .padding = 0xCC, .timeout_ms = 1000, .trace = 0,
                          .other_frame = on_bus_frame, .ctx = NULL };
    printf("[uds_ecu] diagnostic server on %s (%s): requests 0x%03X, answers 0x%03X\n", ifname,
           can_bus_backend_name(&bus), REQ_ID, RESP_ID);
    fflush(stdout);

    s_speed_rx = now_ms();                           /* give the speed sender 1 s to appear */
    uint8_t req[4095], resp[4095];
    while (!g_stop) {
        int len = isotp_recv(&link, req, sizeof req, 10);
        long long now = now_ms();
        monitor(now);
        if (len > 0) {
            s_last_request = now;
            int n = handle(req, len, resp, &link);
            if (n > 0) isotp_send(&link, resp, n);
        }
        fflush(stdout);
    }
    printf("[uds_ecu] stopped\n");
    can_bus_close(&bus);
    return 0;
}

/*
 * uds_tester.c - Lab 4: the "garage tester" side. It sends one UDS request
 * to the ECU (CAN ID 0x7E0), waits for the answer (0x7E8) and explains it.
 *
 *   ./build/uds_tester 22 F1 90           read the VIN
 *   ./build/uds_tester -f 22 F1 90        same, and show every CAN frame (watch ISO-TP work)
 *   ./build/uds_tester unlock             extended session + seed/key, in one go
 *   ./build/uds_tester demo               a guided tour of every service the ECU knows
 *   ./build/uds_tester -i vcan0 19 02 0F  pick the interface (default vcan0)
 *
 * Java analogy: a small HTTP client like curl: build the request, send it,
 * print the status and the body in a readable form.
 */
#define _DEFAULT_SOURCE
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#include "can_bus.h"
#include "isotp.h"

static isotp_link_t g_link;

static const char *service_name(uint8_t sid) {
    switch (sid) {
    case 0x10: return "DiagnosticSessionControl";
    case 0x11: return "ECUReset";
    case 0x14: return "ClearDiagnosticInformation";
    case 0x19: return "ReadDTCInformation";
    case 0x22: return "ReadDataByIdentifier";
    case 0x23: return "ReadMemoryByAddress";
    case 0x27: return "SecurityAccess";
    case 0x2E: return "WriteDataByIdentifier";
    case 0x31: return "RoutineControl";
    case 0x3E: return "TesterPresent";
    default:   return "unknown service";
    }
}

static const char *nrc_name(uint8_t nrc) {
    switch (nrc) {
    case 0x10: return "generalReject";
    case 0x11: return "serviceNotSupported";
    case 0x12: return "subFunctionNotSupported";
    case 0x13: return "incorrectMessageLengthOrInvalidFormat";
    case 0x22: return "conditionsNotCorrect";
    case 0x24: return "requestSequenceError";
    case 0x31: return "requestOutOfRange";
    case 0x33: return "securityAccessDenied";
    case 0x35: return "invalidKey";
    case 0x36: return "exceededNumberOfAttempts";
    case 0x37: return "requiredTimeDelayNotExpired";
    case 0x78: return "requestCorrectlyReceived-ResponsePending";
    case 0x7E: return "subFunctionNotSupportedInActiveSession";
    case 0x7F: return "serviceNotSupportedInActiveSession";
    default:   return "other";
    }
}

static void print_hex(const char *label, const uint8_t *d, int n) {
    printf("%s", label);
    for (int i = 0; i < n; i++) printf(" %02X", d[i]);
    printf("\n");
}

/* Explain a positive answer in words. */
static void explain(const uint8_t *r, int n) {
    switch (r[0]) {
    case 0x50:
        printf("   = session 0x%02X active. P2 %d ms, P2* %d ms\n", r[1], r[2] << 8 | r[3], (r[4] << 8 | r[5]) * 10);
        break;
    case 0x62: {
        int i = 1;
        while (i + 2 <= n) {
            uint16_t did = (uint16_t)(r[i] << 8 | r[i + 1]);
            i += 2;
            int len = did == 0xF190 ? 17 : did == 0xF18C ? 9 : did == 0x0100 ? 2 : 1;
            if (i + len > n) break;
            if (did == 0xF190 || did == 0xF18C)
                printf("   = DID %04X: \"%.*s\"%s\n", did, len, (const char *)(r + i), did == 0xF190 ? "  (VIN)" : "  (ECU serial number)");
            else if (did == 0x0100) {
                uint16_t raw = (uint16_t)(r[i] << 8 | r[i + 1]);
                if (raw == 0xFFFF) printf("   = DID 0100: vehicle speed unknown (no speed frames on the bus)\n");
                else printf("   = DID 0100: vehicle speed %.2f km/h (heard on CAN ID 0x100)\n", raw * 0.01);
            } else if (did == 0xF186) printf("   = DID F186: active session 0x%02X\n", r[i]);
            else if (did == 0x0200) printf("   = DID 0200: overspeed warning limit %d km/h\n", r[i]);
            i += len;
        }
        break;
    }
    case 0x59:
        if (r[1] == 0x01 && n >= 6) printf("   = %d DTC%s match\n", r[4] << 8 | r[5], (r[4] << 8 | r[5]) == 1 ? "" : "s");
        if (r[1] == 0x02) {
            if (n == 3) printf("   = no DTCs match\n");
            for (int i = 3; i + 4 <= n; i += 4) {
                const char *letters = "PCBU";                    /* top 2 bits: system letter */
                printf("   = DTC %c%d%X%X%X-%02X status %02X:%s%s%s%s\n", letters[r[i] >> 6], (r[i] >> 4) & 3,
                       r[i] & 0xF, r[i + 1] >> 4, r[i + 1] & 0xF, r[i + 2], r[i + 3],
                       r[i + 3] & 1 ? " failing-now" : "", r[i + 3] & 2 ? " failed-this-cycle" : "",
                       r[i + 3] & 4 ? " pending" : "", r[i + 3] & 8 ? " confirmed" : "");
            }
        }
        break;
    case 0x67:
        if (r[1] == 0x01 && n >= 4) printf("   = seed %02X %02X%s\n", r[2], r[3], (r[2] | r[3]) ? "" : " (already unlocked)");
        if (r[1] == 0x02) printf("   = key accepted: unlocked\n");
        break;
    case 0x71:
        if (n >= 5) printf("   = routine %02X%02X finished: %s\n", r[2], r[3], r[4] == 0 ? "passed" : "FAILED");
        break;
    case 0x6E: printf("   = written\n"); break;
    case 0x54: printf("   = fault memory cleared\n"); break;
    case 0x51: printf("   = ECU reset\n"); break;
    case 0x7E: printf("   = ECU is alive, session kept open\n"); break;
    default: break;
    }
}

/* Send a request and print the final answer. Returns its length (0 = no answer). */
static int ask(const uint8_t *req, int len, uint8_t *resp, int cap) {
    print_hex("-> request ", req, len);
    printf("   (%s)\n", service_name(req[0]));
    if (isotp_send(&g_link, req, len) != 0) { printf("   send failed (no flow control from the ECU?)\n"); return 0; }
    int wait = 1000;                                   /* a little more than P2, for slow PCs */
    for (;;) {
        int n = isotp_recv(&g_link, resp, cap, wait);
        if (n <= 0) { printf("<- no answer\n"); return 0; }
        print_hex("<- response", resp, n);
        if (n >= 3 && resp[0] == 0x7F && resp[2] == 0x78) {
            printf("   = not yet: \"request received, answer pending\" (NRC 0x78). Waiting up to P2* = 5 s\n");
            wait = 5000;
            continue;
        }
        if (n >= 3 && resp[0] == 0x7F) {
            printf("   = negative: %s rejected with NRC 0x%02X %s\n", service_name(resp[1]), resp[2], nrc_name(resp[2]));
        } else {
            explain(resp, n);
        }
        return n;
    }
}

static int ask_hex(const char *hex, uint8_t *resp) {
    uint8_t req[64];
    int n = 0;
    const char *p = hex;
    while (*p && n < 64) {
        char *end;
        unsigned long v = strtoul(p, &end, 16);
        if (end == p) break;                           /* not a hex number: stop */
        req[n++] = (uint8_t)v;
        p = end;
    }
    if (n == 0) { printf("no request bytes given\n"); return 0; }
    printf("\n");
    return ask(req, n, resp, 4095);
}

static void unlock(uint8_t *resp) {
    ask_hex("10 03", resp);                            /* security access needs the extended session */
    if (ask_hex("27 01", resp) != 4 || resp[0] != 0x67) return;
    uint16_t seed = (uint16_t)(resp[2] << 8 | resp[3]);
    if (seed == 0) return;
    uint16_t key = (uint16_t)((seed ^ 0x5A3C) + 0x1234);  /* the same toy algorithm as the ECU */
    char req[32];
    snprintf(req, sizeof req, "27 02 %02X %02X", key >> 8, key & 0xFF);
    printf("\n   key = (seed XOR 5A3C) + 1234 = %04X\n", key);
    ask_hex(req, resp);
}

static void demo(uint8_t *resp) {
    printf("A guided tour. Each request is followed by the ECU's answer and what it means.\n");
    ask_hex("3E 00", resp);           /* are you there? */
    ask_hex("22 F1 90", resp);        /* VIN: 20-byte answer, so it uses ISO-TP multi-frame */
    ask_hex("22 01 00 F1 86", resp);  /* two DIDs in one request: live speed + session */
    ask_hex("19 02 0F", resp);        /* stored faults */
    ask_hex("2E 02 00 64", resp);     /* write in the default session: refused */
    unlock(resp);
    ask_hex("2E 02 00 64", resp);     /* now it works: 100 km/h */
    ask_hex("22 02 00", resp);
    ask_hex("31 01 FF 00", resp);     /* slow routine: watch the 0x78 "pending" first */
    ask_hex("14 FF FF FF", resp);     /* clear all faults */
    ask_hex("19 02 0F", resp);
    ask_hex("23 00", resp);           /* a service this ECU does not have */
    ask_hex("10 01", resp);           /* back to default: locks again */
}

int main(int argc, char **argv) {
    const char *ifname = "vcan0";
    int argi = 1, trace = 0;
    while (argi < argc && argv[argi][0] == '-') {
        if (strcmp(argv[argi], "-f") == 0) trace = 1;
        else if (strcmp(argv[argi], "-i") == 0 && argi + 1 < argc) ifname = argv[++argi];
        argi++;
    }
    if (argi >= argc) {
        fprintf(stderr, "usage: %s [-i ifname] [-f] <hex bytes> | unlock | demo\n", argv[0]);
        return 2;
    }
    can_bus_t bus;
    if (can_bus_open(&bus, ifname) != 0) return 1;
    g_link = (isotp_link_t){ .bus = &bus, .tx_id = 0x7E0, .rx_id = 0x7E8, .block_size = 0, .st_min = 0,
                             .padding = 0xCC, .timeout_ms = 1000, .trace = trace };
    static uint8_t resp[4095];

    if (strcmp(argv[argi], "demo") == 0) demo(resp);
    else if (strcmp(argv[argi], "unlock") == 0) unlock(resp);
    else {
        char hex[256] = "";
        for (int i = argi; i < argc; i++) {
            strncat(hex, argv[i], sizeof hex - strlen(hex) - 2);
            strcat(hex, " ");
        }
        if (ask_hex(hex, resp) == 0) { can_bus_close(&bus); return 1; }
    }
    can_bus_close(&bus);
    return 0;
}

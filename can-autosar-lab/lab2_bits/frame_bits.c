/*
 * frame_bits.c - Lab 2: see every bit of a classic CAN frame, including the
 * CRC and the "stuff bits" that the CAN controller adds by itself.
 *
 *   ./build/frame_bits 100 10 27 00 00 00 00 00 00    virtual-ecu's speed frame at 100.00 km/h
 *   ./build/frame_bits 555                            a frame with no data bytes
 *   ./build/frame_bits --selftest                     check CRC and stuffing against known answers
 *
 * Plain idea: your program only hands the CAN controller an ID and some bytes.
 * The controller wraps them in a fixed envelope (start bit, control bits, a
 * checksum, an acknowledge slot, end bits) and sends it one bit at a time.
 * This program builds that envelope in software so you can see it.
 *
 * Proper names you will meet below:
 *   SOF   start of frame, one dominant 0
 *   RTR   remote transmission request bit, 0 for a normal data frame
 *   IDE   identifier extension bit, 0 for an 11-bit ID, 1 for a 29-bit ID
 *   DLC   data length code, how many data bytes follow (0 to 8)
 *   CRC   cyclic redundancy check, a 15-bit checksum of everything before it
 *   ACK   acknowledge slot: the sender sends 1, any receiver that got the
 *         frame intact overwrites it with 0 ("got it")
 *   EOF   end of frame, seven recessive 1s
 *   IFS   interframe space, three 1s before the next frame may start
 *   bit stuffing: after five equal bits in a row, the sender inserts one
 *         opposite bit. Receivers remove it again. This guarantees edges on the
 *         wire, so every node's clock stays in step.
 *
 * Java analogy: like a Serializable object being written with a header and a
 * checksum around your fields: you never write those bytes, the library does.
 */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define MAX_BITS 256

typedef struct { const char *name; int start; int len; } field_t;

static uint8_t raw[MAX_BITS];        /* the frame before stuffing, one bit per entry */
static int     nraw;
static uint8_t wire[MAX_BITS];       /* the frame as it really travels, stuff bits included */
static uint8_t stuffed[MAX_BITS];    /* 1 where wire[i] is a stuff bit */
static int     nwire;
static field_t fields[16];
static int     nfields;

static void add_field(const char *name, uint32_t value, int count) {
    fields[nfields].name = name;
    fields[nfields].start = nraw;
    fields[nfields].len = count;
    nfields++;
    for (int i = count - 1; i >= 0; i--) raw[nraw++] = (uint8_t)((value >> i) & 1u); /* MSB first */
}

/* CRC-15/CAN, polynomial x^15+x^14+x^10+x^8+x^7+x^4+x^3+1 (0x4599), fed one bit at a time. */
static uint16_t crc15(const uint8_t *bits, int n) {
    uint16_t crc = 0;
    for (int i = 0; i < n; i++) {
        unsigned next = bits[i] ^ ((crc >> 14) & 1u);
        crc = (uint16_t)((crc << 1) & 0x7FFF);
        if (next) crc ^= 0x4599;
    }
    return crc;
}

/* Build the whole frame: fields, CRC, then the stuffed version. Returns the stuff-bit count. */
static int build_frame(uint32_t id, const uint8_t *data, int dlc) {
    nraw = nwire = nfields = 0;
    add_field("SOF", 0, 1);
    add_field("Identifier", id, 11);
    add_field("RTR", 0, 1);
    add_field("IDE", 0, 1);
    add_field("r0", 0, 1);
    add_field("DLC", (uint32_t)dlc, 4);
    if (dlc > 0) {
        fields[nfields] = (field_t){ "Data", nraw, dlc * 8 };
        nfields++;
        for (int b = 0; b < dlc; b++)
            for (int i = 7; i >= 0; i--) raw[nraw++] = (uint8_t)((data[b] >> i) & 1u);
    }
    uint16_t crc = crc15(raw, nraw);          /* covers SOF up to the last data bit */
    add_field("CRC", crc, 15);
    int stuff_end = nraw;                     /* stuffing covers SOF .. last CRC bit */
    add_field("CRC delimiter", 1, 1);
    add_field("ACK slot", 0, 1);              /* as seen on the bus when a receiver says "got it" */
    add_field("ACK delimiter", 1, 1);
    add_field("EOF", 0x7F, 7);

    int run_val = -1, run_len = 0, nstuff = 0;
    for (int i = 0; i < nraw; i++) {
        wire[nwire] = raw[i];
        stuffed[nwire++] = 0;
        if (i >= stuff_end) continue;
        if (raw[i] == run_val) run_len++;
        else { run_val = raw[i]; run_len = 1; }
        if (run_len == 5) {                   /* five equal bits: insert the opposite bit */
            wire[nwire] = (uint8_t)!raw[i];
            stuffed[nwire++] = 1;
            nstuff++;
            run_val = !raw[i];                /* the stuff bit starts a new run */
            run_len = 1;
        }
    }
    return nstuff;
}

static void print_bits(const uint8_t *bits, int start, int len) {
    for (int i = 0; i < len; i++) {
        putchar('0' + bits[start + i]);
        if (len > 8 && i % 8 == 7 && i != len - 1) putchar(' ');
    }
}

static void explain(uint32_t id, const uint8_t *data, int dlc) {
    int nstuff = build_frame(id, data, dlc);

    printf("Frame: ID 0x%03X, %d data byte%s:", id, dlc, dlc == 1 ? "" : "s");
    for (int i = 0; i < dlc; i++) printf(" %02X", data[i]);
    printf("\n\n%-14s %4s   %s\n", "field", "bits", "value");
    for (int f = 0; f < nfields; f++) {
        printf("%-14s %4d   ", fields[f].name, fields[f].len);
        print_bits(raw, fields[f].start, fields[f].len);
        if (strcmp(fields[f].name, "Identifier") == 0) printf("   = 0x%03X", id);
        if (strcmp(fields[f].name, "DLC") == 0) printf("   = %d bytes", dlc);
        if (strcmp(fields[f].name, "CRC") == 0) {
            unsigned v = 0;
            for (int i = 0; i < 15; i++) v = (v << 1) | raw[fields[f].start + i];
            printf("   = 0x%04X", v);
        }
        printf("\n");
    }
    printf("%-14s %4d   111   (gap before the next frame)\n", "IFS", 3);

    printf("\nOn the wire (stuff bits marked with ^ underneath):\n");
    for (int row = 0; row < nwire; row += 48) {
        int end = row + 48 < nwire ? row + 48 : nwire;
        printf("  ");
        for (int i = row; i < end; i++) putchar('0' + wire[i]);
        printf("\n  ");
        for (int i = row; i < end; i++) putchar(stuffed[i] ? '^' : ' ');
        printf("\n");
    }

    int total = nwire + 3;                      /* + interframe space */
    int worst = (34 + 8 * dlc - 1) / 4;         /* most stuff bits any frame of this length can need */
    printf("Bits before stuffing: %d (+3 IFS = %d)\n", nraw, nraw + 3);
    printf("Stuff bits added:     %d   (worst case for %d bytes: %d)\n", nstuff, dlc, worst);
    printf("Bits on the wire:     %d including IFS\n", total);
    printf("Time on the bus:      %.0f us at 500 kbit/s, %.0f us at 125 kbit/s\n", total * 2.0, total * 8.0);
}

/* Parse hex bytes like "10" "27" into data[]; returns the count, or -1 if invalid. */
static int parse_bytes(int argc, char **argv, uint8_t *data) {
    if (argc > 8) return -1;
    for (int i = 0; i < argc; i++) {
        char *end;
        unsigned long v = strtoul(argv[i], &end, 16);
        if (*end != '\0' || v > 0xFF) return -1;
        data[i] = (uint8_t)v;
    }
    return argc;
}

static int selftest(void) {
    int fails = 0;

    /* 1. The CRC catalogue's check value: CRC-15/CAN over ASCII "123456789" is 0x059E. */
    const char *msg = "123456789";
    uint8_t bits[72];
    for (int i = 0; i < 9; i++)
        for (int b = 0; b < 8; b++) bits[i * 8 + b] = (uint8_t)((msg[i] >> (7 - b)) & 1);
    uint16_t c = crc15(bits, 72);
    printf("CRC-15 of \"123456789\" = 0x%04X (expected 0x059E) %s\n", c, c == 0x059E ? "ok" : "FAIL");
    fails += c != 0x059E;

    /* 2. A frame captured from real hardware: ID 0x555, no data. Expected bits
     *    from SOF to the end of EOF, with its one stuff bit, as published. */
    const char *expect = "010101010101000001001100111010011001011111111";
    build_frame(0x555, NULL, 0);
    char got[MAX_BITS + 1];
    for (int i = 0; i < nwire; i++) got[i] = (char)('0' + wire[i]);
    got[nwire] = '\0';
    int same = strcmp(got, expect) == 0;
    printf("Frame 0x555 bits = %s\n            want   %s %s\n", got, expect, same ? "ok" : "FAIL");
    fails += !same;

    printf(fails ? "SELFTEST FAILED\n" : "selftest passed\n");
    return fails ? 1 : 0;
}

int main(int argc, char **argv) {
    if (argc == 2 && strcmp(argv[1], "--selftest") == 0) return selftest();
    if (argc < 2) {
        fprintf(stderr, "usage: %s <id> [byte ...]   e.g. %s 100 10 27 00 00 00 00 00 00\n"
                        "       %s --selftest\n", argv[0], argv[0], argv[0]);
        return 2;
    }
    char *end;
    unsigned long id = strtoul(argv[1], &end, 16);
    if (*end != '\0' || id > 0x7FF) { fprintf(stderr, "ID must be 11-bit hex (000 to 7FF)\n"); return 2; }
    uint8_t data[8] = {0};
    int dlc = parse_bytes(argc - 2, argv + 2, data);
    if (dlc < 0) { fprintf(stderr, "give 0 to 8 data bytes in hex, like: 10 27 00\n"); return 2; }
    explain((uint32_t)id, data, dlc);
    return 0;
}

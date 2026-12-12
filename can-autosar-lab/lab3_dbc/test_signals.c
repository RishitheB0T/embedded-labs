/*
 * test_signals.c - Lab 3: prove that signals.c decodes and encodes exactly like
 * cantools, for Intel and Motorola, signed and unsigned, every bit length in lab.dbc.
 *
 *   make test_signals && ./build/test_signals
 *
 * Then it decodes two example frames by hand-written recipe, so you can
 * compare with `python3 -m cantools decode`.
 */
#include <stdio.h>
#include <string.h>

#include "signals.h"
#include "vectors.h"

int main(void) {
    int fails = 0, checks = 0;

    for (int v = 0; v < NUM_VECTORS; v++) {
        const vector_t *t = &VECTORS[v];
        uint8_t rebuilt[8] = {0};
        for (int k = 0; k < t->num_sigs; k++) {
            const signal_def_t *s = &SIGNALS[t->first_sig + k];
            int64_t got = sig_get_raw(t->data, s);
            checks++;
            if (got != t->raw[k]) {
                if (fails++ < 10)
                    printf("decode FAIL vector %d %s: got %lld, cantools says %lld\n", v, s->name,
                           (long long)got, (long long)t->raw[k]);
            }
            sig_set_raw(rebuilt, s, t->raw[k]);
        }
        checks++;
        if (memcmp(rebuilt, t->data, 8) != 0 && fails++ < 10) {
            printf("encode FAIL vector %d: got", v);
            for (int i = 0; i < 8; i++) printf(" %02X", rebuilt[i]);
            printf(", cantools says");
            for (int i = 0; i < 8; i++) printf(" %02X", t->data[i]);
            printf("\n");
        }
    }
    printf("%d checks against cantools, %d failures\n", checks, fails);

    /* Two worked examples you can redo by hand. */
    const uint8_t speed[8]  = { 0x10, 0x27, 0x00, 0x00, 0x00, 0x00, 0x03, 0x00 };
    const uint8_t engine[8] = { 0x1F, 0x40, 0x5A, 0x64, 0xFF, 0x80, 0x00, 0x00 };
    const signal_def_t vehicle_speed = { "VehicleSpeed", 0, 16, SIG_INTEL, 0, 0.01, 0 };
    printf("\nVEHICLE_SPEED 10 27 ... -> VehicleSpeed = %.2f km/h (raw 0x2710 = 10000, x 0.01)\n",
           sig_decode(speed, &vehicle_speed));
    for (int i = 0; i < NUM_SIGNALS; i++) {
        const signal_def_t *s = &SIGNALS[i];
        if (s->order != SIG_MOTOROLA) continue;   /* the ENGINE_DATA signals */
        printf("ENGINE_DATA 1F 40 5A 64 FF 80 -> %-15s = %8.2f  (raw %lld)\n", s->name,
               sig_decode(engine, s), (long long)sig_get_raw(engine, s));
    }
    return fails ? 1 : 0;
}

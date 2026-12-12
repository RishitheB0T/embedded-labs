/*
 * signals.c - Lab 3: the bit walking behind every DBC decoder. See signals.h.
 */
#include "signals.h"

#include <math.h>

/* Where is the i-th bit of the signal, counting from its LOWEST bit (i = 0)?
 * Returns the DBC bit position (byte * 8 + bit-in-byte). */
static int bit_position(const signal_def_t *s, int i) {
    if (s->order == SIG_INTEL)
        return s->start + i;                     /* simply walk upward */

    /* Motorola: the start bit is the HIGHEST bit. Walk from there down to the
     * lowest bit; when we fall off bit 0 of a byte, continue at bit 7 of the
     * next byte. The lowest bit is the last one reached, so count backwards. */
    int pos = s->start;
    for (int step = 0; step < s->length - 1 - i; step++)
        pos = (pos % 8 == 0) ? pos + 15 : pos - 1;   /* bit 0 of byte n -> bit 7 of byte n+1 */
    return pos;
}

int64_t sig_get_raw(const uint8_t data[8], const signal_def_t *s) {
    uint64_t raw = 0;
    for (int i = 0; i < s->length; i++) {
        int pos = bit_position(s, i);
        uint64_t bit = (data[pos / 8] >> (pos % 8)) & 1u;
        raw |= bit << i;
    }
    if (s->is_signed && s->length < 64 && (raw >> (s->length - 1)) & 1u)
        raw |= ~0ULL << s->length;                /* sign extension: copy the top bit upward */
    return (int64_t)raw;
}

void sig_set_raw(uint8_t data[8], const signal_def_t *s, int64_t raw) {
    for (int i = 0; i < s->length; i++) {
        int pos = bit_position(s, i);
        uint8_t mask = (uint8_t)(1u << (pos % 8));
        if (((uint64_t)raw >> i) & 1u) data[pos / 8] |= mask;
        else                           data[pos / 8] &= (uint8_t)~mask;
    }
}

double sig_decode(const uint8_t data[8], const signal_def_t *s) {
    return (double)sig_get_raw(data, s) * s->factor + s->offset;
}

void sig_encode(uint8_t data[8], const signal_def_t *s, double physical) {
    double r = round((physical - s->offset) / s->factor);
    double lo = s->is_signed ? -ldexp(1.0, s->length - 1) : 0.0;
    double hi = s->is_signed ? ldexp(1.0, s->length - 1) - 1.0 : ldexp(1.0, s->length) - 1.0;
    if (r < lo) r = lo;                           /* clamp instead of wrapping around */
    if (r > hi) r = hi;
    sig_set_raw(data, s, (int64_t)r);
}

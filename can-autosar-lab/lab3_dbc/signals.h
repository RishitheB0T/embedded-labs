/*
 * signals.h - Lab 3: read and write DBC signals inside the 8 data bytes, in C.
 *
 * Plain idea: a DBC line such as
 *     SG_ EngineSpeed : 7|16@0+ (0.25,0) [0|16383.75] "rpm"
 * is a recipe: "start at bit 7, take 16 bits, Motorola order, unsigned;
 * multiply the whole number you get by 0.25 and add 0". This file follows
 * any such recipe. Tools like cantools, CANoe or an AUTOSAR Com module do
 * exactly this, usually from generated code.
 *
 * The two byte orders, using the bit numbering every DBC tool uses
 * (bit 0 = lowest bit of byte 0, bit 7 = highest bit of byte 0, bit 8 = lowest bit of byte 1):
 *   Intel  (@1, little-endian): the start bit is the LOWEST bit of the value;
 *                               the value continues upward: bit 8, 9, 10 ...
 *   Motorola (@0, big-endian):  the start bit is the HIGHEST bit of the value;
 *                               it continues downward inside the byte, then jumps
 *                               to bit 7 of the NEXT byte ("sawtooth" order).
 *
 * Java analogy: ByteBuffer.order(ByteOrder.LITTLE_ENDIAN) vs BIG_ENDIAN, except a
 * signal can be any number of bits (1, 4, 12 ...), not just whole bytes.
 */
#ifndef SIGNALS_H
#define SIGNALS_H

#include <stdint.h>

#define SIG_MOTOROLA 0   /* "@0" in a DBC file */
#define SIG_INTEL    1   /* "@1" in a DBC file */

typedef struct {
    const char *name;
    uint8_t  start;      /* DBC start bit */
    uint8_t  length;     /* number of bits, 1..32 */
    uint8_t  order;      /* SIG_INTEL or SIG_MOTOROLA */
    uint8_t  is_signed;  /* '-' in the DBC = two's complement */
    double   factor;     /* physical = raw * factor + offset */
    double   offset;
} signal_def_t;

/* Raw integer value of the signal (sign-extended when is_signed). */
int64_t sig_get_raw(const uint8_t data[8], const signal_def_t *s);

/* Write a raw integer value into the signal's bits; other bits stay untouched. */
void    sig_set_raw(uint8_t data[8], const signal_def_t *s, int64_t raw);

/* Physical value, e.g. 2000.0 rpm. */
double  sig_decode(const uint8_t data[8], const signal_def_t *s);

/* Store a physical value: rounds to the nearest raw step, clamps to what fits in the bits. */
void    sig_encode(uint8_t data[8], const signal_def_t *s, double physical);

#endif

/*
 * max1111.h - driver for the MAX1111, a 4-channel, 8-bit ADC chip on SPI.
 *
 * ADC = Analog-to-Digital Converter: it measures a voltage (0 to 3.3 V here)
 * and answers with a number (0 to 255). Many car sensors output a voltage,
 * so an ADC is how the ECU "reads" them. QEMU can emulate this exact chip
 * (-device max1111), which makes it our simulated sensor front end.
 */
#ifndef MAX1111_H
#define MAX1111_H

#include <stdint.h>

/* Read one channel (0..3). Returns 0 and stores 0..255 in *counts on
 * success, or -1 if the reply has bits set that must be zero. */
int max1111_read(uint8_t channel, uint8_t *counts);

#endif /* MAX1111_H */

/*
 * max1111.c - read the MAX1111 ADC over SPI. Uses only the spi.h "interface",
 * so the same file runs on the chip (spi.c) and on the PC (host-test/).
 *
 * One reading = 3 bytes on the wire:
 *   byte 1  we send the CONTROL byte (which channel, which mode); reply = junk
 *   byte 2  we send 0; reply = result bits 7..2 in its low 6 bits
 *   byte 3  we send 0; reply = result bits 1..0 in its top 2 bits
 * Decoding (hi << 2) | (lo >> 6) and the "these bits must be zero" check are
 * the same as in the Linux kernel's driver for this chip (hwmon/max1111.c).
 */
#include "max1111.h"
#include "spi.h"

/* Control byte bits */
#define CTRL_START  0x80u   /* 1 = "this byte is a command"            */
#define CTRL_UNI    0x08u   /* unipolar: 0 V..Vref maps to 0..255       */
#define CTRL_SGL    0x04u   /* single-ended: measure against ground     */
#define CTRL_PD     0x03u   /* PD1 PD0 = 11: stay powered up            */

/* Channel-select bits (SEL2 = bit 6, SEL1 = bit 5) as QEMU's model of the
 * chip decodes them. On a real board, take them from the datasheet table. */
static const uint8_t channel_bits[4] = { 0x00u, 0x40u, 0x20u, 0x60u };

int max1111_read(uint8_t channel, uint8_t *counts)
{
    uint8_t control = CTRL_START | channel_bits[channel & 3u] |
                      CTRL_UNI | CTRL_SGL | CTRL_PD;

    spi_select();
    (void)spi_transfer(control);     /* byte 1: the command        */
    uint8_t hi = spi_transfer(0x00); /* byte 2: top 6 result bits  */
    uint8_t lo = spi_transfer(0x00); /* byte 3: low 2 result bits  */
    spi_deselect();

    if ((hi & 0xC0u) || (lo & 0x3Fu)) {
        return -1;                   /* impossible reply: wiring or chip problem */
    }
    *counts = (uint8_t)((hi << 2) | (lo >> 6));
    return 0;
}

/*
 * fake_spi.c - a pretend MAX1111 chip, written in C, for tests on the PC.
 *
 * It provides the same functions as the real driver (lab5-spi-sensor/spi.c),
 * so max1111.c links against it without any change. Instead of touching
 * hardware registers, it plays the chip's side of the SPI conversation.
 * That makes it a tiny "digital twin" of the chip: a model that behaves
 * like the real part, which is the everyday work of a simulation team.
 *
 * Java analogy: a hand-written fake that implements the same interface as
 * the real class (like a Mockito mock, but with real behaviour inside).
 */
#include "spi.h"
#include "fake_spi.h"

uint8_t fake_adc_input[4];
int     fake_corrupt_reply;
int     fake_transfers;
uint8_t fake_last_control;

static int     selected;
static int     cycle;
static uint8_t result;

void spi_init(void)
{
}

void spi_select(void)
{
    selected = 1;
}

void spi_deselect(void)
{
    selected = 0;
}

uint8_t spi_transfer(uint8_t out)
{
    fake_transfers++;
    if (!selected) {
        return 0xFF;                       /* nobody answers: the line floats high */
    }
    if (out & 0x80u) {                     /* START bit set: a control byte */
        fake_last_control = out;
        int channel = (((out >> 5) & 1) << 1) | ((out >> 6) & 1);  /* SEL1*2 + SEL2 */
        result = fake_adc_input[channel];
        cycle = 1;
        return 0x00;
    }
    switch (cycle++) {
    case 1:                                /* result bits 7..2 in the low 6 bits */
        return fake_corrupt_reply ? 0xFF : (uint8_t)(result >> 2);
    case 2:                                /* result bits 1..0 in the top 2 bits */
        return (uint8_t)((result & 0x03u) << 6);
    default:
        return 0x00;
    }
}

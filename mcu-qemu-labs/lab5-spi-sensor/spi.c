/*
 * spi.c - SPI driver for the SSI0 block of the LM3S6965 (ARM PL022 design).
 *
 * Plain idea: SPI is a conversation on 4 wires where the MCU is the boss.
 *   SCLK - clock: the boss ticks it, one tick per bit
 *   MOSI - "boss out": bits going to the sensor      (pin PA5)
 *   MISO - "boss in":  bits coming back from it      (pin PA4)
 *   CS   - chip select: pulled LOW to pick which chip listens (pin PA3)
 * Every tick moves one bit OUT and one bit IN at the same time, so sending
 * a byte always brings a byte back. Like two people swapping notes.
 */
#include "spi.h"
#include "lm3s6965.h"

#define PIN(n) (1u << (n))

void spi_init(void)
{
    /* 1. Clocks on: the SSI0 block, and GPIO ports A (SPI pins) and C. */
    SYSCTL_RCGC1 |= RCGC1_SSI0;
    SYSCTL_RCGC2 |= RCGC2_GPIOA | RCGC2_GPIOC;
    (void)SYSCTL_RCGC2;

    /* 2. Pins: PA2 = SCLK, PA4 = MISO, PA5 = MOSI are handed to the SSI block.
     *    PA3 = chip select, driven by us as a plain output (idle high). */
    GPIO_AFSEL(GPIOA_BASE) |= PIN(2) | PIN(4) | PIN(5);
    GPIO_DEN(GPIOA_BASE)   |= PIN(2) | PIN(3) | PIN(4) | PIN(5);
    GPIO_DIR(GPIOA_BASE)   |= PIN(3);
    GPIO_DATA(GPIOA_BASE)  |= PIN(3);

    /* 3. QEMU board detail: this board also has a small OLED screen on the
     *    same SPI wires, and QEMU keeps it always listening. Pin PC7 is the
     *    screen's "data/command" input: high = "these bytes are pixels", so
     *    it quietly ignores our sensor traffic instead of complaining. */
    GPIO_DIR(GPIOC_BASE)  |= PIN(7);
    GPIO_DEN(GPIOC_BASE)  |= PIN(7);
    GPIO_DATA(GPIOC_BASE) |= PIN(7);

    /* 4. Configure the SSI block while it is switched off.
     *    Bit rate = 12.5 MHz / (CPSR * (1 + SCR)) = 12.5 MHz / (10 * 2) = 625 kHz
     *    CR0: SCR=1 (bits 15:8), SPH=0 and SPO=0 ("SPI mode 0"),
     *         FRF=0 (Freescale SPI format), DSS=7 (8 bits per frame). */
    SSI0_CR1  = 0u;                      /* off, and "master" (we are the boss) */
    SSI0_CPSR = 10u;
    SSI0_CR0  = (1u << 8) | 0x7u;
    SSI0_CR1  = SSI_CR1_SSE;             /* switch on */
}

void spi_select(void)
{
    GPIO_DATA(GPIOA_BASE) &= ~PIN(3);    /* CS low: the sensor listens */
}

void spi_deselect(void)
{
    GPIO_DATA(GPIOA_BASE) |= PIN(3);     /* CS high: the sensor stops listening */
}

uint8_t spi_transfer(uint8_t out)
{
    while (!(SSI0_SR & SSI_SR_TNF)) {    /* wait for room in the transmit queue */
    }
    SSI0_DR = out;                       /* this starts the clock: 8 bits go out... */
    while (!(SSI0_SR & SSI_SR_RNE)) {    /* ...and 8 bits come back at the same time */
    }
    return (uint8_t)(SSI0_DR & 0xFFu);
}

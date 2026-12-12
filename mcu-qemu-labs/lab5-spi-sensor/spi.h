/*
 * spi.h - the SPI "port" the sensor driver talks through.
 *
 * Java analogy: this is an INTERFACE with two implementations.
 *   spi.c                    - the real one, on the chip's SSI0 registers
 *   ../host-test/fake_spi.c  - a fake one for tests on your PC
 * The linker picks which one is used, at build time ("link seam").
 */
#ifndef SPI_H
#define SPI_H

#include <stdint.h>

void    spi_init(void);
void    spi_select(void);              /* chip select low:  "you, listen"   */
void    spi_deselect(void);            /* chip select high: "done with you" */
uint8_t spi_transfer(uint8_t out);     /* send one byte AND receive one byte */

#endif /* SPI_H */

/*
 * fake_spi.h - knobs the tests use to control the pretend ADC chip.
 */
#ifndef FAKE_SPI_H
#define FAKE_SPI_H

#include <stdint.h>

extern uint8_t fake_adc_input[4];   /* the "voltage" on each channel, 0..255   */
extern int     fake_corrupt_reply;  /* 1 = answer with an impossible reply     */
extern int     fake_transfers;      /* how many bytes went over the "wire"     */
extern uint8_t fake_last_control;   /* the last control byte the driver sent   */

#endif /* FAKE_SPI_H */

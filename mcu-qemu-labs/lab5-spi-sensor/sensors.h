/*
 * sensors.h - turn raw ADC numbers into real units ("signal conditioning").
 *
 * Three made-up but realistic analog sensors sit on the ADC:
 *   ch0  speed sensor via a pulse-to-voltage converter: 0..3.3 V = 0..250 km/h
 *   ch1  accelerometer, 1.65 V = 0, each 1.65 V = 10 m/s2 either way
 *   ch2  slope sensor (inclinometer), 1.65 V = flat, each 1.65 V = 20 %
 *
 * Everything is integer maths in small units (0.01 km/h...), no float:
 * this chip has no floating-point unit, so float maths is slow software.
 * In AUTOSAR this layer is called the IoHwAb (I/O Hardware Abstraction).
 */
#ifndef SENSORS_H
#define SENSORS_H

#include <stdint.h>

int32_t adc_counts_to_mv(uint8_t counts);   /* 0..255 -> 0..3300 mV          */
int32_t speed_centi_kph(int32_t mv);        /* -> speed in 0.01 km/h units   */
int32_t accel_centi_mps2(int32_t mv);       /* -> acceleration in 0.01 m/s2  */
int32_t grade_deci_pct(int32_t mv);         /* -> road slope in 0.1 % units  */

#endif /* SENSORS_H */

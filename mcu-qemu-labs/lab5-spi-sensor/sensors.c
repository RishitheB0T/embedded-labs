/*
 * sensors.c - raw counts -> millivolts -> physical units.
 * Pure functions with no hardware access, so they are easy to unit-test.
 */
#include "sensors.h"

int32_t adc_counts_to_mv(uint8_t counts)
{
    return ((int32_t)counts * 3300 + 127) / 255;   /* +127 rounds to nearest */
}

int32_t speed_centi_kph(int32_t mv)
{
    return mv * 25000 / 3300;                      /* 3300 mV -> 250.00 km/h */
}

int32_t accel_centi_mps2(int32_t mv)
{
    return (mv - 1650) * 1000 / 1650;              /* +-1650 mV -> +-10.00 m/s2 */
}

int32_t grade_deci_pct(int32_t mv)
{
    return (mv - 1650) * 200 / 1650;               /* +-1650 mV -> +-20.0 % */
}

/*
 * test_sensor_driver.c - unit tests for the Lab 5 sensor code, run on the PC.
 *
 * The same max1111.c and sensors.c that run on the chip are compiled here
 * with the normal PC compiler and linked against fake_spi.c. No QEMU, no
 * board: this is software-in-the-loop (SIL) testing in its smallest form.
 *
 *   make host-test
 */
#include <stdio.h>
#include "max1111.h"
#include "sensors.h"
#include "fake_spi.h"

static int failures;

/* Like JUnit's assertTrue, but it also prints the condition it checked. */
#define CHECK(cond)                                                     \
    do {                                                                \
        if (cond) {                                                     \
            printf("  ok    %s\n", #cond);                              \
        } else {                                                        \
            printf("  FAIL  %s   (line %d)\n", #cond, __LINE__);        \
            failures++;                                                 \
        }                                                               \
    } while (0)

int main(void)
{
    uint8_t v = 0;
    printf("Lab 5 sensor driver, tested on the PC against a fake MAX1111\n");

    printf("1. each channel returns that channel's input\n");
    fake_adc_input[0] = 0x5C;
    fake_adc_input[1] = 0x8A;
    fake_adc_input[2] = 0x86;
    fake_adc_input[3] = 0xFF;
    CHECK(max1111_read(0, &v) == 0 && v == 0x5C);
    CHECK(max1111_read(1, &v) == 0 && v == 0x8A);
    CHECK(max1111_read(2, &v) == 0 && v == 0x86);
    CHECK(max1111_read(3, &v) == 0 && v == 0xFF);

    printf("2. the driver speaks the protocol: 3 bytes, the right control byte\n");
    fake_transfers = 0;
    (void)max1111_read(0, &v);
    CHECK(fake_transfers == 3);
    CHECK(fake_last_control == 0x8F);   /* START | UNI | SGL | PD1 | PD0, channel 0 */

    printf("3. every possible value (0..255) survives the trip\n");
    int all_ok = 1;
    for (int x = 0; x <= 255; x++) {
        fake_adc_input[0] = (uint8_t)x;
        if (max1111_read(0, &v) != 0 || v != x) {
            all_ok = 0;
        }
    }
    CHECK(all_ok);

    printf("4. an impossible reply is reported, not silently used\n");
    fake_corrupt_reply = 1;
    CHECK(max1111_read(0, &v) == -1);
    fake_corrupt_reply = 0;

    printf("5. unit conversion at the ends of each range\n");
    CHECK(adc_counts_to_mv(0) == 0);
    CHECK(adc_counts_to_mv(255) == 3300);
    CHECK(speed_centi_kph(0) == 0);
    CHECK(speed_centi_kph(3300) == 25000);      /* 250.00 km/h */
    CHECK(accel_centi_mps2(1650) == 0);         /* mid-rail = no acceleration */
    CHECK(accel_centi_mps2(0) == -1000);        /* -10.00 m/s2 */
    CHECK(grade_deci_pct(3300) == 200);         /* +20.0 %     */

    printf("6. the full chain gives the same number the QEMU run prints\n");
    CHECK(speed_centi_kph(adc_counts_to_mv(0x5C)) == 9022);   /* 90.22 km/h */

    printf(failures ? "\n%d CHECK(S) FAILED\n" : "\nALL CHECKS PASSED\n", failures);
    return failures ? 1 : 0;
}

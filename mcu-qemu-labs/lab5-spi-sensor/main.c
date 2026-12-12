/*
 * Lab 5 - a tiny "sensor ECU": read sensors over SPI, convert to real
 * units, pack them into a CAN frame, every 100 ms.
 *
 * The chain, bottom to top:
 *   simulated sensor voltages (QEMU: -device max1111,input0=...)
 *     -> ADC chip on SPI          max1111.c  (uses spi.c)
 *     -> real units               sensors.c
 *     -> CAN frame VEHICLE_SPEED  encode_vehicle_speed() from
 *                                 virtual-ecu/common/can_messages.h, the SAME
 *                                 code the vECU's plant model uses on Linux.
 *
 * The frame is printed as "CAN 100#<hex bytes>" so tools/uart_to_vecu_bus.py
 * can put it on the virtual-ecu virtual CAN bus, where build/canmon decodes it.
 * (A real ECU would hand it to its CAN controller instead.)
 */
#include "lm3s6965.h"
#include "uart.h"
#include "tick.h"
#include "spi.h"
#include "max1111.h"
#include "sensors.h"
#include "can_messages.h"        /* from virtual-ecu/common (see Makefile VECU_DIR) */

#define LED_MASK (1u << 0)

static uint8_t s_counter;        /* 0..15, lets receivers spot stale frames */

static void led_init(void)
{
    SYSCTL_RCGC2 |= RCGC2_GPIOF;
    (void)SYSCTL_RCGC2;
    GPIO_DIR(GPIOF_BASE) |= LED_MASK;
    GPIO_DEN(GPIOF_BASE) |= LED_MASK;
}

static void print_frame(const can_frame_t *f)
{
    uart_puts("CAN ");
    uart_put_hex(f->id, 3);
    uart_putc('#');
    for (int i = 0; i < f->dlc; i++) {
        uart_put_hex(f->data[i], 2);
    }
    uart_puts("\n");
}

static void task_100ms(uint32_t now)
{
    uint8_t raw[3];
    for (uint8_t ch = 0; ch < 3u; ch++) {
        if (max1111_read(ch, &raw[ch]) != 0) {
            uart_puts("ADC read error on channel ");
            uart_put_dec(ch);
            uart_puts("\n");
            return;                    /* a real ECU would set a fault flag (DTC) */
        }
    }

    int32_t speed = speed_centi_kph(adc_counts_to_mv(raw[0]));   /* 0.01 km/h */
    int32_t accel = accel_centi_mps2(adc_counts_to_mv(raw[1]));  /* 0.01 m/s2 */
    int32_t grade = grade_deci_pct(adc_counts_to_mv(raw[2]));    /* 0.1 %     */

    /* Hand over to virtual-ecu's message code. It works in double, which this
     * chip does in software: see the map file in Lab 6 for the cost. */
    msg_vehicle_speed_t msg = {
        .speed_kph  = speed / 100.0,
        .accel_mps2 = accel / 100.0,
        .grade_pct  = grade / 10.0,
        .counter    = s_counter,
    };
    s_counter = (uint8_t)((s_counter + 1u) & 0x0Fu);

    can_frame_t frame;
    encode_vehicle_speed(&msg, &frame);

    uart_puts("[t=");
    uart_put_dec((int32_t)now);
    uart_puts(" ms] ADC 0x");
    uart_put_hex(raw[0], 2);
    uart_puts(" 0x");
    uart_put_hex(raw[1], 2);
    uart_puts(" 0x");
    uart_put_hex(raw[2], 2);
    uart_puts(" -> speed ");
    uart_put_fixed(speed, 2);
    uart_puts(" km/h, accel ");
    uart_put_fixed(accel, 2);
    uart_puts(" m/s2, grade ");
    uart_put_fixed(grade, 1);
    uart_puts(" %\n");
    print_frame(&frame);

    GPIO_DATA(GPIOF_BASE) ^= LED_MASK;   /* heartbeat */
}

int main(void)
{
    uart_init();
    led_init();
    spi_init();
    tick_init_1ms();
    uart_puts("\nLab 5: sensor ECU. Reading the MAX1111 ADC over SPI every 100 ms\n");

    uint32_t next_100ms = 100u;
    while (1) {
        uint32_t now = g_ms;
        if ((int32_t)(now - next_100ms) >= 0) {
            next_100ms += 100u;
            task_100ms(now);
        }
        __asm volatile ("wfi");
    }
}

/*
 * pil_main.c - processor-in-the-loop (PIL) test harness for the Cortex-M3 (QEMU lm3s6965evb).
 *
 * Plain idea: the same generated controller code that passed on your PC now
 * runs on the target processor. This program feeds it the test vectors that
 * Lab 6 wrote into vectors.h and prints every output over the serial port.
 * Lab 6 reads those lines and compares them with the PC results: they must
 * match bit for bit.
 *
 * It also times both controllers with SysTick. Run QEMU with -icount shift=0
 * and one instruction takes one nanosecond of QEMU time, so the count gives
 * instructions executed (not real CPU cycles: QEMU does not model the
 * pipeline or flash wait states).
 *
 * Built and run by lab6_discretize.py, with the MCU labs' startup code,
 * linker script and UART driver (../mcu-qemu-labs/common).
 */
#include <stdint.h>

#include "lm3s6965.h"
#include "speed_pi.h"
#include "speed_pi_q16.h"
#include "uart.h"
#include "vectors.h"

static uint32_t float_bits(real32_T f)
{
    union { real32_T f; uint32_t u; } x;   /* read the 32 bits of a float as an integer */
    x.f = f;
    return x.u;
}

static real32_T out_f[N_VECTORS];
static q16_T out_q[N_VECTORS];

int main(void)
{
    uart_init();
    uart_puts("PIL start\n");

    /* SysTick as a stopwatch: count down from 2^24 - 1 on the CPU clock, no interrupt. */
    SYSTICK_LOAD = 0xFFFFFFu;
    SYSTICK_VAL = 0u;
    SYSTICK_CTRL = SYSTICK_CLKSOURCE | SYSTICK_ENABLE;

    SpeedPi_DW dw;
    SpeedPi_init(&dw, 0.0f);
    uint32_t t0 = SYSTICK_VAL;
    for (uint32_t i = 0; i < N_VECTORS; i++) {
        SpeedPi_U u = { vec_set_kph[i], vec_speed_kph[i] };
        SpeedPi_Y y;
        SpeedPi_step(&SpeedPi_P_default, &dw, &u, &y);
        out_f[i] = y.effort_pct;
    }
    uint32_t t1 = SYSTICK_VAL;

    SpeedPiQ_DW dq;
    SpeedPiQ_init(&dq, 0);
    uint32_t t2 = SYSTICK_VAL;
    for (uint32_t i = 0; i < N_VECTORS; i++) {
        out_q[i] = SpeedPiQ_step(&SpeedPiQ_P_default, &dq, vecq_set_kph[i], vecq_speed_kph[i]);
    }
    uint32_t t3 = SYSTICK_VAL;

    for (uint32_t i = 0; i < N_VECTORS; i++) {
        uart_put_hex(float_bits(out_f[i]), 8);
        uart_putc(' ');
        uart_put_hex((uint32_t)out_q[i], 8);
        uart_putc('\n');
    }
    /* SysTick counts DOWN, so elapsed ticks = start - end */
    uart_puts("ticks float ");
    uart_put_dec((int32_t)((t0 - t1) & 0xFFFFFFu));
    uart_puts(" fixed ");
    uart_put_dec((int32_t)((t2 - t3) & 0xFFFFFFu));
    uart_puts("\nPIL done\n");
    for (;;) {
    }
}

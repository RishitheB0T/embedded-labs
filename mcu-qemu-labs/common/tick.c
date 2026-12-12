/*
 * tick.c - the 1 ms SysTick clock from Lab 4, moved here so Lab 5 can reuse it.
 */
#include "tick.h"
#include "lm3s6965.h"

volatile uint32_t g_ms;

void SysTick_Handler(void)
{
    g_ms++;
}

void tick_init_1ms(void)
{
    SYSTICK_LOAD = SYSTEM_CLOCK_HZ / 1000u - 1u;   /* 12 500 CPU cycles = 1 ms */
    SYSTICK_VAL  = 0u;
    SYSTICK_CTRL = SYSTICK_CLKSOURCE | SYSTICK_TICKINT | SYSTICK_ENABLE;
}

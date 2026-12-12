/*
 * tick.h - a millisecond clock driven by the SysTick interrupt (see Lab 4).
 */
#ifndef TICK_H
#define TICK_H

#include <stdint.h>

extern volatile uint32_t g_ms;   /* milliseconds since tick_init_1ms() */

void tick_init_1ms(void);

#endif /* TICK_H */

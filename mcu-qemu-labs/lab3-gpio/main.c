/*
 * Lab 3 - GPIO: switch a pin on and off ("blink the LED").
 *
 * The board's status LED sits on port F, pin 0 (written "PF0").
 * Three bit tricks do all the work (Java has the same operators):
 *     x |=  mask   -> turn ON   the bits in mask   (OR)
 *     x &= ~mask   -> turn OFF  the bits in mask   (AND with NOT)
 *     x ^=  mask   -> FLIP      the bits in mask   (XOR)
 *     x &   mask   -> TEST      is the bit on?
 * Memory hook: "OR sets, AND-NOT clears, XOR flips, AND tests".
 */
#include "lm3s6965.h"
#include "uart.h"

#define LED_PIN   0u
#define LED_MASK  (1u << LED_PIN)          /* 0b0000_0001 */

/* A rough busy-wait. "volatile" stops the compiler deleting the empty loop.
 * Its length depends on CPU speed and compiler flags: Lab 4 replaces it
 * with a real hardware timer. */
static void delay(volatile uint32_t count)
{
    while (count > 0u) {
        count--;
    }
}

static void led_init(void)
{
    SYSCTL_RCGC2 |= RCGC2_GPIOF;           /* 1. clock on for port F           */
    (void)SYSCTL_RCGC2;
    GPIO_DIR(GPIOF_BASE) |= LED_MASK;      /* 2. pin 0 is an OUTPUT  (OR sets) */
    GPIO_DEN(GPIOF_BASE) |= LED_MASK;      /* 3. digital function on           */
    GPIO_DATA(GPIOF_BASE) &= ~LED_MASK;    /* 4. start with LED off (AND-NOT)  */
}

int main(void)
{
    uart_init();
    led_init();
    uart_puts("\nLab 3: blinking the LED on PF0 six times\n");

    for (int i = 1; i <= 6; i++) {
        GPIO_DATA(GPIOF_BASE) ^= LED_MASK;                 /* flip (XOR) */
        uint32_t pins = GPIO_DATA(GPIOF_BASE);             /* read back  */

        uart_puts("blink ");
        uart_put_dec(i);
        uart_puts(": port F data = 0x");
        uart_put_hex(pins, 2);
        uart_puts((pins & LED_MASK) ? "  LED ON\n" : "  LED off\n");   /* test (AND) */
        delay(2000000u);
    }

    uart_puts("done\n");
    while (1) {
    }
}

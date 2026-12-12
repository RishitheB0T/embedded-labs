/*
 * Lab 4 - interrupts: a 1 ms timer tick, a keyboard interrupt, and a tiny
 * cyclic scheduler (the same idea as virtual-ecu/ecu/os/scheduler.c and an
 * AUTOSAR OS with 10 ms / 100 ms tasks).
 *
 * Plain idea: instead of the CPU constantly checking "is it time yet?",
 * hardware taps the CPU on the shoulder. The CPU pauses main() between two
 * instructions, runs a short function (an interrupt handler, "ISR"),
 * then carries on exactly where it stopped.
 *
 *   SysTick_Handler - the core's built-in timer fires every 1 ms
 *   UART0_Handler   - fires when a byte arrives on the serial port
 *
 * Neither function is called by our code: the CPU finds them through the
 * vector table in common/startup.c (entries 15 and IRQ 5).
 *
 * Keys you can press while it runs: f = blink faster, s = slower, n = normal.
 */
#include "lm3s6965.h"
#include "uart.h"

#define LED_MASK (1u << 0)

/* Shared between interrupt handlers and main(), so they MUST be volatile:
 * main() must re-read them from memory every time, because they change
 * "behind its back". (Java's volatile has the same spirit.) */
volatile uint32_t g_ms;          /* milliseconds since boot, counted by SysTick */
volatile uint32_t g_key_count;   /* how many keys arrived                       */
volatile char     g_last_key;    /* the most recent key                         */

/* ---------------- interrupt handlers: keep them SHORT ---------------- */

void SysTick_Handler(void)
{
    g_ms++;
}

void UART0_Handler(void)
{
    while (!(UART0_FR & UART_FR_RXFE)) {     /* read every byte that arrived */
        g_last_key = (char)(UART0_DR & 0xFFu);
        g_key_count++;
    }
    UART0_ICR = UART_INT_RX | UART_INT_RT;   /* tell the UART "handled" */
}

/* ---------------- set-up ---------------- */

static void systick_init_1ms(void)
{
    SYSTICK_LOAD = SYSTEM_CLOCK_HZ / 1000u - 1u;   /* 12 500 CPU cycles = 1 ms */
    SYSTICK_VAL  = 0u;                             /* start counting from 0    */
    SYSTICK_CTRL = SYSTICK_CLKSOURCE | SYSTICK_TICKINT | SYSTICK_ENABLE;
}

static void uart_rx_interrupt_init(void)
{
    UART0_IM  |= UART_INT_RX | UART_INT_RT;  /* 1. the UART may raise its hand     */
    NVIC_ISER0 = 1u << IRQ_UART0;            /* 2. the NVIC lets IRQ 5 reach the CPU */
}

static void led_init(void)
{
    SYSCTL_RCGC2 |= RCGC2_GPIOF;
    (void)SYSCTL_RCGC2;
    GPIO_DIR(GPIOF_BASE) |= LED_MASK;
    GPIO_DEN(GPIOF_BASE) |= LED_MASK;
}

/* ---------------- the "application": cyclic tasks ---------------- */

static uint32_t blink_period_ms = 500u;
static uint32_t task10_runs;

static void task_10ms(void)
{
    /* In a real ECU this is where sensors are read and the controller runs. */
    task10_runs++;
}

static void task_blink(uint32_t now)
{
    GPIO_DATA(GPIOF_BASE) ^= LED_MASK;
    uart_puts("[t=");
    uart_put_dec((int32_t)now);
    uart_puts(" ms] LED ");
    uart_puts((GPIO_DATA(GPIOF_BASE) & LED_MASK) ? "ON " : "off");
    uart_puts("  (10 ms task has run ");
    uart_put_dec((int32_t)task10_runs);
    uart_puts(" times)\n");
}

static void handle_key(char k)
{
    switch (k) {
    case 'f': blink_period_ms = 100u;  break;
    case 's': blink_period_ms = 1000u; break;
    case 'n': blink_period_ms = 500u;  break;
    default:  break;
    }
    uart_puts("key '");
    uart_putc(k);
    uart_puts("' -> blink period ");
    uart_put_dec((int32_t)blink_period_ms);
    uart_puts(" ms\n");
}

int main(void)
{
    uart_init();
    led_init();
    systick_init_1ms();
    uart_rx_interrupt_init();
    uart_puts("\nLab 4: SysTick every 1 ms, 10 ms task, LED task. Keys: f / s / n\n");

    uint32_t next_10ms  = 10u;
    uint32_t next_blink = blink_period_ms;
    uint32_t keys_seen  = 0u;

    while (1) {
        uint32_t now = g_ms;                  /* one snapshot of the shared clock */

        /* "(int32_t)(now - next) >= 0" means "now has reached next", and it
         * stays correct even when the counter wraps around after 49 days. */
        if ((int32_t)(now - next_10ms) >= 0) {
            next_10ms += 10u;
            task_10ms();
        }
        if ((int32_t)(now - next_blink) >= 0) {
            next_blink += blink_period_ms;
            task_blink(now);
        }
        if (g_key_count != keys_seen) {
            keys_seen = g_key_count;
            handle_key(g_last_key);
        }

        __asm volatile ("wfi");   /* sleep until the next interrupt: saves power */
    }
}

/*
 * Lab 6 - what the compiler really made. Built with -O2 (see Makefile).
 *
 * Two functions write 'A', 'B', 'C' to the UART data register. The only
 * difference: one forgot "volatile". At -O2 the compiler thinks "three writes
 * to the same variable? only the last one matters" and deletes two of them.
 * For RAM that would be fine. For a hardware register it is a bug.
 *
 * Read build/lab6.lst to see it: one store instruction instead of three.
 */
#include "lm3s6965.h"
#include "uart.h"

/* BUG ON PURPOSE: the same register address, but without volatile. */
#define UART0_DR_NO_VOLATILE (*(uint32_t *)0x4000C000u)

/* "noipa" keeps each demo a separate function, easy to find in the listing
 * (otherwise -O2 would paste them into main). */
#define DEMO __attribute__((noipa))

DEMO void send_abc_no_volatile(void)
{
    UART0_DR_NO_VOLATILE = 'A';
    UART0_DR_NO_VOLATILE = 'B';
    UART0_DR_NO_VOLATILE = 'C';
}

DEMO void send_abc_volatile(void)
{
    UART0_DR = 'A';
    UART0_DR = 'B';
    UART0_DR = 'C';
}

/* An empty counting loop without volatile: the compiler sees it does
 * nothing useful and removes it completely. (Lab 3's delay uses volatile.) */
DEMO void delay_no_volatile(uint32_t n)
{
    while (n > 0u) {
        n--;
    }
}

int main(void)
{
    uart_init();
    uart_puts("\nwithout volatile: ");
    send_abc_no_volatile();
    uart_puts("\nwith volatile:    ");
    send_abc_volatile();
    uart_puts("\n");
    delay_no_volatile(1000000u);
    uart_puts("done\n");
    while (1) {
    }
}

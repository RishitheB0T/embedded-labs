/*
 * Lab 2 - talk to the outside world through the serial port (UART).
 *
 * The UART driver is in common/uart.c. This file just uses it, then echoes
 * whatever you type back in UPPERCASE, to show receiving as well.
 */
#include "uart.h"

uint32_t boot_magic = 0xC0FFEEu;

int main(void)
{
    uart_init();

    uart_puts("\nHello from bare metal! No OS, no JVM: just our code and the chip.\n");
    uart_puts("boot_magic = 0x");
    uart_put_hex(boot_magic, 8);
    uart_puts("\n");
    uart_puts("-42 in decimal = ");
    uart_put_dec(-42);
    uart_puts(", 12345 with 2 decimals = ");
    uart_put_fixed(12345, 2);
    uart_puts("\n");
    uart_puts("Type letters: I echo them in UPPERCASE. (Quit QEMU: Ctrl-A, then X)\n");

    while (1) {
        int c = uart_getc_nowait();        /* -1 means "nothing arrived yet" */
        if (c < 0) {
            continue;                      /* keep polling */
        }
        if (c >= 'a' && c <= 'z') {
            c = c - 'a' + 'A';
        }
        if (c == '\r') {
            uart_puts("\n");
        } else {
            uart_putc((char)c);
        }
    }
}

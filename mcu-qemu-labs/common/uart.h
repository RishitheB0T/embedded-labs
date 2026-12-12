/*
 * uart.h - print text through the serial port (UART0). Built in Lab 2.
 *
 * There is no printf on bare metal unless you add a C library (newlib),
 * which costs several KB of flash. These few helpers are enough.
 */
#ifndef UART_H
#define UART_H

#include <stdint.h>

void uart_init(void);                       /* 115200 baud, 8 data bits, no parity, 1 stop bit */
void uart_putc(char c);                     /* send one character                    */
void uart_puts(const char *s);              /* send a string                         */
void uart_put_dec(int32_t v);               /* send a number in decimal, e.g. -42    */
void uart_put_hex(uint32_t v, int digits);  /* send a number in hex, e.g. 0C0FFEE    */
void uart_put_fixed(int32_t v, int decimals); /* 12345, 2 -> "123.45"               */
int  uart_getc_nowait(void);                /* a received char, or -1 if none        */

#endif /* UART_H */

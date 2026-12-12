/*
 * uart.c - a tiny serial-port driver for UART0, written straight on the
 * registers. Explained step by step in Lab 2.
 */
#include "uart.h"
#include "lm3s6965.h"

void uart_init(void)
{
    /* 1. Switch on the clock of the blocks we need. A block without a clock
     *    is "unplugged": touching its registers on real hardware faults. */
    SYSCTL_RCGC1 |= RCGC1_UART0;
    SYSCTL_RCGC2 |= RCGC2_GPIOA;
    (void)SYSCTL_RCGC2;               /* a dummy read = a few cycles' wait for the clock */

    /* 2. Hand pins PA0 (receive) and PA1 (transmit) to the UART. */
    GPIO_AFSEL(GPIOA_BASE) |= (1u << 0) | (1u << 1);
    GPIO_DEN(GPIOA_BASE)   |= (1u << 0) | (1u << 1);

    /* 3. Configure while switched off. Baud-rate divisor for 115200 baud:
     *    12 500 000 / (16 * 115200) = 6.78  ->  6 + 50/64 */
    UART0_CTL  = 0;
    UART0_IBRD = 6;
    UART0_FBRD = 50;
    UART0_LCRH = UART_LCRH_WLEN_8 | UART_LCRH_FEN;  /* 8 bits, no parity, 1 stop, FIFOs on */

    /* 4. Switch on: the whole UART, its transmitter and its receiver. */
    UART0_CTL = UART_CTL_UARTEN | UART_CTL_TXE | UART_CTL_RXE;
}

void uart_putc(char c)
{
    while (UART0_FR & UART_FR_TXFF) {
        /* transmit queue full: wait (this loop is called "polling") */
    }
    UART0_DR = (uint32_t)(uint8_t)c;
}

void uart_puts(const char *s)
{
    while (*s) {
        if (*s == '\n') {
            uart_putc('\r');   /* terminals want "\r\n" for a new line */
        }
        uart_putc(*s++);
    }
}

void uart_put_dec(int32_t v)
{
    char buf[12];
    int i = 0;
    uint32_t u = (v < 0) ? (uint32_t)0 - (uint32_t)v : (uint32_t)v;

    do {                       /* digits come out backwards: 123 -> '3','2','1' */
        buf[i++] = (char)('0' + u % 10u);
        u /= 10u;
    } while (u != 0u);
    if (v < 0) {
        buf[i++] = '-';
    }
    while (i > 0) {
        uart_putc(buf[--i]);
    }
}

void uart_put_hex(uint32_t v, int digits)
{
    for (int shift = (digits - 1) * 4; shift >= 0; shift -= 4) {
        uart_putc("0123456789ABCDEF"[(v >> shift) & 0xFu]);
    }
}

void uart_put_fixed(int32_t v, int decimals)
{
    int32_t scale = 1;
    for (int i = 0; i < decimals; i++) {
        scale *= 10;
    }
    if (v < 0) {
        uart_putc('-');
        v = -v;
    }
    uart_put_dec(v / scale);
    if (decimals > 0) {
        int32_t frac = v % scale;
        uart_putc('.');
        for (int32_t d = scale / 10; d > 0; d /= 10) {   /* keep leading zeros: 5 -> "05" */
            uart_putc((char)('0' + (frac / d) % 10));
        }
    }
}

int uart_getc_nowait(void)
{
    if (UART0_FR & UART_FR_RXFE) {
        return -1;                       /* receive queue empty */
    }
    return (int)(UART0_DR & 0xFFu);
}

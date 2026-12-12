/*
 * lm3s6965.h - names for the hardware registers these labs use.
 *
 * The chip: TI Stellaris LM3S6965, an ARM Cortex-M3 microcontroller.
 * QEMU emulates its evaluation board as the machine "lm3s6965evb".
 *
 * Plain idea: the chip's helpers (serial port, pins, timer, SPI) are
 * controlled through special memory addresses called REGISTERS. Writing to
 * address 0x4000C000 sends a character out of the serial port. No RAM lives
 * there: the address is wired straight to the hardware.
 *
 * REG(addr) turns an address into something you read and write like a
 * normal variable:
 *     REG(0x4000C000) = 'A';     // sends 'A' out of UART0
 * "volatile" tells the compiler: every read and write here matters, never
 * skip or merge them. Lab 6 shows what breaks without it.
 *
 * Real projects get this header from the chip vendor (thousands of lines,
 * often generated from an SVD file). We write the few we need by hand.
 * Addresses come from the LM3S6965 datasheet (TI document SPMS001).
 */
#ifndef LM3S6965_H
#define LM3S6965_H

#include <stdint.h>

#define REG(addr) (*(volatile uint32_t *)(addr))

/* QEMU's model of this chip runs at 12.5 MHz after reset.
 * (The real board runs from its 8 MHz crystal until you set up the PLL.) */
#define SYSTEM_CLOCK_HZ 12500000u

/* ---- System control: switch each block's clock on (datasheet ch. 6) ---- */
#define SYSCTL_RCGC1   REG(0x400FE104u)  /* Run-mode Clock Gating Control 1 */
#define SYSCTL_RCGC2   REG(0x400FE108u)  /* Run-mode Clock Gating Control 2 */
#define RCGC1_UART0    (1u << 0)
#define RCGC1_SSI0     (1u << 4)
#define RCGC2_GPIOA    (1u << 0)
#define RCGC2_GPIOC    (1u << 2)
#define RCGC2_GPIOF    (1u << 5)

/* ---- GPIO ports: general-purpose pins (ARM PL061 design, ch. 8) -------- */
#define GPIOA_BASE     0x40004000u
#define GPIOC_BASE     0x40006000u
#define GPIOF_BASE     0x40025000u
#define GPIO_DATA(b)   REG((b) + 0x3FCu) /* pin levels: bit n = pin n (all 8 pins) */
#define GPIO_DIR(b)    REG((b) + 0x400u) /* direction: 1 = output, 0 = input      */
#define GPIO_AFSEL(b)  REG((b) + 0x420u) /* 1 = pin is driven by a peripheral      */
#define GPIO_DEN(b)    REG((b) + 0x51Cu) /* 1 = digital function switched on       */

/* ---- UART0: the serial port (ARM PL011 design, ch. 12) ------------------ */
#define UART0_BASE     0x4000C000u
#define UART0_DR       REG(UART0_BASE + 0x000u) /* data: write = send, read = receive */
#define UART0_FR       REG(UART0_BASE + 0x018u) /* flags (status)                     */
#define UART0_IBRD     REG(UART0_BASE + 0x024u) /* baud-rate divisor, whole part      */
#define UART0_FBRD     REG(UART0_BASE + 0x028u) /* baud-rate divisor, fraction (/64)  */
#define UART0_LCRH     REG(UART0_BASE + 0x02Cu) /* line control: 8N1, FIFOs           */
#define UART0_CTL      REG(UART0_BASE + 0x030u) /* control: enable TX / RX            */
#define UART0_IM       REG(UART0_BASE + 0x038u) /* interrupt mask: which events fire  */
#define UART0_ICR      REG(UART0_BASE + 0x044u) /* interrupt clear                    */
#define UART_FR_RXFE   (1u << 4)   /* receive FIFO empty: nothing to read      */
#define UART_FR_TXFF   (1u << 5)   /* transmit FIFO full: wait before writing  */
#define UART_LCRH_FEN  (1u << 4)   /* FIFOs on                                 */
#define UART_LCRH_WLEN_8 (3u << 5) /* 8 data bits                              */
#define UART_CTL_UARTEN (1u << 0)
#define UART_CTL_TXE   (1u << 8)
#define UART_CTL_RXE   (1u << 9)
#define UART_INT_RX    (1u << 4)   /* "a byte arrived" interrupt               */
#define UART_INT_RT    (1u << 6)   /* "bytes waiting, line went quiet"         */

/* ---- SSI0: the SPI controller (ARM PL022 design, ch. 13) ---------------- */
#define SSI0_BASE      0x40008000u
#define SSI0_CR0       REG(SSI0_BASE + 0x000u) /* frame format, bits per frame   */
#define SSI0_CR1       REG(SSI0_BASE + 0x004u) /* enable, master/slave           */
#define SSI0_DR        REG(SSI0_BASE + 0x008u) /* data: write = send, read = got */
#define SSI0_SR        REG(SSI0_BASE + 0x00Cu) /* status                         */
#define SSI0_CPSR      REG(SSI0_BASE + 0x010u) /* clock prescaler                */
#define SSI_CR1_SSE    (1u << 1)   /* SSI enable                               */
#define SSI_SR_TNF     (1u << 1)   /* transmit FIFO not full                   */
#define SSI_SR_RNE     (1u << 2)   /* receive FIFO not empty                   */

/* ---- Inside the Cortex-M3 core itself (same on every Cortex-M3 chip) ---- */
#define SYSTICK_CTRL   REG(0xE000E010u) /* SysTick control and status */
#define SYSTICK_LOAD   REG(0xE000E014u) /* value to restart from      */
#define SYSTICK_VAL    REG(0xE000E018u) /* current count              */
#define SYSTICK_ENABLE    (1u << 0)
#define SYSTICK_TICKINT   (1u << 1)     /* fire an interrupt at zero  */
#define SYSTICK_CLKSOURCE (1u << 2)     /* count CPU clock cycles     */

#define NVIC_ISER0     REG(0xE000E100u) /* NVIC: set-enable for IRQ 0..31 */
#define IRQ_UART0      5u               /* UART0's line number on the NVIC */

#endif /* LM3S6965_H */

/*
 * startup.c - everything that happens between power-on and main().
 *
 * Plain idea: on a PC, the operating system loads your program, sets up its
 * memory and then calls main(). In Java the JVM does even more (loads
 * classes, runs static initialisers). On a bare microcontroller there is
 * nobody to do that, so this file does it:
 *
 *   1. The VECTOR TABLE at address 0: a list the CPU reads by itself.
 *      Entry 0 = where the stack starts, entry 1 = the first function to run
 *      (Reset_Handler), the rest = which function to run for each interrupt.
 *   2. Reset_Handler: copy start values of globals into RAM (.data),
 *      zero the other globals (.bss), then call main().
 *
 * Memory hook for the power-on story: "Vector, Reset, Copy, Clear, main".
 */
#include <stdint.h>

/* These symbols are not variables: they are addresses made up by the linker
 * script (linker.ld). Only their ADDRESS (&_sdata) means anything. */
extern uint32_t _estack, _sidata, _sdata, _edata, _sbss, _ebss;

int main(void);

void Reset_Handler(void);
void Default_Handler(void);

/* "weak alias": if a lab defines its own SysTick_Handler, that one wins.
 * Otherwise the name quietly points at Default_Handler. */
#define WEAK_DEFAULT __attribute__((weak, alias("Default_Handler")))
void NMI_Handler(void)        WEAK_DEFAULT;
void HardFault_Handler(void)  WEAK_DEFAULT;
void MemManage_Handler(void)  WEAK_DEFAULT;
void BusFault_Handler(void)   WEAK_DEFAULT;
void UsageFault_Handler(void) WEAK_DEFAULT;
void SVC_Handler(void)        WEAK_DEFAULT;
void DebugMon_Handler(void)   WEAK_DEFAULT;
void PendSV_Handler(void)     WEAK_DEFAULT;
void SysTick_Handler(void)    WEAK_DEFAULT;
void UART0_Handler(void)      WEAK_DEFAULT;
void SSI0_Handler(void)       WEAK_DEFAULT;
void Timer0A_Handler(void)    WEAK_DEFAULT;

/* The vector table. section(".isr_vector") + the linker script put it at
 * address 0x00000000. "used" stops the compiler deleting it as unused. */
__attribute__((section(".isr_vector"), used))
void (*const vector_table[])(void) = {
    (void (*)(void))(&_estack), /*  0: initial stack pointer (not a function!) */
    Reset_Handler,              /*  1: reset: the first code that runs        */
    NMI_Handler,                /*  2: non-maskable interrupt                 */
    HardFault_Handler,          /*  3: something went badly wrong             */
    MemManage_Handler,          /*  4 */
    BusFault_Handler,           /*  5: bad memory access                      */
    UsageFault_Handler,         /*  6: bad instruction, divide by zero...     */
    0, 0, 0, 0,                 /*  7-10: reserved                            */
    SVC_Handler,                /* 11: system call (used by RTOSes)           */
    DebugMon_Handler,           /* 12 */
    0,                          /* 13: reserved                               */
    PendSV_Handler,             /* 14: used by RTOSes to switch tasks         */
    SysTick_Handler,            /* 15: the core's built-in timer (Lab 4)      */
    /* From here on: the chip's own peripherals, "IRQ 0, 1, 2..." (NVIC) */
    Default_Handler,            /* IRQ 0: GPIO port A */
    Default_Handler,            /* IRQ 1: GPIO port B */
    Default_Handler,            /* IRQ 2: GPIO port C */
    Default_Handler,            /* IRQ 3: GPIO port D */
    Default_Handler,            /* IRQ 4: GPIO port E */
    UART0_Handler,              /* IRQ 5: UART0 (Lab 4) */
    Default_Handler,            /* IRQ 6: UART1 */
    SSI0_Handler,               /* IRQ 7: SSI0 (SPI) */
    Default_Handler,            /* IRQ 8: I2C0 */
    Default_Handler,            /* IRQ 9: PWM fault */
    Default_Handler,            /* IRQ 10: PWM generator 0 */
    Default_Handler,            /* IRQ 11: PWM generator 1 */
    Default_Handler,            /* IRQ 12: PWM generator 2 */
    Default_Handler,            /* IRQ 13: QEI0 */
    Default_Handler,            /* IRQ 14: ADC sequence 0 */
    Default_Handler,            /* IRQ 15: ADC sequence 1 */
    Default_Handler,            /* IRQ 16: ADC sequence 2 */
    Default_Handler,            /* IRQ 17: ADC sequence 3 */
    Default_Handler,            /* IRQ 18: watchdog */
    Timer0A_Handler,            /* IRQ 19: general-purpose timer 0A */
};

void Reset_Handler(void)
{
    /* Step 1 "Copy": start values of initialised globals live in flash
     * (_sidata). Copy them, word by word, to their home in RAM. */
    uint32_t *src = &_sidata;
    uint32_t *dst = &_sdata;
    while (dst < &_edata) {
        *dst++ = *src++;
    }

    /* Step 2 "Clear": C promises that globals without a start value begin
     * at 0. RAM holds random junk at power-on, so zero .bss ourselves. */
    dst = &_sbss;
    while (dst < &_ebss) {
        *dst++ = 0;
    }

    /* Step 3: hand over to the program. */
    main();

    /* main() should never return on a microcontroller: there is nobody to
     * return to. If it does, park the CPU here. */
    while (1) {
    }
}

/* Any interrupt we did not write a handler for ends up here. In gdb, if you
 * find the CPU stuck in this loop, type:  p/x $xpsr & 0x1ff
 * That number is the exception that fired (3 = HardFault, 15 = SysTick,
 * 16 + n = IRQ n). */
void Default_Handler(void)
{
    while (1) {
    }
}

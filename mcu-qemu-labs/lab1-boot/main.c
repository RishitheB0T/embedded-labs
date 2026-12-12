/*
 * Lab 1 - the smallest program that runs on a chip with no operating system.
 *
 * It has no screen and prints nothing (printing comes in Lab 2). We watch it
 * with the debugger (gdb) instead: that is how you check firmware anyway.
 *
 * Each global below lands in a different section. Find them in the map file
 * (build/lab1.map) after you build: "Code, Constants, Copied, Cleared".
 */
#include <stdint.h>

uint32_t boot_magic = 0xC0FFEEu;  /* has a start value -> .data   (Copied)    */
uint32_t fib[10];                 /* no start value    -> .bss    (Cleared)   */
uint32_t loop_count;              /* no start value    -> .bss    (Cleared)   */
uint32_t greeting_len;            /* no start value    -> .bss    (Cleared)   */
const char greeting[] = "hello";  /* never changes     -> .rodata (Constants) */

static uint32_t add(uint32_t a, uint32_t b)   /* code -> .text (Code) */
{
    return a + b;
}

static uint32_t length(const char *s)
{
    uint32_t n = 0;
    while (s[n] != '\0') {
        n++;
    }
    return n;
}

int main(void)
{
    fib[0] = 0;
    fib[1] = 1;
    for (int i = 2; i < 10; i++) {
        fib[i] = add(fib[i - 1], fib[i - 2]);
    }

    /* Use the .rodata and .data values, so the linker keeps them
     * (it throws away anything nobody uses). .data is in RAM: we may change it. */
    greeting_len = length(greeting);
    if (boot_magic == 0xC0FFEEu && greeting_len == 5u) {
        boot_magic = 0xC0DEu;
    }

    /* A microcontroller program never ends: there is no OS to return to. */
    while (1) {
        loop_count++;
    }
}

/*
 * linker.ld - the floor plan of our program in the chip's memory.
 *
 * Plain idea: the compiler turns each .c file into pieces of machine code
 * and data, but it does not know WHERE in memory they will live. The linker
 * glues the pieces together and gives every function and variable its final
 * address, following this script.
 *
 * The LM3S6965 has two kinds of memory:
 *   FLASH 256 KB at 0x00000000: keeps its content without power (like a disk).
 *                               Code and constants live here.
 *   RAM    64 KB at 0x20000000: fast, but empty at power-on.
 *                               Variables and the stack live here.
 *
 * The four kinds of section, as a memory hook "Code, Constants, Copied, Cleared":
 *   .text   = Code       -> flash
 *   .rodata = Constants  -> flash
 *   .data   = Copied     -> RAM, but its start values are stored in flash and
 *                           copied to RAM by startup.c before main()
 *   .bss    = Cleared    -> RAM, set to zero by startup.c before main()
 */

ENTRY(Reset_Handler)   /* tells the debugger where the program starts */

MEMORY
{
  FLASH (rx)  : ORIGIN = 0x00000000, LENGTH = 256K
  RAM   (rwx) : ORIGIN = 0x20000000, LENGTH = 64K
}

/* The stack starts at the very top of RAM and grows downwards. */
_estack = ORIGIN(RAM) + LENGTH(RAM);

SECTIONS
{
  /* The vector table MUST be first: at power-on the CPU reads address 0. */
  .isr_vector :
  {
    KEEP(*(.isr_vector))   /* KEEP: never throw this away, even if "unused" */
  } > FLASH

  .text :
  {
    *(.text*)
  } > FLASH

  .rodata :
  {
    *(.rodata*)
    . = ALIGN(4);
  } > FLASH

  /* .data lives in RAM (its "VMA", where the code uses it) but its start
   * values are stored in flash (its "LMA", load address). "> RAM AT > FLASH"
   * says exactly that. startup.c copies flash -> RAM using these symbols.  */
  .data :
  {
    . = ALIGN(4);
    _sdata = .;            /* start of .data in RAM */
    *(.data*)
    . = ALIGN(4);
    _edata = .;            /* end of .data in RAM   */
  } > RAM AT > FLASH
  _sidata = LOADADDR(.data); /* where the start values sit in flash */

  .bss (NOLOAD) :
  {
    . = ALIGN(4);
    _sbss = .;
    *(.bss*)
    *(COMMON)
    . = ALIGN(4);
    _ebss = .;
  } > RAM

  /* Keep at least 2 KB free for the stack. If globals grow too big, the
   * link fails with "region RAM overflowed" instead of crashing at run time. */
  .stack_reserve (NOLOAD) :
  {
    . = ALIGN(8);
    . = . + 2K;
  } > RAM

  /* Debug info sections are added by the linker automatically. */
}

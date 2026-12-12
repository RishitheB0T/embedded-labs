# gdb/lab1.gdb - a guided debugger tour of Lab 1.   Run:  make tour-lab1
# Or type the commands yourself: "make debug-lab1" in one terminal, "make gdb-lab1" in another.
set pagination off
set confirm off
# (scripts/gdb_tour.sh connects to QEMU first: target remote :1234)

echo \n=== 1. Power-on. QEMU froze the CPU before its first instruction. ===\n
echo The CPU has already read SP and PC from the vector table:\n
info registers sp pc

echo \n=== 2. The vector table = the first two words of flash, at address 0 ===\n
x/2xw 0
echo Word 0 is the initial stack pointer (top of RAM). Word 1 is the address of\n
echo Reset_Handler PLUS ONE. The odd address is the "Thumb bit": it tells the\n
echo CPU to run Thumb instructions, the only kind a Cortex-M understands.\n
print Reset_Handler

echo \n=== 3. Before the startup code runs, the globals are not set up yet ===\n
print/x boot_magic
print fib

echo \n=== 4. Run to main(): Reset_Handler has copied .data and cleared .bss ===\n
break main
continue
print/x boot_magic
echo 0xc0ffee arrived: Reset_Handler copied it from flash into RAM.\n
print &boot_magic
print &greeting

echo \n=== 5. Stop inside add() and look at the call stack ===\n
break add
continue
backtrace
info args
finish
delete

echo \n=== 6. A watchpoint: stop when a variable CHANGES ===\n
watch loop_count
continue
print fib
print greeting_len
print/x boot_magic
echo main() changed boot_magic to 0xc0de: .data lives in RAM, so it can change.\n

echo \n=== 7. One pass of the endless loop, one machine instruction at a time ===\n
delete
display/i $pc
stepi
stepi
stepi
stepi
stepi
print loop_count

echo \n=== Tour finished: stopping QEMU ===\n
kill

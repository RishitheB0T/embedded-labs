# gdb/lab4.gdb - catch an interrupt in the act.   Run:  make tour-lab4
set pagination off
set confirm off

echo \n=== 1. Stop at the first SysTick interrupt ===\n
break SysTick_Handler
continue
echo Nobody called SysTick_Handler: the CPU jumped here by itself.\n
echo The backtrace shows what it interrupted, below "<signal handler called>":\n
backtrace

echo \n=== 2. The fingerprints of an interrupt ===\n
print/x $lr
echo LR = 0xfffffff9 is a magic "EXC_RETURN" value, not a real address. When the\n
echo handler returns to it, the CPU restores the interrupted code's registers.\n
print $xpsr & 0x1ff
echo The low bits of xPSR = which exception is running: 15 = SysTick.\n
print g_ms

echo \n=== 3. Skip 99 more ticks: g_ms counts milliseconds ===\n
continue 100
print g_ms
delete

echo \n=== 4. Stop in the LED task and look at the scheduler's numbers ===\n
break task_blink
continue
print now
print task10_runs
print blink_period_ms
backtrace

echo \n=== 5. Read hardware registers by name (works because of -g3) ===\n
print/x SYSTICK_LOAD
print/x SYSTICK_CTRL
print/x GPIO_DATA(GPIOF_BASE)

echo \n=== Tour finished: stopping QEMU ===\n
kill

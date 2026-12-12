# gdb/lab5.gdb - watch one SPI conversation with the ADC chip.   Run:  make tour-lab5
set pagination off
set confirm off

echo \n=== 1. Stop when the first sensor reading starts ===\n
break max1111_read
continue
print channel

echo \n=== 2. Let the 3 SPI bytes go out and come back, then look at them ===\n
tbreak max1111.c:34
continue
print/x control
print/x hi
print/x lo
echo The result is (hi << 2) | (lo >> 6):\n
print/x (hi << 2) | (lo >> 6)
delete

echo \n=== 3. The SPI controller's registers, read straight from their addresses ===\n
echo CR0 and CR1 (0x40008000, 0x40008004):\n
x/2xw 0x40008000
echo SR, the status register (0x4000800C):\n
x/xw 0x4000800C
echo SR = 0x3: transmit queue empty (bit 0) and not full (bit 1), nothing to read.\n
echo We skip DR (0x40008008) on purpose: reading it, even from the debugger,\n
echo takes a byte out of the receive queue. Hardware registers can have side effects.\n

echo \n=== 4. The message, just before virtual-ecu's encode function packs it ===\n
break encode_vehicle_speed
continue
print *m
finish
print/x frame
echo Same bytes as the "CAN 100#..." line the firmware prints.\n

echo \n=== Tour finished: stopping QEMU ===\n
kill

# Makefile - build, run and debug the MCU labs.
#
#   make               build every lab into build/  (.elf .map .lst .sym)
#   make run-lab2      run one lab in QEMU          (quit QEMU: Ctrl-A, then X)
#   make debug-lab1    run it frozen at power-on, waiting for gdb on port 1234
#   make gdb-lab1      (in a second terminal) attach gdb to it
#   make tour-lab1     a guided gdb session for Lab 1, 4 or 5 (gdb/labN.gdb)
#   make trace-lab3    run Lab 3 and print every GPIO pin change QEMU sees
#   make host-test     unit-test the Lab 5 sensor driver on your PC (no QEMU)
#   make check         build, run and verify everything (scripts/check_all.sh)
#   make clean         delete build/
#
# Lab 5 uses virtual-ecu's CAN message code. It expects the virtual-ecu folder
# next to this one; otherwise:  make VECU_DIR=/path/to/virtual-ecu

CROSS    ?= arm-none-eabi-
CC        = $(CROSS)gcc
OBJDUMP   = $(CROSS)objdump
NM        = $(CROSS)nm
SIZE      = $(CROSS)size
GDB      ?= gdb-multiarch
QEMU     ?= qemu-system-arm
HOSTCC   ?= gcc

VECU_DIR ?= ../virtual-ecu
BUILD    ?= build
OPT      ?= -O0

# -mcpu/-mthumb : make code for a Cortex-M3 (it only runs "Thumb" instructions)
# -g3           : full debug info, so gdb shows source lines and even macros
# -ffreestanding: no OS and no C library are assumed
# -ffunction-sections -fdata-sections + --gc-sections: drop unused functions
# -fno-tree-loop-distribute-patterns: we have no C library, so stop GCC from
#                 turning our copy loops into memcpy()/memset() calls at -O2
CPU       = -mcpu=cortex-m3 -mthumb
CFLAGS    = $(CPU) $(OPT) -g3 -std=c11 -Wall -Wextra \
            -ffreestanding -fno-common -ffunction-sections -fdata-sections \
            -fno-tree-loop-distribute-patterns -Icommon
LDFLAGS   = $(CPU) -nostdlib -T common/linker.ld -Wl,--gc-sections
LDLIBS    = -lgcc   # the compiler's helper library (64-bit and floating-point maths)

COMMON    = common/startup.c
lab1_SRCS = lab1-boot/main.c $(COMMON)
lab2_SRCS = lab2-uart/main.c $(COMMON) common/uart.c
lab3_SRCS = lab3-gpio/main.c $(COMMON) common/uart.c
lab4_SRCS = lab4-interrupts/main.c $(COMMON) common/uart.c
lab5_SRCS = lab5-spi-sensor/main.c lab5-spi-sensor/spi.c lab5-spi-sensor/max1111.c \
            lab5-spi-sensor/sensors.c $(COMMON) common/uart.c common/tick.c
lab6_SRCS = lab6-compiler-output/volatile_demo.c $(COMMON) common/uart.c

lab5_CFLAGS = -Ilab5-spi-sensor -I$(VECU_DIR)/common
lab6_OPT    = -O2          # Lab 6 is about what the optimiser does

LABS = lab1 lab2 lab3 lab4 lab5 lab6

all: $(foreach lab,$(LABS),$(BUILD)/$(lab).elf)

$(BUILD):
	mkdir -p $(BUILD)

# One set of rules per lab:
#   each .c -> its own .o in build/<lab>/ (so the map file shows real names)
#   all .o + libgcc -> build/<lab>.elf, then the files Lab 6 reads:
#     .map = the linker's report    .lst = disassembly mixed with source
#     .sym = every symbol with its address and size
# -MMD -MP: the compiler lists each file's headers, so editing a .h rebuilds.
define LAB_template
$(1)_OBJS = $$(patsubst %.c,$(BUILD)/$(1)/%.o,$$($(1)_SRCS))

$(BUILD)/$(1)/%.o: %.c
	@mkdir -p $$(dir $$@)
	$$(CC) $$(CFLAGS) $$($(1)_CFLAGS) $$($(1)_OPT) -MMD -MP -c $$< -o $$@

$(BUILD)/$(1).elf: $$($(1)_OBJS) common/linker.ld
	$$(CC) $$(LDFLAGS) $$($(1)_OBJS) -Wl,-Map=$(BUILD)/$(1).map $$(LDLIBS) -o $$@
	$$(OBJDUMP) -d -S $$@ > $(BUILD)/$(1).lst
	$$(NM) -n -S $$@ > $(BUILD)/$(1).sym
	$$(SIZE) $$@
endef
$(foreach lab,$(LABS),$(eval $(call LAB_template,$(lab))))
-include $(shell find $(BUILD) -name '*.d' 2>/dev/null)

$(lab5_OBJS): | vecu-check
vecu-check:
	@test -f $(VECU_DIR)/common/can_messages.h || { \
	  echo "Lab 5 needs virtual-ecu/common/can_messages.h. Put the virtual-ecu folder"; \
	  echo "next to this one, or run: make VECU_DIR=/path/to/virtual-ecu"; exit 1; }

# ---- running in QEMU ------------------------------------------------------
QEMU_BOARD = $(QEMU) -M lm3s6965evb -nographic

# Lab 5's simulated sensor chip: a MAX1111 ADC on the SPI bus. The inputN
# values are the "voltages" (0x00 = 0 V ... 0xFF = 3.3 V) the sensors give.
# cs=2 is a free chip-select slot (the board already uses 0 and 1).
SPEED ?= 0x5C
ACCEL ?= 0x8A
GRADE ?= 0x86
lab5_QEMU = -device max1111,cs=2,input0=$(SPEED),input1=$(ACCEL),input2=$(GRADE)

run-%: $(BUILD)/%.elf
	$(QEMU_BOARD) $($*_QEMU) -kernel $<

debug-%: $(BUILD)/%.elf
	@echo "QEMU is frozen at the first instruction, waiting for gdb on port 1234."
	@echo "In a second terminal:  make gdb-$*     (quit QEMU here: Ctrl-A, then X)"
	$(QEMU_BOARD) $($*_QEMU) -kernel $< -S -gdb tcp::1234

gdb-%: $(BUILD)/%.elf
	$(GDB) -q -ex "target remote :1234" $<

trace-lab3: $(BUILD)/lab3.elf
	$(QEMU_BOARD) -kernel $< -trace pl061_set_output

# A guided gdb session: starts QEMU frozen, runs gdb/labN.gdb, stops QEMU.
tour-%: $(BUILD)/%.elf
	BUILD=$(BUILD) GDB=$(GDB) bash scripts/gdb_tour.sh $*

# ---- unit test on the PC: same driver code, fake SPI chip -----------------
host-test: | $(BUILD)
	$(HOSTCC) -std=c11 -Wall -Wextra -Ilab5-spi-sensor \
	    host-test/test_sensor_driver.c host-test/fake_spi.c \
	    lab5-spi-sensor/max1111.c lab5-spi-sensor/sensors.c -o $(BUILD)/host_test
	./$(BUILD)/host_test

check:
	bash scripts/check_all.sh

clean:
	rm -rf -- "$(BUILD)"

.PHONY: all clean check host-test trace-lab3 vecu-check
.SECONDARY:   # keep the .o files (Lab 6 looks at them too)

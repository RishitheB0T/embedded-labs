# Makefile for the CAN bus + AUTOSAR labs.
#
#   make            build every lab into build/
#   make test       run the checks that need no bus (CRC, DBC decoder, AUTOSAR stack SIL test)
#   make gen        regenerate lab 3 test vectors and lab 5's generated code (needs: pip install cantools)
#   make clean
#
# Java analogy: this file is the pom.xml / build.gradle of a C project. Each
# rule says "to make this file, you need those files, and here is the command".

CC      ?= gcc
CFLAGS  ?= -std=gnu11 -Wall -Wextra -O2 -g
B       := build
COMMON  := common/can_bus.c
A5      := lab5_autosar

STACK_SRC := $(A5)/swc/SpeedMonitor.c $(A5)/gen/Rte.c $(A5)/gen/Com_Cfg.c $(A5)/gen/PduR_Cfg.c \
             $(A5)/gen/CanIf_Cfg.c $(A5)/bsw/Com.c $(A5)/bsw/PduR.c $(A5)/bsw/CanIf.c $(A5)/mcal/Can.c \
             $(A5)/os/Os.c $(A5)/os/Os_Cfg.c $(A5)/EcuM.c
STACK_INC := -I$(A5)/include -I$(A5)/gen -I$(A5)/swc -I$(A5)/bsw -I$(A5)/mcal -I$(A5)/os -I$(A5) -Icommon

PROGRAMS := $(B)/can_send $(B)/can_dump $(B)/arbitration $(B)/frame_bits $(B)/test_signals \
            $(B)/speed_source $(B)/uds_ecu $(B)/uds_tester $(B)/cluster_ecu $(B)/test_stack

all: $(PROGRAMS)

$(B):
	mkdir -p $(B)

# Lab 1: raw SocketCAN (Linux only)
$(B)/can_send: lab1_socketcan/can_send.c | $(B)
	$(CC) $(CFLAGS) -o $@ $<
$(B)/can_dump: lab1_socketcan/can_dump.c | $(B)
	$(CC) $(CFLAGS) -o $@ $<

# Lab 2: bits on the wire (pure computation, runs anywhere)
$(B)/arbitration: lab2_bits/arbitration.c | $(B)
	$(CC) $(CFLAGS) -o $@ $<
$(B)/frame_bits: lab2_bits/frame_bits.c | $(B)
	$(CC) $(CFLAGS) -o $@ $<

# Lab 3: DBC signals in C, checked against cantools
$(B)/test_signals: lab3_dbc/test_signals.c lab3_dbc/signals.c lab3_dbc/signals.h lab3_dbc/vectors.h | $(B)
	$(CC) $(CFLAGS) -Ilab3_dbc -o $@ lab3_dbc/test_signals.c lab3_dbc/signals.c -lm

# A stand-in for the virtual-ecu plant (sends VEHICLE_SPEED 0x100 every 10 ms)
$(B)/speed_source: tools/speed_source.c $(COMMON) | $(B)
	$(CC) $(CFLAGS) -Icommon -o $@ tools/speed_source.c $(COMMON)

# Lab 4: ISO-TP + UDS
$(B)/uds_ecu: lab4_diag/uds_ecu.c lab4_diag/isotp.c lab4_diag/isotp.h $(COMMON) | $(B)
	$(CC) $(CFLAGS) -Icommon -Ilab4_diag -o $@ lab4_diag/uds_ecu.c lab4_diag/isotp.c $(COMMON)
$(B)/uds_tester: lab4_diag/uds_tester.c lab4_diag/isotp.c lab4_diag/isotp.h $(COMMON) | $(B)
	$(CC) $(CFLAGS) -Icommon -Ilab4_diag -o $@ lab4_diag/uds_tester.c lab4_diag/isotp.c $(COMMON)

# Lab 5: a mini AUTOSAR Classic stack. The same layers are linked twice:
#   cluster_ecu = real program, its "CAN hardware" is common/can_bus.c (vcan0 or UDP)
#   test_stack  = SIL test, its "CAN hardware" is a fake in memory (link-time substitution)
$(B)/cluster_ecu: $(STACK_SRC) $(A5)/main.c $(A5)/mcal/CanHw_Bus.c $(COMMON) $(wildcard $(A5)/*/*.h) | $(B)
	$(CC) $(CFLAGS) $(STACK_INC) -o $@ $(STACK_SRC) $(A5)/main.c $(A5)/mcal/CanHw_Bus.c $(COMMON)
$(B)/test_stack: $(STACK_SRC) $(A5)/test/test_stack.c $(A5)/test/CanHw_Fake.c $(wildcard $(A5)/*/*.h) | $(B)
	$(CC) $(CFLAGS) $(STACK_INC) -I$(A5)/test -o $@ $(STACK_SRC) $(A5)/test/test_stack.c $(A5)/test/CanHw_Fake.c

test: $(B)/frame_bits $(B)/test_signals $(B)/test_stack
	./$(B)/frame_bits --selftest
	./$(B)/test_signals
	./$(B)/test_stack

gen:
	python3 lab3_dbc/make_vectors.py lab3_dbc/lab.dbc > lab3_dbc/vectors.h
	python3 $(A5)/tools/generate.py --dbc $(A5)/config/cluster.dbc --arxml $(A5)/config/SpeedMonitor.arxml --out $(A5)/gen

clean:
	rm -rf $(B)

.PHONY: all test gen clean

# Makefile - run the control and vehicle dynamics labs.
#
#   make venv        create .venv and install the Python packages (do this once)
#   make lab1        run one lab: lab1 ... lab7 (plots and files go to out/)
#   make octave      the MATLAB-style commands in GNU Octave (octave/lab_commands.m)
#   make check       run every lab and the Octave script, count all the checks
#   make clean       delete out/
#
# Labs 2 and 7 reuse the virtual-ecu C code, and Lab 6's PIL part reuses the
# mcu-qemu-labs startup code. They expect both folders next to this one;
# otherwise:  make check VECU_DIR=/path/to/virtual-ecu MCU_DIR=/path/to/mcu-qemu-labs

# Use .venv's Python if `make venv` made one, else the system's python3.
PY       ?= $(if $(wildcard .venv/bin/python),.venv/bin/python,python3)
OCTAVE   ?= octave
VECU_DIR ?= ../virtual-ecu
MCU_DIR  ?= ../mcu-qemu-labs
export VECU_DIR MCU_DIR

.PHONY: help venv lab1 lab2 lab3 lab4 lab5 lab6 lab7 octave check clean

help:
	@sed -n '2,8p' Makefile

venv:
	python3 -m venv .venv
	.venv/bin/python -m pip install --upgrade pip
	.venv/bin/python -m pip install -r requirements.txt

lab1:
	$(PY) lab1_transfer_functions/lab1_tf.py
lab2:
	$(PY) lab2_longitudinal/lab2_longitudinal.py
lab3:
	$(PY) lab3_pid/lab3_pid.py
lab4:
	$(PY) lab4_bicycle/lab4_bicycle.py
lab5:
	$(PY) lab5_ev/lab5_ev.py
lab6:
	$(PY) lab6_discrete_c/lab6_discretize.py
lab7:
	$(PY) lab7_fmu/lab7_cosim.py

octave:
	$(OCTAVE) --no-gui -q octave/lab_commands.m

check:
	PY="$(PY)" OCTAVE="$(OCTAVE)" bash scripts/check_all.sh

clean:
	rm -rf out

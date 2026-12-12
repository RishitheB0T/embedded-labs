# Makefile - one command per lab. Run from this folder, with virtual-ecu next to it.
#   make venv build sil-lib     once: Python tools, the ECU programs, the SIL library
#   make lab1 ... lab5          one lab
#   make check                  every lab + the traceability matrix
# Override any path:  make check VECU_DIR=~/virtual-ecu
VECU_DIR ?= $(abspath ../virtual-ecu)
VENV     ?= .venv
PY       := $(VENV)/bin/python
RESULTS_DIR ?= $(CURDIR)/results
export VECU_DIR RESULTS_DIR
export VECU_BUILD ?= $(CURDIR)/build/vecu
export SIL_LIB ?= $(CURDIR)/build/sil/libcruise_sil.so
export PY
PYTEST := $(PY) -m pytest -p no:cacheprovider

.PHONY: venv build sil-lib lab1 lab2 lab3 lab4 lab5 trace mutants check
venv:
	python3 -m venv $(VENV)
	$(VENV)/bin/pip install -q -r requirements.txt
	$(VENV)/bin/pip install -q -e . --no-deps

build:
	cmake -S $(VECU_DIR) -B $(VECU_BUILD) -DCMAKE_BUILD_TYPE=Debug > /dev/null
	cmake --build $(VECU_BUILD) -j

sil-lib:
	bash scripts/build_sil_lib.sh $(VECU_DIR) $(dir $(SIL_LIB))

lab1:   # MIL vs SIL back-to-back, and one requirement on three rungs
	$(PYTEST) lab1_xil -v --junitxml=$(RESULTS_DIR)/junit/lab1.xml

lab2:   # requirement-based unit tests of the cruise SWC
	$(PYTEST) lab2_requirements -v --junitxml=$(RESULTS_DIR)/junit/lab2.xml

lab3:   # YAML scenarios + bus contract on the virtual CAN bus
	$(PYTEST) lab3_scenarios -v --junitxml=$(RESULTS_DIR)/junit/lab3.xml

lab4:   # gap-closing tests, coverage at three levels (gate), mutation testing
	$(PYTEST) lab4_coverage -v --junitxml=$(RESULTS_DIR)/junit/lab4.xml
	bash lab4_coverage/run_coverage.sh
	$(MAKE) --no-print-directory mutants

mutants:
	$(PY) lab4_coverage/mutation_run.py --label before lab2_requirements
	$(PY) lab4_coverage/mutation_run.py --label after lab2_requirements lab4_coverage \
	  "lab1_xil/test_ladder.py::test_model_and_code_agree"

lab5:   # cppcheck (gate: 0) and MISRA add-on (gate: baseline)
	bash lab5_static/run_static.sh

trace:  # requirement -> test -> verdict matrix (add GATE=--gate to fail on gaps)
	$(PY) lab2_requirements/trace_matrix.py $(GATE) $(RESULTS_DIR)/junit/*.xml

check: lab1 lab2 lab3 lab4 lab5 trace
	@echo "ALL LABS DONE: see $(RESULTS_DIR)"

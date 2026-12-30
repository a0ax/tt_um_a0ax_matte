# Simulates the FPGA wrapper (without the Xilinx clock and pad primitives).
SIM ?= icarus
TOPLEVEL_LANG = verilog
ROOT = $(abspath ../..)
VERILOG_SOURCES = $(addprefix $(ROOT)/src/,$(shell sed -n 's/^    - "\(.*\)"$$/\1/p' $(ROOT)/info.yaml)) \
                  $(ROOT)/fpga/fpga_core.sv
COMPILE_ARGS += -g2012
COCOTB_TOPLEVEL = fpga_core
COCOTB_TEST_MODULES = test_fpga
export PYTHONPATH := $(ROOT):$(ROOT)/test:$(PWD):$(PYTHONPATH)
include $(shell cocotb-config --makefiles)/Makefile.sim

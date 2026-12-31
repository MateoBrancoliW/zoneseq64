# make            full run (minutes)        RABI_MS=2 SCAN_MS=2 make    quick look
SIM ?= icarus
TOPLEVEL_LANG = verilog
S = $(CURDIR)/../src
VERILOG_SOURCES = $(S)/project.v $(S)/engine.v $(S)/photon.v $(CURDIR)/../test/tb.v
COMPILE_ARGS += -DNODUMP
TOPLEVEL = tb
COCOTB_TEST_MODULES = cosim
include $(shell cocotb-config --makefiles)/Makefile.sim

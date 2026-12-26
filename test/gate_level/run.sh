#!/bin/sh
# Zero-delay gate-level simulation of the Yosys netlist (not the post-layout one; the GDS
# workflow's gl_test job covers that).  CELLS=path/to/sg13cmos5l_stdcell.v, run synth.sh first.
set -e
cd "$(dirname "$0")/.."
: "${CELLS:?set CELLS to \"sg13cmos5l_udp.v sg13cmos5l_stdcell.v\" (full paths)}"
# Icarus does not drive the delayed_* nets of the timing checks, so drop them in a copy.
mkdir -p ../build
cat $CELLS | sed -E '/^[[:space:]]*specify/,/endspecify/d; /^[[:space:]]*wire[^;]*delayed_[^;]*;/d; s/delayed_//g' > ../build/cells_func.v
CELLS="$PWD/../build/cells_func.v"
export GATES=yes
make -B SIM_BUILD=sim_build/gl VERILOG_SOURCES="$CELLS $PWD/../build/netlist_${N:-12}.v $PWD/tb.v" \
     COMPILE_ARGS="-g2012 -DFUNCTIONAL -DSIM"
python3 -m cocotb_tools.check_results results.xml

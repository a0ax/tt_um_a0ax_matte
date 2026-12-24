#!/bin/sh
# Yosys synthesis to IHP sg13cmos5l cells (area estimate + netlist). NOT place-and-route.
# usage: LIB=path/to/sg13cmos5l_stdcell_typ_1p20V_25C.lib synth.sh [NUM_RULES]
set -e
cd "$(dirname "$0")/../.."
: "${LIB:?set LIB to the sg13cmos5l typical liberty file}"
N=${1:-16}
SRC=$(sed -n 's/^    - "\(.*\)"$/src\/\1/p' info.yaml | tr '\n' ' ')
mkdir -p build
yosys -q -l build/synth_$N.log -p "read_verilog -sv $SRC; chparam -set NUM_RULES $N tt_um_a0ax_matte;
  synth -flatten -top tt_um_a0ax_matte; dfflibmap -liberty $LIB; abc -liberty $LIB; opt_clean;
  tee -o build/area_$N.txt stat -liberty $LIB; write_verilog -noattr build/netlist_$N.v"
grep -E "Number of cells|Chip area|sequential" build/area_$N.txt

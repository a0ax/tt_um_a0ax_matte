#!/bin/sh
# k-induction with Yosys's built-in SAT solver (much faster than z3 for these blocks).
# usage: sat.sh trace|arbiter|loader|datapath|spi|reset
set -e
cd "$(dirname "$0")"
S=../../src
case $1 in
  trace)   F="$S/matte_trace.sv" ;;
  arbiter) F="$S/matte_arbiter.sv" ;;
  loader)  F="$S/matte_cfg_loader.sv" ;;
  datapath) F="$S/matte_timer.sv $S/matte_datapath.sv" ;;
  spi)     F="$S/matte_sync.sv $S/matte_cfg_spi.sv" ;;
  reset)   F="$S/matte_cfg_loader.sv" ;;
  *) echo "usage: $0 trace|arbiter|loader|datapath|spi|reset"; exit 2 ;;
esac
yosys -q -p "read_verilog -formal -sv $S/matte_pkg.sv $F props.sv; prep -top f_$1; flatten;
  memory_map; async2sync; dffunmap; setundef -undriven -zero; opt_clean;
  sat -tempinduct -prove-asserts -set-assumes -set-init-zero -maxsteps 12 -verify f_$1"
echo "$1: PROVED"

# vivado -mode batch -source fpga/build.tcl        (run from the repository root)
foreach f {matte_pkg.sv matte_reset_sync.sv matte_sync.sv matte_event_detect.sv matte_rule_bank.sv matte_matcher.sv matte_arbiter.sv matte_timer.sv matte_datapath.sv matte_pin_driver.sv matte_trace.sv matte_cfg_spi.sv matte_cfg_loader.sv matte_top.sv } { read_verilog -sv src/$f }
read_verilog -sv {fpga/fpga_core.sv fpga/basys3_top.sv}
read_xdc fpga/basys3.xdc
synth_design -top basys3_top -part xc7a35tcpg236-1
opt_design
place_design
route_design
report_utilization -file fpga/utilization.txt
report_timing_summary -file fpga/timing.txt
write_bitstream -force fpga/matte_basys3.bit

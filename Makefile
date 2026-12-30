.PHONY: test random formal mutation synth gates examples
test:
	python3 -m pytest -q test/test_compiler.py
	$(MAKE) -C test
random:
	for s in 2 3 4; do MATTE_SEED=$$s MATTE_RANDOM=20 $(MAKE) -C test COCOTB_TEST_MODULES=test_random && python3 -m cocotb_tools.check_results test/results.xml || exit 1; done
examples:
	python3 examples/spi/generate.py
	for f in examples/*/*.yaml; do python3 -m mattec compile $$f -o build/$$(basename $$f .yaml) || exit 1; done
formal:
	cd test/formal && sby -f matte.sby pins timer oneshot
	for b in trace arbiter loader datapath spi reset; do sh test/formal/sat.sh $$b || exit 1; done
mutation:
	python3 test/mutation/run.py
synth:
	sh test/gate_level/synth.sh
gates:
	sh test/gate_level/run.sh
fpga-sim:
	$(MAKE) -C test/fpga
fpga:
	vivado -mode batch -source fpga/build.tcl

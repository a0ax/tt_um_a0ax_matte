# Verification and area

## Simulation (`make test`, `make random`)
RTL is compared with `mattec.reference_model` on every clock of the protocol and random tests.
Covers UART TX/RX, SPI controller and target (modes 0-3), I2C write (100/400 kHz, stretching,
NACK), 1-Wire write, fault injection with trace readback, and random rule tables.

## Formal (`make formal`)
Block-level proofs: pin electrical safety, timer expiry, one-shot blocking, arbiter winner
and conflict (3 rules, sorted table), trace bounds/freeze, rules written only by complete
frames with good CRC. SymbiYosys (z3) for pins/timer/one-shot, Yosys `sat -tempinduct` for
the rest. There is no whole-chip proof.

## Mutation (`make mutation`)
8 of 8 injected bugs detected.

## Gate level (`test/gate_level/`)
Zero-delay simulation of the Yosys netlist passed config_protocol, pin_modes and uart_tx.
The other tests were not run at gate level.

## Area and physical estimate (IHP sg13cmos5l, 16 rules)
Yosys cell area 0.438 mm2. OpenROAD (2024-02 build) on the 1724 x 711 um 8x4 template,
slow corner, 60 MHz: 43% utilization, setup slack +0.95 ns, hold +0.30 ns, global route
overflow 0 at 45% placement density (16397 overflow with the previous arbiter at 60%).
Detailed routing, DRC and LVS were not run here; the GDS workflow is the authority.

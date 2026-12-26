# MATTE architecture notes

The project specification is the reference. This file records timing and the places where the
implementation differs from it or fills a gap.

## Modules (`src/`)
reset_sync, sync, event_detect -> cfg_spi -> cfg_loader -> rule_bank -> matcher -> arbiter ->
datapath (+2 timers) -> pin_driver, with trace observing. Top: `matte_top.sv`.
The rule record layout is `matte_pkg.sv`, mirrored by `mattec/rule_encoder.py`.

## Timing
- Pad change to matcher: two synchronizer flops (up to 2 clocks plus sampling uncertainty).
- Match to registered output: the next rising edge. Pad and mux delay are extra.
- Internal events (timer, counter, state change) are visible the cycle after the commit.
- A timer loaded with N raises ZERO after N clocks and the rule acts on the following edge,
  so a self-reloading timer has period N+1. `period:` in YAML accounts for this.
- SCLK <= clk/8.

## Rule store and trace wiring
The 12 rule records form a ring (slot i loads slot i+1). WRITE_RULE rotates one full turn after
CS_N rises and inserts the record; READ_RULE turns the ring to the wanted record and back.
This takes at most 16 clocks, inside one SPI byte, and the engine is held off while the ring is
away from home. The trace buffer is a shift register for the same reason.

## Why 12 rules
With 16 rules the CI global route overflowed by 12,568, of which 12,310 were on Metal3, the only
horizontal routing layer on this wide die (Metal3 88% used). 12 rules lowers routing demand by
about 30% in a local comparison. `NUM_RULES` is a parameter; also change it in
`mattec/rule_encoder.py` and the tests if you raise it.

## Clock
40 MHz (25 ns). The specification's 60 MHz target did not meet setup timing in the slow corner
(the first routed design needed 22.76 ns). Programs must use `clock_hz: 40000000`.

## Deviations and clarifications
0. Fault flags, FAULT_TO_UO7 and trace capture lag the engine by one clock (timing closure).
   `ena` reaches the engine through a register. Protocol pins and state are not delayed.
1. `priority` is a SystemVerilog keyword; signals use other names. The field is unchanged.
2. TRACE_OVERFLOW and CFG_ERROR do not freeze the trace. Otherwise the ring could not wrap.
   Freezing is triggered by a flag going from 0 to 1 while running.
3. A fault-override rule beating a normal rule on a pin is not a RULE_CONFLICT.
4. Register 0x07 (read-only) returns SR_RX.
5. Trace timestamp saturation is bit 7 of status byte 6.
6. Device error indication on reads: zero data, inverted CRC, CFG_ERROR.
7. Writes take effect when CS_N rises, only if the length and CRC are exact.
8. WRITE_REG rejects values with bits set above the register width.
9. COMMIT fails if a fault-override rule is loaded while injection is disabled.
10. STOP and CLEAR timer commands behave identically.
11. Trace event summary, MSB first: new freezing fault, marker, state changed,
    counter event, T1 zero, T0 zero, any falling edge, any rising edge.
12. COMMIT rejects a table in which a later slot has a higher priority than an earlier one.
    Arbitration is then "lowest matching slot", which equals the specified behaviour and
    removes the priority comparators that made routing congested. `mattec` sorts for you.
13. A TX-routed bit follows the routing rule's own tx_op, even if another rule wins TX.

## Known limitations
- TX_DATA is one static byte per run.
- Rules cannot compare a sampled pin with the bit being sent (no I2C arbitration detection).
- Two timer presets per program; long or varied delays use the counter (see 1-Wire).
- Outputs are low from START until a rule drives them.

# Verification and physical results

## Simulation (`make test`, `make random`)
31 cocotb tests and 56 compiler unit tests. Protocol and random tests compare the RTL with
`mattec.reference_model` on every clock. Covered: UART TX/RX, SPI controller and target (modes
0-3), I2C write and read (100/400 kHz, clock stretching, NACK), 1-Wire, fault injection with trace
readback, datapath behaviour and random rule tables.

## Formal (`make formal`)
Block-level proofs: pin safety, timer expiry, one-shot blocking, arbiter winner and conflict
(3 rules, sorted table), trace bounds and freeze, rule writes only from complete good-CRC frames,
datapath shift and counter behaviour, SPI quiet outside configuration mode, reset state.
There is no whole-chip proof.

## Mutation (`make mutation`)
8 of 8 injected bugs detected.

## Gate level
The GDS workflow runs the test suite on the post-layout netlist (`gl_test`) and passes.

## Physical (GDS workflow, IHP sg13cmos5l, 8x4 tiles)
| Item | Result |
|---|---|
| Clock period | 28 ns (35 MHz) |
| Setup slack, slow corner | +1.64 ns |
| Utilization | 48% |
| Routing DRC, Magic DRC, LVS errors | 0 |

Slack and utilization are from a CI experiment run with the same RTL and settings.

## Not verified
Operation on silicon or with real external devices. `mattec upload` over spidev.

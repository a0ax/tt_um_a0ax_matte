# Verification and area

## Simulation (`make test`, `make random`)
RTL is compared with `mattec.reference_model` on every clock of the protocol and random tests.
Covers UART TX/RX, SPI controller and target (modes 0-3), I2C write (100/400 kHz, stretching,
NACK), 1-Wire write, fault injection with trace readback, and random rule tables.

## Formal (`make formal`)
Block-level proofs: pin safety, timer expiry, one-shot blocking, arbiter winner and conflict
(3 rules, sorted table), trace bounds/freeze, rule writes only from complete good-CRC frames,
datapath shift/counter semantics, SPI quiet outside configuration mode, reset state.
There is no whole-chip proof.

## Mutation (`make mutation`)
8 of 8 injected bugs were detected (run before the ring rule store).

## Physical status: NOT CLOSED
The GDS workflow has not completed. The run with the flop-array rule bank was cancelled at the
6 h limit with about 570,000 detailed-routing violations. The ring rule store reduces wirelength
26% in a local OpenROAD (2024-02) comparison, but that tool showed no overflow for the failing
design either, so it does not predict CI. `GRT_ALLOW_CONGESTION` is now 0 so that congestion
stops the run at global routing with a report instead of running detailed routing for hours.

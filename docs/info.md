## How it works

MATTE has no program counter. Up to 12 rules are compared in parallel every clock against the
5-bit protocol state, a 36-bit event vector and 15 synchronized inputs. Matching rules request
actions, each resource is arbitrated separately (higher priority, then lower index), and all
winners commit on the next clock edge. See `docs/architecture.md`.

## How to test

1. Hold `ui[7]` high (configuration mode) and wait 4 clocks.
2. Send the program over SPI mode 0 on `ui[0]` (SCLK, at most clk/8), `ui[1]` (MOSI),
   `ui[2]` (CS_N), `uo[0]` (MISO), then START. `mattec upload file.yaml --start` does this.
3. Drive `ui[7]` low. The program starts running.

`examples/uart/uart_tx.yaml` should send 0x5A on `uo[0]` at 115200 baud with a 60 MHz clock.

## External hardware

A host with SPI to load programs. Open-drain protocols (I2C, 1-Wire) need pull-up resistors.

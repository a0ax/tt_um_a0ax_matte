## How it works

MATTE is a programmable protocol emulator with no program counter. Up to 16 rules are compared in
parallel every clock against the 5-bit protocol state, a 36-bit event vector and 15 synchronized
inputs. Matching rules request actions, each resource is arbitrated separately (higher priority
first), and the winners take effect together on the next clock edge. Rules can also raise
assertion flags, inject faults and capture a diagnostic trace.

## How to test

The design is signed off at 35 MHz.

1. Hold `ui[7]` high (configuration mode) and wait 4 clocks.
2. Send the program over SPI mode 0 on `ui[0]` (SCLK, at most clk/8), `ui[1]` (MOSI),
   `ui[2]` (CS_N) and `uo[0]` (MISO), then START. `mattec upload file.yaml --start` does this.
3. Drive `ui[7]` low. The program starts running.

`examples/uart/uart_tx.yaml` sends 0x5A on `uo[0]` at 115200 baud.

## External hardware

A host with SPI to load programs. I2C and 1-Wire need pull-up resistors.

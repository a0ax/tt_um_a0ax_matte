![](../../workflows/gds/badge.svg) ![](../../workflows/docs/badge.svg) ![](../../workflows/test/badge.svg)

# MATTE: Match-Action Timed Transaction Engine

A programmable protocol emulator for Tiny Tapeout (IHP CMOS5L, 8x4 tiles). Protocols are
YAML rule tables, not RTL: UART, SPI, I2C and 1-Wire examples run on the same hardware.

```sh
pip install -r test/requirements.txt           # plus Icarus Verilog
python3 -m mattec lint examples/i2c/i2c_write.yaml
python3 -m mattec compile examples/uart/uart_tx.yaml -o build
python3 -m mattec simulate examples/uart/uart_tx.yaml --cycles 6000
make test      # RTL against the Python reference model
make random    # more random seeds
```

- [Datasheet](docs/info.md)
- [Architecture, deviations and limitations](docs/architecture.md)
- [Verification and area](docs/verification.md)

## AI use
The RTL, compiler, tests and documentation were generated with Claude (Anthropic) from the
author's specification. Review them before relying on them.

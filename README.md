[![GDS Viewer](https://img.shields.io/badge/GDS_Viewer-0072CE?style=flat&logo=data%3Aimage%2Fsvg%2Bxml%3Bbase64%2CPHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjIwMCA5MCAyODIgMjgyIj48cGF0aCBmaWxsPSIjZmZmIiBkPSJNMzQxLDk2LjRjLTQ0LjUsMC04My45LDIxLjktMTA4LjEsNTUuNWMtNy45LDExLTE0LjIsMjMuMi0xOC41LDM2LjRoMjEuNmg1Mi4xdjkwLjFoMzkuM3YtMjQuM2gyMi43djg3LjhjLTMsMC4zLTYuMSwwLjQtOS4yLDAuNGMtNjIuMiwwLTExMi44LTUwLjYtMTEyLjgtMTEyLjhjMC0xMC4zLDEuNC0yMC4yLDQtMjkuNmgtMjFjLTIuMiw5LjUtMy4zLDE5LjQtMy4zLDI5LjZjMCw3My40LDU5LjcsMTMzLjEsMTMzLjEsMTMzLjFjMy4xLDAsNi4xLTAuMSw5LjItMC4zYzEuNy0wLjEsMy40LTAuMyw1LjEtMC41YzAuMSwwLDAuMywwLDAuNCwwYzExLjgtMS4zLDIzLjEtNC4xLDMzLjgtOC4zdjBjMCwwLDAsMCwwLDB2LTk5LjRINDI4di0zNi40SDMyNy41di0yOS41SDM2NnYtMzYuNEgyNTkuM2MyMC41LTIxLjYsNDkuNi0zNS4xLDgxLjctMzUuMWM2Mi4yLDAsMTEyLjgsNTAuNiwxMTIuOCwxMTIuOGMwLDQwLjEtMjEsNzUuNC01Mi42LDk1LjR2MjMuNGM0My4zLTIyLDczLTY3LDczLTExOC44QzQ3NC4xLDE1Ni4xLDQxNC40LDk2LjQsMzQxLDk2LjR6Ii8%2BPC9zdmc%2B)](https://gds-viewer.tinytapeout.com/?pdk=ihp-sg13cmos5l&model=https%3A%2F%2Fa0ax.github.io%2Ftt_um_a0ax_matte%2F%2Ftinytapeout.oas) [![GDS Explorer](https://img.shields.io/badge/GDS_Explorer-7ed741?style=flat&logo=data%3Aimage%2Fsvg%2Bxml%3Bbase64%2CPHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjIwMCA5MCAyODIgMjgyIj48cGF0aCBmaWxsPSIjZmZmIiBkPSJNMzQxLDk2LjRjLTQ0LjUsMC04My45LDIxLjktMTA4LjEsNTUuNWMtNy45LDExLTE0LjIsMjMuMi0xOC41LDM2LjRoMjEuNmg1Mi4xdjkwLjFoMzkuM3YtMjQuM2gyMi43djg3LjhjLTMsMC4zLTYuMSwwLjQtOS4yLDAuNGMtNjIuMiwwLTExMi44LTUwLjYtMTEyLjgtMTEyLjhjMC0xMC4zLDEuNC0yMC4yLDQtMjkuNmgtMjFjLTIuMiw5LjUtMy4zLDE5LjQtMy4zLDI5LjZjMCw3My40LDU5LjcsMTMzLjEsMTMzLjEsMTMzLjFjMy4xLDAsNi4xLTAuMSw5LjItMC4zYzEuNy0wLjEsMy40LTAuMyw1LjEtMC41YzAuMSwwLDAuMywwLDAuNCwwYzExLjgtMS4zLDIzLjEtNC4xLDMzLjgtOC4zdjBjMCwwLDAsMCwwLDB2LTk5LjRINDI4di0zNi40SDMyNy41di0yOS41SDM2NnYtMzYuNEgyNTkuM2MyMC41LTIxLjYsNDkuNi0zNS4xLDgxLjctMzUuMWM2Mi4yLDAsMTEyLjgsNTAuNiwxMTIuOCwxMTIuOGMwLDQwLjEtMjEsNzUuNC01Mi42LDk1LjR2MjMuNGM0My4zLTIyLDczLTY3LDczLTExOC44QzQ3NC4xLDE1Ni4xLDQxNC40LDk2LjQsMzQxLDk2LjR6Ii8%2BPC9zdmc%2B)](https://gds-explorer.tinytapeout.com/viewer?file=https://a0ax.github.io/tt_um_a0ax_matte/tinytapeout.oas&pdk=ihp-sg13cmos5l) <p align="center">
  <span style="display:inline-block;width:1px;height:18px;background:#8b949e;vertical-align:middle;margin:0 8px;"></span>
</p> ![](../../workflows/gds/badge.svg) ![](../../workflows/docs/badge.svg) ![](../../workflows/test/badge.svg)

# MATTE (Match-action Timed Transaction Engine) 

MATTE is a programmable protocol emulator for Tiny Tapeout with built-in support for fault injection, timing assertions and trace capture. These use the same rulesets that implement the protocol itself, which means no separate debug hardware is needed to define a fault/check.

This is a submission to the Jane Street Tiny Tapeout Protocol Emulator Competition using the IHP 130nm CMOS5L process.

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

#!/usr/bin/env python3
"""Writes the SPI controller and target programs for all four modes (1 MHz)."""
import pathlib


def controller(cpol, cpha):
    idle, act = cpol, 1 - cpol
    lead, trail = [f"sclk={act}"], [f"sclk={idle}"]
    head = f"""# SPI controller mode {cpol * 2 + cpha}: SCLK=uo0 MOSI=uo1 CS_N=uo2 MISO=ui0, MSB first.
program: {{name: spi_controller_mode{cpol * 2 + cpha}, clock_hz: 40000000, initial_state: INIT}}
states: {{INIT: 0, SETUP: 1, LOW: 2, HIGH: 3, {"TAIL: 4, " if cpha == 0 else ""}END: 5, DONE: 6}}
registers: {{t0: {{period: 500ns}}, tx_data: 0xA7, cnt_compare: 8}}
rules:
  - name: init
    when: {{state: INIT, events: {{all: [tick]}}}}
    then: {{state: SETUP, set: {{uo0: {idle}, uo2: 1}}, tx: {{op: load}}, cnt: clear, t0: load}}
"""
    out = "tx: {op: shift_left, to: uo1}"
    sample = "rx: {op: shift_left, from: ui0}, cnt: inc"

    def rule(name, state, event, then):
        return (f"  - name: {name}\n    when: {{state: {state}, events: {{all: [{event}]}}}}\n"
                f"    then: {{{then}}}\n")

    if cpha == 0:
        body = (rule("select", "SETUP", "t0_zero", f"state: LOW, set: {{uo2: 0}}, {out}, t0: load") +
                rule("leading", "LOW", "t0_zero", f"state: HIGH, set: {{uo0: {act}}}, {sample}, t0: load") +
                rule("trailing", "HIGH", "t0_zero", f"state: LOW, set: {{uo0: {idle}}}, {out}, t0: load") +
                rule("last", "HIGH", "cnt_match", "state: TAIL") +
                rule("final_edge", "TAIL", "t0_zero", f"state: END, set: {{uo0: {idle}}}, t0: load"))
    else:
        body = (rule("select", "SETUP", "t0_zero", "state: LOW, set: {uo2: 0}, t0: load") +
                rule("leading", "LOW", "t0_zero", f"state: HIGH, set: {{uo0: {act}}}, {out}, t0: load") +
                rule("trailing", "HIGH", "t0_zero", f"state: LOW, set: {{uo0: {idle}}}, {sample}, t0: load") +
                rule("last", "LOW", "cnt_match", "state: END"))
    return head + body + rule("deselect", "END", "t0_zero", "state: DONE, set: {uo2: 1}")


def target(cpol, cpha):
    lead, trail = ("rising", "falling") if cpol == 0 else ("falling", "rising")
    sample_edge, shift_edge = (lead, trail) if cpha == 0 else (trail, lead)
    first = "ARM" if cpha == 0 else "XFER"
    text = f"""# SPI target mode {cpol * 2 + cpha}: SCLK=ui0 MOSI=ui1 CS_N=ui2 MISO=uo0, MSB first.
program: {{name: spi_target_mode{cpol * 2 + cpha}, clock_hz: 40000000, initial_state: IDLE}}
states: {{IDLE: 0, {"ARM: 1, " if cpha == 0 else ""}XFER: 2}}
registers: {{tx_data: 0x3C}}
rules:
  - name: selected
    when: {{state: IDLE, events: {{all: [ui2.falling]}}}}
    then: {{state: {first}, tx: {{op: load}}, rx: {{op: clear}}}}
"""
    if cpha == 0:
        text += """  - name: first_bit
    when: {state: ARM, events: {all: [tick]}}
    then: {state: XFER, tx: {op: shift_left, to: uo0}}
"""
    text += f"""  - name: sample
    when: {{state: XFER, events: {{all: [ui0.{sample_edge}]}}}}
    then: {{rx: {{op: shift_left, from: ui1}}}}
  - name: shift
    when: {{state: XFER, events: {{all: [ui0.{shift_edge}]}}}}
    then: {{tx: {{op: shift_left, to: uo0}}}}
  - name: deselected
    when: {{state: {"[ARM, XFER]" if cpha == 0 else "XFER"}, events: {{all: [ui2.rising]}}}}
    then: {{state: IDLE, trace: mark}}
"""
    return text


if __name__ == "__main__":
    here = pathlib.Path(__file__).parent
    for cpol in (0, 1):
        for cpha in (0, 1):
            (here / f"controller_mode{cpol * 2 + cpha}.yaml").write_text(controller(cpol, cpha))
            (here / f"target_mode{cpol * 2 + cpha}.yaml").write_text(target(cpol, cpha))

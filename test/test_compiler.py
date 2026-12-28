"""Compiler unit tests (pytest, no simulator). Expected bit positions are typed in
from the specification (section 17), independently of the encoder."""
import json
import pathlib

import pytest

from mattec.cli import main
from mattec.compiler import compile_program, write_outputs
from mattec.parser import CompileError, parse
from mattec.rule_decoder import decode
from mattec.rule_encoder import blank_rule, encode
from mattec.spi_transport import Host, crc16, frame
from mattec.static_analysis import lint

ROOT = pathlib.Path(__file__).resolve().parent.parent
LSB = dict(state_val=203, state_mask=198, event_val=162, event_mask=126, level_val=111,
           level_mask=96, priority=92, next_state=87, update_state_en=86, uo_action_mask=78,
           uo_out_val=70, uio_action_mask=62, uio_out_val=54, uio_oe_val=46, t0_cmd=44,
           t1_cmd=42, tx_op=39, tx_route_en=38, tx_pin_sel=34, rx_op=31, rx_pin_sel=27,
           cnt_op=24, cnt_imm=16, fault_set=8, trace_cmd=6, fault_override=5, one_shot=4)


@pytest.mark.parametrize("field", LSB)
def test_field_position(field):
    record = encode(blank_rule() | {field: 1})
    assert record == (1 << LSB[field]).to_bytes(26, "big")
    assert decode(record)[field] == 1


def test_field_overflow_and_length():
    with pytest.raises(ValueError):
        encode(blank_rule() | {"priority": 16})
    with pytest.raises(ValueError):
        decode(bytes(25))


def test_crc_and_frame():
    assert crc16(b"123456789") == 0x29B1
    assert crc16(frame(5)) == 0


def program(rules, extra=""):
    return f"""program: {{name: t, initial_state: A}}
states: {{A: 0, B: 1}}
{extra}
rules:
{rules}"""


def codes(source):
    return {d["code"] for d in lint(parse(source))}


GO = "  - {name: go, when: {events: {all: [tick]}}, then: {state: B}}\n"


@pytest.mark.parametrize("code,source", [
    ("empty", program("  []")),
    ("too-many-rules", program(GO * 17)),
    ("unreachable-state", program("  - {name: a, when: {state: A}, then: {set: {uo0: 1}}}")),
    ("terminal-state", program(GO)),
    ("unreachable-rule", program("  - {name: a, when: {state: B}, then: {set: {uo0: 1}}}")),
    ("route-conflict", program("  - {name: a, when: {events: {all: [tick]}}, "
                               "then: {set: {uo0: 1}, tx: {to: uo0}}}")),
    ("load-and-route", program("  - {name: a, when: {events: {all: [tick]}}, "
                               "then: {tx: {op: load, to: uo0}}}")),
    ("input-only", program("  - {name: a, when: {events: {all: [tick]}}, then: {set: {uio0: 1}}}",
                           "pin_modes: {uio0: input}")),
    ("uo7-reserved", program("  - {name: a, when: {events: {all: [tick]}}, then: {set: {uo7: 1}}}",
                             "options: {fault_to_uo7: true}")),
    ("fault-injection", program("  - {name: a, fault_override: true, "
                                "when: {events: {all: [tick]}}, then: {set: {uo0: 0}}}")),
    ("repeats", program("  - {name: a, when: {state: A}, then: {cnt: inc}}")),
    ("overlap", program("  - {name: a, when: {events: {all: [tick]}}, then: {cnt: inc}}\n"
                        "  - {name: b, when: {events: {all: [tick]}}, then: {cnt: dec}}")),
])
def test_lint(code, source):
    assert code in codes(source)


def test_no_overlap_for_opposite_edges():
    rules = ("  - {name: a, when: {events: {all: [ui0.rising]}}, then: {cnt: inc}}\n"
             "  - {name: b, when: {events: {all: [ui0.falling]}}, then: {cnt: dec}}")
    assert "overlap" not in codes(program(rules))


@pytest.mark.parametrize("source", [
    program(GO.replace("state: B", "state: C")),
    program(GO.replace("tick", "nonsense")),
    program(GO, "registers: {t0: {cycles: 16777216}}"),
    program(GO, "registers: {t0: {time: -1us}}"),
    program(GO, "registers: {tx_data: 256}"),
    program(GO.replace("name: go,", "name: go, priority: 16,")),
    program(GO, "bogus_key: 1"),
    program(GO).replace("B: 1", "B: 0"),
])
def test_rejected(source):
    with pytest.raises(CompileError):
        parse(source)


def test_timing_rounds_up():
    p = parse(program(GO, "registers: {t0: {time: 100ns}, t1: {period: 100ns}}"))
    assert (p["regs"]["t0_preset"], p["regs"]["t1_preset"]) == (4, 3)
    p = parse(program(GO, "registers: {t0: {time: 101ns}}"))
    assert p["regs"]["t0_preset"] == 4


def test_sorting_and_expansion():
    p = parse(program("  - {name: lo, priority: 1, when: {state: [A, B]}, then: {cnt: inc}}\n"
                      "  - {name: hi, priority: 9, when: {events: {any: [t0_zero, t1_zero]}}, "
                      "then: {cnt: dec}}"))
    assert p["names"] == ["hi", "hi", "lo", "lo"]


def test_reproducible_outputs(tmp_path):
    source = (ROOT / "examples/i2c/i2c_write.yaml").read_text()
    for name in ("a", "b"):
        write_outputs(compile_program(source), tmp_path / name)
    files = sorted(f.name for f in (tmp_path / "a").iterdir())
    assert files == ["config.json", "disassembly.txt", "lint_report.json", "program.bin",
                     "program_summary.txt", "rules.bin"]
    for name in files:
        assert (tmp_path / "a" / name).read_bytes() == (tmp_path / "b" / name).read_bytes()
    assert json.loads((tmp_path / "a/config.json").read_text())["registers"]["uio_mode"] == 5


def test_cli(tmp_path, capsys):
    source = str(ROOT / "examples/uart/uart_tx.yaml")
    assert main(["lint", source]) == 0
    assert main(["compile", source, "-o", str(tmp_path)]) == 0
    assert main(["disasm", str(tmp_path / "rules.bin")]) == 0
    assert main(["simulate", source, "--cycles", "2000"]) == 0
    assert "uo=" in capsys.readouterr().out
    assert main(["compile", str(tmp_path / "rules.bin")]) == 1


def test_host_checks_response_crc():
    good = Host(lambda tx: bytes(3) + bytes(4) + crc16(bytes(4)).to_bytes(2, "big"))
    assert good.read_reg(0) == 0
    bad = Host(lambda tx: bytes(len(tx)))
    with pytest.raises(IOError):
        bad.read_reg(0)


def test_tx_data_list():
    p = parse(program(GO, "registers: {tx_data: [1, 2, 3]}\noptions: {tx_more_to_ui6: true}"))
    assert p["regs"]["tx_data"] == 0x030201 and p["regs"]["options"] == 0b101010
    with pytest.raises(CompileError):
        parse(program(GO, "registers: {tx_data: [1, 2, 3, 4, 5]}"))

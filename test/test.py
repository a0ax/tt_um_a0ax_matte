"""Directed tests: configuration protocol, safety and control."""
import cocotb
from cocotb.triggers import ClockCycles, FallingEdge

from common import GATES, Chip
from mattec.parser import parse
from mattec.rule_encoder import encode
from mattec.spi_transport import crc16, frame

DRIVE_ALL = """
program: {name: t, initial_state: A}
states: {A: 0}
rules:
  - name: drive
    when: {events: {all: [tick]}}
    then: {set: {uo0: 1, uo7: 1, uio0: 1, uio1: 0, uio2: 1, uio3: 0, uio4: 1,
                 uio5: 0, uio6: 1, uio7: 0}}
"""


def program():
    p = parse(DRIVE_ALL)
    return [encode(r) for r in p["rules"]], p["regs"]


@cocotb.test()
async def config_protocol(dut):
    chip = Chip(dut)
    await chip.reset()
    assert (await chip.status())["valid"] == 0
    rec, _ = program()

    await chip.cmd(0x05)                                  # COMMIT with no rules
    assert (await chip.status())["faults"] == 4
    await chip.cmd(0x0C)

    good = frame(0x02, 3, *rec[0])
    for bad in (good[:-1] + bytes([good[-1] ^ 1]), good[:-1], good + b"\0",
                frame(0x02, 16, *rec[0]), frame(0x7F), frame(0x08, 0x06, 0, 0, 0, 64),
                frame(0x02, 3, *rec[0][:-1], rec[0][-1] | 1)):
        await chip.xfer(bad)
        s = await chip.status()
        assert s["valid"] == 0 and s["faults"] == 4, bad.hex()
        await chip.cmd(0x0C)
    await chip.xfer(good, extra_bits=3)                    # CS rises mid-byte
    assert (await chip.status())["valid"] == 0
    await chip.cmd(0x0C)

    await chip.cmd(0x06)                                   # START before COMMIT
    assert (await chip.status())["faults"] == 4
    await chip.cmd(0x0C)

    await chip.xfer(good)
    assert (await chip.status())["valid"] == 8
    data, ok = await chip.read((0x03, 3, 0), 26)
    assert ok and data == rec[0]
    data, ok = await chip.read((0x03, 20, 0), 26)
    assert not ok and data == bytes(26)
    data, ok = await chip.read((0x0B, 0, 0), 6)
    assert not ok and data == bytes(6)
    await chip.cmd(0x0C)

    for addr, val in enumerate([0x123456, 0x0ABCDE, 0xA5C3F00D, 8, 17, 0xE4E4, 0x25]):
        await chip.cmd(0x08, addr, *val.to_bytes(4, "big"))
        assert await chip.reg(addr) == val
    assert (await chip.status())["faults"] == 0
    assert crc16(b"123456789") == 0x29B1                   # CCITT-FALSE check value

    await chip.cmd(0x05)
    assert (await chip.status())["flags"] & 1
    await chip.cmd(0x04, 3)                                # DISABLE invalidates
    s = await chip.status()
    assert s["valid"] == 0 and not s["flags"] & 1
    await chip.xfer(good)
    await chip.cmd(0x01)                                   # CLEAR_PROGRAM
    assert (await chip.status())["valid"] == 0


@cocotb.test()
async def pin_modes_and_stop(dut):
    """Every electrical mode, ena, config entry and fault-to-uo7."""
    chip = Chip(dut)
    await chip.reset()
    rec, regs = program()

    async def settle():
        await ClockCycles(dut.clk, 8)
        await FallingEdge(dut.clk)
        return int(dut.uo_out.value), int(dut.uio_out.value), int(dut.uio_oe.value)

    # requested data 0b01010101 with OE on every uio pin
    expect = {0x0000: (0x55, 0xFF), 0x5555: (0x00, 0xAA), 0xAAAA: (0xFF, 0x55),
              0xFFFF: (None, 0x00)}
    for mode, (out, oe) in expect.items():
        regs["uio_mode"] = mode
        await chip.load(rec, regs)
        await chip.cmd(0x06)
        await FallingEdge(dut.clk)
        dut.ui_in.value = 0
        uo, got_out, got_oe = await settle()
        assert got_oe == oe and uo == 0x81, (hex(mode), uo, got_oe)
        if out is not None:
            assert got_out == out
        if mode != 0xFFFF:
            dut.ena.value = 0
            assert await settle() == (0, 0, 0)
            dut.ena.value = 1
            assert await settle() == (0, 0, 0), "ena must clear run enable"
        await chip.to_config()
        assert int(dut.uio_oe.value) == 0
        s = await chip.status()
        assert not s["flags"] & 2 and bool(s["faults"] & 8) == (mode == 0xFFFF)
        await chip.cmd(0x0C)

    regs["uio_mode"], regs["options"] = 0xFFFF, 3          # FAULT_TO_UO7
    await chip.load(rec, regs)
    await chip.cmd(0x06)
    await FallingEdge(dut.clk)
    dut.ui_in.value = 0
    assert (await settle())[0] == 0x81                     # ILLEGAL_ACTION raises uo7
    await chip.to_config()
    await chip.cmd(0x07)
    await FallingEdge(dut.clk)
    dut.ui_in.value = 0
    assert await settle() == (0, 0, 0)


@cocotb.test()
async def commit_needs_priority_order(dut):
    chip = Chip(dut)
    await chip.reset()
    p = parse(DRIVE_ALL)
    low = encode(p["rules"][0] | {"priority": 3})
    high = encode(p["rules"][0] | {"priority": 9})
    for slots, ok in (((low, high), False), ((high, low), True), ((high, high), True)):
        await chip.cmd(0x02, 1, *slots[0])                 # gaps between slots are fine
        await chip.cmd(0x02, 5, *slots[1])
        await chip.cmd(0x0C)
        await chip.cmd(0x05)
        s = await chip.status()
        assert bool(s["flags"] & 1) == ok and s["faults"] == (0 if ok else 4)


@cocotb.test()
async def one_shot_fires_once(dut):
    """A one-shot rule fires exactly once per START, however long it keeps matching."""
    chip = Chip(dut)
    await chip.reset()
    p = parse("""
program: {name: t, initial_state: A}
states: {A: 0}
rules:
  - {name: once, one_shot: true, when: {events: {all: [tick]}}, then: {cnt: inc}}
""")
    records = [encode(r) for r in p["rules"]]
    for _ in range(2):                       # START must rearm it
        await chip.run_program(records, p["regs"])
        for _ in range(20):
            await chip.step(0, 0)
        await chip.to_config()
        assert (await chip.status())["cnt"] == 1


@cocotb.test()
async def rule_ring_keeps_every_slot(dut):
    """Fill all slots, read them in scattered order, rewrite one: nothing moves."""
    chip = Chip(dut)
    await chip.reset()
    records = [encode(parse(DRIVE_ALL)["rules"][0] | {"priority": 15 - i, "next_state": i,
                                                     "cnt_imm": 17 * i}) for i in range(16)]
    for i in (5, 0, 15, 1, 14, 2, 13, 3, 12, 4, 11, 6, 10, 7, 9, 8):
        await chip.cmd(0x02, i, *records[i])
    for i in (15, 0, 7, 7, 1, 14):
        data, ok = await chip.read((0x03, i, 0), 26)
        assert ok and data == records[i], i
    await chip.cmd(0x02, 9, *records[9])
    for i in range(16):
        data, ok = await chip.read((0x03, i, 0), 26)
        assert ok and data == records[i], i
    await chip.cmd(0x05)
    s = await chip.status()
    assert s["flags"] & 1 and s["valid"] == 0xFFFF and s["faults"] == 0


@cocotb.test(skip=GATES)
async def override_needs_option(dut):
    chip = Chip(dut)
    await chip.reset()
    p = parse(DRIVE_ALL)
    p["rules"][0]["fault_override"] = 1
    rec = encode(p["rules"][0])
    await chip.cmd(0x02, 0, *rec)
    assert (await chip.status())["valid"] == 0
    await chip.cmd(0x08, 6, 0, 0, 0, 6)
    await chip.cmd(0x02, 0, *rec)
    assert (await chip.status())["valid"] == 1
    await chip.cmd(0x08, 6, 0, 0, 0, 2)                    # disable injection again
    await chip.cmd(0x0C)
    await chip.cmd(0x05)
    s = await chip.status()
    assert not s["flags"] & 1 and s["faults"] == 4

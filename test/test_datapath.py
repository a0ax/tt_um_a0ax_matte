"""Directed tests with hand-written expected values (independent of the model)."""
import cocotb
from cocotb.triggers import ClockCycles, FallingEdge

from common import Chip
from mattec.compiler import compile_program


def build(rules, registers="{}", extra=""):
    return compile_program(f"""program: {{name: t, initial_state: A}}
states: {{A: 0, B: 1, C: 2}}
registers: {registers}
{extra}
rules:
{rules}""")


async def boot(dut, p, **pins):
    chip = Chip(dut)
    await chip.reset()
    await chip.run_program(p["records"], p["regs"], **pins)
    return chip


async def run(chip, cycles, ui=0):
    return [(await chip.step(ui, 0))[0] for _ in range(cycles)]


async def pulse(chip, bit, n=1):
    for _ in range(n):
        await run(chip, 3, 1 << bit)
        await run(chip, 3, 0)


def first(wave, bit):
    return next((i for i, v in enumerate(wave) if v >> bit & 1), None)


TIMER = """
  - {name: go, when: {state: A, events: {all: [tick]}},
     then: {state: B, set: {uo0: 1}, t0: load, t1: load}}
  - {name: done, when: {events: {all: [t0_zero]}}, then: {set: {uo1: 1}}}
  - {name: other, one_shot: true, when: {events: {all: [t1_zero]}}, then: {%s}}
"""


@cocotb.test()
async def timer_commands(dut):
    """Expiry is preset+1 cycles after the load; stop/clear cancel; reload restarts."""
    for action, expected in (("set: {uo2: 1}", 13), ("t0: stop", None), ("t0: clear", None),
                             ("t0: load", 6 + 13)):
        p = build(TIMER % action, "{t0: 12, t1: 5}")
        chip = await boot(dut, p)
        wave = await run(chip, 60)
        start, end = first(wave, 0), first(wave, 1)
        assert (None if end is None else end - start) == expected, (action, start, end)
        await chip.to_config()


@cocotb.test()
async def zero_preset_never_expires(dut):
    chip = await boot(dut, build(TIMER % "set: {uo2: 1}", "{t0: 0, t1: 5}"))
    wave = await run(chip, 40)
    assert first(wave, 1) is None and first(wave, 2) is not None


@cocotb.test()
async def tx_shift_both_directions(dut):
    for op, order in (("shift_left", range(7, -1, -1)), ("shift_right", range(8))):
        p = build(f"""
  - {{name: load, when: {{state: A, events: {{all: [tick]}}}}, then: {{state: B, tx: {{op: load}}, t0: load}}}}
  - {{name: odd, when: {{state: B, events: {{all: [t0_zero]}}}},
      then: {{state: C, tx: {{op: {op}, to: uo0}}, set: {{uo1: 1}}, t0: load}}}}
  - {{name: even, when: {{state: C, events: {{all: [t0_zero]}}}},
      then: {{state: B, tx: {{op: {op}, to: uo0}}, set: {{uo1: 0}}, t0: load}}}}
""", "{t0: 3, tx_data: 0xB4}")
        chip = await boot(dut, p)
        bits, strobe = [], 0
        for uo in await run(chip, 60):
            if uo >> 1 & 1 != strobe:
                strobe ^= 1
                bits.append(uo & 1)
        assert bits[:10] == [0xB4 >> i & 1 for i in order] + [0, 0], (op, bits)
        await chip.to_config()


@cocotb.test()
async def rx_shift_both_directions(dut):
    stream = [1, 0, 1, 1, 0, 0, 1, 0]
    for op, expected in (("shift_left", 0xB2), ("shift_right", 0x4D)):
        p = build(f"  - {{name: s, when: {{events: {{all: [ui1.rising]}}}}, "
                  f"then: {{rx: {{op: {op}, from: ui0}}}}}}")
        chip = await boot(dut, p)
        for bit in stream:
            await run(chip, 3, bit)
            await run(chip, 3, bit | 2)
            await run(chip, 3, bit)
        await chip.to_config()
        assert await chip.reg(7) == expected, op


@cocotb.test()
async def counter_wrap_zero_match(dut):
    p = build("""
  - {name: init, when: {state: A, events: {all: [tick]}}, then: {state: B, cnt: {load: 254}}}
  - {name: up, when: {events: {all: [ui0.rising]}}, then: {cnt: inc}}
  - {name: down, when: {events: {all: [ui1.rising]}}, then: {cnt: dec}}
  - {name: z, when: {events: {all: [cnt_zero]}}, then: {set: {uo0: 1}}}
  - {name: m, when: {events: {all: [cnt_match]}}, then: {set: {uo1: 1}}}
""", "{cnt_compare: 255}")
    chip = await boot(dut, p)
    await run(chip, 5)
    for bit, count, flags, value in ((0, 1, 2, 255), (0, 1, 3, 0), (1, 1, 3, 255), (0, 2, 3, 1)):
        await pulse(chip, bit, count)
        assert (await run(chip, 1))[0] & 3 == flags
        assert int(dut.uo_out.value) & 3 == flags
        model_cnt = chip.model.cnt
        assert model_cnt == value, (model_cnt, value)
    await chip.to_config()
    assert (await chip.status())["cnt"] == 1


@cocotb.test()
async def arbitration(dut):
    """Priority, slot tie-break, independent resources, conflict flag, override."""
    two = """
  - {name: a, priority: %d, when: {events: {all: [ui0.rising]}}, then: {set: {uo0: 1, uo1: 1}}}
  - {name: b, priority: %d, when: {events: {all: [ui0.rising]}}, then: {set: {uo0: 0, uo2: 1}}}
"""
    for pa, pb, expected in ((5, 2, 0b111), (2, 5, 0b110), (3, 3, 0b111)):
        chip = await boot(dut, build(two % (pa, pb)))
        await pulse(chip, 0)
        assert (await run(chip, 1))[0] == expected, (pa, pb)
        await chip.to_config()
        assert (await chip.status())["faults"] == 1
        await chip.cmd(0x0C)
    p = build("""
  - {name: a, priority: 15, when: {events: {all: [ui0.rising]}}, then: {set: {uo0: 1, uo1: 1}}}
  - {name: b, fault_override: true, when: {events: {all: [ui0.rising]}}, then: {set: {uo0: 0}}}
""", extra="options: {fault_injection: true}")
    chip = await boot(dut, p)
    await pulse(chip, 0)
    assert (await run(chip, 1))[0] == 0b010
    await chip.to_config()
    assert (await chip.status())["faults"] == 0


@cocotb.test()
async def trace_freeze_unfreeze_overflow(dut):
    p = build("""
  - {name: f, when: {events: {all: [ui1.rising]}}, then: {trace: freeze}}
  - {name: u, when: {events: {all: [ui2.rising]}}, then: {trace: unfreeze}}
""")
    chip = await boot(dut, p)
    await run(chip, 4)
    for i in range(10):                      # edges every 5 cycles
        await run(chip, 5, i & 1 ^ 1)
    await run(chip, 5, 2)                    # freeze (this edge is still captured)
    for i in range(8):
        await run(chip, 5, 2 | i & 1 ^ 1)
    frozen_count = len(chip.model.trace)
    assert frozen_count == 11
    await run(chip, 5, 6)                    # unfreeze
    for i in range(20):
        await run(chip, 5, 6 | i & 1 ^ 1)
    await chip.to_config()
    s = await chip.status()
    assert s["count"] == 16 and s["flags"] & 0x20 and s["faults"] == 2
    entries = await chip.read_trace()
    assert [e >> 32 for e in entries[-8:]] == [5] * 8


@cocotb.test()
async def reset_and_mode_protection(dut):
    p = build("  - {name: a, when: {events: {all: [tick]}}, then: {set: {uo0: 1}}}")
    chip = Chip(dut)
    await chip.reset()
    await chip.load(p["records"], p["regs"])
    assert (await chip.status())["flags"] & 1

    # CLEAR_PROGRAM bit-banged with configuration mode off must do nothing
    from mattec.spi_transport import frame
    await FallingEdge(dut.clk)
    for byte in frame(0x01):
        for i in range(7, -1, -1):
            for sclk in (0, 1):
                dut.ui_in.value = (byte >> i & 1) << 1 | sclk
                await ClockCycles(dut.clk, 4)
    dut.ui_in.value = 0x84
    await ClockCycles(dut.clk, 8)
    s = await chip.status()
    assert s["valid"] == 1 and s["flags"] & 1

    dut.rst_n.value = 0
    await ClockCycles(dut.clk, 4)
    dut.rst_n.value = 1
    await ClockCycles(dut.clk, 8)
    s = await chip.status()
    assert s["valid"] == 0 and s["flags"] & 0x7F == 0 and s["faults"] == 0

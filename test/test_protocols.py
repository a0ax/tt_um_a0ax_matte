"""The protocol demonstrations. Every cycle is also checked against the model."""
import cocotb

from common import Chip, example

BIT = 347  # 115200 baud at 40 MHz (40e6/115200 = 347.2)


def uart_wave(byte, stop=1):
    bits = [0] + [byte >> i & 1 for i in range(8)] + [stop]
    return [b for b in bits for _ in range(BIT)]


async def capture_uart(chip, cycles, ui=0, device=None):
    """Run and return the uo0 waveform. `device` maps the waveform so far to ui bits."""
    wave = []
    for _ in range(cycles):
        extra = device(wave) if device else 0
        uo, _, _ = await chip.step(ui | extra, 0)
        wave.append(uo & 1)
    return wave


def decode_uart(wave, start_from=100):
    start = next(i for i in range(start_from, len(wave)) if wave[i] == 0)
    bits = [wave[start + BIT // 2 + n * BIT] for n in range(10)]
    return sum(b << i for i, b in enumerate(bits[1:9])), bits[0], bits[9]


@cocotb.test()
async def uart_tx(dut):
    chip = Chip(dut)
    await chip.reset()
    p = example("uart/uart_tx.yaml")
    await chip.run_program(p["records"], p["regs"])
    wave = await capture_uart(chip, 12 * BIT)
    assert decode_uart(wave) == (0x5A, 0, 1)


@cocotb.test()
async def uart_rx_and_framing_error(dut):
    chip = Chip(dut)
    await chip.reset()
    p = example("uart/uart_rx.yaml")
    for byte, stop in ((0xC3, 1), (0x96, 0)):
        await chip.run_program(p["records"], p["regs"], ui=1)
        for level in [1] * 100 + uart_wave(byte, stop) + [1] * BIT:
            await chip.step(level, 0)
        await chip.to_config()
        assert await chip.reg(7) == byte
        assert (await chip.status())["faults"] == (0 if stop else 0x10)
        await chip.cmd(0x0C)


async def spi_controller(dut, mode):
    cpol, cpha = mode >> 1, mode & 1
    chip = Chip(dut)
    await chip.reset()
    p = example(f"spi/controller_mode{mode}.yaml")
    await chip.run_program(p["records"], p["regs"])
    reply, got, prev, miso, n = 0x6B, [], None, 0, 0
    for _ in range(800):
        uo, _, _ = await chip.step(miso, 0)
        sclk, mosi, cs_n = uo & 1, uo >> 1 & 1, uo >> 2 & 1
        if cs_n:
            prev = sclk
            miso, n = (reply >> 7 if cpha == 0 else 0), 0
            continue
        if prev is not None and sclk != prev:
            leading = sclk != cpol
            if leading != bool(cpha):           # sampling edge
                got.append(mosi)
                n += 1
            else:                               # device shifts
                idx = n if cpha == 0 else len(got)
                miso = reply >> (7 - idx) & 1 if idx < 8 else 0
        prev = sclk
    assert got[:8] == [0xA7 >> i & 1 for i in range(7, -1, -1)] and len(got) == 8, got
    await chip.to_config()
    assert await chip.reg(7) == reply


async def spi_target(dut, mode):
    cpol, cpha = mode >> 1, mode & 1
    chip = Chip(dut)
    await chip.reset()
    p = example(f"spi/target_mode{mode}.yaml")
    idle = cpol | 4
    await chip.run_program(p["records"], p["regs"], ui=idle)
    sent, got = 0xD2, []

    async def hold(sclk, mosi, cs_n, n=30):
        uo = 0
        for _ in range(n):
            uo, _, _ = await chip.step(sclk | mosi << 1 | cs_n << 2, 0)
        return uo & 1

    await hold(cpol, 0, 1)
    await hold(cpol, sent >> 7, 0)
    for i in range(7, -1, -1):
        bit = sent >> i & 1
        if cpha == 0:
            miso = await hold(cpol, bit, 0)
            got.append(miso)
            await hold(1 - cpol, bit, 0)
        else:
            await hold(1 - cpol, bit, 0)
            got.append(await hold(cpol, bit, 0))
    await hold(cpol, 0, 0)
    await hold(cpol, 0, 1)
    assert got == [0x3C >> i & 1 for i in range(7, -1, -1)], got
    await chip.to_config()
    assert await chip.reg(7) == sent


@cocotb.test()
async def spi_controller_mode0(dut):
    await spi_controller(dut, 0)


@cocotb.test()
async def spi_controller_mode1(dut):
    await spi_controller(dut, 1)


@cocotb.test()
async def spi_controller_mode2(dut):
    await spi_controller(dut, 2)


@cocotb.test()
async def spi_controller_mode3(dut):
    await spi_controller(dut, 3)


@cocotb.test()
async def spi_target_mode0(dut):
    await spi_target(dut, 0)


@cocotb.test()
async def spi_target_mode1(dut):
    await spi_target(dut, 1)


@cocotb.test()
async def spi_target_mode2(dut):
    await spi_target(dut, 2)


@cocotb.test()
async def spi_target_mode3(dut):
    await spi_target(dut, 3)


async def i2c(dut, ack, stretch, program="write", reply=None, sent=(0xA0, 0x10, 0x5A), **regs):
    chip = Chip(dut)
    await chip.reset()
    p = example(f"i2c/i2c_{program}.yaml", **regs)
    await chip.run_program(p["records"], p["regs"], uio=3)
    scl = sda = 1
    dev_scl = dev_sda = 1
    bits, events, falls, hold, rises, high_cycles = [], [], 0, 0, [], 0
    lows, fell = [], 0
    for cycle in range(9000 * len(sent)):
        _, out, oe = await chip.step(0, scl | sda << 1)
        assert not (oe & 3 & out), "open-drain pin drove high"
        new_scl = int(not oe & 1) & dev_scl
        new_sda = int(not oe >> 1 & 1) & dev_sda
        if scl and new_scl and sda != new_sda:
            events.append("START" if sda else "STOP")
        if not scl and new_scl:
            bits.append(new_sda)
            rises.append(cycle)
            lows.append(cycle - fell)
        if scl and not new_scl:
            falls += 1
            fell = cycle
            slot = (falls - 1) % 9              # 0..7 data, 8 ACK
            if reply is not None and 9 < falls <= 17:
                dev_sda = reply >> (17 - falls) & 1
            elif slot == 8 and (reply is None or falls == 9):
                dev_sda = 0 if ack else 1       # device's ACK
            else:
                dev_sda = 1
            if stretch and falls == 4:
                dev_scl, hold = 0, stretch
        if hold:
            hold -= 1
            if not hold:
                dev_scl = 1
        scl, sda = new_scl, new_sda
    assert events == ["START", "STOP"], events
    # nine bits per byte, then the rising edge that sets up STOP
    assert len(bits) == 9 * len(sent) + 1, len(bits)
    for n, byte in enumerate(sent):
        got = bits[9 * n:9 * n + 9]
        if reply is not None and n == 1:
            assert got == [reply >> i & 1 for i in range(7, -1, -1)] + [1], (got, "NACK after read")
        else:
            assert got == [byte >> i & 1 for i in range(7, -1, -1)] + [0 if ack else 1], (n, got)
    await chip.to_config()
    # bit 1 (TRACE_OVERFLOW) is expected: a transaction has more than 16 edges
    assert (await chip.status())["faults"] & ~2 == 0
    result = await chip.reg(7)
    if reply is None:
        assert result & 1 == (0 if ack else 1), "ACK bit is left in SR_RX"
    else:
        assert result == reply << 1 | 1, hex(result)
    periods = sorted(b - a for a, b in zip(rises, rises[1:]))
    return periods[0], min(lows[1:])


@cocotb.test()
async def i2c_100k_three_byte_write(dut):
    period, low = await i2c(dut, ack=True, stretch=0)
    assert period >= 400 and low >= 188, (period, low)     # 100 kHz, tLOW 4.7 us


@cocotb.test()
async def i2c_clock_stretch_and_nack(dut):
    await i2c(dut, ack=False, stretch=2000, sent=(0xA0,), tx_data=0xA0, options=0b1010)


@cocotb.test()
async def i2c_100k_read(dut):
    await i2c(dut, ack=True, stretch=0, program="read", reply=0x3C, sent=(0xA1, 0xFF))


@cocotb.test()
async def i2c_400k(dut):
    fast = dict(t0_preset=52, t1_preset=14)
    for program, reply, sent in (("write", None, (0xA0, 0x10, 0x5A)), ("read", 0xC5, (0xA1, 0xFF))):
        period, low = await i2c(dut, ack=True, stretch=0, program=program, reply=reply,
                                sent=sent, **fast)
        assert period >= 100 and low >= 52, (period, low)  # 400 kHz, tLOW 1.3 us


@cocotb.test()
async def onewire(dut):
    chip = Chip(dut)
    await chip.reset()
    p = example("onewire/onewire_write.yaml")
    await chip.run_program(p["records"], p["regs"], uio=4)
    line, low_for, lows, pull_from, pull_to = 1, 0, [], -1, -1
    for cycle in range(95000):
        _, out, oe = await chip.step(0, line << 2)
        master_low = bool(oe & 4) and not out & 4
        if master_low:
            low_for += 1
        elif low_for:
            lows.append(low_for)
            if low_for > 18600:                 # presence: 30 us later, 120 us long
                pull_from, pull_to = cycle + 1200, cycle + 6000
            low_for = 0
        line = 0 if master_low or pull_from <= cycle < pull_to else 1
    assert lows[0] >= 19200, "reset shorter than 480 us"
    slots = lows[1:]
    assert len(slots) == 8
    assert [int(n < 600) for n in slots] == [0xCC >> i & 1 for i in range(8)], slots
    await chip.to_config()
    s = await chip.status()
    assert s["faults"] & ~2 == 0 and s["state"] == 7


@cocotb.test()
async def fault_injection(dut):
    """Valid run, then injected run: device reacts, assertion, frozen trace, readback."""
    chip = Chip(dut)
    await chip.reset()
    p = example("fault_injection/uart_bad_stop.yaml")
    for inject in (0, 1):
        ui = inject << 1
        await chip.run_program(p["records"], p["regs"], ui=ui)

        def device(wave):
            start = next((i for i in range(100, len(wave)) if not wave[i]), None)
            if start is None or len(wave) <= start + BIT // 2 + 9 * BIT:
                return 0
            return 0 if wave[start + BIT // 2 + 9 * BIT] else 4   # ERR on ui2

        wave = await capture_uart(chip, 13 * BIT, ui, device)
        assert decode_uart(wave) == (0x5A, 0, 1 - inject)
        model_trace = list(chip.model.trace)
        await chip.to_config()
        s = await chip.status()
        assert s["faults"] == (0x10 if inject else 0)
        assert bool(s["flags"] & 0x10) == bool(inject), "trace frozen"
    trace = await chip.read_trace()
    assert trace == model_trace
    last = trace[-1]
    assert last >> 4 & 0x80 and last >> 17 & 4, "last entry shows the device error on ui2"
    await chip.cmd(0x0C)
    await chip.cmd(0x0D)
    assert (await chip.status())["count"] == 0

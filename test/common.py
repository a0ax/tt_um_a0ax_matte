"""Shared harness: clock, reset, configuration SPI and RTL/model lockstep."""
import os
import pathlib

from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, FallingEdge, ReadOnly, RisingEdge, Timer

from mattec.compiler import compile_program
from mattec.reference_model import Model
from mattec.rule_decoder import decode
from mattec.spi_transport import frame, upload_frames

ROOT = pathlib.Path(__file__).resolve().parent.parent
GATES = os.environ.get("GATES") == "yes"


class Chip:
    def __init__(self, dut):
        self.dut = dut
        self.model = None

    async def reset(self):
        import cocotb
        d = self.dut
        cocotb.start_soon(Clock(d.clk, 16666, unit="ps").start())
        d.ena.value, d.ui_in.value, d.uio_in.value = 1, 0x84, 0
        d.rst_n.value = 0
        await ClockCycles(d.clk, 5)
        d.rst_n.value = 1
        await ClockCycles(d.clk, 8)

    async def xfer(self, tx, extra_bits=0):
        """One SPI mode-0 transaction, SCLK = clk/8. Returns the MISO bytes."""
        d = self.dut

        async def pins(sclk, mosi, cs_n):
            d.ui_in.value = 0x80 | cs_n << 2 | mosi << 1 | sclk
            await ClockCycles(d.clk, 4)

        await FallingEdge(d.clk)
        await pins(0, 0, 0)
        rx = bytearray()
        bits = [b >> (7 - i) & 1 for b in tx for i in range(8)] + [0] * extra_bits
        acc = 0
        for n, bit in enumerate(bits):
            await pins(0, bit, 0)
            acc = (acc << 1 | int(d.uo_out.value) & 1) & 0xFF
            await pins(1, bit, 0)
            if n % 8 == 7:
                rx.append(acc)
        await pins(0, 0, 0)
        await pins(0, 0, 1)
        await pins(0, 0, 1)
        return bytes(rx)

    async def cmd(self, *body):
        return await self.xfer(frame(*body))

    async def read(self, header, n):
        from mattec.spi_transport import crc16
        rx = await self.xfer(bytes(header) + bytes(n + 2))
        data = rx[len(header):len(header) + n]
        ok = int.from_bytes(rx[len(header) + n:], "big") == crc16(data)
        return data, ok

    async def status(self):
        s, ok = await self.read((0x0A, 0), 8)
        assert ok
        return dict(flags=s[0], faults=s[1], valid=int.from_bytes(s[2:5], "big"),
                    count=s[5], state=s[6] & 31, sat=s[6] >> 7, cnt=s[7])

    async def reg(self, addr):
        v, ok = await self.read((0x09, addr, 0), 4)
        assert ok
        return int.from_bytes(v, "big")

    async def read_trace(self):
        out = []
        for i in range((await self.status())["count"]):
            e, ok = await self.read((0x0B, i, 0), 6)
            assert ok
            out.append(int.from_bytes(e, "big"))
        return out

    async def load(self, records, regs):
        for f in upload_frames(records, regs):
            await self.xfer(f)

    async def run_program(self, records, regs, ui=0, uio=0):
        """Load, START, leave configuration mode. Creates the lockstep model."""
        await self.load(records, regs)
        await self.cmd(0x06)
        s = await self.status()
        assert s["flags"] & 3 == 3 and s["faults"] == 0, s
        await FallingEdge(self.dut.clk)
        self.dut.ui_in.value, self.dut.uio_in.value = 0x80 | ui, uio
        await ClockCycles(self.dut.clk, 8)
        self.model = Model([decode(r) for r in records], regs)
        self.model.prime(0x80 | ui, uio)
        self.model.start()

    async def step(self, ui, uio):
        """One execution-mode clock. Checks the RTL against the reference model."""
        d = self.dut
        await FallingEdge(d.clk)
        d.ui_in.value, d.uio_in.value = ui, uio
        await RisingEdge(d.clk)
        await ReadOnly()
        m = self.model
        m.step(ui, uio)
        got = (int(d.uo_out.value), int(d.uio_out.value), int(d.uio_oe.value))
        # in the first cycles after leaving config mode uo still shows MISO
        if not m.cfg2:
            assert got == m.outputs(), f"pins: rtl {got} model {m.outputs()}"
        if not GATES:
            u = d.user_project
            rtl = [int(x.value) for x in (u.u_dp.state, u.u_dp.cnt, u.u_dp.sr_tx, u.u_dp.sr_rx,
                                          u.u_dp.u_t0.count, u.u_dp.u_t1.count, u.faults)]
            ref = [m.state, m.cnt, m.sr_tx, m.sr_rx, m.t[0], m.t[1], m.faults]
            assert rtl == ref, f"state,cnt,tx,rx,t0,t1,faults: rtl {rtl} model {ref}"
        return got

    async def to_config(self):
        # the engine keeps running until the mode bit is through its synchronizer,
        # so the model has to follow those cycles too
        uio = int(self.dut.uio_in.value)
        for _ in range(6):
            if self.model:
                await self.step(0x84, uio)
            else:
                await FallingEdge(self.dut.clk)
                self.dut.ui_in.value = 0x84
        self.model = None
        await FallingEdge(self.dut.clk)


def example(path, **registers):
    p = compile_program((ROOT / "examples" / path).read_text())
    p["regs"].update(registers)
    return p

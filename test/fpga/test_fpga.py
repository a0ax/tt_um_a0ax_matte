"""Runs fpga/demo.py, unchanged, against a simulation of the FPGA wrapper."""
import os
import sys

import cocotb
from cocotb.clock import Clock
from cocotb.task import bridge as in_thread
from cocotb.task import resume
from cocotb.triggers import ClockCycles, FallingEdge, Timer

from common import ROOT

sys.path.insert(0, str(ROOT / "fpga"))
import demo                                   # noqa: E402
from mattec.spi_transport import Bridge       # noqa: E402

DIV = 304


class SimPort:
    def __init__(self, dut):
        self.dut, self.buffer = dut, bytearray()

    async def listen(self):
        d = self.dut
        while True:
            await FallingEdge(d.txd)
            await ClockCycles(d.clk, DIV + DIV // 2)
            value = 0
            for i in range(8):
                value |= int(d.txd.value) << i
                await ClockCycles(d.clk, DIV)
            if int(d.txd.value):
                self.buffer.append(value)

    async def _write(self, data):
        for byte in data:
            for bit in [0] + [byte >> i & 1 for i in range(8)] + [1]:
                self.dut.rxd.value = bit
                await ClockCycles(self.dut.clk, DIV)

    async def _read(self, n):
        for _ in range(4000):
            if len(self.buffer) >= n:
                break
            await ClockCycles(self.dut.clk, 100)
        out, self.buffer = bytes(self.buffer[:n]), self.buffer[n:]
        return out

    async def _sleep(self, seconds):
        # real-time waits are far longer than needed; 1 ms of chip time is plenty
        await ClockCycles(self.dut.clk, min(int(seconds * 35e6), 20000))

    def write(self, data):
        resume(self._write)(data)

    def read(self, n):
        return resume(self._read)(n)

    def sleep(self, seconds):
        resume(self._sleep)(seconds)

    def flush_input(self):
        self.buffer.clear()


@cocotb.test()
async def demos(dut):
    cocotb.start_soon(Clock(dut.clk, 28, unit="ns").start())
    dut.rxd.value, dut.use_pmod.value, dut.pmod_ui.value, dut.uio_in.value = 1, 0, 0, 0xFF
    dut.rst_n.value = 0
    await ClockCycles(dut.clk, 5)
    dut.rst_n.value = 1
    await ClockCycles(dut.clk, 10)
    port = SimPort(dut)
    cocotb.start_soon(port.listen())
    link = Bridge(port)
    for name in os.environ.get("DEMOS", "uart_tx uart_rx spi fault").split():
        dut._log.info("demo %s", name)
        await in_thread(demo.DEMOS[name])(link)

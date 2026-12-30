"""Configuration protocol framing and a host client.

A transport is any callable xfer(tx: bytes) -> bytes that performs one full-duplex
SPI mode-0 transaction with CS_N low for its whole length. The caller puts the chip
in configuration mode (ui_in[7]=1) first. SCLK must be <= clk/8.
"""
from .rule_encoder import REGS, REG_WIDTHS


def crc16(data):
    crc = 0xFFFF
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            crc = (crc << 1 ^ 0x1021 if crc & 0x8000 else crc << 1) & 0xFFFF
    return crc


def frame(*body):
    body = bytes(body)
    return body + crc16(body).to_bytes(2, "big")


def upload_frames(records, regs):
    frames = [frame(0x07), frame(0x01)]
    # OPTIONS goes first: fault-override rules are only accepted once it is set
    for name in sorted(REGS, key=lambda n: n != "options"):
        frames.append(frame(0x08, REGS.index(name), *regs.get(name, 0).to_bytes(4, "big")))
    frames += [frame(0x02, i, *rec) for i, rec in enumerate(records)]
    frames.append(frame(0x05))
    return frames


class Host:
    def __init__(self, xfer):
        self.xfer = xfer

    def _write(self, *body):
        self.xfer(frame(*body))

    def _read(self, header, n):
        rx = self.xfer(bytes(header) + bytes(n + 2))
        data = rx[len(header):len(header) + n]
        if int.from_bytes(rx[len(header) + n:], "big") != crc16(data):
            raise IOError("device reported an error or the CRC did not match")
        return bytes(data)

    def upload(self, records, regs):
        for f in upload_frames(records, regs):
            self.xfer(f)
        status = self.status()
        if not status["program_valid"] or status["faults"] & 0x04:
            raise IOError(f"device rejected the program: {status}")

    def start(self):
        self._write(0x06)

    def stop(self):
        self._write(0x07)

    def clear_faults(self):
        self._write(0x0C)

    def clear_trace(self):
        self._write(0x0D)

    def read_rule(self, i):
        return self._read((0x03, i, 0), 26)

    def read_reg(self, addr):
        return int.from_bytes(self._read((0x09, addr, 0), 4), "big")

    def status(self):
        s = self._read((0x0A, 0), 8)
        flags = ["program_valid", "run_enabled", "active", "trace_nonempty",
                 "trace_frozen", "trace_overflow", "cfg_error", "cfg_mode"]
        out = {name: bool(s[0] >> i & 1) for i, name in enumerate(flags)}
        out.update(faults=s[1], rule_valid=int.from_bytes(s[2:5], "big"), trace_count=s[5],
                   trace_saturated=bool(s[6] & 0x80), state=s[6] & 31, counter=s[7])
        return out

    def read_trace(self):
        entries = []
        for i in range(self.status()["trace_count"]):
            v = int.from_bytes(self._read((0x0B, i, 0), 6), "big")
            entries.append(dict(delta=v >> 32, inputs=v >> 17 & 0x7FFF,
                                state=v >> 12 & 31, events=v >> 4 & 0xFF, raw=v))
        return entries


def spidev_transport(bus=0, device=0, hz=1_000_000):
    """Linux spidev adapter (needs the 'spidev' package and real hardware)."""
    import spidev
    spi = spidev.SpiDev()
    spi.open(bus, device)
    spi.max_speed_hz, spi.mode = hz, 0
    return lambda tx: bytes(spi.xfer2(list(tx)))


assert len(REGS) == len(REG_WIDTHS)


class Bridge:
    """Host side of fpga/fpga_core.sv. `port` needs write(bytes), read(n), sleep(seconds)
    and flush_input()."""

    def __init__(self, port):
        self.port = port

    def xfer(self, tx):
        self.port.write(bytes((0xA5, ord("X"), len(tx))) + tx)
        rx = self.port.read(len(tx))
        if len(rx) != len(tx):
            raise IOError("no reply from the FPGA: check the port and that it is programmed")
        return rx

    def config_mode(self):
        self.port.write(b"\xa5C")
        self.port.sleep(0.02)
        self.port.flush_input()

    def run(self):
        self.port.write(b"\xa5R")

    def send_byte(self, value):
        self.port.write(bytes((0xA5, ord("T"), value)))

    def helpers(self, value):
        self.port.write(bytes((0xA5, ord("G"), value)))


def serial_port(name):
    """A pyserial port wrapped for Bridge."""
    import time

    import serial

    ser = serial.Serial(name, 115200, timeout=2)

    class Port:
        write = staticmethod(ser.write)
        read = staticmethod(ser.read)
        sleep = staticmethod(time.sleep)
        flush_input = staticmethod(ser.reset_input_buffer)

    return Port()

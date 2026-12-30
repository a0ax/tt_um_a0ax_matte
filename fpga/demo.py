#!/usr/bin/env python3
"""MATTE demos on the FPGA, over the one USB cable. usage: demo.py PORT [name ...]"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from mattec.compiler import compile_program                      # noqa: E402
from mattec.spi_transport import Bridge, Host, serial_port      # noqa: E402

FAULTS = ["RULE_CONFLICT", "TRACE_OVERFLOW", "CFG_ERROR", "ILLEGAL_ACTION",
          "USER_ASSERT_0", "USER_ASSERT_1", "USER_ASSERT_2", "USER_ASSERT_3"]


def names(bits):
    return ", ".join(n for i, n in enumerate(FAULTS) if bits >> i & 1) or "none"


def load(bridge, path, helpers=0):
    program = compile_program((ROOT / "examples" / path).read_text())
    host = Host(bridge.xfer)
    bridge.config_mode()
    bridge.helpers(helpers)
    host.clear_faults()
    host.clear_trace()
    host.upload(program["records"], program["regs"])
    host.start()
    print(f"loaded {path}: {len(program['records'])} rules")
    return host


def uart_tx(bridge):
    load(bridge, "uart/uart_tx.yaml")
    bridge.run()
    got = bridge.port.read(1)
    print(f"PC received {got!r} from the chip (expected b'Z', 0x5A)")
    assert got == b"Z"


def uart_rx(bridge):
    host = load(bridge, "uart/uart_rx.yaml")
    bridge.run()
    bridge.port.sleep(0.01)
    bridge.send_byte(ord("K"))
    bridge.port.sleep(0.01)
    bridge.config_mode()
    got = host.read_reg(7) & 0xFF
    print(f"chip received {chr(got)!r} (sent 'K')")
    assert got == ord("K")


def spi(bridge):
    host = load(bridge, "spi/controller_mode0.yaml", helpers=0x40)
    bridge.run()
    bridge.port.sleep(0.01)
    bridge.config_mode()
    got = host.read_reg(7) & 0xFF
    print(f"SPI loopback MOSI->MISO read 0x{got:02X} (sent 0xA7)")
    assert got == 0xA7


def fault(bridge):
    for inject in (False, True):
        print("\n--- " + ("stop bit corrupted" if inject else "valid frame") + " ---")
        host = load(bridge, "fault_injection/uart_bad_stop.yaml", helpers=0x80 | inject << 0)
        bridge.run()
        bridge.port.sleep(0.02)
        bridge.config_mode()
        status = host.status()
        print(f"faults: {names(status['faults'])}; trace frozen: {status['trace_frozen']}")
        for n, e in enumerate(host.read_trace()):
            print(f"  {n:2d} +{e['delta']:5d} clk  ui/uio={e['inputs']:015b}  state={e['state']}")
        assert bool(status["faults"] & 0x10) == inject


def i2c(bridge):
    """Needs pull-ups on JB1 (SCL) and JB2 (SDA). Without a device the result is NACK."""
    host = load(bridge, "i2c/i2c_write.yaml")
    bridge.run()
    bridge.port.sleep(0.02)
    bridge.config_mode()
    print("device answered:", "NACK (nothing there?)" if host.read_reg(7) & 1 else "ACK")


DEMOS = dict(uart_tx=uart_tx, uart_rx=uart_rx, spi=spi, fault=fault, i2c=i2c)

if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    bridge = Bridge(serial_port(sys.argv[1]))
    for name in sys.argv[2:] or ["uart_tx", "uart_rx", "spi", "fault"]:
        print(f"\n=== {name} ===")
        DEMOS[name](bridge)

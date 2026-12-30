import argparse
import pathlib
import sys

import yaml

from .compiler import compile_program, disassemble, write_outputs
from .parser import CompileError, parse
from .reference_model import Model
from .spi_transport import Bridge, Host, serial_port, spidev_transport
from .static_analysis import lint


def simulate(p, cycles, stimulus):
    """stimulus: list of {cycle, ui, uio}. Prints every output change."""
    model = Model(p["rules"], p["regs"])
    ui, uio = 0, 0
    changes = {s["cycle"]: s for s in stimulus}
    first = changes.get(0, {})
    ui, uio = first.get("ui", 0), first.get("uio", 0)
    model.prime(ui, uio)
    model.start()
    last = None
    names = {v: k for k, v in p["states"].items()}
    for cycle in range(cycles):
        s = changes.get(cycle, {})
        ui, uio = s.get("ui", ui), s.get("uio", uio)
        model.step(ui, uio)
        now = (names.get(model.state, model.state), *model.outputs(), model.faults)
        if now != last:
            print(f"{cycle:8d} state={now[0]:<10} uo={now[1]:08b} uio={now[2]:08b} "
                  f"oe={now[3]:08b} faults={now[4]:02x}")
            last = now


def main(argv=None):
    ap = argparse.ArgumentParser(prog="mattec")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for cmd in ("compile", "lint", "disasm", "simulate", "upload"):
        s = sub.add_parser(cmd)
        s.add_argument("file")
        if cmd == "compile":
            s.add_argument("-o", "--out", default="build")
        if cmd == "simulate":
            s.add_argument("--cycles", type=int, default=10000)
            s.add_argument("--stimulus", help="YAML list of {cycle, ui, uio}")
        if cmd == "upload":
            s.add_argument("--bus", type=int, default=0)
            s.add_argument("--device", type=int, default=0)
            s.add_argument("--start", action="store_true")
            s.add_argument("--port", help="serial port of the FPGA bridge instead of spidev")
    a = ap.parse_args(argv)
    path = pathlib.Path(a.file)
    try:
        if a.cmd == "disasm":
            print(disassemble(path.read_bytes()))
        elif a.cmd == "lint":
            diags = lint(parse(path.read_text()))
            for d in diags:
                print(f"{d['level']}: {d['message']}")
            return int(any(d["level"] == "error" for d in diags))
        else:
            p = compile_program(path.read_text())
            if a.cmd == "compile":
                print("\n".join(write_outputs(p, a.out)))
            elif a.cmd == "simulate":
                stim = yaml.safe_load(open(a.stimulus)) if a.stimulus else []
                simulate(p, a.cycles, stim)
            else:
                link = Bridge(serial_port(a.port)) if a.port else None
                if link:
                    link.config_mode()
                host = Host(link.xfer if link else spidev_transport(a.bus, a.device))
                host.upload(p["records"], p["regs"])
                if a.start:
                    host.start()
                    if link:
                        link.run()
    except (CompileError, ValueError, OSError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    return 0

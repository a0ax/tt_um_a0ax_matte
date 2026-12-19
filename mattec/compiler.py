"""Build outputs. Output depends only on the input, so builds are reproducible."""
import json
import pathlib

from . import __version__
from .parser import CompileError, parse
from .rule_decoder import decode, describe
from .rule_encoder import encode
from .spi_transport import upload_frames
from .static_analysis import lint


def compile_program(source):
    p = parse(source)
    p["diagnostics"] = lint(p)
    errors = [d["message"] for d in p["diagnostics"] if d["level"] == "error"]
    if errors:
        raise CompileError("; ".join(errors))
    p["records"] = [encode(r) for r in p["rules"]]
    return p


def disassemble(blob, state_names=None):
    return "\n".join(f"{i:2d}: {describe(decode(blob[i * 26:i * 26 + 26]), state_names)}"
                     for i in range(len(blob) // 26))


def write_outputs(p, outdir):
    out = pathlib.Path(outdir)
    out.mkdir(parents=True, exist_ok=True)
    rules = b"".join(p["records"])
    frames = upload_frames(p["records"], p["regs"])
    (out / "rules.bin").write_bytes(rules)
    # program.bin: SPI transactions, each preceded by a 2-byte big-endian length
    (out / "program.bin").write_bytes(b"".join(len(f).to_bytes(2, "big") + f for f in frames))
    cfg = dict(compiler=__version__, name=p["name"], clock_hz=p["clock_hz"],
               states=p["states"], registers=p["regs"], rule_names=p["names"])
    (out / "config.json").write_text(json.dumps(cfg, indent=2) + "\n")
    byval = {v: k for k, v in p["states"].items()}
    (out / "disassembly.txt").write_text(disassemble(rules, byval) + "\n")
    (out / "lint_report.json").write_text(json.dumps(p["diagnostics"], indent=2) + "\n")
    inputs, outputs = set(), set()
    from .rule_decoder import EVENTS, INPUTS
    from .static_analysis import resources
    for r in p["rules"]:
        for i, pin in enumerate(INPUTS):
            if (r["level_mask"] >> i | r["event_mask"] >> i | r["event_mask"] >> i + 15) & 1 \
                    or r["rx_op"] in (1, 2) and r["rx_pin_sel"] == i:
                inputs.add(pin)
        outputs |= {x for x in resources(r) if x.startswith("u")}
    summary = [f"program: {p['name']}", f"rules: {len(p['records'])}",
               f"states: {len(p['states'])}", f"binary size: {len(rules)} bytes",
               f"registers: {p['regs']}", f"inputs used: {sorted(inputs)}",
               f"outputs used: {sorted(outputs)}"] + p["timing"]
    summary += [f"{d['level']}: {d['message']}" for d in p["diagnostics"]]
    (out / "program_summary.txt").write_text("\n".join(summary) + "\n")
    return summary

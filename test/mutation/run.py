#!/usr/bin/env python3
"""Inject one bug at a time into a copy of the project; the tests must fail for each."""
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
RAND = ("test_random", None)
MUTANTS = [  # name, file, original, mutated, (test module, filter)
    ("edge polarity", "src/matte_event_detect.sv", "level & ~prev", "~level & prev", RAND),
    ("timer expiry", "src/matte_timer.sv", "count == {{(W-1){1'b0}}, 1'b1}",
     "count == {{(W-2){1'b0}}, 2'd2}", RAND),
    ("tie break", "src/matte_arbiter.sv", "w_st  = q_st  & ~pre(q_st);", "w_st  = q_st;", RAND),
    ("pin value", "src/matte_arbiter.sv", "assign p_d[b]    = |(w & d);",
     "assign p_d[b]    = ~|(w & d);", RAND),
    ("one-shot check", "src/matte_matcher.sv", "& ~(r[matte_pkg::P_ONESHOT] & fired[i])", "",
     ("test", "one_shot")),
    ("CRC ignored", "src/matte_cfg_loader.sv", "(is_read || crc == 16'd0)", "1'b1",
     ("test", "config_protocol")),
    ("open-drain drives high", "src/matte_pin_driver.sv", "& ~(od & data[i])", "",
     ("test", "pin_modes")),
    ("commit order check", "src/matte_cfg_loader.sv", "&& !rule_unsorted ", "",
     ("test", "commit_needs")),
]

survivors = []
for name, path, old, new, (module, flt) in MUTANTS:
    with tempfile.TemporaryDirectory() as tmp:
        work = pathlib.Path(tmp) / "p"
        shutil.copytree(ROOT, work, ignore=shutil.ignore_patterns(".git", "build", "sim_build"))
        source = (work / path).read_text()
        assert source.count(old) == 1, f"{name}: mutation site not found"
        (work / path).write_text(source.replace(old, new))
        env = dict(os.environ, MATTE_RANDOM="4", COCOTB_TEST_MODULES=module)
        env.pop("PWD", None)
        if flt:
            env["COCOTB_TEST_FILTER"] = flt
        subprocess.run(["make", "-C", str(work / "test")], env=env, capture_output=True)
        results = work / "test" / "results.xml"
        caught = results.exists() and "<failure" in results.read_text()
        print(f"{'caught ' if caught else 'SURVIVED'} {name}", flush=True)
        if not caught:
            survivors.append(name)
sys.exit(1 if survivors else 0)

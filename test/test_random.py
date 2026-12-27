"""Differential test: random rule tables and stimulus, RTL vs reference model."""
import os
import random

import cocotb

from common import Chip
from mattec.rule_decoder import EVENTS
from mattec.rule_encoder import blank_rule, encode

PINS = ["ui0", "ui1", "uio0", "uio3"]
POOL = [EVENTS.index(f"{p}.{e}") for p in PINS for e in ("rising", "falling")] + \
       [30, 31, 32, 33, 34, 35, 35, 35]


def random_rule(rng, inject):
    r = blank_rule()
    r["state_val"], r["state_mask"] = rng.randrange(4), rng.choice([0, 1, 3, 3])
    for bit in rng.sample(POOL, rng.choice([0, 1, 1, 2])):
        r["event_mask"] |= 1 << bit
        r["event_val"] |= (rng.random() < 0.9) << bit
    if rng.random() < 0.3:
        bit = rng.choice([0, 1, 7, 10])
        r["level_mask"], r["level_val"] = 1 << bit, rng.randrange(2) << bit
    r["priority"] = rng.randrange(16)

    def maybe(p, hi, lo=1):
        return rng.randrange(lo, hi) if rng.random() < p else 0

    if rng.random() < 0.5:
        r["update_state_en"], r["next_state"] = 1, rng.randrange(4)
    for k in ("uo_action_mask", "uio_action_mask"):
        r[k] = rng.randrange(256) & rng.randrange(256) & rng.randrange(256)
    for k in ("uo_out_val", "uio_out_val", "uio_oe_val"):
        r[k] = rng.randrange(256)
    r["t0_cmd"], r["t1_cmd"] = maybe(0.25, 4), maybe(0.2, 4)
    r["tx_op"], r["rx_op"], r["cnt_op"] = maybe(0.3, 6), maybe(0.25, 4), maybe(0.35, 5)
    r["tx_pin_sel"], r["rx_pin_sel"] = rng.randrange(16), rng.randrange(15)
    if rng.random() < 0.25:
        r["tx_route_en"] = 1
        key = "uio_action_mask" if r["tx_pin_sel"] < 8 else "uo_action_mask"
        r[key] &= ~(1 << r["tx_pin_sel"] % 8)
    r["cnt_imm"] = rng.randrange(4)
    r["fault_set"] = (1 << rng.randrange(4, 8)) if rng.random() < 0.03 else 0
    r["trace_cmd"] = maybe(0.08, 4)
    r["fault_override"] = int(inject and rng.random() < 0.2)
    r["one_shot"] = int(rng.random() < 0.1)
    return r


@cocotb.test()
async def differential(dut):
    seed = int(os.environ.get("MATTE_SEED", "1"))
    for n in range(int(os.environ.get("MATTE_RANDOM", "12"))):
        rng = random.Random(seed * 1000 + n)
        chip = Chip(dut)
        if n == 0:
            await chip.reset()
        else:
            await chip.to_config()
        await chip.cmd(0x0C)
        inject = rng.random() < 0.5
        # half the programs avoid conflicts, so the trace runs long enough to wrap
        quiet = n % 2 == 0
        count = rng.choice([1, 2, 3]) if quiet else rng.choice([4, 8, 16])
        table = sorted((random_rule(rng, inject) for _ in range(count)),
                       key=lambda r: -r["priority"])     # slot order required by COMMIT
        records = [encode(r) for r in table]
        regs = dict(t0_preset=rng.randrange(8), t1_preset=rng.randrange(20),
                    tx_data=rng.randrange(1 << 32), cnt_compare=rng.randrange(4),
                    initial_state=rng.randrange(4), uio_mode=rng.randrange(65536),
                    options=rng.choice([2, 2, 2, 0, 3]) | inject << 2 | rng.randrange(8) << 3)
        await chip.cmd(0x01)
        ui, uio = rng.randrange(128), rng.randrange(256)
        await chip.run_program(records, regs, ui, uio)
        for _ in range(600):
            if rng.random() < 0.25:
                ui ^= 1 << rng.choice([0, 1, 2, 6])
            if rng.random() < 0.25:
                uio ^= 1 << rng.choice([0, 3, 7])
            await chip.step(ui, uio)
        model = chip.model
        await chip.to_config()
        s = await chip.status()
        assert s["faults"] == model.faults and s["count"] == len(model.trace), (n, s)
        assert s["sat"] == model.saturated
        assert await chip.read_trace() == model.trace, n

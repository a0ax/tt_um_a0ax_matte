"""YAML protocol description -> rule dicts + register values."""
import math
import re

import yaml

from .rule_decoder import EVENTS, INPUTS, TX_PINS
from .rule_encoder import blank_rule

MODES = {"push_pull": 0, "open_drain": 1, "open_source": 2, "input": 3}
UNITS = {"ns": 1e-9, "us": 1e-6, "ms": 1e-3, "s": 1.0}


class CompileError(Exception):
    pass


def _check_keys(obj, allowed, where):
    if not isinstance(obj, dict):
        raise CompileError(f"{where}: expected a mapping")
    extra = set(obj) - set(allowed)
    if extra:
        raise CompileError(f"{where}: unknown key(s) {sorted(map(str, extra))}")


def timer_cycles(spec, clock_hz, notes, name):
    """{cycles: N} raw preset | {time: T} delay | {period: T} self-reloading period."""
    if isinstance(spec, int):
        spec = {"cycles": spec}
    _check_keys(spec, ["cycles", "time", "period"], name)
    if len(spec) != 1:
        raise CompileError(f"{name}: give exactly one of cycles/time/period")
    kind, value = next(iter(spec.items()))
    if kind == "cycles":
        cycles = int(value)
    else:
        m = re.fullmatch(r"\s*(-?[\d.]+)\s*(ns|us|ms|s)\s*", str(value))
        if not m:
            raise CompileError(f"{name}: bad duration {value!r}")
        exact = float(m[1]) * UNITS[m[2]] * clock_hz
        total = math.ceil(exact - 1e-9)
        # a self-reloading timer repeats every preset+1 cycles
        cycles = total - 1 if kind == "period" else total
        notes.append(f"{name}: {value} = {exact:.2f} cycles, using {total} "
                     f"(preset {cycles}, error {100 * (total - exact) / exact:.3f}%)")
    if not 0 <= cycles < 1 << 24:
        raise CompileError(f"{name}: {cycles} cycles is outside the 24-bit timer range")
    return cycles


def _pin(name, table, what):
    if name not in table:
        raise CompileError(f"unknown {what} {name!r}")
    return table.index(name)


def _list(x):
    return x if isinstance(x, list) else [x]


def _parse_rule(raw, states):
    """Returns a list of (name, rule): `state` lists and `events.any` expand."""
    name = raw.get("name", "?")
    where = f"rule {name}"
    _check_keys(raw, ["name", "priority", "one_shot", "fault_override", "when", "then"], where)
    when, then = raw.get("when") or {}, raw.get("then") or {}
    _check_keys(when, ["state", "events", "levels"], where + ".when")
    _check_keys(then, ["state", "set", "t0", "t1", "tx", "rx", "cnt", "assert", "trace"],
                where + ".then")
    r = blank_rule()
    prio = raw.get("priority")
    r["priority"] = 0 if prio is None else int(prio)
    if not 0 <= r["priority"] <= 15:
        raise CompileError(f"{where}: priority must be 0..15")
    r["one_shot"] = int(bool(raw.get("one_shot")))
    r["fault_override"] = int(bool(raw.get("fault_override")))

    def state(s):
        if s not in states:
            raise CompileError(f"{where}: unknown state {s!r}")
        return states[s]

    for i, v in (when.get("levels") or {}).items():
        bit = _pin(i, INPUTS, "input pin")
        r["level_mask"] |= 1 << bit
        r["level_val"] |= (1 << bit) * bool(v)
    events = when.get("events") or {}
    _check_keys(events, ["all", "none", "any"], where + ".events")
    for key, val in (("all", 1), ("none", 0)):
        for e in _list(events.get(key, [])):
            bit = _pin(e, EVENTS, "event")
            if r["event_mask"] >> bit & 1 and r["event_val"] >> bit & 1 != val:
                raise CompileError(f"{where}: {e} both required and prohibited")
            r["event_mask"] |= 1 << bit
            r["event_val"] |= val << bit

    if "state" in then:
        r["update_state_en"], r["next_state"] = 1, state(then["state"])
    for pin, v in (then.get("set") or {}).items():
        n = _pin(pin, TX_PINS, "output pin")
        kind, bit = ("uio", n) if n < 8 else ("uo", n - 8)
        if v not in (0, 1, "release") or (v == "release" and kind == "uo"):
            raise CompileError(f"{where}: bad value {v!r} for {pin}")
        r[f"{kind}_action_mask"] |= 1 << bit
        if v != "release":
            r[f"{kind}_out_val"] |= v << bit
            if kind == "uio":
                r["uio_oe_val"] |= 1 << bit
    for t in ("t0", "t1"):
        if t in then:
            r[t + "_cmd"] = {"load": 1, "stop": 2, "clear": 3}.get(then[t]) or 0
            if not r[t + "_cmd"]:
                raise CompileError(f"{where}: bad {t} command {then[t]!r}")
    if "tx" in then:
        tx = then["tx"]
        _check_keys(tx, ["op", "to"], where + ".tx")
        ops = {"hold": 0, "load": 1, "shift_left": 2, "shift_right": 3, "clear": 4,
               "load_next": 5}
        if tx.get("op", "hold") not in ops:
            raise CompileError(f"{where}: bad tx op")
        r["tx_op"] = ops[tx.get("op", "hold")]
        if "to" in tx:
            r["tx_route_en"], r["tx_pin_sel"] = 1, _pin(tx["to"], TX_PINS, "output pin")
    if "rx" in then:
        rx = then["rx"]
        _check_keys(rx, ["op", "from"], where + ".rx")
        ops = {"shift_left": 1, "shift_right": 2, "clear": 3}
        if rx.get("op") not in ops:
            raise CompileError(f"{where}: bad rx op")
        r["rx_op"] = ops[rx["op"]]
        if r["rx_op"] < 3:
            r["rx_pin_sel"] = _pin(rx.get("from"), INPUTS, "input pin")
    if "cnt" in then:
        c = then["cnt"]
        if isinstance(c, dict):
            _check_keys(c, ["load"], where + ".cnt")
            r["cnt_op"], r["cnt_imm"] = 1, int(c["load"])
            if not 0 <= r["cnt_imm"] <= 255:
                raise CompileError(f"{where}: counter load out of range")
        elif c in ("inc", "dec", "clear"):
            r["cnt_op"] = {"inc": 2, "dec": 3, "clear": 4}[c]
        else:
            raise CompileError(f"{where}: bad cnt command {c!r}")
    for a in _list(then.get("assert", [])):
        if a not in (0, 1, 2, 3):
            raise CompileError(f"{where}: assert index must be 0..3")
        r["fault_set"] |= 1 << 4 + a
    if "trace" in then:
        r["trace_cmd"] = {"mark": 1, "freeze": 2, "unfreeze": 3}.get(then["trace"]) or 0
        if not r["trace_cmd"]:
            raise CompileError(f"{where}: bad trace command")

    st = when.get("state", "any")
    matches = [(None, 0)] if st == "any" else [(state(s), 31) for s in _list(st)]
    anys = _list(events["any"]) if "any" in events else [None]
    out = []
    for sv, sm in matches:
        for e in anys:
            q = dict(r, state_val=sv or 0, state_mask=sm)
            if e is not None:
                bit = _pin(e, EVENTS, "event")
                if q["event_mask"] >> bit & 1 and not q["event_val"] >> bit & 1:
                    continue
                q["event_mask"] |= 1 << bit
                q["event_val"] |= 1 << bit
            out.append((name, q, prio is not None))
    return out


def parse(source):
    """source: YAML text or an already loaded dict."""
    doc = yaml.safe_load(source) if isinstance(source, str) else source
    _check_keys(doc, ["program", "states", "pin_modes", "options", "registers", "rules"], "top")
    prog = doc.get("program") or {}
    _check_keys(prog, ["name", "clock_hz", "initial_state"], "program")
    clock = int(prog.get("clock_hz", 35_000_000))
    states = doc.get("states") or {}
    if not states:
        raise CompileError("no states defined")
    if any(not isinstance(v, int) or not 0 <= v <= 31 for v in states.values()):
        raise CompileError("state values must be integers 0..31")
    if len(set(states.values())) != len(states):
        raise CompileError("duplicate state values")
    if prog.get("initial_state") not in states:
        raise CompileError("program.initial_state must name a state")

    opts = doc.get("options") or {}
    _check_keys(opts, ["fault_to_uo7", "trace", "fault_injection", "tx_more_to_ui6"],
                "options")
    regs = dict(t0_preset=0, t1_preset=0, tx_data=0, cnt_compare=0,
                initial_state=states[prog["initial_state"]], uio_mode=0,
                options=(bool(opts.get("fault_to_uo7")) | bool(opts.get("trace", True)) << 1 |
                         bool(opts.get("fault_injection")) << 2 |
                         bool(opts.get("tx_more_to_ui6")) << 3))
    for pin, mode in (doc.get("pin_modes") or {}).items():
        n = _pin(pin, TX_PINS[:8], "bidirectional pin")
        if mode not in MODES:
            raise CompileError(f"bad pin mode {mode!r}")
        regs["uio_mode"] |= MODES[mode] << 2 * n
    notes = []
    given = doc.get("registers") or {}
    _check_keys(given, ["t0", "t1", "tx_data", "cnt_compare"], "registers")
    for t in ("t0", "t1"):
        if t in given:
            regs[t + "_preset"] = timer_cycles(given[t], clock, notes, t)
    # tx_data: one byte, or a list of up to four sent in order by load / load_next
    tx = given.get("tx_data", 0)
    tx = tx if isinstance(tx, list) else [tx]
    if not 1 <= len(tx) <= 4 or any(not 0 <= int(b) <= 255 for b in tx):
        raise CompileError("tx_data must be 0..255, or a list of 1..4 such bytes")
    regs["tx_data"] = sum(int(b) << 8 * i for i, b in enumerate(tx))
    regs["options"] |= (len(tx) - 1) << 4
    regs["cnt_compare"] = int(given.get("cnt_compare", 0))
    if not 0 <= regs["cnt_compare"] <= 255:
        raise CompileError("cnt_compare must be 0..255")

    rules = []
    for raw in doc.get("rules") or []:
        rules.extend(_parse_rule(raw, states))
    # the hardware requires slot order to follow priority (stable: ties keep file order)
    rules.sort(key=lambda item: -item[1]["priority"])
    return dict(name=prog.get("name", "unnamed"), clock_hz=clock, states=states, regs=regs,
                rules=[r for _, r, _ in rules], names=[n for n, _, _ in rules],
                explicit=[e for _, _, e in rules], timing=notes)

from .rule_encoder import FIELDS


def decode(record):
    if len(record) != 26:
        raise ValueError("a rule record is exactly 26 bytes")
    value = int.from_bytes(record, "big")
    out, pos = {}, 208
    for name, width in FIELDS:
        pos -= width
        out[name] = value >> pos & ((1 << width) - 1)
    return out


INPUTS = [f"ui{i}" for i in range(7)] + [f"uio{i}" for i in range(8)]
EVENTS = ([f"{p}.rising" for p in INPUTS] + [f"{p}.falling" for p in INPUTS] +
          ["t0_zero", "t1_zero", "cnt_zero", "cnt_match", "state_changed", "tick"])
TX_PINS = [f"uio{i}" for i in range(8)] + [f"uo{i}" for i in range(8)]


def describe(r, state_names=None):
    """One-line human readable form of a decoded rule."""
    names = state_names or {}
    st = lambda v: names.get(v, str(v))
    when = []
    if r["state_mask"] == 31:
        when.append(f"state={st(r['state_val'])}")
    elif r["state_mask"]:
        when.append(f"state&{r['state_mask']:#x}={r['state_val']:#x}")
    for i, e in enumerate(EVENTS):
        if r["event_mask"] >> i & 1:
            when.append(e if r["event_val"] >> i & 1 else "!" + e)
    for i, p in enumerate(INPUTS):
        if r["level_mask"] >> i & 1:
            when.append(f"{p}={r['level_val'] >> i & 1}")
    then = []
    if r["update_state_en"]:
        then.append(f"state={st(r['next_state'])}")
    for i in range(8):
        if r["uo_action_mask"] >> i & 1:
            then.append(f"uo{i}={r['uo_out_val'] >> i & 1}")
        if r["uio_action_mask"] >> i & 1:
            oe = r["uio_oe_val"] >> i & 1
            then.append(f"uio{i}={r['uio_out_val'] >> i & 1 if oe else 'release'}")
    cmds = ["", "load", "stop", "clear"]
    for t in ("t0", "t1"):
        if r[t + "_cmd"]:
            then.append(f"{t}.{cmds[r[t + '_cmd']]}")
    if r["tx_op"]:
        then.append("tx." + ["", "load", "shl", "shr", "clear", "load_next"][r["tx_op"]])
    if r["tx_route_en"]:
        then.append(f"tx->{TX_PINS[r['tx_pin_sel']]}")
    if r["rx_op"]:
        then.append("rx." + ["", "shl", "shr", "clear"][r["rx_op"]] +
                    (f"<-{INPUTS[r['rx_pin_sel']]}" if r["rx_op"] < 3 else ""))
    if r["cnt_op"]:
        then.append("cnt." + ["", f"load({r['cnt_imm']})", "inc", "dec", "clear"][r["cnt_op"]])
    if r["fault_set"]:
        then.append(f"fault|={r['fault_set']:#04x}")
    if r["trace_cmd"]:
        then.append("trace." + ["", "mark", "freeze", "unfreeze"][r["trace_cmd"]])
    flags = f"p{r['priority']}" + (" OVERRIDE" if r["fault_override"] else "") + \
            (" one_shot" if r["one_shot"] else "")
    return f"[{flags}] when {' & '.join(when) or 'always'} -> {', '.join(then) or 'nothing'}"

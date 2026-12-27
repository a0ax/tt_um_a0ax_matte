"""Lint checks. Returns a list of {level, code, message}."""
from .rule_decoder import EVENTS, TX_PINS
from .rule_encoder import NUM_RULES


def resources(r):
    res = {k for k, f in (("state", "update_state_en"), ("t0", "t0_cmd"), ("t1", "t1_cmd"),
                          ("tx", "tx_op"), ("rx", "rx_op"), ("cnt", "cnt_op"),
                          ("trace", "trace_cmd")) if r[f]}
    res |= {TX_PINS[i] for i in range(8) if r["uio_action_mask"] >> i & 1}
    res |= {TX_PINS[8 + i] for i in range(8) if r["uo_action_mask"] >> i & 1}
    if r["tx_route_en"]:
        res.add(TX_PINS[r["tx_pin_sel"]])
    return res


def can_overlap(a, b):
    for k in ("state", "event", "level"):
        if (a[k + "_val"] ^ b[k + "_val"]) & a[k + "_mask"] & b[k + "_mask"]:
            return False
    # A pin cannot rise and fall at once, and an edge fixes the level.
    need = lambda r, bit: r["event_mask"] >> bit & r["event_val"] >> bit & 1
    for pin in range(15):
        up = need(a, pin) or need(b, pin)
        down = need(a, pin + 15) or need(b, pin + 15)
        if up and down:
            return False
        for r in (a, b):
            if r["level_mask"] >> pin & 1:
                if (up and not r["level_val"] >> pin & 1) or (down and r["level_val"] >> pin & 1):
                    return False
    return True


def lint(p, num_rules=NUM_RULES):
    out = []
    err = lambda c, m: out.append(dict(level="error", code=c, message=m))
    warn = lambda c, m: out.append(dict(level="warning", code=c, message=m))
    rules, names, regs = p["rules"], p["names"], p["regs"]
    byval = {v: k for k, v in p["states"].items()}
    if not rules:
        err("empty", "program has no rules")
    if len(rules) > num_rules:
        err("too-many-rules", f"{len(rules)} rules, hardware has {num_rules}")

    matches = lambda r, s: (s ^ r["state_val"]) & r["state_mask"] == 0
    reach, todo = {regs["initial_state"]}, [regs["initial_state"]]
    while todo:
        s = todo.pop()
        for r in rules:
            if matches(r, s) and r["update_state_en"] and r["next_state"] not in reach:
                reach.add(r["next_state"])
                todo.append(r["next_state"])
    for name, v in p["states"].items():
        if v not in reach:
            warn("unreachable-state", f"state {name} is unreachable")
        elif not any(matches(r, v) and r["update_state_en"] and r["next_state"] != v
                     for r in rules):
            warn("terminal-state", f"state {name} has no outgoing transition")

    for i, r in enumerate(rules):
        n = names[i]
        if not any(matches(r, s) for s in reach):
            warn("unreachable-rule", f"rule {n} can never match")
        if r["tx_route_en"]:
            sel = r["tx_pin_sel"]
            mask = r["uio_action_mask"] if sel < 8 else r["uo_action_mask"]
            if mask >> sel % 8 & 1:
                err("route-conflict", f"rule {n} writes {TX_PINS[sel]} directly and by TX routing")
            if r["tx_op"] in (1, 5):
                warn("load-and-route", f"rule {n} routes the TX value from before the load")
        for pin in range(8):
            drives = (r["uio_action_mask"] >> pin & r["uio_oe_val"] >> pin & 1 or
                      r["tx_route_en"] and r["tx_pin_sel"] == pin)
            if drives and regs["uio_mode"] >> 2 * pin & 3 == 3:
                err("input-only", f"rule {n} drives input-only pin uio{pin}")
        if regs["options"] & 1 and "uo7" in resources(r):
            err("uo7-reserved", f"rule {n} writes uo7 while fault_to_uo7 is enabled")
        if r["fault_override"]:
            if not regs["options"] & 4:
                err("fault-injection", f"rule {n} uses fault_override; enable fault_injection")
            else:
                warn("fault-injection", f"FAULT-INJECTION rule: {n}")
        side = r["cnt_op"] in (2, 3) or r["tx_op"] in (2, 3, 5) or r["rx_op"] in (1, 2)
        leaves = r["update_state_en"] and not matches(r, r["next_state"])
        if not r["event_mask"] and not r["one_shot"] and not leaves and \
                (side or r["t0_cmd"] == 1 or r["t1_cmd"] == 1):
            warn("repeats", f"rule {n} has no event condition and repeats its side effects")

    for i in range(len(rules)):
        for j in range(i + 1, len(rules)):
            a, b = rules[i], rules[j]
            shared = resources(a) & resources(b)
            if shared and can_overlap(a, b):
                if a["fault_override"] != b["fault_override"] and \
                        all(s in TX_PINS for s in shared):
                    continue
                how = ("default index order decides" if a["priority"] == b["priority"]
                       else "priority decides")
                warn("overlap", f"rules {names[i]} and {names[j]} may both write "
                     f"{', '.join(sorted(shared))}; {how} and RULE_CONFLICT will be set")
    return out

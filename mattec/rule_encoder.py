"""Canonical 208-bit rule record (spec section 17). Must match src/matte_pkg.sv."""
FIELDS = [  # MSB first
    ("state_val", 5), ("state_mask", 5), ("event_val", 36), ("event_mask", 36),
    ("level_val", 15), ("level_mask", 15), ("priority", 4), ("next_state", 5),
    ("update_state_en", 1), ("uo_action_mask", 8), ("uo_out_val", 8),
    ("uio_action_mask", 8), ("uio_out_val", 8), ("uio_oe_val", 8), ("t0_cmd", 2),
    ("t1_cmd", 2), ("tx_op", 3), ("tx_route_en", 1), ("tx_pin_sel", 4), ("rx_op", 3),
    ("rx_pin_sel", 4), ("cnt_op", 3), ("cnt_imm", 8), ("fault_set", 8),
    ("trace_cmd", 2), ("fault_override", 1), ("one_shot", 1), ("reserved", 4),
]
WIDTHS = dict(FIELDS)
assert sum(WIDTHS.values()) == 208

NUM_RULES = 16
TRACE_DEPTH = 16
REGS = ["t0_preset", "t1_preset", "tx_data", "cnt_compare", "initial_state",
        "uio_mode", "options"]
REG_WIDTHS = [24, 24, 32, 8, 5, 16, 6]


def blank_rule():
    return {name: 0 for name, _ in FIELDS}


def encode(rule):
    value = 0
    for name, width in FIELDS:
        field = rule.get(name, 0)
        if not 0 <= field < (1 << width):
            raise ValueError(f"{name}={field} does not fit in {width} bits")
        value = value << width | field
    return value.to_bytes(26, "big")

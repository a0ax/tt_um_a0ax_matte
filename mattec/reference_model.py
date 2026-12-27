"""Cycle-accurate golden model of the MATTE engine (configuration bus excluded)."""
from .rule_encoder import NUM_RULES, TRACE_DEPTH


class Model:
    def __init__(self, rules, regs, num_rules=NUM_RULES, trace_depth=TRACE_DEPTH):
        """rules: decoded rule dicts (or None for empty slots); regs: register dict."""
        self.rules = list(rules) + [None] * (num_rules - len(rules))
        self.regs = dict(t0_preset=0, t1_preset=0, tx_data=0, cnt_compare=0,
                         initial_state=0, uio_mode=0, options=2)
        self.regs.update(regs)
        self.depth = trace_depth
        self.s1 = self.s2 = self.prev = 0
        self.cfg1 = self.cfg2 = 0
        self.run_en = False
        self.faults = 0
        self.fault_frz = False
        self.start()
        self.run_en = False

    def prime(self, ui, uio):
        """Settle the synchronizers on constant inputs."""
        self.s1 = self.s2 = self.prev = (uio << 7) | (ui & 0x7F)
        self.cfg1 = self.cfg2 = ui >> 7

    def start(self):
        self.run_en = True
        self.state = self.regs["initial_state"]
        self.t = [0, 0]
        self.busy = [False, False]
        self.sr_tx = self.sr_rx = self.cnt = self.tx_index = 0
        self.uo = self.uio = self.oe = 0
        self.state_changed = self.cnt_match = self.cnt_zero = 0
        self.zero = [0, 0]
        self.fired = set()
        self.obs = None  # fault/trace observation stage
        self.trace, self.ts = [], 0
        self.man_frz = self.overflow = self.saturated = self.sat_now = False

    @property
    def active(self):
        return self.run_en and not self.cfg2

    def outputs(self):
        """(uo_out, uio_out, uio_oe) as seen right now in execution mode."""
        if self.cfg2 or not self.active:
            return 0, 0, 0
        uo = self.uo
        if self.regs["options"] & 1:
            uo = uo & 0x7F | (0x80 if self.faults else 0)
        out = oe = 0
        for i in range(8):
            mode = self.regs["uio_mode"] >> 2 * i & 3
            d, e = self.uio >> i & 1, self.oe >> i & 1
            if mode == 1:
                d, e = 0, e & (d ^ 1)
            elif mode == 2:
                d, e = 1, e & d
            elif mode == 3:
                e = 0
            out |= d << i
            oe |= e << i
        return uo, out, oe

    def _observe(self, obs):
        """Fault flags and trace work on the previous cycle's snapshot."""
        engine_set, active, changed, level, state, cmd, summary = obs or (0,) * 7
        freezing = bool(engine_set & ~self.faults & 0xF9)
        frozen = self.man_frz or self.fault_frz
        capture = (self.regs["options"] >> 1 & 1 and active and not frozen and
                   (changed or freezing or cmd == 1))
        overwrite = capture and len(self.trace) == self.depth
        delta = min(self.ts + 1, 0xFFFF)
        if capture:
            entry = delta << 32 | level << 17 | state << 12 | (freezing << 7 | summary) << 4
            self.trace = (self.trace + [entry])[-self.depth:]
            self.saturated |= self.sat_now
            self.overflow |= bool(overwrite)
            self.ts, self.sat_now = 0, False
        elif active:
            self.sat_now |= self.ts == 0xFFFF
            self.ts = delta
        if freezing:
            self.fault_frz = True
        if active and cmd == 2:
            self.man_frz = True
        elif active and cmd == 3:
            self.man_frz = False
        self.faults |= engine_set | int(overwrite) << 1

    def step(self, ui, uio_in):
        """Advance one rising clock edge with the given pad values."""
        active = self.active
        level, rise, fall = self.s2, self.s2 & ~self.prev, ~self.s2 & self.prev & 0x7FFF
        events = (rise | fall << 15 | self.zero[0] << 30 | self.zero[1] << 31 |
                  self.cnt_zero << 32 | self.cnt_match << 33 |
                  self.state_changed << 34 | int(active) << 35)
        inject = self.regs["options"] >> 2 & 1

        seen = level
        if self.regs["options"] >> 3 & 1:
            more = self.tx_index <= (self.regs["options"] >> 4 & 3)
            seen = level & ~(1 << 6) | int(more) << 6
        matched = []
        if active:
            for i, r in enumerate(self.rules):
                if r is None or (r["one_shot"] and i in self.fired):
                    continue
                if ((self.state ^ r["state_val"]) & r["state_mask"] == 0 and
                        (events ^ r["event_val"]) & r["event_mask"] == 0 and
                        (seen ^ r["level_val"]) & r["level_mask"] == 0):
                    matched.append((i, r))

        conflict = False

        def pick(cands, pin=False):
            key = lambda c: (-((c[1]["fault_override"] & inject) * 16 * pin +
                               c[1]["priority"]), c[0])
            return min(cands, key=key)

        def arbitrate(field):
            nonlocal conflict
            c = [m for m in matched if m[1][field]]
            conflict |= len(c) > 1
            return pick(c)[1] if c else None

        w_state = arbitrate("update_state_en")
        w_t = [arbitrate("t0_cmd"), arbitrate("t1_cmd")]
        w_tx, w_rx = arbitrate("tx_op"), arbitrate("rx_op")
        w_cnt, w_trc = arbitrate("cnt_op"), arbitrate("trace_cmd")

        pins = {}  # pin number (tx_pin_sel numbering) -> (data, oe)
        for pin in range(16):
            cands = []
            for i, r in matched:
                bit = pin % 8
                kind = "uio" if pin < 8 else "uo"
                direct = r[f"{kind}_action_mask"] >> bit & 1
                route = r["tx_route_en"] and r["tx_pin_sel"] == pin
                if not (direct or route):
                    continue
                if route:
                    d = self.sr_tx & 1 if r["tx_op"] == 3 else self.sr_tx >> 7 & 1
                    e = 1
                else:
                    d = r[f"{kind}_out_val"] >> bit & 1
                    e = r["uio_oe_val"] >> bit & 1 if pin < 8 else 1
                conflict |= bool(direct and route)
                cands.append((i, r, d, e))
            if cands:
                levels = [c[1]["fault_override"] & inject for c in cands]
                conflict |= levels.count(0) > 1 or levels.count(1) > 1
                win = pick(cands, pin=True)
                pins[pin] = (win[2], win[3])

        illegal = any(p < 8 and e and self.regs["uio_mode"] >> 2 * p & 3 == 3
                      for p, (d, e) in pins.items())
        engine_set = 0
        for _, r in matched:
            engine_set |= r["fault_set"]
        engine_set |= int(conflict) | int(illegal) << 3
        if not active:
            engine_set = 0
        cmd = w_trc["trace_cmd"] if w_trc else 0
        summary = ((cmd == 1) << 6 | self.state_changed << 5 |
                   (self.cnt_match | self.cnt_zero) << 4 | self.zero[1] << 3 |
                   self.zero[0] << 2 | bool(fall) << 1 | bool(rise))
        self._observe(self.obs)
        self.obs = (engine_set, active, bool(rise or fall), level, self.state, cmd, summary)

        # ---- datapath commit ----
        sc = bool(active and w_state and w_state["next_state"] != self.state)
        cm = cz = 0
        zero = [0, 0]
        if active:
            for n in range(2):
                cmd_t = w_t[n][f"t{n}_cmd"] if w_t[n] else 0
                if cmd_t == 1:
                    self.t[n] = self.regs[f"t{n}_preset"]
                    self.busy[n] = self.t[n] != 0
                elif cmd_t:
                    self.t[n], self.busy[n] = 0, False
                elif self.busy[n]:
                    self.t[n] -= 1
                    if self.t[n] == 0:
                        self.busy[n], zero[n] = False, 1
            rx_bit = 0
            if w_rx and w_rx["rx_pin_sel"] < 15:
                rx_bit = level >> w_rx["rx_pin_sel"] & 1
            if w_tx:
                op = w_tx["tx_op"]
                data = self.regs["tx_data"]
                if op == 1:
                    self.sr_tx, self.tx_index = data & 0xFF, 1
                elif op == 5:
                    self.sr_tx = data >> 8 * (self.tx_index & 3) & 0xFF
                    self.tx_index = min(self.tx_index + 1, 4)
                else:
                    self.sr_tx = [self.sr_tx << 1 & 0xFF, self.sr_tx >> 1, 0][op - 2]
            if w_rx:
                op = w_rx["rx_op"]
                self.sr_rx = [None, (self.sr_rx << 1 | rx_bit) & 0x1FF,
                              (self.sr_rx & 0xFF) >> 1 | rx_bit << 7, 0][op]
            if w_cnt:
                op = w_cnt["cnt_op"]
                new = [None, w_cnt["cnt_imm"], (self.cnt + 1) & 0xFF,
                       (self.cnt - 1) & 0xFF, 0][op]
                cm = int(op != 4 and new == self.regs["cnt_compare"])
                cz = int(self.cnt != 0 and new == 0)
                self.cnt = new
            if w_state:
                self.state = w_state["next_state"]
            for pin, (d, e) in pins.items():
                bit = 1 << pin % 8
                if pin < 8:
                    self.uio = self.uio & ~bit | bit * d
                    self.oe = self.oe & ~bit | bit * e
                else:
                    self.uo = self.uo & ~bit | bit * d
        self.state_changed, self.cnt_match, self.cnt_zero = int(sc), cm, cz
        self.zero = zero
        self.fired.update(i for i, _ in matched)

        # ---- synchronizers ----
        self.prev = self.s2
        self.s2, self.s1 = self.s1, (uio_in << 7) | (ui & 0x7F)
        self.cfg2, self.cfg1 = self.cfg1, ui >> 7

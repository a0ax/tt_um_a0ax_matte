`default_nettype none
// Independent per-resource arbitration. COMMIT only accepts tables whose priorities
// do not increase with the slot number, so "higher priority, then lower index" is
// simply "lowest matching slot". Fault-override rules form a higher class on pins.
module matte_arbiter #(parameter NUM_RULES = 16) (
    input  wire [NUM_RULES*208-1:0] rules,
    input  wire [NUM_RULES-1:0]     match,
    input  wire                     inject_en,
    input  wire [7:0]               sr_tx,

    output logic        st_we,
    output logic [4:0]  st_next,
    output logic [1:0]  t0_cmd,
    output logic [1:0]  t1_cmd,
    output logic [2:0]  tx_op,
    output logic [2:0]  rx_op,
    output logic [3:0]  rx_sel,
    output logic [2:0]  cnt_op,
    output logic [7:0]  cnt_imm,
    output wire  [7:0]  uo_we,
    output wire  [7:0]  uo_d,
    output wire  [7:0]  uio_we,
    output wire  [7:0]  uio_d,
    output wire  [7:0]  uio_oe_d,
    output logic [1:0]  trc_cmd,
    output logic [7:0]  fault_set,
    output wire [22:0]  conflicts   // per resource; OR-ed after a register
);
  localparam N = NUM_RULES;

  wire [N-1:0] hi;          // fault-override elevation in effect
  genvar i, b;
  generate
    for (i = 0; i < N; i = i + 1) begin : g_hi
      assign hi[i] = inject_en & rules[i*208 + matte_pkg::P_OVR];
    end
  endgenerate

  // pre(q)[i] = some slot below i is requesting (parallel prefix OR)
  function automatic [N-1:0] pre(input [N-1:0] q);
    logic [N-1:0] x;
    x = q << 1;
    for (int s = 1; s < N; s = s * 2) x = x | (x << s);
    pre = x;
  endfunction

  // ---- request vectors ----
  logic [N-1:0] q_st, q_t0, q_t1, q_tx, q_rx, q_cnt, q_trc;
  always_comb begin
    for (int k = 0; k < N; k = k + 1) begin
      q_st[k]  = match[k] & rules[k*208 + matte_pkg::P_UPD];
      q_t0[k]  = match[k] & |rules[k*208 + matte_pkg::P_T0 +: 2];
      q_t1[k]  = match[k] & |rules[k*208 + matte_pkg::P_T1 +: 2];
      q_tx[k]  = match[k] & |rules[k*208 + matte_pkg::P_TXOP +: 3];
      q_rx[k]  = match[k] & |rules[k*208 + matte_pkg::P_RXOP +: 3];
      q_cnt[k] = match[k] & |rules[k*208 + matte_pkg::P_CNTOP +: 3];
      q_trc[k] = match[k] & |rules[k*208 + matte_pkg::P_TRC +: 2];
    end
  end

  // ---- one-hot winners ----
  wire [N-1:0] w_st  = q_st  & ~pre(q_st);
  wire [N-1:0] w_t0  = q_t0  & ~pre(q_t0);
  wire [N-1:0] w_t1  = q_t1  & ~pre(q_t1);
  wire [N-1:0] w_tx  = q_tx  & ~pre(q_tx);
  wire [N-1:0] w_rx  = q_rx  & ~pre(q_rx);
  wire [N-1:0] w_cnt = q_cnt & ~pre(q_cnt);
  wire [N-1:0] w_trc = q_trc & ~pre(q_trc);

  always_comb begin
    st_we = |q_st;
    st_next = '0; t0_cmd = '0; t1_cmd = '0; tx_op = '0; rx_op = '0; rx_sel = '0;
    cnt_op = '0; cnt_imm = '0; trc_cmd = '0; fault_set = '0;
    for (int k = 0; k < N; k = k + 1) begin
      st_next   = st_next | ({5{w_st[k]}}  & rules[k*208 + matte_pkg::P_NEXT +: 5]);
      t0_cmd    = t0_cmd  | ({2{w_t0[k]}}  & rules[k*208 + matte_pkg::P_T0 +: 2]);
      t1_cmd    = t1_cmd  | ({2{w_t1[k]}}  & rules[k*208 + matte_pkg::P_T1 +: 2]);
      tx_op     = tx_op   | ({3{w_tx[k]}}  & rules[k*208 + matte_pkg::P_TXOP +: 3]);
      rx_op     = rx_op   | ({3{w_rx[k]}}  & rules[k*208 + matte_pkg::P_RXOP +: 3]);
      rx_sel    = rx_sel  | ({4{w_rx[k]}}  & rules[k*208 + matte_pkg::P_RXSEL +: 4]);
      cnt_op    = cnt_op  | ({3{w_cnt[k]}} & rules[k*208 + matte_pkg::P_CNTOP +: 3]);
      cnt_imm   = cnt_imm | ({8{w_cnt[k]}} & rules[k*208 + matte_pkg::P_CNTIMM +: 8]);
      trc_cmd   = trc_cmd | ({2{w_trc[k]}} & rules[k*208 + matte_pkg::P_TRC +: 2]);
      fault_set = fault_set | ({8{match[k]}} & rules[k*208 + matte_pkg::P_FSET +: 8]);
    end
  end

  // ---- pins: resources 0-7 = uio, 8-15 = uo (same numbering as tx_pin_sel) ----
  wire [15:0] p_we, p_d, p_oe, p_conf, p_dup;
  generate
    for (b = 0; b < 16; b = b + 1) begin : g_pin
      logic [N-1:0] q, d, oe, dup;
      wire  [N-1:0] w;
      always_comb begin
        for (int k = 0; k < N; k = k + 1) begin : per_rule
          logic direct, route, bitv, direct_d, direct_oe;
          route = rules[k*208 + matte_pkg::P_TXRT] &&
                  rules[k*208 + matte_pkg::P_TXSEL +: 4] == b;
          direct = b < 8 ? rules[k*208 + matte_pkg::P_UIO_MASK + (b % 8)]
                         : rules[k*208 + matte_pkg::P_UO_MASK + (b % 8)];
          direct_d = b < 8 ? rules[k*208 + matte_pkg::P_UIO_VAL + (b % 8)]
                           : rules[k*208 + matte_pkg::P_UO_VAL + (b % 8)];
          direct_oe = b < 8 ? rules[k*208 + matte_pkg::P_UIO_OE + (b % 8)] : 1'b1;
          // SHIFT_RIGHT sends the old LSB, everything else the old MSB.
          bitv = rules[k*208 + matte_pkg::P_TXOP +: 3] == 3'd3 ? sr_tx[0] : sr_tx[7];
          q[k]   = match[k] & (direct | route);
          d[k]   = route ? bitv : direct_d;
          oe[k]  = route | direct_oe;
          dup[k] = match[k] & direct & route;
        end
      end
      wire [N-1:0] qh = q & hi;
      wire [N-1:0] ql = q & ~hi;
      wire [N-1:0] sel = |qh ? qh : ql;
      assign w = sel & ~pre(sel);
      assign p_we[b]   = |q;
      assign p_d[b]    = |(w & d);
      assign p_oe[b]   = |(w & oe);
      // A fault override beating a normal rule is intentional, not a conflict.
      assign p_conf[b] = |(qh & pre(qh)) | |(ql & pre(ql));
      assign p_dup[b]  = |dup;
    end
  endgenerate

  assign uio_we = p_we[7:0];
  assign uio_d = p_d[7:0];
  assign uio_oe_d = p_oe[7:0];
  assign uo_we = p_we[15:8];
  assign uo_d = p_d[15:8];

  assign conflicts = {|(q_st & pre(q_st)), |(q_t0 & pre(q_t0)), |(q_t1 & pre(q_t1)),
                      |(q_tx & pre(q_tx)), |(q_rx & pre(q_rx)), |(q_cnt & pre(q_cnt)),
                      |(q_trc & pre(q_trc)), p_conf | p_dup};
endmodule

`default_nettype none
// Independent per-resource arbitration. Higher priority wins, then lower index.
// The "who beats whom" matrix only depends on the (static) rule table, so it is
// registered to keep the match-to-commit path short.
module matte_arbiter #(parameter NUM_RULES = 16) (
    input  wire                     clk,
    input  wire                     rst_n,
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
    output wire         conflict
);
  localparam N = NUM_RULES;

  // by_n[i][j] = rule j beats rule i; by_p is the same for pin writes.
  logic [N-1:0] by_n [N];
  logic [N-1:0] by_p [N];
  wire  [N-1:0] hi;          // fault-override elevation in effect

  genvar i, j, b;
  generate
    for (i = 0; i < N; i = i + 1) begin : g_row
      assign hi[i] = inject_en & rules[i*208 + matte_pkg::P_OVR];
      for (j = 0; j < N; j = j + 1) begin : g_col
        wire [3:0] pi = rules[i*208 + matte_pkg::P_PRIO +: 4];
        wire [3:0] pj = rules[j*208 + matte_pkg::P_PRIO +: 4];
        wire idx_first = j < i;
        wire self = i == j;
        wire bn = !self && (pj > pi || (pj == pi && idx_first));
        wire [4:0] qi = {hi[i], pi};
        wire [4:0] qj = {hi[j], pj};
        wire bp = !self && (qj > qi || (qj == qi && idx_first));
        always_ff @(posedge clk or negedge rst_n)
          if (!rst_n) begin by_n[i][j] <= 1'b0; by_p[i][j] <= 1'b0; end
          else        begin by_n[i][j] <= bn;   by_p[i][j] <= bp;   end
      end
    end
  endgenerate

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
  logic [N-1:0] w_st, w_t0, w_t1, w_tx, w_rx, w_cnt, w_trc;
  always_comb begin
    for (int k = 0; k < N; k = k + 1) begin
      w_st[k]  = q_st[k]  & ~|(q_st  & by_n[k]);
      w_t0[k]  = q_t0[k]  & ~|(q_t0  & by_n[k]);
      w_t1[k]  = q_t1[k]  & ~|(q_t1  & by_n[k]);
      w_tx[k]  = q_tx[k]  & ~|(q_tx  & by_n[k]);
      w_rx[k]  = q_rx[k]  & ~|(q_rx  & by_n[k]);
      w_cnt[k] = q_cnt[k] & ~|(q_cnt & by_n[k]);
      w_trc[k] = q_trc[k] & ~|(q_trc & by_n[k]);
    end
  end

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
      logic [N-1:0] q, w, d, oe, dup;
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
        for (int k = 0; k < N; k = k + 1) w[k] = q[k] & ~|(q & by_p[k]);
      end
      wire [N-1:0] qh = q & hi;
      wire [N-1:0] ql = q & ~hi;
      assign p_we[b]   = |q;
      assign p_d[b]    = |(w & d);
      assign p_oe[b]   = |(w & oe);
      // A fault override beating a normal rule is intentional, not a conflict.
      assign p_conf[b] = |(qh & (qh - 1'b1)) | |(ql & (ql - 1'b1));
      assign p_dup[b]  = |dup;
    end
  endgenerate

  assign uio_we = p_we[7:0];
  assign uio_d = p_d[7:0];
  assign uio_oe_d = p_oe[7:0];
  assign uo_we = p_we[15:8];
  assign uo_d = p_d[15:8];

  assign conflict = |(q_st & (q_st - 1'b1)) | |(q_t0 & (q_t0 - 1'b1)) |
                    |(q_t1 & (q_t1 - 1'b1)) | |(q_tx & (q_tx - 1'b1)) |
                    |(q_rx & (q_rx - 1'b1)) | |(q_cnt & (q_cnt - 1'b1)) |
                    |(q_trc & (q_trc - 1'b1)) | |p_conf | |p_dup;
endmodule

// SPDX-License-Identifier: Apache-2.0
// MATTE: Match-Action Timed Transaction Engine.
`default_nettype none

module tt_um_a0ax_matte #(
    parameter NUM_RULES = 16,          // 1..24; 24 misses 40 MHz timing
    parameter TRACE_DEPTH = 16,        // power of two, <= 32
    parameter TIMER_WIDTH = 24,        // <= 24
    parameter CLK_HZ = 35_000_000      // informational; timing is in cycles
) (
    input  wire [7:0] ui_in,
    output wire [7:0] uo_out,
    input  wire [7:0] uio_in,
    output wire [7:0] uio_out,
    output wire [7:0] uio_oe,
    input  wire       ena,
    input  wire       clk,
    input  wire       rst_n
);
  wire rstn;
  matte_reset_sync u_rst (.clk(clk), .rst_n(rst_n), .rst_sync_n(rstn));

  // ---- inputs ----
  wire cfg_mode;
  matte_sync u_cfg_sync (.clk(clk), .rst_n(rstn), .d(ui_in[7]), .q(cfg_mode));
  wire [14:0] level, rising, falling;
  matte_sync #(.W(15)) u_in_sync (.clk(clk), .rst_n(rstn), .d({uio_in, ui_in[6:0]}), .q(level));
  matte_event_detect u_edge (.clk(clk), .rst_n(rstn), .level(level), .rising(rising), .falling(falling));

  // ---- configuration ----
  wire selected, byte_valid, frame_end, partial, miso;
  wire [7:0] rx_byte, tx_byte;
  wire [5:0] byte_idx;
  matte_cfg_spi u_spi (
      .clk(clk), .rst_n(rstn), .enable(cfg_mode), .sclk_pin(ui_in[0]), .mosi_pin(ui_in[1]),
      .cs_n_pin(ui_in[2]), .tx_byte(tx_byte), .miso(miso), .selected(selected),
      .byte_valid(byte_valid), .rx_byte(rx_byte), .byte_idx(byte_idx),
      .frame_end(frame_end), .partial(partial));

  wire [4:0] rule_idx, initial_state, state;
  wire rule_reading;
  wire rule_wr, rule_disable, rule_clear, rearm, start, clear_faults, clear_trace, cfg_error;
  wire program_valid, run_en;
  wire [207:0] rule_wdata, rule_rdata;
  wire [NUM_RULES*208-1:0] rules;
  wire [NUM_RULES-1:0] rule_valid, rule_fired, rule_ovr, match;
  wire rule_unsorted, bank_busy;
  wire [23:0] t0_preset, t1_preset;
  wire [31:0] tx_data;
  wire [8:0] sr_rx;
  wire [7:0] cnt_compare, sr_tx, cnt, trace_index;
  wire tx_more;
  wire [15:0] uio_mode;
  // 0 FAULT_TO_UO7, 1 TRACE_ENABLE, 2 FAULT_INJECTION_ENABLE, 3 TX_MORE_TO_UI6,
  // 5:4 number of TX_DATA bytes minus one
  wire [5:0] options;
  logic [7:0] faults;
  wire [5:0] trace_count;
  wire [47:0] trace_entry;
  wire trace_rd_valid, trace_frozen, trace_overflow, trace_sat, trace_overwrite;

  logic ena_q;  // registered: keeps the pad out of the match-to-commit path
  always_ff @(posedge clk or negedge rstn)
    if (!rstn) ena_q <= 1'b0;
    else       ena_q <= ena;
  wire active = run_en & ~cfg_mode & ena_q & ~bank_busy;
  wire [7:0] status0 = {cfg_mode, faults[2], trace_overflow, trace_frozen,
                        trace_count != 6'd0, active, run_en, program_valid};

  matte_cfg_loader #(.NUM_RULES(NUM_RULES)) u_loader (
      .clk(clk), .rst_n(rstn), .ena(ena), .cfg_mode(cfg_mode), .selected(selected),
      .byte_valid(byte_valid), .rx_byte(rx_byte), .byte_idx(byte_idx), .frame_end(frame_end),
      .partial(partial), .tx_byte(tx_byte), .rule_idx(rule_idx), .rule_wr(rule_wr),
      .rule_wdata(rule_wdata), .rule_reading(rule_reading), .rule_disable(rule_disable), .rule_clear(rule_clear),
      .rearm(rearm), .rule_rdata(rule_rdata), .rule_valid(rule_valid), .rule_ovr(rule_ovr),
      .rule_unsorted(rule_unsorted), .start(start), .clear_faults(clear_faults), .clear_trace(clear_trace),
      .cfg_error(cfg_error), .program_valid(program_valid), .run_en(run_en),
      .t0_preset(t0_preset), .t1_preset(t1_preset), .tx_data(tx_data),
      .cnt_compare(cnt_compare), .initial_state(initial_state), .uio_mode(uio_mode),
      .options(options), .sr_rx(sr_rx), .status0(status0), .faults(faults),
      .trace_count(trace_count), .trace_sat(trace_sat), .state(state), .cnt(cnt),
      .trace_index(trace_index), .trace_entry(trace_entry), .trace_rd_valid(trace_rd_valid));

  matte_rule_bank #(.NUM_RULES(NUM_RULES)) u_bank (
      .clk(clk), .rst_n(rstn), .idx(rule_idx), .wr(rule_wr), .wdata(rule_wdata),
      .disable_rule(rule_disable), .reading(rule_reading), .busy(bank_busy), .clear_all(rule_clear), .rearm(rearm), .match(match),
      .rules(rules), .valid(rule_valid), .fired(rule_fired), .rdata(rule_rdata), .ovr(rule_ovr),
      .unsorted(rule_unsorted));

  // ---- engine ----
  wire state_changed, cnt_match, cnt_zero, t0_zero, t1_zero;
  // bit 35 = CYCLE_TICK
  wire [35:0] events = {active, state_changed, cnt_match, cnt_zero, t1_zero, t0_zero,
                        falling, rising};

  // Like FAULT_TO_UO7: rules can test "more TX bytes left" as the level of ui6.
  wire [14:0] match_level = {level[14:7], options[3] ? tx_more : level[6], level[5:0]};

  matte_matcher #(.NUM_RULES(NUM_RULES)) u_match (
      .rules(rules), .valid(rule_valid), .fired(rule_fired), .active(active),
      .state(state), .events(events), .level(match_level), .match(match));

  wire st_we;
  wire [22:0] conflicts;
  wire [4:0] st_next;
  wire [1:0] t0_cmd, t1_cmd, trc_cmd;
  wire [2:0] tx_op, rx_op, cnt_op;
  wire [3:0] rx_sel;
  wire [7:0] cnt_imm, uo_we, uo_d, uio_we, uio_d, uio_oe_d, rule_fault_set;

  matte_arbiter #(.NUM_RULES(NUM_RULES)) u_arb (
      .rules(rules), .match(match), .inject_en(options[2]),
      .sr_tx(sr_tx), .st_we(st_we), .st_next(st_next), .t0_cmd(t0_cmd), .t1_cmd(t1_cmd),
      .tx_op(tx_op), .rx_op(rx_op), .rx_sel(rx_sel), .cnt_op(cnt_op), .cnt_imm(cnt_imm),
      .uo_we(uo_we), .uo_d(uo_d), .uio_we(uio_we), .uio_d(uio_d), .uio_oe_d(uio_oe_d),
      .trc_cmd(trc_cmd), .fault_set(rule_fault_set), .conflicts(conflicts));

  wire [7:0] uo_q, uio_q, uio_oe_q;
  matte_datapath #(.TIMER_WIDTH(TIMER_WIDTH)) u_dp (
      .clk(clk), .rst_n(rstn), .start(start), .active(active), .initial_state(initial_state),
      .t0_preset(t0_preset), .t1_preset(t1_preset), .tx_data(tx_data),
      .cnt_compare(cnt_compare), .level(level), .tx_last(options[5:4]), .tx_more(tx_more),
      .st_we(st_we), .st_next(st_next),
      .t0_cmd(t0_cmd), .t1_cmd(t1_cmd), .tx_op(tx_op), .rx_op(rx_op), .rx_sel(rx_sel),
      .cnt_op(cnt_op), .cnt_imm(cnt_imm), .uo_we(uo_we), .uo_d(uo_d), .uio_we(uio_we),
      .uio_d(uio_d), .uio_oe_d(uio_oe_d), .state(state), .sr_tx(sr_tx), .sr_rx(sr_rx),
      .cnt(cnt), .uo_q(uo_q), .uio_q(uio_q), .uio_oe_q(uio_oe_q),
      .state_changed(state_changed), .cnt_match(cnt_match), .cnt_zero(cnt_zero),
      .t0_zero(t0_zero), .t1_zero(t1_zero));

  // ---- faults ----
  // input-only pin asked to drive
  wire [7:0] in_only;
  genvar i;
  generate
    for (i = 0; i < 8; i = i + 1) begin : g_in_only
      assign in_only[i] = uio_mode[2*i +: 2] == 2'd3;
    end
  endgenerate
  // Observation stage. Fault flags and the trace are one clock behind the engine, so that
  // match -> arbitrate -> conflict detect -> trace write is not a single-cycle path.
  // Protocol state and pins are not delayed.
  logic [7:0] obs_fset, obs_drive;
  logic [22:0] obs_conf;
  logic [6:0] obs_summary;
  logic [14:0] obs_level;
  logic [4:0] obs_state;
  logic [1:0] obs_cmd;
  logic obs_active, obs_changed;
  always_ff @(posedge clk or negedge rstn)
    if (!rstn) begin
      obs_fset <= '0; obs_drive <= '0; obs_conf <= '0; obs_summary <= '0; obs_level <= '0; obs_state <= '0; obs_cmd <= '0;
      obs_active <= 1'b0; obs_changed <= 1'b0;
    end else begin
      // conflicts and requests are already zero when inactive (nothing matches)
      obs_fset    <= start ? 8'd0 : rule_fault_set;
      obs_conf    <= start ? 23'd0 : conflicts;
      obs_drive   <= start ? 8'd0 : uio_we & uio_oe_d;   // pins asked to drive
      obs_active  <= active & ~start;
      obs_changed <= |(rising | falling);
      obs_level   <= level;
      obs_state   <= state;
      obs_cmd     <= trc_cmd;
      obs_summary <= {trc_cmd == 2'd1, state_changed, cnt_match | cnt_zero,
                      t1_zero, t0_zero, |falling, |rising};
    end

  wire illegal = |(obs_drive & in_only);
  wire [7:0] obs_set = obs_fset | {4'd0, illegal, 2'd0, |obs_conf};
  wire [7:0] fault_now = obs_set | {5'd0, cfg_error, trace_overwrite, 1'b0};
  always_ff @(posedge clk or negedge rstn)
    if (!rstn) faults <= '0;
    else        faults <= (clear_faults ? 8'd0 : faults) | fault_now;
  // TRACE_OVERFLOW and CFG_ERROR do not freeze the trace (see docs/architecture.md).
  wire freezing = |(obs_set & ~faults & 8'hF9);
  wire [7:0] summary = {freezing, obs_summary};

  matte_trace #(.DEPTH(TRACE_DEPTH)) u_trace (
      .clk(clk), .rst_n(rstn), .new_session(start), .clear_trace(clear_trace),
      .clear_faults(clear_faults), .enable(options[1]), .active(obs_active),
      .input_changed(obs_changed), .freezing_fault(freezing), .cmd(obs_cmd),
      .inputs(obs_level), .state(obs_state), .summary(summary), .rd_index(trace_index),
      .rd_entry(trace_entry), .rd_valid(trace_rd_valid), .count(trace_count),
      .frozen(trace_frozen), .overflow(trace_overflow), .saturated(trace_sat),
      .overwrite(trace_overwrite));

  // ---- pins ----
  wire [7:0] uo_run = {options[0] ? |faults : uo_q[7], uo_q[6:0]};
  assign uo_out = !ena ? 8'd0 : cfg_mode ? {7'd0, miso} : active ? uo_run : 8'd0;
  matte_pin_driver u_pins (
      .drive(active), .mode(uio_mode), .data(uio_q), .oe_req(uio_oe_q),
      .pad_out(uio_out), .pad_oe(uio_oe));

  wire _unused = &{CLK_HZ[0], 1'b0};
endmodule

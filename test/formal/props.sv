// Formal properties for individual MATTE blocks. One top per sby task.
`default_nettype none

module f_pins (input wire drive, input wire [15:0] mode, input wire [7:0] data, oe_req);
  wire [7:0] out, oe;
  matte_pin_driver dut (.drive(drive), .mode(mode), .data(data), .oe_req(oe_req),
                        .pad_out(out), .pad_oe(oe));
  integer i;
  always @* for (i = 0; i < 8; i = i + 1) begin
    if (mode[2*i +: 2] == 2'd1) assert (!(oe[i] && out[i]));   // open drain never high
    if (mode[2*i +: 2] == 2'd2) assert (!(oe[i] && !out[i]));  // open source never low
    if (mode[2*i +: 2] == 2'd3) assert (!oe[i]);               // input only
    if (!drive || !oe_req[i]) assert (!oe[i]);
  end
endmodule

module f_timer (input wire clk, input wire clr, run, input wire [1:0] cmd, input wire [3:0] preset);
  reg init = 1'b1;
  always @(posedge clk) init <= 1'b0;
  wire rst_n = !init;
  wire [3:0] count;
  wire busy, zero;
  matte_timer #(.W(4)) dut (.clk(clk), .rst_n(rst_n), .clr(clr), .run(run), .cmd(cmd),
                            .preset(preset), .count(count), .busy(busy), .zero(zero));
  reg past = 1'b0;
  always @(posedge clk) past <= rst_n;
  always @* if (rst_n) begin
    assert (busy == (count != 0));
    if (zero) assert (!busy && count == 0);
  end
  always @(posedge clk) if (past && rst_n) begin
    // expires exactly on the 1 -> 0 decrement, never otherwise
    assert (zero == $past(run && !clr && cmd == 0 && busy && count == 1));
    if ($past(busy && run && !clr && cmd == 0)) assert (count == $past(count) - 4'd1);
  end
endmodule

module f_arbiter (input wire [623:0] rules, input wire [2:0] match, input wire inject,
                  input wire [7:0] sr);
  wire st_we;
  wire [22:0] conflicts;
  wire [4:0] st_next;
  wire [7:0] uo_we, uo_d;
  matte_arbiter #(.NUM_RULES(3)) dut (.rules(rules), .match(match),
      .inject_en(inject), .sr_tx(sr), .st_we(st_we), .st_next(st_next), .uo_we(uo_we),
      .uo_d(uo_d), .conflicts(conflicts));

  // independent reference: scan from the highest priority, lowest index
  reg found;
  reg [4:0] ref_next;
  integer p, k, writers;
  always @* begin
    found = 1'b0;
    ref_next = 5'd0;
    writers = 0;
    for (p = 15; p >= 0; p = p - 1)
      for (k = 0; k < 3; k = k + 1)
        if (!found && match[k] && rules[k*208 + 86] && rules[k*208 + 92 +: 4] == p[3:0]) begin
          found = 1'b1;
          ref_next = rules[k*208 + 87 +: 5];
        end
    for (k = 0; k < 3; k = k + 1)
      if (match[k] && rules[k*208 + 86]) writers = writers + 1;
  end
  always @* begin
    assume (rules[92 +: 4] >= rules[208 + 92 +: 4]);        // what COMMIT guarantees
    assume (rules[208 + 92 +: 4] >= rules[416 + 92 +: 4]);
  end
  always @* begin
    assert (st_we == found);
    if (found) assert (st_next == ref_next);
    if (writers > 1) assert (|conflicts);
  end
endmodule

module f_trace (input wire clk, input wire new_session, clr_t, clr_f, enable, active, changed,
                fault, input wire [1:0] cmd);
  reg init = 1'b1;
  always @(posedge clk) init <= 1'b0;
  wire rst_n = !init;
  wire [5:0] count;
  wire frozen, overflow, overwrite;
  matte_trace #(.DEPTH(4)) dut (.clk(clk), .rst_n(rst_n), .new_session(new_session),
      .clear_trace(clr_t), .clear_faults(clr_f), .enable(enable), .active(active),
      .input_changed(changed), .freezing_fault(fault), .cmd(cmd), .inputs(15'd0),
      .state(5'd0), .summary(8'd0), .rd_index(8'd0), .count(count), .frozen(frozen),
      .overflow(overflow), .overwrite(overwrite));
  // shadow registers: what was true in the previous cycle
  reg held = 1'b0, carried = 1'b0, faulted = 1'b0;
  reg [5:0] old_count = 6'd0;
  always @(posedge clk) begin
    held    <= rst_n && frozen && !new_session && !clr_t;
    carried <= rst_n && fault && !frozen && enable && active && !new_session && !clr_t;
    faulted <= rst_n && fault && !clr_t && !clr_f;
    old_count <= count;
  end
  always @* if (rst_n) begin
    assert (count <= 4);
    if (frozen) assert (!overwrite);
    if (held) assert (count == old_count);
    // the entry that carries a fault is written before the freeze takes hold
    if (carried) assert (count != 0);
    if (faulted) assert (frozen);
  end
endmodule

module f_oneshot (input wire clk, input wire wr, dis, clear_all, rearm,
                  input wire [4:0] idx, input wire [207:0] wdata,
                  input wire [4:0] state, input wire [35:0] events, input wire [14:0] level);
  reg init = 1'b1;
  always @(posedge clk) init <= 1'b0;
  wire rst_n = !init;
  wire [415:0] rules;
  wire [1:0] valid, fired, match;
  matte_rule_bank #(.NUM_RULES(2)) bank (.clk(clk), .rst_n(rst_n), .idx(idx), .wr(wr),
      .wdata(wdata), .disable_rule(dis), .reading(1'b0), .clear_all(clear_all), .rearm(rearm), .match(match),
      .rules(rules), .valid(valid), .fired(fired));
  matte_matcher #(.NUM_RULES(2)) m (.rules(rules), .valid(valid), .fired(fired), .active(1'b1),
      .state(state), .events(events), .level(level), .match(match));
  reg past = 1'b0;
  always @(posedge clk) past <= rst_n;
  // a consumed one-shot rule stays blocked until something rearms it
  always @* if (rst_n && fired[0] && rules[4]) assert (!match[0]);
  always @(posedge clk) if (past && rst_n) begin
    if ($past(match[0] && !rearm && !clear_all && !((wr || dis) && idx == 0))) assert (fired[0]);
    if ($past(rearm)) assert (fired == 0);
  end
endmodule

module f_loader (input wire clk, input wire ena, cfg_mode, selected, byte_valid, frame_end,
                 partial, input wire [7:0] rx_byte, input wire [5:0] byte_idx);
  reg init = 1'b1;
  always @(posedge clk) init <= 1'b0;
  wire rst_n = !init;
  wire rule_wr, program_valid, run_en;
  wire [207:0] wdata;
  matte_cfg_loader #(.NUM_RULES(2)) dut (.clk(clk), .rst_n(rst_n), .ena(ena),
      .cfg_mode(cfg_mode), .selected(selected), .byte_valid(byte_valid), .rx_byte(rx_byte),
      .byte_idx(byte_idx), .frame_end(frame_end), .partial(partial), .rule_wr(rule_wr),
      .rule_wdata(wdata), .program_valid(program_valid), .run_en(run_en),
      .rule_rdata(208'd0), .rule_valid(2'b0), .rule_ovr(2'b0), .rule_unsorted(1'b0), .sr_rx(9'd0), .status0(8'd0),
      .faults(8'd0), .trace_count(6'd0), .trace_sat(1'b0), .state(5'd0), .cnt(8'd0),
      .trace_entry(48'd0), .trace_rd_valid(1'b0));
  // a rule is only written by a complete frame with a good CRC and a legal record
  always @* if (rst_n && rule_wr) begin
    assert (frame_end && !partial && ena && byte_idx == 6'd30);
    assert (wdata[3:0] == 4'd0 && wdata[41:39] <= 3'd5 && wdata[33:31] <= 3'd3 &&
            wdata[26:24] <= 3'd4 && wdata[11:8] == 4'd0);
  end
  reg past = 1'b0;
  always @(posedge clk) past <= rst_n;
  always @(posedge clk) if (past && rst_n) if ($past(!ena)) assert (!run_en);
endmodule

module f_datapath (input wire clk, input wire start, active, st_we, input wire [4:0] st_next, init_state,
                   input wire [2:0] tx_op, rx_op, cnt_op, input wire [3:0] rx_sel,
                   input wire [7:0] cnt_imm, cmp, input wire [14:0] level,
                   input wire [31:0] tx_data, input wire [1:0] tx_last);
  reg init = 1'b1;
  always @(posedge clk) init <= 1'b0;
  wire rst_n = !init;
  wire [4:0] state;
  wire [7:0] sr_tx, cnt;
  wire [8:0] sr_rx;
  wire tx_more;
  wire cnt_match, cnt_zero;
  matte_datapath #(.TIMER_WIDTH(4)) dut (.clk(clk), .rst_n(rst_n), .start(start), .active(active),
      .initial_state(init_state), .tx_last(tx_last), .tx_more(tx_more), .t0_preset(24'd3), .t1_preset(24'd2), .tx_data(tx_data),
      .cnt_compare(cmp), .level(level), .st_we(st_we), .st_next(st_next), .t0_cmd(2'd0),
      .t1_cmd(2'd0), .tx_op(tx_op), .rx_op(rx_op), .rx_sel(rx_sel), .cnt_op(cnt_op),
      .cnt_imm(cnt_imm), .uo_we(8'd0), .uo_d(8'd0), .uio_we(8'd0), .uio_d(8'd0),
      .uio_oe_d(8'd0), .state(state), .sr_tx(sr_tx), .sr_rx(sr_rx), .cnt(cnt),
      .cnt_match(cnt_match), .cnt_zero(cnt_zero));

  wire rx_bit = rx_sel == 4'd15 ? 1'b0 : level[rx_sel];
  reg live = 1'b0, idle = 1'b0, p_bit = 1'b0;
  reg [2:0] p_tx = 0, p_rx = 0, p_cnt = 0;
  reg [8:0] o_rx = 0;
  reg [7:0] o_tx = 0, o_cnt = 0, p_data = 0, p_imm = 0, p_cmp = 0;
  reg [4:0] o_state = 0;
  always @(posedge clk) begin
    live <= rst_n && !start && active;
    idle <= rst_n && !start && !active;
    p_tx <= tx_op; p_rx <= rx_op; p_cnt <= cnt_op; p_bit <= rx_bit;
    o_tx <= sr_tx; o_rx <= sr_rx; o_cnt <= cnt; o_state <= state;
    p_data <= tx_data[7:0]; p_imm <= cnt_imm; p_cmp <= cmp;
  end
  always @* if (rst_n) begin
    if (live && p_tx == 3'd1) assert (sr_tx == p_data);
    if (live && p_tx == 3'd2) assert (sr_tx == {o_tx[6:0], 1'b0});
    if (live && p_tx == 3'd3) assert (sr_tx == {1'b0, o_tx[7:1]});
    if (live && p_rx == 3'd1) assert (sr_rx == {o_rx[7:0], p_bit});
    if (live && p_rx == 3'd2) assert (sr_rx == {1'b0, p_bit, o_rx[7:1]});
    if (live && p_cnt == 3'd1) assert (cnt == p_imm);
    if (live && p_cnt == 3'd2) assert (cnt == ((o_cnt + 9'd1) & 9'h0FF));
    if (live && p_cnt == 3'd3) assert (cnt == ((o_cnt + 9'h0FF) & 9'h0FF));
    if (cnt_zero) assert (cnt == 8'd0);
    if (cnt_match) assert (cnt == p_cmp);
    if (idle) assert (state == o_state && sr_tx == o_tx && sr_rx == o_rx && cnt == o_cnt);
  end
endmodule

// outside configuration mode the SPI pins cannot produce a byte or end a frame
module f_spi (input wire clk, enable, sclk, mosi, cs_n, input wire [7:0] tx_byte);
  reg init = 1'b1;
  always @(posedge clk) init <= 1'b0;
  wire rst_n = !init;
  wire selected, byte_valid, frame_end;
  matte_cfg_spi dut (.clk(clk), .rst_n(rst_n), .enable(enable), .sclk_pin(sclk),
      .mosi_pin(mosi), .cs_n_pin(cs_n), .tx_byte(tx_byte), .selected(selected),
      .byte_valid(byte_valid), .frame_end(frame_end));
  reg was_off = 1'b0;
  always @(posedge clk) was_off <= !enable;
  always @* if (rst_n) begin
    if (!enable) assert (!selected && !frame_end);
    if (was_off) assert (!byte_valid);
  end
endmodule

// while reset is asserted nothing is committed or running
module f_reset (input wire clk, rst_n, ena, cfg_mode, selected, byte_valid, frame_end, partial,
                input wire [7:0] rx_byte, input wire [5:0] byte_idx);
  wire program_valid, run_en;
  matte_cfg_loader #(.NUM_RULES(2)) dut (.clk(clk), .rst_n(rst_n), .ena(ena),
      .cfg_mode(cfg_mode), .selected(selected), .byte_valid(byte_valid), .rx_byte(rx_byte),
      .byte_idx(byte_idx), .frame_end(frame_end), .partial(partial),
      .program_valid(program_valid), .run_en(run_en), .rule_rdata(208'd0), .rule_valid(2'b0),
      .rule_ovr(2'b0), .rule_unsorted(1'b0), .sr_rx(9'd0), .status0(8'd0), .faults(8'd0),
      .trace_count(6'd0), .trace_sat(1'b0), .state(5'd0), .cnt(8'd0), .trace_entry(48'd0),
      .trace_rd_valid(1'b0));
  always @* if (!rst_n) assert (!program_valid && !run_en);
endmodule

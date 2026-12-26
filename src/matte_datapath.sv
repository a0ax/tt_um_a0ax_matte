`default_nettype none
// The single shared datapath: state, timers, TX/RX, counter, pin latches.
module matte_datapath #(parameter TIMER_WIDTH = 24) (
    input  wire        clk,
    input  wire        rst_n,
    input  wire        start,
    input  wire        active,
    input  wire [4:0]  initial_state,
    input  wire [23:0] t0_preset,
    input  wire [23:0] t1_preset,
    input  wire [7:0]  tx_data,
    input  wire [7:0]  cnt_compare,
    input  wire [14:0] level,

    input  wire        st_we,
    input  wire [4:0]  st_next,
    input  wire [1:0]  t0_cmd,
    input  wire [1:0]  t1_cmd,
    input  wire [2:0]  tx_op,
    input  wire [2:0]  rx_op,
    input  wire [3:0]  rx_sel,
    input  wire [2:0]  cnt_op,
    input  wire [7:0]  cnt_imm,
    input  wire [7:0]  uo_we,
    input  wire [7:0]  uo_d,
    input  wire [7:0]  uio_we,
    input  wire [7:0]  uio_d,
    input  wire [7:0]  uio_oe_d,

    output logic [4:0] state,
    output logic [7:0] sr_tx,
    output logic [7:0] sr_rx,
    output logic [7:0] cnt,
    output logic [7:0] uo_q,
    output logic [7:0] uio_q,
    output logic [7:0] uio_oe_q,
    output logic       state_changed,
    output logic       cnt_match,
    output logic       cnt_zero,
    output wire        t0_zero,
    output wire        t1_zero
);
  wire [TIMER_WIDTH-1:0] t0_count, t1_count;
  wire t0_busy, t1_busy;

  matte_timer #(.W(TIMER_WIDTH)) u_t0 (
      .clk(clk), .rst_n(rst_n), .clr(start), .run(active), .cmd(t0_cmd),
      .preset(t0_preset[TIMER_WIDTH-1:0]), .count(t0_count), .busy(t0_busy), .zero(t0_zero));
  matte_timer #(.W(TIMER_WIDTH)) u_t1 (
      .clk(clk), .rst_n(rst_n), .clr(start), .run(active), .cmd(t1_cmd),
      .preset(t1_preset[TIMER_WIDTH-1:0]), .count(t1_count), .busy(t1_busy), .zero(t1_zero));

  wire rx_bit = rx_sel == 4'd15 ? 1'b0 : level[rx_sel];
  wire cnt_go = active && cnt_op != 3'd0 && cnt_op <= 3'd4;
  wire [7:0] cnt_new = cnt_op == 3'd1 ? cnt_imm :
                       cnt_op == 3'd2 ? cnt + 8'd1 :
                       cnt_op == 3'd3 ? cnt - 8'd1 : 8'd0;

  // Flags are compared for every operation in parallel, from registers, then selected.
  // This keeps the adder out of the path after arbitration.
  wire inc_match = (cnt + 8'd1) == cnt_compare;
  wire dec_match = (cnt - 8'd1) == cnt_compare;
  wire match_next = cnt_op == 3'd1 ? cnt_imm == cnt_compare :
                    cnt_op == 3'd2 ? inc_match : cnt_op == 3'd3 && dec_match;
  wire zero_next = cnt != 8'd0 &&
                   (cnt_op == 3'd1 ? cnt_imm == 8'd0 : cnt_op == 3'd2 ? cnt == 8'hFF :
                    cnt_op == 3'd3 ? cnt == 8'd1 : cnt_op == 3'd4);

  always_ff @(posedge clk or negedge rst_n)
    if (!rst_n) begin
      state <= '0; sr_tx <= '0; sr_rx <= '0; cnt <= '0;
      uo_q <= '0; uio_q <= '0; uio_oe_q <= '0;
      state_changed <= 1'b0; cnt_match <= 1'b0; cnt_zero <= 1'b0;
    end else if (start) begin
      state <= initial_state; sr_tx <= '0; sr_rx <= '0; cnt <= '0;
      uo_q <= '0; uio_q <= '0; uio_oe_q <= '0;
      state_changed <= 1'b0; cnt_match <= 1'b0; cnt_zero <= 1'b0;
    end else begin
      state_changed <= active && st_we && st_next != state;
      cnt_match <= cnt_go && match_next;
      cnt_zero <= cnt_go && zero_next;
      if (active) begin
        if (st_we) state <= st_next;
        case (tx_op)
          3'd1: sr_tx <= tx_data;
          3'd2: sr_tx <= {sr_tx[6:0], 1'b0};
          3'd3: sr_tx <= {1'b0, sr_tx[7:1]};
          3'd4: sr_tx <= '0;
          default: ;
        endcase
        case (rx_op)
          3'd1: sr_rx <= {sr_rx[6:0], rx_bit};
          3'd2: sr_rx <= {rx_bit, sr_rx[7:1]};
          3'd3: sr_rx <= '0;
          default: ;
        endcase
        if (cnt_go) cnt <= cnt_new;
        uo_q     <= (uo_q & ~uo_we) | (uo_d & uo_we);
        uio_q    <= (uio_q & ~uio_we) | (uio_d & uio_we);
        uio_oe_q <= (uio_oe_q & ~uio_we) | (uio_oe_d & uio_we);
      end
    end
endmodule

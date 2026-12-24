`default_nettype none
// Diagnostic ring buffer. Entry = {delta[16], inputs[15], state[5], summary[8], 4'b0}.
module matte_trace #(parameter DEPTH = 16) (
    input  wire        clk,
    input  wire        rst_n,
    input  wire        new_session,    // START
    input  wire        clear_trace,
    input  wire        clear_faults,
    input  wire        enable,
    input  wire        active,
    input  wire        input_changed,
    input  wire        freezing_fault, // newly set fault that freezes the trace
    input  wire [1:0]  cmd,            // 1 mark, 2 freeze, 3 unfreeze
    input  wire [14:0] inputs,
    input  wire [4:0]  state,
    input  wire [7:0]  summary,
    input  wire [7:0]  rd_index,
    output logic [47:0] rd_entry,
    output wire        rd_valid,
    output logic [5:0] count,
    output wire        frozen,
    output logic       overflow,
    output logic       saturated,
    output wire        overwrite
);
  localparam AW = $clog2(DEPTH);
  logic [43:0] mem [DEPTH];
  logic [15:0] ts;
  logic sat_now, man_frz, fault_frz;

  assign frozen = man_frz | fault_frz;
  wire capture = enable & active & ~frozen & (input_changed | freezing_fault | (cmd == 2'd1));
  assign overwrite = capture && count == DEPTH;
  wire clr = new_session | clear_trace;
  // cycles since the previous entry, including this one, saturating
  wire [15:0] delta = ts == 16'hFFFF ? 16'hFFFF : ts + 16'd1;

  always_ff @(posedge clk or negedge rst_n)
    if (!rst_n) begin
      count <= '0; ts <= '0; sat_now <= 1'b0;
      man_frz <= 1'b0; fault_frz <= 1'b0; overflow <= 1'b0; saturated <= 1'b0;
    end else begin
      if (clear_trace || clear_faults) fault_frz <= 1'b0;
      else if (freezing_fault)         fault_frz <= 1'b1;
      if (clr) begin
        count <= '0; ts <= '0; sat_now <= 1'b0;
        man_frz <= 1'b0; overflow <= 1'b0; saturated <= 1'b0;
      end else begin
        if (active && cmd == 2'd2)      man_frz <= 1'b1;
        else if (active && cmd == 2'd3) man_frz <= 1'b0;
        if (capture) begin
          ts <= '0; sat_now <= 1'b0;
          if (sat_now) saturated <= 1'b1;
          if (count == DEPTH) overflow <= 1'b1;
          else count <= count + 6'd1;
        end else if (active) begin
          ts <= delta;
          if (ts == 16'hFFFF) sat_now <= 1'b1;
        end
      end
    end

  // shift register: the newest entry enters at the top, so no write decoder or pointer
  genvar i;
  generate
    for (i = 0; i < DEPTH; i = i + 1) begin : g_mem
      wire [43:0] above;
      if (i == DEPTH - 1) begin : g_new
        assign above = {delta, inputs, state, summary};
      end else begin : g_old
        assign above = mem[i+1];
      end
      always_ff @(posedge clk or negedge rst_n)
        if (!rst_n)               mem[i] <= '0;
        else if (capture && !clr) mem[i] <= above;
    end
  endgenerate

  assign rd_valid = rd_index < {2'b0, count};
  wire [AW-1:0] raddr = rd_index[AW-1:0] - count[AW-1:0];  // oldest = DEPTH - count
  always_comb begin
    rd_entry = '0;
    for (int k = 0; k < DEPTH; k = k + 1)
      if (rd_valid && raddr == k[AW-1:0]) rd_entry = {mem[k], 4'b0};
  end
endmodule

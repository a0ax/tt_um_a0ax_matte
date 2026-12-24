`default_nettype none
// Register-based rule storage, valid bitmap and one-shot "fired" bitmap.
module matte_rule_bank #(parameter NUM_RULES = 16) (
    input  wire                     clk,
    input  wire                     rst_n,
    input  wire [4:0]               idx,       // write / disable / read index
    input  wire                     wr,
    input  wire [207:0]             wdata,
    input  wire                     disable_rule,
    input  wire                     clear_all,
    input  wire                     rearm,
    input  wire [NUM_RULES-1:0]     match,
    output wire [NUM_RULES*208-1:0] rules,
    output logic [NUM_RULES-1:0]    valid,
    output logic [NUM_RULES-1:0]    fired,
    output logic [207:0]            rdata,
    output wire [NUM_RULES-1:0]     ovr,
    output wire                     unsorted    // a later valid slot has higher priority
);
  logic [207:0] mem [NUM_RULES];
  // lim[i] = priority of the nearest valid slot below i
  wire [3:0] lim [NUM_RULES+1];
  wire [NUM_RULES-1:0] bad;
  assign lim[0] = 4'hF;
  assign unsorted = |bad;
  genvar i;
  generate
    for (i = 0; i < NUM_RULES; i = i + 1) begin : g_rule
      wire sel = idx == i;
      always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin mem[i] <= '0; valid[i] <= 1'b0; fired[i] <= 1'b0; end
        else begin
          if (wr && sel) mem[i] <= wdata;
          if (clear_all || (disable_rule && sel)) valid[i] <= 1'b0;
          else if (wr && sel)                     valid[i] <= 1'b1;
          if (rearm || clear_all || ((wr || disable_rule) && sel)) fired[i] <= 1'b0;
          else if (match[i])                                       fired[i] <= 1'b1;
        end
      assign rules[i*208 +: 208] = mem[i];
      assign ovr[i] = rules[i*208 + matte_pkg::P_OVR];
      wire [3:0] prio_i = rules[i*208 + matte_pkg::P_PRIO +: 4];
      assign bad[i] = valid[i] && prio_i > lim[i];
      assign lim[i+1] = valid[i] ? prio_i : lim[i];
    end
  endgenerate

  always_comb begin
    rdata = '0;
    for (int k = 0; k < NUM_RULES; k = k + 1)
      rdata = rdata | ({208{idx == k[4:0]}} & rules[k*208 +: 208]);
  end
endmodule

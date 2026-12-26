`default_nettype none
// Register-based rule storage, valid bitmap and one-shot "fired" bitmap.
// The records form a ring: each bit only talks to the same bit of the next slot, so
// there is no write bus to every slot and no wide readback mux. A write makes one full
// revolution and swaps in the new record; a read turns the ring until the record is at
// slot 0 and turns it back afterwards. The ring is only moved in configuration mode.
module matte_rule_bank #(parameter NUM_RULES = 16) (
    input  wire                     clk,
    input  wire                     rst_n,
    input  wire [4:0]               idx,       // write / disable / read index
    input  wire                     wr,
    input  wire [207:0]             wdata,
    input  wire                     reading,   // keep rule idx at slot 0
    input  wire                     disable_rule,
    input  wire                     clear_all,
    input  wire                     rearm,
    input  wire [NUM_RULES-1:0]     match,
    output wire [NUM_RULES*208-1:0] rules,
    output logic [NUM_RULES-1:0]    valid,
    output logic [NUM_RULES-1:0]    fired,
    output wire [207:0]             rdata,     // slot 0
    output logic                    busy,      // ring not home (registered for timing)
    output wire [NUM_RULES-1:0]     ovr,
    output wire                     unsorted    // a later valid slot has higher priority
);
  localparam [4:0] LAST = NUM_RULES - 1;
  logic [207:0] mem [NUM_RULES];
  logic [4:0] pos;        // logical rule currently in slot 0
  logic writing;
  wire [4:0] target = reading ? idx : 5'd0;
  wire turn = writing || pos != target;
  wire [207:0] back = (writing && pos == idx) ? wdata : mem[0];
  assign rdata = mem[0];
  always_ff @(posedge clk or negedge rst_n)
    if (!rst_n) busy <= 1'b0;
    else        busy <= writing || pos != 5'd0;

  always_ff @(posedge clk or negedge rst_n)
    if (!rst_n) begin pos <= '0; writing <= 1'b0; end
    else begin
      if (wr) writing <= 1'b1;
      else if (writing && pos == LAST) writing <= 1'b0;
      if (turn) pos <= pos == LAST ? 5'd0 : pos + 5'd1;
    end

  // lim[i] = priority of the nearest valid slot below i
  wire [3:0] lim [NUM_RULES+1];
  wire [NUM_RULES-1:0] bad;
  assign lim[0] = 4'hF;
  assign unsorted = |bad;
  genvar i;
  generate
    for (i = 0; i < NUM_RULES; i = i + 1) begin : g_rule
      wire [207:0] from_next;
      if (i == NUM_RULES - 1) begin : g_wrap
        assign from_next = back;
      end else begin : g_link
        assign from_next = mem[i+1];
      end
      always_ff @(posedge clk or negedge rst_n)
        if (!rst_n)    mem[i] <= '0;
        else if (turn) mem[i] <= from_next;
      wire sel = idx == i;
      always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin valid[i] <= 1'b0; fired[i] <= 1'b0; end
        else begin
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
endmodule

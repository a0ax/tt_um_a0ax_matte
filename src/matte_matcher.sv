`default_nettype none
// All rules are compared in parallel against one pre-commit snapshot.
module matte_matcher #(parameter NUM_RULES = 16) (
    input  wire [NUM_RULES*208-1:0] rules,
    input  wire [NUM_RULES-1:0]     valid,
    input  wire [NUM_RULES-1:0]     fired,
    input  wire                     active,
    input  wire [4:0]               state,
    input  wire [35:0]              events,
    input  wire [14:0]              level,
    output wire [NUM_RULES-1:0]     match
);
  genvar i;
  generate
    for (i = 0; i < NUM_RULES; i = i + 1) begin : g_match
      wire [207:0] r = rules[i*208 +: 208];
      wire s_ok = ((state ^ r[matte_pkg::P_SVAL +: 5]) & r[matte_pkg::P_SMASK +: 5]) == 5'd0;
      wire e_ok = ((events ^ r[matte_pkg::P_EVAL +: 36]) & r[matte_pkg::P_EMASK +: 36]) == 36'd0;
      wire l_ok = ((level ^ r[matte_pkg::P_LVAL +: 15]) & r[matte_pkg::P_LMASK +: 15]) == 15'd0;
      assign match[i] = active & valid[i] & ~(r[matte_pkg::P_ONESHOT] & fired[i]) & s_ok & e_ok & l_ok;
    end
  endgenerate
endmodule

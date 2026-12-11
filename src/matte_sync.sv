`default_nettype none
// Two-flop synchronizer.
module matte_sync #(parameter W = 1, parameter [W-1:0] INIT = '0) (
    input  wire         clk,
    input  wire         rst_n,
    input  wire [W-1:0] d,
    output logic [W-1:0] q
);
  logic [W-1:0] meta;
  always_ff @(posedge clk or negedge rst_n)
    if (!rst_n) begin meta <= INIT; q <= INIT; end
    else        begin meta <= d;    q <= meta; end
endmodule

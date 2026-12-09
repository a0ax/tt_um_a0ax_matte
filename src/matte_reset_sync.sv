`default_nettype none
// Asynchronous assert, synchronous deassert.
module matte_reset_sync (
    input  wire clk,
    input  wire rst_n,
    output wire rst_sync_n
);
  logic [1:0] ff;
  always_ff @(posedge clk or negedge rst_n)
    if (!rst_n) ff <= 2'b00;
    else        ff <= {ff[0], 1'b1};
  assign rst_sync_n = ff[1];
endmodule

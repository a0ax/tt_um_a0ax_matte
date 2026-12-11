`default_nettype none
module matte_event_detect (
    input  wire        clk,
    input  wire        rst_n,
    input  wire [14:0] level,
    output wire [14:0] rising,
    output wire [14:0] falling
);
  logic [14:0] prev;
  always_ff @(posedge clk or negedge rst_n)
    if (!rst_n) prev <= '0;
    else        prev <= level;
  assign rising  = level & ~prev;
  assign falling = ~level & prev;
endmodule

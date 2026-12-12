`default_nettype none
// Electrical safety: enforced here, whatever the rules request.
// mode: 0 push-pull, 1 open-drain, 2 open-source, 3 input-only.
module matte_pin_driver (
    input  wire        drive,
    input  wire [15:0] mode,
    input  wire [7:0]  data,
    input  wire [7:0]  oe_req,
    output wire [7:0]  pad_out,
    output wire [7:0]  pad_oe
);
  genvar i;
  generate
    for (i = 0; i < 8; i = i + 1) begin : g_pad
      wire od = mode[2*i +: 2] == 2'd1;
      wire os = mode[2*i +: 2] == 2'd2;
      wire in = mode[2*i +: 2] == 2'd3;
      assign pad_out[i] = drive & ~od & (os | data[i]);
      assign pad_oe[i]  = drive & oe_req[i] & ~in & ~(od & data[i]) & ~(os & ~data[i]);
    end
  endgenerate
endmodule

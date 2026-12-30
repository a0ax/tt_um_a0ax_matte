// Digilent Basys 3 (Artix-7). 100 MHz -> 35 MHz, the clock the ASIC is signed off at.
`default_nettype none
module basys3_top (
    input  wire        clk100,
    input  wire        btnC,       // reset
    input  wire        RsRx,
    output wire        RsTx,
    input  wire        sw15,       // up: take ui inputs from PMOD JA / JXADC
    input  wire [6:0]  ja,         // ui[6:0]
    output wire [7:0]  jc,         // uo[7:0]
    inout  wire [7:0]  jb,         // uio[7:0]
    output wire [15:0] led         // uo[7:0] low byte, uio levels high byte
);
  wire fb, clk35_raw, clk35, locked;
  MMCME2_BASE #(.CLKIN1_PERIOD(10.0), .CLKFBOUT_MULT_F(10.5), .CLKOUT0_DIVIDE_F(30.0))
      mmcm (.CLKIN1(clk100), .CLKFBIN(fb), .CLKFBOUT(fb), .CLKOUT0(clk35_raw),
            .LOCKED(locked), .PWRDWN(1'b0), .RST(1'b0));
  BUFG bufg (.I(clk35_raw), .O(clk35));

  wire [7:0] uo, uio_out, uio_oe;
  fpga_core core (
      .clk(clk35), .rst_n(locked & ~btnC), .rxd(RsRx), .txd(RsTx), .use_pmod(sw15),
      .pmod_ui(ja), .uo_out(uo), .uio_in(jb), .uio_out(uio_out), .uio_oe(uio_oe));

  genvar i;
  generate
    for (i = 0; i < 8; i = i + 1) begin : g_io
      assign jb[i] = uio_oe[i] ? uio_out[i] : 1'bz;
    end
  endgenerate
  assign jc = uo;
  assign led = {jb, uo};
endmodule

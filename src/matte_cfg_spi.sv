`default_nettype none
// SPI mode 0 byte engine, oversampled with the system clock (SCLK <= clk/8).
module matte_cfg_spi (
    input  wire       clk,
    input  wire       rst_n,
    input  wire       enable,     // configuration mode
    input  wire       sclk_pin,
    input  wire       mosi_pin,
    input  wire       cs_n_pin,
    input  wire [7:0] tx_byte,    // byte to send at position byte_idx
    output wire       miso,
    output wire       selected,
    output logic      byte_valid, // one-cycle pulse; byte_idx still names this byte
    output logic [7:0] rx_byte,
    output logic [5:0] byte_idx,  // saturates at 63
    output wire       frame_end,  // CS_N rose
    output wire       partial     // CS_N rose mid-byte
);
  wire sclk, mosi, cs_n;
  matte_sync #(.W(3), .INIT(3'b100)) u_sync (
      .clk(clk), .rst_n(rst_n), .d({cs_n_pin, mosi_pin, sclk_pin}), .q({cs_n, mosi, sclk}));

  logic sclk_q, cs_q;
  logic [2:0] bits;
  logic [7:0] shout;
  assign selected = enable & ~cs_n;
  wire rise = selected & sclk & ~sclk_q;
  wire fall = selected & ~sclk & sclk_q;
  assign frame_end = enable & cs_n & ~cs_q;
  assign partial = bits != 3'd0;
  assign miso = shout[7];

  always_ff @(posedge clk or negedge rst_n)
    if (!rst_n) begin
      sclk_q <= 1'b0; cs_q <= 1'b1; bits <= '0; shout <= '0;
      byte_valid <= 1'b0; rx_byte <= '0; byte_idx <= '0;
    end else begin
      sclk_q <= sclk;
      cs_q <= cs_n | ~enable;
      byte_valid <= 1'b0;
      if (byte_valid && byte_idx != 6'd63) byte_idx <= byte_idx + 6'd1;
      if (!selected) begin
        if (!frame_end) begin bits <= '0; byte_idx <= '0; end
        shout <= '0;
      end else begin
        if (rise) begin
          rx_byte <= {rx_byte[6:0], mosi};
          bits <= bits + 3'd1;
          byte_valid <= bits == 3'd7;
        end
        if (fall) shout <= bits == 3'd0 ? tx_byte : {shout[6:0], 1'b0};
      end
    end
endmodule

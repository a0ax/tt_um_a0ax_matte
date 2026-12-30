// FPGA-only wrapper around the unchanged chip: a USB-UART to configuration-SPI bridge,
// plus a few helpers so the demos need no wiring. Not part of the ASIC.
//
// Serial protocol (115200 8N1). Every command starts with 0xA5:
//   A5 'X' n <n bytes>  one SPI transaction; n bytes come back (chip goes to config mode)
//   A5 'R'              run: leave config mode; serial out now shows the chip's uo[0]
//   A5 'C'              back to config mode
//   A5 'T' b            send byte b to the chip's ui[0] as a UART frame
//   A5 'G' g            helpers: g[5:0] drive ui[6:1], g[6] loop uo[1] to ui[0],
//                       g[7] enable the built-in "device" that reports bad stop bits on ui[2]
`default_nettype none
module fpga_core #(parameter DIV = 304) (   // clocks per serial bit: 35 MHz / 115200
    input  wire       clk,
    input  wire       rst_n,
    input  wire       rxd,
    output wire       txd,
    input  wire       use_pmod,   // ui inputs come from the connector as well
    input  wire [6:0] pmod_ui,
    output wire [7:0] uo_out,
    input  wire [7:0] uio_in,
    output wire [7:0] uio_out,
    output wire [7:0] uio_oe
);
  // ---- serial receiver ----
  logic [2:0] rx_sync;
  logic [15:0] rx_cnt;
  logic [3:0] rx_bits;
  logic [7:0] rx_data;
  logic rx_valid;
  wire rx_line = rx_sync[2];
  always_ff @(posedge clk or negedge rst_n)
    if (!rst_n) begin
      rx_sync <= 3'b111; rx_cnt <= '0; rx_bits <= '0; rx_data <= '0; rx_valid <= 1'b0;
    end else begin
      rx_sync <= {rx_sync[1:0], rxd};
      rx_valid <= 1'b0;
      if (rx_bits == 0) begin
        if (!rx_line) begin rx_bits <= 4'd10; rx_cnt <= DIV / 2; end
      end else if (rx_cnt != 0) rx_cnt <= rx_cnt - 1'b1;
      else begin
        rx_cnt <= DIV - 1;
        rx_bits <= rx_bits - 1'b1;
        if (rx_bits == 4'd10 && rx_line) rx_bits <= '0;            // glitch
        else if (rx_bits >= 4'd2 && rx_bits <= 4'd9) rx_data <= {rx_line, rx_data[7:1]};
        else if (rx_bits == 4'd1) rx_valid <= rx_line;
      end
    end

  // ---- two serial transmitters: replies to the PC, and test bytes into the chip ----
  logic [9:0] pc_sh, dev_sh;
  logic [15:0] pc_cnt, dev_cnt;
  logic [3:0] pc_left, dev_left;
  logic [7:0] hold;
  logic hold_full, spi_done, dev_load;
  logic [7:0] spi_in;
  always_ff @(posedge clk or negedge rst_n)
    if (!rst_n) begin
      pc_sh <= '1; pc_cnt <= '0; pc_left <= '0; hold <= '0; hold_full <= 1'b0;
      dev_sh <= '1; dev_cnt <= '0; dev_left <= '0;
    end else begin
      if (spi_done) begin hold <= spi_in; hold_full <= 1'b1; end
      if (pc_left == 0) begin
        if (hold_full && !spi_done) begin
          pc_sh <= {1'b1, hold, 1'b0}; pc_left <= 4'd10; pc_cnt <= DIV - 1; hold_full <= 1'b0;
        end
      end else if (pc_cnt != 0) pc_cnt <= pc_cnt - 1'b1;
      else begin pc_cnt <= DIV - 1; pc_left <= pc_left - 1'b1; pc_sh <= {1'b1, pc_sh[9:1]}; end

      if (dev_load) begin dev_sh <= {1'b1, rx_data, 1'b0}; dev_left <= 4'd10; dev_cnt <= DIV - 1; end
      else if (dev_left != 0) begin
        if (dev_cnt != 0) dev_cnt <= dev_cnt - 1'b1;
        else begin dev_cnt <= DIV - 1; dev_left <= dev_left - 1'b1; dev_sh <= {1'b1, dev_sh[9:1]}; end
      end
    end

  // ---- command parser and SPI controller (SCLK = clk/16) ----
  typedef enum logic [2:0] {IDLE, CMD, LEN, DATA, SHIFT, ARG_T, ARG_G, WAIT} state_t;
  state_t st;
  logic cfg, cs_n, sclk, show_chip, released;
  logic [7:0] left, sh, gpio;
  logic [6:0] tick;
  logic [5:0] settle;
  assign dev_load = st == ARG_T && rx_valid;
  always_ff @(posedge clk or negedge rst_n)
    if (!rst_n) begin
      st <= IDLE; cfg <= 1'b1; cs_n <= 1'b1; sclk <= 1'b0; show_chip <= 1'b0; released <= 1'b0;
      left <= '0; sh <= '0; gpio <= '0; tick <= '0; settle <= '0; spi_done <= 1'b0; spi_in <= '0;
    end else begin
      spi_done <= 1'b0;
      case (st)
        IDLE: if (rx_valid && rx_data == 8'hA5) st <= CMD;
        CMD: if (rx_valid)
          case (rx_data)
            "X": begin cfg <= 1'b1; show_chip <= 1'b0; released <= 1'b0; st <= LEN; end
            "C": begin cfg <= 1'b1; show_chip <= 1'b0; released <= 1'b0; st <= IDLE; end
            "R": begin released <= 1'b1; settle <= 6'd63; st <= WAIT; end
            "T": st <= ARG_T;
            "G": st <= ARG_G;
            default: st <= IDLE;
          endcase
        // ui[2:0] take their run values first, then config mode ends, and only when uo[0]
        // no longer carries MISO is it shown on the serial line
        WAIT: begin
          if (settle == 6'd32) cfg <= 1'b0;
          if (settle != 0) settle <= settle - 1'b1;
          else begin show_chip <= 1'b1; st <= IDLE; end
        end
        ARG_T: if (rx_valid) st <= IDLE;
        ARG_G: if (rx_valid) begin gpio <= rx_data; st <= IDLE; end
        LEN: if (rx_valid) begin left <= rx_data; st <= rx_data == 0 ? IDLE : DATA; end
        DATA: if (rx_valid) begin cs_n <= 1'b0; sh <= rx_data; tick <= '0; st <= SHIFT; end
        SHIFT: begin
          tick <= tick + 1'b1;
          if (tick[2:0] == 3'd7) begin
            if (!tick[3]) begin sclk <= 1'b1; spi_in <= {spi_in[6:0], uo_out[0]}; end
            else begin sclk <= 1'b0; sh <= {sh[6:0], 1'b0}; end
          end
          if (tick == 7'd127) begin
            spi_done <= 1'b1;
            left <= left - 1'b1;
            if (left == 8'd1) begin settle <= 6'd63; st <= IDLE; end else st <= DATA;
          end
        end
        default: st <= IDLE;
      endcase
      // raise CS_N a little after the last bit of the transaction
      if (st == IDLE && !cs_n) begin
        if (settle != 0) settle <= settle - 1'b1; else cs_n <= 1'b1;
      end
    end

  assign txd = show_chip ? uo_out[0] : (pc_left == 0 ? 1'b1 : pc_sh[0]);

  // ---- built-in "device under test": a UART receiver that complains about bad stop bits ----
  logic [15:0] m_cnt;
  logic [3:0] m_bits;
  logic [4:0] err;
  always_ff @(posedge clk or negedge rst_n)
    if (!rst_n) begin m_cnt <= '0; m_bits <= '0; err <= '0; end
    else begin
      if (err != 0) err <= err - 1'b1;
      if (!gpio[7] || !show_chip) m_bits <= '0;
      else if (m_bits == 0) begin
        if (!uo_out[0]) begin m_bits <= 4'd10; m_cnt <= DIV / 2; end
      end else if (m_cnt != 0) m_cnt <= m_cnt - 1'b1;
      else begin
        m_cnt <= DIV - 1; m_bits <= m_bits - 1'b1;
        if (m_bits == 4'd1 && !uo_out[0]) err <= 5'd31;
      end
    end

  // ---- chip inputs ----
  wire dev_line = dev_left == 0 ? 1'b1 : dev_sh[0];
  wire [6:0] ext = use_pmod ? pmod_ui : 7'd0;
  wire [6:0] run_ui;
  assign run_ui[0] = use_pmod ? pmod_ui[0] : gpio[6] ? uo_out[1] : dev_line;
  assign run_ui[6:1] = ext[6:1] | gpio[5:0] | {4'd0, |err, 1'b0};
  // ui[2:0] is the SPI bus until a run command releases it to the program
  wire [7:0] ui_in = {cfg, run_ui[6:3], released ? run_ui[2:0] : {cs_n, sh[7], sclk}};

  tt_um_a0ax_matte chip (
      .ui_in(ui_in), .uo_out(uo_out), .uio_in(uio_in), .uio_out(uio_out), .uio_oe(uio_oe),
      .ena(1'b1), .clk(clk), .rst_n(rst_n));
endmodule

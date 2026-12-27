`default_nettype none
// Command parser, CRC-16/CCITT-FALSE, configuration registers and run control.
// Writes take effect when CS_N rises, only if length and CRC are exact.
module matte_cfg_loader #(parameter NUM_RULES = 16) (
    input  wire         clk,
    input  wire         rst_n,
    input  wire         ena,
    input  wire         cfg_mode,
    input  wire         selected,
    input  wire         byte_valid,
    input  wire [7:0]   rx_byte,
    input  wire [5:0]   byte_idx,
    input  wire         frame_end,
    input  wire         partial,
    output logic [7:0]  tx_byte,

    // rule bank
    output wire [4:0]   rule_idx,
    output wire         rule_wr,
    output wire [207:0] rule_wdata,
    output wire         rule_disable,
    output wire         rule_reading,   // READ_RULE in progress, index known
    output wire         rule_clear,
    output wire         rearm,
    input  wire [207:0] rule_rdata,
    input  wire [NUM_RULES-1:0] rule_valid,
    input  wire [NUM_RULES-1:0] rule_ovr,
    input  wire         rule_unsorted,

    // control
    output wire         start,
    output wire         clear_faults,
    output wire         clear_trace,
    output wire         cfg_error,
    output logic        program_valid,
    output logic        run_en,

    // registers
    output logic [23:0] t0_preset,
    output logic [23:0] t1_preset,
    output logic [31:0] tx_data,      // up to four bytes, [7:0] first
    output logic [7:0]  cnt_compare,
    output logic [4:0]  initial_state,
    output logic [15:0] uio_mode,
    output logic [5:0]  options,

    // readback
    input  wire [8:0]   sr_rx,
    input  wire [7:0]   status0,
    input  wire [7:0]   faults,
    input  wire [5:0]   trace_count,
    input  wire         trace_sat,
    input  wire [4:0]   state,
    input  wire [7:0]   cnt,
    output wire [7:0]   trace_index,
    input  wire [47:0]  trace_entry,
    input  wire         trace_rd_valid
);
  logic [7:0] op, arg;
  logic [207:0] pay;
  logic [15:0] crc;

  function automatic [15:0] crc_byte(input [15:0] c, input [7:0] d);
    logic [15:0] x;
    x = c ^ {d, 8'h00};
    for (int k = 0; k < 8; k = k + 1) x = x[15] ? {x[14:0], 1'b0} ^ 16'h1021 : {x[14:0], 1'b0};
    crc_byte = x;
  endfunction

  // Frame shape per opcode: header bytes before a read response, payload length.
  logic is_read, known;
  logic [5:0] hdr, len, total;
  always_comb begin
    is_read = 1'b0; known = 1'b1; hdr = 6'd1; len = 6'd0;
    case (op)
      8'h01, 8'h05, 8'h06, 8'h07, 8'h0C, 8'h0D: ;
      8'h02: begin hdr = 6'd2; len = 6'd26; end
      8'h04: hdr = 6'd2;
      8'h08: begin hdr = 6'd2; len = 6'd4; end
      8'h03: begin is_read = 1'b1; hdr = 6'd3; len = 6'd26; end
      8'h09: begin is_read = 1'b1; hdr = 6'd3; len = 6'd4; end
      8'h0A: begin is_read = 1'b1; hdr = 6'd2; len = 6'd8; end
      8'h0B: begin is_read = 1'b1; hdr = 6'd3; len = 6'd6; end
      default: known = 1'b0;
    endcase
    total = hdr + len + 6'd2;
  end

  // ---- read data ----
  wire rule_ok = arg < NUM_RULES;
  assign rule_reading = selected && op == 8'h03 && byte_idx >= 6'd2 && rule_ok;
  wire addr_ok = arg <= 8'h07;
  wire rd_bad = (op == 8'h03 && !rule_ok) || (op == 8'h09 && !addr_ok) ||
                (op == 8'h0B && !trace_rd_valid);
  logic [31:0] reg_val;
  always_comb
    case (arg[2:0])
      3'd0: reg_val = {8'd0, t0_preset};
      3'd1: reg_val = {8'd0, t1_preset};
      3'd2: reg_val = tx_data;
      3'd3: reg_val = {24'd0, cnt_compare};
      3'd4: reg_val = {27'd0, initial_state};
      3'd5: reg_val = {16'd0, uio_mode};
      3'd6: reg_val = {26'd0, options};
      3'd7: reg_val = {23'd0, sr_rx};  // read-only extension
    endcase

  wire [23:0] valid24 = {{(24-NUM_RULES){1'b0}}, rule_valid};
  wire [63:0] status = {status0, faults, valid24, 2'b0, trace_count, trace_sat, 2'b0, state, cnt};
  assign trace_index = arg;

  wire [5:0] r = byte_idx - hdr;
  logic [7:0] resp;
  always_comb begin
    resp = 8'h00;
    case (op)
      8'h03: if (rule_ok) resp = rule_rdata[{5'd25 - r[4:0], 3'b000} +: 8];
      8'h09: if (addr_ok) resp = reg_val[{2'd3 - r[1:0], 3'b000} +: 8];
      8'h0A: resp = status[{3'd7 - r[2:0], 3'b000} +: 8];
      8'h0B: if (r < 6'd6) resp = trace_entry[{3'd5 - r[2:0], 3'b000} +: 8];
      default: ;
    endcase
    tx_byte = 8'h00;
    if (is_read && byte_idx >= hdr) begin
      if (byte_idx < hdr + len)          tx_byte = resp;
      else if (byte_idx == hdr + len)    tx_byte = rd_bad ? ~crc[15:8] : crc[15:8];
      else if (byte_idx == hdr + len + 6'd1) tx_byte = rd_bad ? ~crc[7:0] : crc[7:0];
    end
  end

  always_ff @(posedge clk or negedge rst_n)
    if (!rst_n) begin op <= '0; arg <= '0; pay <= '0; crc <= 16'hFFFF; end
    else if (!selected && !frame_end) begin op <= '0; crc <= 16'hFFFF; end
    else if (byte_valid) begin
      if (byte_idx == 6'd0) begin op <= rx_byte; crc <= crc_byte(16'hFFFF, rx_byte); end
      else begin
        if (byte_idx == 6'd1) arg <= rx_byte;
        if (!is_read) begin
          crc <= crc_byte(crc, rx_byte);  // residue is zero after a good CRC
          if (byte_idx >= hdr && byte_idx < hdr + len) pay <= {pay[199:0], rx_byte};
        end else if (byte_idx < hdr) crc <= 16'hFFFF;
        else if (byte_idx < hdr + len) crc <= crc_byte(crc, tx_byte);
      end
    end

  // ---- validation ----
  wire [2:0] txop = pay[matte_pkg::P_TXOP +: 3];
  wire [2:0] rxop = pay[matte_pkg::P_RXOP +: 3];
  wire [3:0] txsel = pay[matte_pkg::P_TXSEL +: 4];
  wire [15:0] direct = {pay[matte_pkg::P_UO_MASK +: 8], pay[matte_pkg::P_UIO_MASK +: 8]};
  wire rec_ok = pay[3:0] == 4'd0 && txop <= 3'd5 && rxop <= 3'd3 &&
                pay[matte_pkg::P_CNTOP +: 3] <= 3'd4 &&
                !((rxop == 3'd1 || rxop == 3'd2) && pay[matte_pkg::P_RXSEL +: 4] == 4'd15) &&
                !(pay[matte_pkg::P_TXRT] && direct[txsel]) &&
                pay[matte_pkg::P_FSET +: 4] == 4'd0 &&
                (!pay[matte_pkg::P_OVR] || options[2]);

  wire [31:0] wv = pay[31:0];
  logic reg_ok;
  always_comb
    case (arg)
      8'h00, 8'h01: reg_ok = wv[31:24] == 8'd0;
      8'h02:        reg_ok = 1'b1;
      8'h03:        reg_ok = wv[31:8] == 24'd0;
      8'h04:        reg_ok = wv[31:5] == 27'd0;
      8'h05:        reg_ok = wv[31:16] == 16'd0;
      8'h06:        reg_ok = wv[31:6] == 26'd0;
      default:      reg_ok = 1'b0;
    endcase

  wire commit_ok = |rule_valid && !rule_unsorted && (options[2] || ~|(rule_valid & rule_ovr));

  logic args_ok;
  always_comb
    case (op)
      8'h02:   args_ok = rule_ok && rec_ok;
      8'h04:   args_ok = rule_ok;
      8'h05:   args_ok = commit_ok;
      8'h06:   args_ok = program_valid;
      8'h08:   args_ok = reg_ok;
      default: args_ok = !rd_bad;
    endcase

  wire any_frame = frame_end && (byte_idx != 6'd0 || partial);
  wire good = any_frame && ena && !partial && known && byte_idx == total &&
              (is_read || crc == 16'd0) && args_ok;
  assign cfg_error = any_frame && ena && !good;

  assign rule_idx     = arg[4:0];
  assign rule_wr      = good && op == 8'h02;
  assign rule_wdata   = pay;
  assign rule_disable = good && op == 8'h04;
  assign rule_clear   = good && op == 8'h01;
  assign start        = good && op == 8'h06;
  assign clear_faults = good && op == 8'h0C;
  assign clear_trace  = good && op == 8'h0D;
  wire commit         = good && op == 8'h05;
  wire reg_wr         = good && op == 8'h08;
  assign rearm        = start || commit;
  wire modify         = rule_wr || rule_disable || rule_clear || reg_wr;

  logic cfg_q;
  always_ff @(posedge clk or negedge rst_n)
    if (!rst_n) begin
      program_valid <= 1'b0; run_en <= 1'b0; cfg_q <= 1'b0;
      t0_preset <= '0; t1_preset <= '0; tx_data <= '0; cnt_compare <= '0;
      initial_state <= '0; uio_mode <= '0; options <= 6'b000010;
    end else begin
      cfg_q <= cfg_mode;
      if (modify)      program_valid <= 1'b0;
      else if (commit) program_valid <= 1'b1;
      if (!ena || (cfg_mode && !cfg_q) || modify || (good && op == 8'h07)) run_en <= 1'b0;
      else if (start) run_en <= 1'b1;
      if (reg_wr)
        case (arg[2:0])
          3'd0: t0_preset <= wv[23:0];
          3'd1: t1_preset <= wv[23:0];
          3'd2: tx_data <= wv;
          3'd3: cnt_compare <= wv[7:0];
          3'd4: initial_state <= wv[4:0];
          3'd5: uio_mode <= wv[15:0];
          3'd6: options <= wv[5:0];
          default: ;
        endcase
    end
`ifdef FORMAL
  always @* if (rst_n && rule_wr) assert (crc == 16'd0);
`endif
endmodule

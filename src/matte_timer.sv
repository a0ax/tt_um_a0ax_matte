`default_nettype none
// One-shot down-counter. cmd: 0 hold, 1 load, 2 stop, 3 clear.
module matte_timer #(parameter W = 24) (
    input  wire          clk,
    input  wire          rst_n,
    input  wire          clr,
    input  wire          run,
    input  wire [1:0]    cmd,
    input  wire [W-1:0]  preset,
    output logic [W-1:0] count,
    output logic         busy,
    output logic         zero
);
  always_ff @(posedge clk or negedge rst_n)
    if (!rst_n) begin count <= '0; busy <= 1'b0; zero <= 1'b0; end
    else begin
      zero <= 1'b0;
      if (clr) begin count <= '0; busy <= 1'b0; end
      else if (run) begin
        if (cmd == 2'd1) begin count <= preset; busy <= preset != '0; end
        else if (cmd != 2'd0) begin count <= '0; busy <= 1'b0; end
        else if (busy) begin
          count <= count - 1'b1;
          if (count == {{(W-1){1'b0}}, 1'b1}) begin busy <= 1'b0; zero <= 1'b1; end
        end
      end
    end
endmodule

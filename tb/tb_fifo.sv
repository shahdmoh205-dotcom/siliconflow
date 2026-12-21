// SiliconFlow - unit testbench for sf_fifo: random push/pop (including illegal push-when-full / pop-when-empty)
// against a reference queue model. Checks flags, data order, and that illegal operations are ignored.
`timescale 1ns/1ps
module tb_fifo;
    parameter int WIDTH = 17;
    parameter int DEPTH = 8;
    parameter int REG_FLAGS = 0;
    parameter int NCYC = 30000;
    parameter int SEED = 3;

    logic clk = 0, rst_n = 0;
    always #5 clk = ~clk;
    logic push = 0, pop = 0;
    logic [WIDTH-1:0] din = '0, dout;
    logic full, empty;

    sf_fifo #(.WIDTH(WIDTH), .DEPTH(DEPTH), .REG_FLAGS(REG_FLAGS)) dut (.*);

    logic [WIDTH-1:0] model [0:DEPTH-1];
    int  head = 0, count = 0, errors = 0;
    logic [31:0] rs = 32'hC0FFEE ^ SEED;
    function automatic logic [31:0] xs(input logic [31:0] x);
        logic [31:0] y; y = x; y ^= y << 13; y ^= y >> 17; y ^= y << 5; return y;
    endfunction
    int phase_push_pct = 50, phase_pop_pct = 50;
    logic m_pop, m_push;

    always @(posedge clk) if (rst_n) begin
        // --- check state seen at this edge, then apply the operation to the model
        if (empty !== (count == 0)) begin errors++; $display("ERR empty=%b count=%0d", empty, count); end
        if (full  !== (count == DEPTH)) begin errors++; $display("ERR full=%b count=%0d", full, count); end
        if (count > 0 && dout !== model[head]) begin errors++; $display("ERR dout=%h exp=%h", dout, model[head]); end
        m_pop  = pop  && count > 0;
        m_push = push && count < DEPTH;
        if (m_pop) begin head = (head + 1) % DEPTH; count--; end
        if (m_push) begin model[(head + count) % DEPTH] = din; count++; end
        // --- next stimulus (phases of different push/pop bias: fill, drain, balanced, hammer)
        rs = xs(rs);
        if (rs[7:0] == 0) begin
            case (rs[10:8] % 4)
                0: begin phase_push_pct = 90; phase_pop_pct = 20; end
                1: begin phase_push_pct = 20; phase_pop_pct = 90; end
                2: begin phase_push_pct = 50; phase_pop_pct = 50; end
                3: begin phase_push_pct = 95; phase_pop_pct = 95; end
            endcase
        end
        rs = xs(rs);
        push <= (int'(rs[15:8]) * 100 < phase_push_pct * 256);
        pop  <= (int'(rs[23:16]) * 100 < phase_pop_pct * 256);
        din  <= {rs[31:24], rs[23:0]} ^ rs;
    end

    initial begin
        repeat (4) @(posedge clk);
        rst_n <= 1;
        repeat (NCYC) @(posedge clk);
        $display("FIFO SUMMARY depth=%0d reg_flags=%0d errors=%0d", DEPTH, REG_FLAGS, errors);
        if (errors == 0) $display("RESULT: PASS"); else $display("RESULT: FAIL");
        $finish;
    end
endmodule

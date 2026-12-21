// SiliconFlow - self-checking testbench for sf_sched (RTL and post-synthesis gate level).
//   MODE 0 random traffic with random backpressure
//   MODE 1 saturation (all ports always sending 4-beat packets, egress always ready): fairness check
//   MODE 2 heavy backpressure (egress mostly stalled): FIFO-full / no-loss check
// -DGLS : DUT is the flattened netlist (no parameters, no hierarchical probes of arbiter internals).
`timescale 1ns/1ps
module tb;
    parameter int N      = 4;
    parameter int W      = 32;
    parameter int DEPTH  = 8;
    parameter int POLICY = 0;
    parameter int REG_FLAGS = 0;
    parameter logic [4*N-1:0] WEIGHTS = {4'd1, 4'd2, 4'd3, 4'd4};
    parameter int MODE   = 0;
    parameter int NCYC   = 20000;
    parameter int SEED   = 1;
    parameter int LOAD   = 60;         // % chance per cycle that an idle port starts a beat
    parameter int RDY    = 70;         // % chance egress is ready (MODE 0)
    parameter string TRACE = "";

    localparam int PW  = $clog2(N);
    localparam int QSZ = 32768;

    logic clk = 0, rst_n = 0;
    always #5 clk = ~clk;

    logic [N-1:0]   in_valid = '0, in_eop = '0, in_ready;
    logic [N*W-1:0] in_data  = '0;
    logic           out_valid, out_eop, out_ready = 0;
    logic [W-1:0]   out_data;
    logic [PW-1:0]  out_port;

`ifdef GLS
    sf_sched dut (.*);
`else
    sf_sched #(.N(N), .W(W), .DEPTH(DEPTH), .POLICY(POLICY), .REG_FLAGS(REG_FLAGS), .WEIGHTS(WEIGHTS)) dut (.*);
`endif

    // ---------------- scoreboard storage ----------------
    logic [W:0] expq [0:N*QSZ-1];
    int  wr [N], rd [N];
    int  pkts [N], beats [N];
    int  errors = 0, total_in = 0, total_out = 0, cyc = 0, stall_cyc = 0, full_seen = 0;

    // ---------------- per-port deterministic RNG ----------------
    logic [31:0] rs [N+1];
    function automatic logic [31:0] xs(input logic [31:0] x);
        logic [31:0] y;
        y = x; y ^= y << 13; y ^= y >> 17; y ^= y << 5;
        return y;
    endfunction

    int  left [N];                  // beats left in current packet
    int  injecting;                 // 1 while stimulus is active
    initial begin
        for (int i = 0; i <= N; i++) rs[i] = 32'h9E3779B9 * (i + 1 + SEED * 7919);
        for (int i = 0; i < N; i++) begin wr[i] = 0; rd[i] = 0; pkts[i] = 0; beats[i] = 0; left[i] = 0; end
        injecting = 1;
        repeat (4) @(posedge clk);
        rst_n <= 1;
    end

    // ---------------- ingress drivers ----------------
    for (genvar i = 0; i < N; i++) begin : g_drv
        always @(posedge clk) if (rst_n) begin
            if (in_valid[i] && in_ready[i]) begin
                expq[i*QSZ + (wr[i] % QSZ)] = {in_eop[i], in_data[i*W +: W]};
                wr[i] = wr[i] + 1;
                total_in = total_in + 1;
            end
            if (!in_ready[i]) full_seen = full_seen + 1;
            if (!in_valid[i] || in_ready[i]) begin   // free to present the next beat
                rs[i] = xs(rs[i]);
                if ((injecting || left[i] > 0) && (MODE == 1 || left[i] > 0 || int'(rs[i][15:8]) * 100 < LOAD * 256)) begin
                    rs[i] = xs(rs[i]);
                    if (left[i] == 0) left[i] = (MODE == 1) ? 4 : 1 + int'(rs[i][18:16]) % 6;
                    rs[i] = xs(rs[i]);
                    in_data[i*W +: W] <= rs[i];
                    in_valid[i]       <= 1'b1;
                    in_eop[i]         <= (left[i] == 1);
                    left[i] = left[i] - 1;
                end else begin
                    in_valid[i] <= 1'b0;
                end
            end
        end
    end

    // ---------------- egress ready ----------------
    always @(posedge clk) if (rst_n) begin
        rs[N] = xs(rs[N]);
        case (MODE)
            1:       out_ready <= 1'b1;
            2:       out_ready <= (int'(rs[N][15:8]) * 100 < 8 * 256);
            default: out_ready <= (int'(rs[N][15:8]) * 100 < RDY * 256);
        endcase
    end

    // ---------------- output monitor ----------------
    logic          in_pkt = 0;  logic [PW-1:0] pkt_port = '0;
    logic          prev_hold = 0; logic [W+PW:0] prev_beat = '0;
    int            fd = 0;
    initial if (TRACE != "") fd = $fopen(TRACE, "w");

    always @(posedge clk) if (rst_n) begin
        cyc = cyc + 1;
        // stability: a stalled valid beat must not change
        if (prev_hold && !(out_valid && {out_eop, out_port, out_data} == prev_beat)) begin
            errors = errors + 1; $display("ERR@%0d output changed while stalled", cyc);
        end
        prev_hold = out_valid && !out_ready;
        prev_beat = {out_eop, out_port, out_data};
        if (out_valid && !out_ready) stall_cyc = stall_cyc + 1;
        if (out_valid && fd != 0) $fdisplay(fd, "%0d %0d %0d %08h %0d", cyc, out_port, out_eop, out_data, out_ready);
        if (out_valid && out_ready) begin
            total_out = total_out + 1;
            if (rd[out_port] >= wr[out_port]) begin
                errors = errors + 1; $display("ERR@%0d beat from port %0d with empty scoreboard", cyc, out_port);
            end else begin
                if (expq[out_port*QSZ + (rd[out_port] % QSZ)] !== {out_eop, out_data}) begin
                    errors = errors + 1;
                    $display("ERR@%0d port %0d data mismatch exp=%h got=%h", cyc, out_port,
                             expq[out_port*QSZ + (rd[out_port] % QSZ)], {out_eop, out_data});
                end
                rd[out_port] = rd[out_port] + 1;
            end
            if (in_pkt && out_port !== pkt_port) begin
                errors = errors + 1; $display("ERR@%0d packet interleaved: port %0d inside packet of port %0d", cyc, out_port, pkt_port);
            end
            beats[out_port] = beats[out_port] + 1;
            if (out_eop) pkts[out_port] = pkts[out_port] + 1;
            in_pkt = !out_eop; pkt_port = out_port;
        end
    end

`ifndef GLS
    // ---------------- independent arbitration reference model (RTL only) ----------------
    int  m_ptr = 0, m_wcnt = 0, grants = 0, m_locked = 0, m_cur = 0;
    function automatic int model_pick(input logic [N-1:0] req);
        int g;
        g = -1;
        if (POLICY == 1) begin
            for (int i = 0; i < N; i++) if (g < 0 && req[i]) g = i;
        end else begin
            for (int k = 0; k < N; k++) if (g < 0 && req[(m_ptr + k) % N]) g = (m_ptr + k) % N;
        end
        return g;
    endfunction

    always @(posedge clk) if (rst_n) begin
        if (dut.advance) begin
            int exp_g;
            exp_g = m_locked ? m_cur : model_pick(dut.req);
            if (exp_g !== int'(dut.gnt_idx)) begin
                errors = errors + 1;
                $display("ERR@%0d policy %0d grant %0d expected %0d (req=%b ptr=%0d)", cyc, POLICY, dut.gnt_idx, exp_g, dut.req, m_ptr);
            end
            grants = grants + 1;
            if (dut.sel_eop) begin
                m_locked = 0;
                if (POLICY == 0) m_ptr = (int'(dut.gnt_idx) + 1) % N;
                else if (POLICY == 2) begin
                    if (int'(dut.gnt_idx) == m_ptr && m_wcnt + 1 < int'(WEIGHTS[4*dut.gnt_idx +: 4])) m_wcnt = m_wcnt + 1;
                    else begin m_wcnt = 0; m_ptr = (int'(dut.gnt_idx) + 1) % N; end
                end
            end else begin
                m_locked = 1; m_cur = dut.gnt_idx;
            end
        end
    end
`endif

    // ---------------- sequencing and final checks ----------------
    int sumw, tot_pk;
    initial begin
        wait (rst_n);
        repeat (NCYC) @(posedge clk);
        if (MODE == 1) begin
            // fairness is evaluated on the saturated window, before draining
            tot_pk = 0; for (int i = 0; i < N; i++) tot_pk += pkts[i];
            sumw = 0;   for (int i = 0; i < N; i++) sumw += int'(WEIGHTS[4*i +: 4]);
            $display("FAIRNESS policy=%0d packets per port: %0d %0d %0d %0d (total %0d)", POLICY,
                     pkts[0], pkts[1], (N > 2) ? pkts[2] : 0, (N > 3) ? pkts[3] : 0, tot_pk);
            if (POLICY == 0) begin
                for (int i = 0; i < N; i++) if (pkts[i] < tot_pk / N - 1 || pkts[i] > tot_pk / N + 1) begin
                    errors = errors + 1; $display("ERR RR share port %0d = %0d (total %0d)", i, pkts[i], tot_pk);
                end
            end else if (POLICY == 1) begin
                if (!(pkts[0] > 0 && pkts[1] == 0)) begin errors = errors + 1; $display("ERR strict priority: expected starvation of port 1"); end
            end else begin
                for (int i = 0; i < N; i++) begin
                    int expct; expct = tot_pk * int'(WEIGHTS[4*i +: 4]) / sumw;
                    if (pkts[i] < expct - 5 || pkts[i] > expct + 5) begin
                        errors = errors + 1; $display("ERR WRR share port %0d = %0d expected ~%0d", i, pkts[i], expct);
                    end
                end
            end
        end
        injecting = 0;
        // drain: stop injecting, egress ready, wait until the scoreboard is empty
        force out_ready = 1'b1;
        repeat (4000) @(posedge clk);
        release out_ready;
        for (int i = 0; i < N; i++) if (rd[i] != wr[i]) begin
            errors = errors + 1; $display("ERR port %0d: %0d beats accepted, %0d delivered", i, wr[i], rd[i]);
        end
        if (fd != 0) $fclose(fd);
        $display("SUMMARY policy=%0d mode=%0d seed=%0d cycles=%0d beats_in=%0d beats_out=%0d full_cycles=%0d stall_cycles=%0d errors=%0d",
                 POLICY, MODE, SEED, cyc, total_in, total_out, full_seen, stall_cyc, errors);
        if (errors == 0 && total_out > 100) $display("RESULT: PASS"); else $display("RESULT: FAIL");
        $finish;
    end
endmodule

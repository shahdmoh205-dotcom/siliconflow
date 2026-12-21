// SiliconFlow - configurable packet scheduler (N ingress FIFOs -> arbiter -> 1 egress register).
//   Each beat is {eop, data[W-1:0]}. Ingress and egress use valid/ready handshakes.
module sf_sched #(
    parameter int N      = 4,
    parameter int W      = 32,
    parameter int DEPTH  = 8,
    parameter int POLICY = 0,
    parameter int REG_FLAGS = 0,
    parameter logic [4*N-1:0] WEIGHTS = {N{4'd1}}
) (
    input  logic                  clk,
    input  logic                  rst_n,
    // ingress (flattened per-port vectors)
    input  logic [N-1:0]          in_valid,
    input  logic [N*W-1:0]        in_data,
    input  logic [N-1:0]          in_eop,
    output logic [N-1:0]          in_ready,
    // egress
    output logic                  out_valid,
    output logic [W-1:0]          out_data,
    output logic                  out_eop,
    output logic [$clog2(N)-1:0]  out_port,
    input  logic                  out_ready
);
    localparam int PW = $clog2(N);

    logic [N-1:0]    f_full, f_empty, f_pop;
    logic [W:0]      f_dout [N];

    for (genvar i = 0; i < N; i++) begin : g_port
        sf_fifo #(.WIDTH(W+1), .DEPTH(DEPTH), .REG_FLAGS(REG_FLAGS)) u_fifo (
            .clk(clk), .rst_n(rst_n),
            .push(in_valid[i]), .din({in_eop[i], in_data[i*W +: W]}), .full(f_full[i]),
            .pop(f_pop[i]),     .dout(f_dout[i]),                      .empty(f_empty[i])
        );
        assign in_ready[i] = !f_full[i];
    end

    // ---- arbitration ------------------------------------------------------------
    logic [N-1:0]  req;
    logic          gnt_valid, advance, sel_eop;
    logic [PW-1:0] gnt_idx;
    logic [W:0]    sel_beat;

    assign req      = ~f_empty;
    assign sel_beat = f_dout[gnt_idx];
    assign sel_eop  = sel_beat[W];
    // egress register is free when empty or being drained this cycle
    assign advance  = gnt_valid && (!out_valid || out_ready);

    sf_arbiter #(.N(N), .POLICY(POLICY), .WEIGHTS(WEIGHTS)) u_arb (
        .clk(clk), .rst_n(rst_n), .req(req), .advance(advance), .eop(sel_eop),
        .gnt_valid(gnt_valid), .gnt_idx(gnt_idx)
    );

    always_comb begin
        f_pop = '0;
        if (advance) f_pop[gnt_idx] = 1'b1;
    end

    // ---- egress register --------------------------------------------------------
    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            out_valid <= 1'b0;
        end else if (!out_valid || out_ready) begin
            out_valid <= gnt_valid;
        end
    end

    always_ff @(posedge clk) begin
        if (advance) begin
            out_data <= sel_beat[W-1:0];
            out_eop  <= sel_eop;
            out_port <= gnt_idx;
        end
    end
endmodule

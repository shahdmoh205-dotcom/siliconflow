// SiliconFlow - packet-granular arbiter.
//   POLICY 0 : round-robin       (pointer moves to winner+1 after every packet)
//   POLICY 1 : strict priority   (port 0 highest)
//   POLICY 2 : weighted round-robin (WEIGHTS[4*i +: 4] = packets port i may send per turn)
// A grant is held ("locked") until the end-of-packet beat has been accepted, so packets
// are never interleaved on the output. N must be a power of two.
module sf_arbiter #(
    parameter int N      = 4,
    parameter int POLICY = 0,
    parameter logic [4*N-1:0] WEIGHTS = {N{4'd1}}   // per-port packets per WRR turn (port0 = lowest nibble)
) (
    input  logic                 clk,
    input  logic                 rst_n,
    input  logic [N-1:0]         req,        // port FIFO non-empty
    input  logic                 advance,    // a beat is moved from the granted FIFO this cycle
    input  logic                 eop,        // that beat is end-of-packet
    output logic                 gnt_valid,
    output logic [$clog2(N)-1:0] gnt_idx
);
    localparam int PW = $clog2(N);

    logic            locked;
    logic [PW-1:0]   cur;           // port that owns the output while locked
    logic [PW-1:0]   ptr;           // RR / WRR search start
    logic [3:0]      wcnt;          // WRR: packets already sent in this turn

    // ---- combinational selection ------------------------------------------------
    logic            sel_valid;
    logic [PW-1:0]   sel_idx;

    always_comb begin
        sel_valid = 1'b0;
        sel_idx   = '0;
        if (POLICY == 1) begin
            for (int i = N-1; i >= 0; i--)
                if (req[i]) begin sel_valid = 1'b1; sel_idx = PW'(i); end
        end else begin
            for (int k = N-1; k >= 0; k--)
                if (req[PW'(ptr + PW'(k))]) begin sel_valid = 1'b1; sel_idx = PW'(ptr + PW'(k)); end
        end
    end

    assign gnt_valid = locked ? req[cur] : sel_valid;
    assign gnt_idx   = locked ? cur      : sel_idx;

    // ---- state update -----------------------------------------------------------
    wire [3:0] weight_g = WEIGHTS[4*gnt_idx +: 4];

    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            locked <= 1'b0;
            cur    <= '0;
            ptr    <= '0;
            wcnt   <= '0;
        end else if (advance) begin
            if (eop) begin
                locked <= 1'b0;
                if (POLICY == 0) begin
                    ptr <= gnt_idx + 1'b1;
                end else if (POLICY == 2) begin
                    if ((gnt_idx == ptr) && (wcnt + 4'd1 < weight_g)) begin
                        wcnt <= wcnt + 4'd1;          // stay on this port for its next packet
                    end else begin
                        wcnt <= '0;
                        ptr  <= gnt_idx + 1'b1;
                    end
                end
            end else begin
                locked <= 1'b1;
                cur    <= gnt_idx;
            end
        end
    end
endmodule

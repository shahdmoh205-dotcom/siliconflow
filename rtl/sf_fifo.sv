// SiliconFlow - synchronous first-word-fall-through FIFO (flop-array storage).
// Storage has no reset (only control state does): contents are don't-care until written.
//   REG_FLAGS = 0 : empty/full derived combinationally from read/write pointers (smallest)
//   REG_FLAGS = 1 : empty/full held in flops, updated from an occupancy counter (shorter path into the arbiter)
module sf_fifo #(
    parameter int WIDTH     = 33,
    parameter int DEPTH     = 8,         // must be a power of two, >= 2
    parameter int REG_FLAGS = 0
) (
    input  logic             clk,
    input  logic             rst_n,
    input  logic             push,
    input  logic [WIDTH-1:0] din,
    output logic             full,
    input  logic             pop,
    output logic [WIDTH-1:0] dout,
    output logic             empty
);
    localparam int AW = $clog2(DEPTH);

    logic [WIDTH-1:0] mem [DEPTH];
    logic [AW-1:0]    wr_idx, rd_idx;

    wire do_push = push && !full;
    wire do_pop  = pop  && !empty;

    always_ff @(posedge clk) begin
        if (do_push) mem[wr_idx] <= din;
    end

    assign dout = mem[rd_idx];

    if (REG_FLAGS == 0) begin : g_cmp
        logic [AW:0] wptr, rptr;       // one extra wrap bit distinguishes full from empty
        assign wr_idx = wptr[AW-1:0];
        assign rd_idx = rptr[AW-1:0];
        assign empty  = (wptr == rptr);
        assign full   = (wptr[AW-1:0] == rptr[AW-1:0]) && (wptr[AW] != rptr[AW]);
        always_ff @(posedge clk or negedge rst_n) begin
            if (!rst_n) begin
                wptr <= '0;
                rptr <= '0;
            end else begin
                if (do_push) wptr <= wptr + 1'b1;
                if (do_pop)  rptr <= rptr + 1'b1;
            end
        end
    end else begin : g_reg
        logic [AW-1:0] wp, rp;
        logic [AW:0]   cnt;            // occupancy
        logic          empty_r, full_r;
        assign wr_idx = wp;
        assign rd_idx = rp;
        assign empty  = empty_r;
        assign full   = full_r;
        always_ff @(posedge clk or negedge rst_n) begin
            if (!rst_n) begin
                wp <= '0; rp <= '0; cnt <= '0;
                empty_r <= 1'b1; full_r <= 1'b0;
            end else begin
                if (do_push) wp <= wp + 1'b1;
                if (do_pop)  rp <= rp + 1'b1;
                case ({do_push, do_pop})
                    2'b10: begin cnt <= cnt + 1'b1; empty_r <= 1'b0; full_r <= (cnt == (AW+1)'(DEPTH - 1)); end
                    2'b01: begin cnt <= cnt - 1'b1; empty_r <= (cnt == (AW+1)'(1)); full_r <= 1'b0; end
                    default: ;
                endcase
            end
        end
    end
endmodule

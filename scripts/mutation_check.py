#!/usr/bin/env python3
"""Mutation check: seed deliberate bugs into a temporary copy of the RTL; the testbench must FAIL on every one.

A surviving mutant means the testbench cannot distinguish that bug from correct behaviour.
"""
import json
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from siliconflow.rtlsim import run_fifo_tb, run_tb  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent

# (id, file, original text, mutated text, description, test configs to try (policy, mode, reg_flags))
MUTANTS = [
    ("M01", "sf_fifo.sv", "wire do_push = push && !full;", "wire do_push = push;", "FIFO accepts pushes when full (overflow)", [(0, 2, 0), ("fifo", 8, 0)]),
    ("M02", "sf_fifo.sv", "wire do_pop  = pop  && !empty;", "wire do_pop  = pop;", "FIFO pops when empty (underflow)", [("fifo", 8, 0)]),
    ("M03", "sf_fifo.sv", "assign dout = mem[rd_idx];", "assign dout = mem[rd_idx + 1'b1];", "read pointer off by one", [(0, 0, 0)]),
    ("M04", "sf_fifo.sv", "assign empty  = (wptr == rptr);", "assign empty  = (wptr[AW-1:0] == rptr[AW-1:0]);", "empty flag ignores wrap bit", [(0, 2, 0), (0, 0, 0)]),
    ("M05", "sf_fifo.sv", "empty_r <= (cnt == (AW+1)'(1));", "empty_r <= (cnt == (AW+1)'(2));", "registered empty flag wrong (REG_FLAGS=1)", [(0, 0, 1)]),
    ("M06", "sf_arbiter.sv", "locked <= 1'b1;\n                cur    <= gnt_idx;", "locked <= 1'b0;\n                cur    <= gnt_idx;", "grant not held through packet (interleaving)", [(0, 0, 0, 10)]),
    ("M07", "sf_arbiter.sv", "ptr <= gnt_idx + 1'b1;\n                end else if (POLICY == 2)", "ptr <= gnt_idx;\n                end else if (POLICY == 2)", "round-robin pointer does not advance", [(0, 1, 0)]),
    ("M08", "sf_arbiter.sv", "for (int i = N-1; i >= 0; i--)", "for (int i = 0; i < N; i++)", "strict priority order reversed", [(1, 0, 0)]),
    ("M09", "sf_arbiter.sv", "(wcnt + 4'd1 < weight_g)", "(wcnt + 4'd1 <= weight_g)", "WRR gives each port one packet too many per turn", [(2, 1, 0)]),
    ("M10", "sf_sched.sv", "assign advance  = gnt_valid && (!out_valid || out_ready);", "assign advance  = gnt_valid;", "egress back-pressure ignored", [(0, 0, 0), (0, 2, 0)]),
    ("M11", "sf_sched.sv", "out_data <= sel_beat[W-1:0];", "out_data <= sel_beat[W:1];", "egress data bit-shifted", [(0, 0, 0)]),
    ("M12", "sf_sched.sv", "assign in_ready[i] = !f_full[i];", "assign in_ready[i] = 1'b1;", "ingress ready always high (silent drop)", [(0, 2, 0)]),
    ("M13", "sf_sched.sv", "assign req      = ~f_empty;", "assign req      = '1;", "arbiter requests from empty FIFOs", [(0, 0, 0)]),
]


def main() -> int:
    survivors, rows = [], []
    base = [run_tb(p, m, reg_flags=rf, ncyc=6000) for (p, m, rf) in [(0, 0, 0), (1, 0, 0), (2, 0, 0), (0, 0, 1)]] + [run_tb(0, 0, ncyc=6000, load=10), run_fifo_tb(8, 0), run_fifo_tb(8, 1)]
    assert all(b["passed"] for b in base), "unmutated RTL must pass before mutation testing"
    for mid, fname, old, new, desc, configs in MUTANTS:
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            for f in (ROOT / "rtl").glob("*.sv"):
                shutil.copy(f, tdp / f.name)
            src = (tdp / fname).read_text()
            if old not in src:
                print(f"{mid}: pattern not found in {fname} (mutation script out of date)"); return 2
            (tdp / fname).write_text(src.replace(old, new, 1))
            caught_by = None
            for cfg in configs:
                if cfg[0] == "fifo":
                    r = run_fifo_tb(depth=cfg[1], reg_flags=cfg[2], rtl_dir=tdp, ncyc=8000)
                    tag = f"fifo unit test depth={cfg[1]} reg_flags={cfg[2]}"
                else:
                    p, m, rf = cfg[:3]
                    ld = cfg[3] if len(cfg) > 3 else None
                    r = run_tb(p, m, reg_flags=rf, rtl_dir=tdp, ncyc=6000, load=ld)
                    tag = f"policy={p} mode={m} reg_flags={rf}" + (f" load={ld}%" if ld else "")
                if not r["passed"]:
                    caught_by = tag
                    break
            rows.append({"id": mid, "file": fname, "bug": desc, "caught": caught_by is not None, "caught_by": caught_by})
            print(f"{mid} {'CAUGHT ' if caught_by else 'SURVIVED'} {desc}  [{caught_by}]")
            if not caught_by:
                survivors.append(mid)
    print(f"\n{len(MUTANTS) - len(survivors)}/{len(MUTANTS)} mutants caught")
    (ROOT / "results").mkdir(exist_ok=True)
    (ROOT / "results/mutation_results.json").write_text(json.dumps(rows, indent=2))
    return 1 if survivors else 0


if __name__ == "__main__":
    sys.exit(main())

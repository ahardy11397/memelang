# BATCH_B_TASK.md — checker truth-up + batch B + the reflexive proof

## Context

The transpiler's own sources (cgen.meme, cgen_prelude.meme, main.meme, plus
the vendored modules) COMPILE with the real compiler (`meme build` works) but
the VENDORED CHECKER rejects them with false positives:

- `incompatible operand types for +: String and Int` (reported "line 115",
  which is actually a statement index, not a source line — the checker's
  line attribution is itself unreliable)
- `or else default expression type Optional<Void> does not match ...`
- `unknown name last` (reported near list-proto code)

Every one of these is a vendored-checker inference/rule gap: the REAL
verifier accepts this code. The reflexive proof (below) is blocked on the
checker accepting the transpiler's own codebase.

## Ground rules (binding)

- VENDORED modules: build on them, do not refactor. Additive edits only.
- EMPIRICAL MIRRORING: before implementing/fixing any rule, probe the REAL
  compiler (compile tiny probes with `uv run --project /mnt/ssd/projects/meme
  meme compile probe.meme --provider heuristic --target c`) and record what
  it actually does in an evidence table in EVIDENCE.md. Never guess a rule.
- Do NOT run the full six-target matrix — python target only.
- NO git commits. Coordinator verifies.
- The oracle is never weakened: every currently-passing program must stay
  byte-identical.

## Task 1 — checker truth-up (make the transpiler check its own source)

`./transpiler_c_bin check cgen.meme cgen_prelude.meme main.meme` must report
zero errors, with the real compiler accepting the same files. Fix the
vendored checker's inference/rules additively, mirroring the real verifier's
behavior per probe. Also fix the checker's LINE ATTRIBUTION to report the
real source line of the failing node (the tree carries line numbers).
Document each rule in EVIDENCE.md.

## Task 2 — batch B features (end-to-end: parse → check → emit)

a) `format <expr> with <N> decimals` — probe the real verifier for its type
   (and what the emitted C does, mirroring src/memelang/codegen/c_gen.py
   exactly — half-away-from-zero rendering matters). Acceptance: examples/
   advanced/527_json_records.meme passes the oracle byte-identically.
b) Parent-relative `use ../<module>` — probe the real compiler's resolution
   and refusal behavior. Acceptance: a new probe program using a
   parent-relative module passes the oracle.
Keep all clean-refusal behavior for genuinely out-of-subset constructs.

## Task 3 — THE REFLEXIVE PROOF (the crown jewel)

After Tasks 1-2:

    ./transpiler_c_bin transpile main.meme cgen.meme cgen_prelude.meme
      (and every vendored module they use) → C sources in selfhost/
    gcc -O2 selfhost/*.c -o selfhost_bin -lm

Then BOTH must hold:
1. `selfhost_bin transpile <P> -o X.c` produces C whose gcc-compiled stdout
   is byte-identical to the real C backend's — for all 7 canonical programs
   (hello, fizzbuzz, 538, 539, 540, 541, 512) plus 527 and the
   parent-relative probe.
2. DETERMINISM ACROSS BUILDS: `transpiler_c_bin transpile main.meme -o a.c`
   and `selfhost_bin transpile main.meme -o b.c` must produce byte-identical
   C TEXT (same source, same transpiler semantics, different build path).

If any own-source construct is outside the transpiler's subset, record it in
GAPS.md and implement it (additive) — the transpiler's own source is by
definition in-subset for the reflexive proof.

## Report back

Evidence table summary, oracle results (before/after), reflexive proof
output (the diff of a.c vs b.c must be empty — show it), git status clean of
commits.

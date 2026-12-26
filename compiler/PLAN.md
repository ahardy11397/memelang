# PLAN: meme-transpiler-c — self-hosting step 11, C-target codegen from the parse tree

## What this is

The Memelang-authored toolchain already has: lexer → parser → checker (vendored
here, unchanged) → python-target transpiler (meme-transpiler, rung 10). This
repo adds the **C target**: same parse-tree input, same acceptance oracle,
C11 output. This is the last major rung of the bootstrap ladder — after it,
the transpiler itself can be compiled to a standalone C binary and Memelang
programs compile to native executables with zero runtime dependencies.

## Ground rules (binding)

- 100% Memelang for all program logic. No Python, no foreign code.
- VENDORED modules (lexer.meme, keywords.meme, ast.meme, expr.meme, stmt.meme,
  checker.meme, main.meme — copied from meme-transpiler): **build on them, do
  not refactor them.** The only sanctioned edits are ADDITIVE: new statement /
  expression cases following the exact patterns already present.
- Every construct must parse with `--provider heuristic`. No new language
  features may be invented; if a needed construct is missing from the vendored
  parser, record the gap in GAPS.md and refuse cleanly instead.
- Do NOT run the full six-target meme test matrix — develop against the python
  target only; the coordinator runs the full matrix.
- NO git commits by the agent. The coordinator verifies and commits.

## THE ORACLE (the acceptance test)

For every program the parser accepts with zero opaque nodes:

    A = `uv run --project /mnt/ssd/projects/meme meme compile <file.meme>
         --provider heuristic --target c -o a.c` then `gcc -O2 a.c -o a && ./a`
    B = `./transpiler_c_bin transpile <file.meme> -o b.c` then
        `gcc -O2 b.c -o b && ./b`

A and B must print **byte-identical stdout** given the same stdin/argv.

Reference for C behavior: `/mnt/ssd/projects/meme/src/memelang/codegen/c_gen.py`
— mirror BEHAVIOR (exit codes, error text, formatting, half-away-from-zero
float rendering, record printing), not code shape.

## Deliverable

- `cgen.meme` (or a small set of modules): parse tree → C11. One C source file
  out per .meme in; recursive transpiling of sibling `use` modules.
- CLI in main.meme: `transpile <file.meme> -o <out.c>` and
  `check <file.meme> [more.meme ...]` (same shape as meme-transpiler).
- Tests under tests/meme/ exercising the oracle on at least: hello, fizzbuzz,
  512_cli_argument_router (argv + stdin), 538_recursive_optional,
  539_json_record_collections, 540_json_nested_records (delete file included),
  541_sha256.
- README.md: what it is, build (`meme build main.meme -o transpiler_c_bin`),
  usage, honest subset statement + clean-refusal behavior.
- Refusals: any construct outside the supported subset exits 1 with
  `transpile: construct '<kind>' is outside the transpiler subset (line L)`.
  NEVER emit silently-wrong C.

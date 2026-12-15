# AGENTS.md — memesh (Memelang demo program)

Rules for coding agents working in this repo. This is a 100% Memelang
program, graded on the beta bar (grad-capstone complexity), compiled by the
umbrella compiler at /mnt/ssd/projects/meme. If a delegated brief or
PLAN.md exists, it wins on scope — never on the non-negotiables below.

## What lives here

- `*.meme` at the root — the program source (vendored frontend modules,
  in-process runtime, hybrid router, POSIX bridge, and `main.meme`).
  Modules are imported with `use <module>` and resolve relative to the
  importing file's directory.
- `{ast,keywords,lexer,expr,stmt,checker}.meme` — vendored compiler frontend
  kept byte-identical to `projects/meme-transpiler-c/`. Never diverge these
  locally.
- `tests/meme/` — test cases discovered by `meme test` (import root modules
  via parent-relative `use ../../<module>`; do not create symlinks —
  symlinked module paths are rejected).
- `tests/run_memesh_oracle.sh` — compiled-vs-interpreted parity oracle and
  CLI/interactive/security integration suite.
- `data/` — runtime state if needed; never write outside the repo during tests.

## Verify — all of these, before claiming done

Run the compiler from the umbrella repo (this repo has no venv of its own):

```bash
cd /mnt/ssd/projects/meme
for t in projects/memesh/tests/meme/*.meme; do
    uv run --no-sync meme test "$t" --provider heuristic --target c
done
projects/meme-transpiler-c/dist/memelang-compiler check projects/memesh/main.meme
MEMELANG_CFLAGS="-std=c11 -O2 -static" projects/meme-transpiler-c/dist/memelang build projects/memesh/main.meme -o projects/memesh/dist/memesh
strip projects/memesh/dist/memesh
```

Then run `projects/memesh/tests/run_memesh_oracle.sh` and check exit codes and
stderr. A passing unit test suite with a broken CLI/REPL or failed parity
oracle is NOT done.

## Non-negotiables

1. **100% Memelang, zero Python and zero `cc` at runtime.** No Python/shell
   glue implementing program logic. The built `memesh` binary must execute
   `.meme` and `.msh` scripts and interactive sessions without invoking Python
   or a C compiler at runtime.
2. **ASCII-only Memelang source.** All identifiers, keywords, comments, and
   string literals in `.meme` files must be pure ASCII.
3. **The deterministic heuristic parser is the only parser:** every
   construct must parse with `--provider heuristic` AND compile cleanly under
   `projects/meme-transpiler-c/dist/memelang-compiler`.
4. **Agents never commit.** Leave all changes uncommitted for coordinator
   review. The coordinator runs the full suite, builds the binary, runs the
   oracle, and commits.
5. **USER-LOCKED language decisions** (from the umbrella AGENTS.md):
   error channel is `Optional<T>`, NOT `Result<T, E>`; C++ contract is
   `g++ -std=c++20`.
6. **Design around open limitations — do not relitigate them.** Check
   `/mnt/ssd/projects/meme/references/language-limitations.md` (or ask the
   coordinator) before designing around a missing feature.
7. **Determinism:** tests must not assert exact wall-clock values — assert
   relational properties only.

## Pitfalls

- Run tests in the FOREGROUND and wait for them. Backgrounding a suite and
  idling burns the run's timeout budget.
- Programs write cwd-relative files — run each compiled binary in its own
  scratch subdirectory when comparing targets.
- Validation and runtime failures in interactive mode must print a clear
  message and set `last_status = 1` without terminating the REPL.
- Non-interactive script errors exit `1`.

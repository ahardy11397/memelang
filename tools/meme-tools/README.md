# meme-tools

The unified Memelang source-pipeline CLI — self-hosting step 7.

`meme-tools` provides ONE binary for the entire source pipeline: `parse`, `emit`, `check`, `hash`, and `lock` — written 100% in Memelang, built with `meme build`, with zero dependencies. It ships with Memelang v0.3.0-beta.2 as the language's own native source-processing toolchain.

## Commands

```bash
# Parse statement/expression tree into indented text:
./memetools_bin parse <file.meme>

# Parse statement/expression tree into JSON records:
./memetools_bin parse <file.meme> -o out.json

# Emit canonical Memelang text to stdout:
./memetools_bin emit <file.meme>

# Emit canonical Memelang text to a file:
./memetools_bin emit <file.meme> -o out.meme

# Check exact and lexical lockfile freshness for one or more files:
./memetools_bin check <file.meme> [file2.meme ...]

# Print the computed normalized source hash:
./memetools_bin hash <file.meme>

# Verify, lower compiled IR, and write a complete single-entry lockfile:
./memetools_bin lock <file.meme> [-o out.lock]
```

### The `lock` command — native IR embedding contract

`memetools lock <file.meme> [-o out.lock]` runs the full native pipeline and
writes a complete single-entry `.meme.lock` document **byte-identical** to the
Python reference writer (`LockFileDocument.model_dump_json(indent=2) + "\n"`),
including populated `draft_items`, `canonical_meme`, `ir` (`statements`,
`imported_definitions`, `module_files`), and top-level `module_files`:

1. **Refuses overwrite & symlinks:** refuses symlinked source paths and
   symlinked (including dangling) target lockfile paths up front with exit `1`
   to stderr. If the target lockfile already exists (default `<file.meme>.lock`
   or `-o <out.lock>`), exits `1` without touching it. Multi-entry
   read-modify-write merging stays with the Python toolchain.
2. **Lex & parse:** tokenizes and parses via `lexer.meme` / `stmt.meme` /
   `expr.meme` (with 128-level expression/statement recursion depth caps).
3. **Verifier-backed acceptance (`compiler/frontend/checker.meme`):** runs the
   shared `check_file_ast_with_cache(tree, in_path)` (with depth guards) on the
   already-parsed AST before locking, caching parsed module ASTs and source text
   in `ModuleExports` to avoid both root and module double-read TOCTOU and double
   parse. Any static type error, negative literal index, symlinked module,
   cycle, or invalid `use` prints `<file>: line <L>: <message>` to stderr and
   exits `1`.
4. **Native IR lowering (`ir_lower.meme`):** lowers the typed parse tree and
   preloaded post-order DFS module imports (`lower_source_to_lock_with_cache`)
   to exact Pydantic JSON matching `legacy/python-workshop/src/memelang/ir/schema.py` (see
   [docs/IR_KIND_MATRIX.md](docs/IR_KIND_MATRIX.md)). Enforces module name
   validation, import depth limit (64), root/cwd containment, and symlink
   refusal inside `load_module_postorder` as well. Any `opaque` node,
   invalid/NUL/lone-surrogate string escape, or construct outside the native
   lock subset exits `1` with
   `<file>: Error: <kind> is outside the native lock subset (line <L>)`.
5. **Atomic write:** computes normalized SHA-256 via `hasher.meme`, derives the
   entry key via `compute_source_key` (cwd-relative when inside cwd), writes
   `doc + "\n"` via `write file`, and prints `<out.lock>: LOCKED` (exit `0`).

Round-trip verification against both readers:
- Native `check`: `./memetools_bin check <file.meme>` -> `<file.meme>: LOCKED-FRESH` (exit `0`).
- Python reader: `LockFileDocument.model_validate_json` parses it and
  `LockfileManager.get_cached_program(key, src, requested_provider="heuristic")`
  returns a verified `ProgramIR` (**cache HIT**).

### Exit Codes

- `0`: Success (for `check`, exits 0 iff every specified file is `LOCKED-FRESH`).
- `1`: Any failure, unknown command, syntax error, or unparseable/drifted file in `check`.

Every error produces one clear line to stderr/stdout and exits with code `1` (no stack traces).

## Check Verdict Table

Output format per file: `<file>: <VERDICT> [detail]`

| Verdict | Detail | Meaning | Exit Code |
| :--- | :--- | :--- | :--- |
| `LOCKED-FRESH` | (empty or `[ambiguous key, matched longest: <key>]`) | Computed source hash matches `entry.source_sha256` exactly. File is byte/semantically identical to locked build. | `0` (if all fresh) |
| `LEXICAL-FRESH` | `[layout-only changes]` | Exact hash differs, but comment-filtered token stream matches `entry.canonical_meme`. File has layout, whitespace, or comment-only changes; safe to relock without logic change. | `1` |
| `DRIFTED` | (empty or ambiguous key note) | Comment-filtered token stream differs from `entry.canonical_meme`. Substantive code edits occurred; recompilation required. | `1` |
| `NO LOCK` | (empty) | Lockfile `<file>.lock` does not exist. | `1` |
| `NO ENTRY` | (empty) | Lockfile exists, but contains no matching entry for the file path or basename. | `1` |
| `ERROR` | `[<reason>]` | Source file cannot be read, or lockfile JSON is malformed/unparseable. | `1` |

## Module Layout

`meme-tools` imports the shared monorepo frontend from `compiler/frontend/` and adds source-pipeline modules under `tools/meme-tools/`:

| Module | Location | Description |
| :--- | :--- | :--- |
| `keywords.meme` | `compiler/frontend/` | Core language keyword definitions and classifier. |
| `lexer.meme` | `compiler/frontend/` | Full Memelang tokenizer (`Token`, `tokenize`). |
| `ast.meme` | `compiler/frontend/` | AST node model (`Node`), tree equality, tree diff, and tree text printing. |
| `expr.meme` | `compiler/frontend/` | Clone-light precedence climbing expression parser. |
| `stmt.meme` | `compiler/frontend/` | Statement parser and block parser (`parse_source`). |
| `emit.meme` | `compiler/frontend/` | Canonical AST-to-text emitter (`emit_program`). |
| `checker.meme` | `compiler/frontend/` | Shared static type-checker (`verify_file`, `verify_source`, `check_file_ast_with_cache`) run by `lock` before writing. |
| `hasher.meme` | `tools/meme-tools/` | Exact source normalization (test block sorting, CRLF/LF) and SHA-256 digest computation. |
| `lock.meme` | `tools/meme-tools/` | Native lockfile document writer: pydantic-exact JSON escaping, `build_lock_document` (null-IR oracle), `build_lock_document_with_ir` (full IR document), `compute_source_key`, and `use`-scan/path helpers. |
| `ir_lower.meme` | `tools/meme-tools/` | Type-aware AST-to-`ProgramIR` JSON lowering, post-order DFS module loading, canonical IR emitter, and explicit refuse-list contract. |
| `lock_checker.meme` | `tools/meme-tools/` | Exact hash matching combined with lexical token comparison. |
| `main.meme` | `tools/meme-tools/` | Unified CLI router composing parser, emitter, hasher, and lock checker into a single tool. |

## Build Instructions

Compile the toolchain (including `build/bin/meme-tools`) from the repository root:

```bash
./scripts/build.sh
```

## Test Instructions

Unit and integration tests are located in `tests/meme-tools/meme/` and can be run from the repository root:

```bash
MEMELANG_ROOT="$PWD" legacy/python-workshop/.venv/bin/meme test tests/meme-tools/meme/ --provider heuristic --target python
```

### Test Suite Structure

- `01_hash_oracle_test.meme`: NIST SHA-256 test vectors, newline normalization, test block sorting, and validation against real lockfile hashes.
- `02_check_locked_fresh_test.meme`: Real `.meme` and `.meme.lock` fixtures verifying `LOCKED-FRESH` verdicts and suffix key-matching rules.
- `03_check_lexical_fresh_test.meme`: Layout modifications (spaces vs tabs, blank lines) and comment edits verifying `LEXICAL-FRESH` and `[layout-only changes]`.
- `04_check_drifted_test.meme`: Substantive edits (identifiers, literals, added/deleted statements) verifying `DRIFTED`.
- `05_check_errors_test.meme`: Missing source files, missing lockfiles (`NO LOCK`), missing entries (`NO ENTRY`), and corrupt JSON (`ERROR`).
- `06_multi_file_check_test.meme`: Multi-file aggregate exit code semantics (exits 0 iff all files are fresh).
- `07_parse_emit_roundtrip_test.meme`: Self-parse and emitter invariant `parse(emit(parse(x))) == parse(x)` across all repo modules and real examples.
- `08_security_fixes_test.meme`: Multi-file module scoping, hash checking, and recursion limit security regressions.
- `09_lock_writer_test.meme`: `json_escape` oracle, null-IR `build_lock_document` byte-parity, `use_spec_from_line`, and `parent_dir`.
- `10_lower_ir_test.meme`: Native IR lowering, negative literal folding, `if`/`else if`/`else`, `for-each` var vs field expr, string unescaping, opaque refusal contract, and verifier rejection.

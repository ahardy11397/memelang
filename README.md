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

# Validate a source as lockable (parse + canonical emit). Currently REFUSES
# before writing: native IR embedding is not implemented yet, and the
# ecosystem lock contract (see below) requires compiled IR in every entry.
./memetools_bin lock <file.meme> [-o out.lock]
```

### The `lock` command — current contract

The lockfile ecosystem (Python `LockfileManager`, `meme-lock-check`, and the
native `check` command) requires every lock entry to carry **compiled IR**:
an entry without `ir` is verdict `INCOMPLETE LOCK` by design (its own test
suite asserts this), because the IR is the provenance that attests the
source actually compiled and verified. Lowering the native parse tree to the
Python-`ProgramIR` JSON schema byte-identically (1146-line schema, 121
discriminated kinds) is a tracked batch — see the delegated brief at the
repo root.

What exists and is oracle-tested today (`tests/meme/09_lock_writer_test.meme`):

- `lock.meme` `build_lock_document` — assembles the single-entry lockfile
  document **byte-identical** to the Python reference writer
  (`LockfileManager._save_doc`: `model_dump_json(indent=2) + "\n"`) for
  entries with `"ir": null`, including the exact pydantic-core string
  escaping rules (`\"` `\\` `\b` `\f` `\n` `\r` `\t` short forms, other
  chars < 0x20 as lowercase `\u00xx`, 0x7f and non-ASCII raw).
- `use_spec_from_line` / `parent_dir` — top-level `use` scanning and module
  path derivation for `module_files` digests.
- `emit` canonical alignment — `emit_program` no longer inserts blank lines
  between top-level statements; the canonical form is the plain `"\n".join`
  of statement lines, byte-identical to Python `to_canonical_meme` (all four
  compared lock-entry fields — `source_sha256`, `provider`, `canonical_meme`,
  `module_files` — verified MATCH against the real Python writer on scratch
  sources with and without imports).

Until the IR batch lands, lock with the Python toolchain:
`uv run meme build <file.meme> --provider heuristic`.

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

## Vendored-Module Provenance

`meme-tools` is composed from components developed across the self-hosting ladder:

| Module | Source Rung | Provenance Repo | Description |
| :--- | :--- | :--- | :--- |
| `keywords.meme` | Step 1 | `projects/meme-tokenizer` | Core language keyword definitions and classifier. |
| `lexer.meme` | Step 1 | `projects/meme-tokenizer` | Full Memelang tokenizer (`Token`, `tokenize`). |
| `hasher.meme` | Step 4 | `projects/meme-lock-check` | Exact source normalization (test block sorting, CRLF/LF) and SHA-256 digest computation. |
| `ast.meme` | Step 5 | `projects/meme-parser` | AST node model (`Node`), tree equality, tree diff, and tree text printing. |
| `expr.meme` | Step 5 | `projects/meme-parser` | Clone-light precedence climbing expression parser. |
| `stmt.meme` | Step 5 | `projects/meme-parser` | Statement parser and block parser (`parse_source`). |
| `emit.meme` | Step 6 | `projects/meme-parser` | Canonical AST-to-text emitter (`emit_program`). |
| `lock.meme` | Step 4 extension | `projects/meme-lock-check` | Native lockfile document writer: pydantic-exact JSON escaping, single-entry `build_lock_document` (byte-identical to the Python writer for `"ir": null` entries), `use`-scan and module path derivation. CLI `lock` refuses until native IR embedding lands. |
| `checker.meme` | Steps 2 & 4 | `projects/meme-canonical-checker` & `projects/meme-lock-check` | Exact hash matching combined with lexical token comparison. |
| `main.meme` | Step 7 | `projects/meme-tools` | Unified CLI router composing parser, emitter, hasher, and checker into a single tool. |

## Build Instructions

Compile to a zero-dependency standalone native binary via the C backend:

```bash
uv run --project /mnt/ssd/projects/meme meme build main.meme -o memetools_bin
```

## Test Instructions

Unit and integration tests are located in `tests/meme/` and can be run against individual targets using `meme test`:

```bash
# Python target:
uv run --project /mnt/ssd/projects/meme meme test tests/meme/ --target python

# Rust target:
uv run --project /mnt/ssd/projects/meme meme test tests/meme/ --target rust

# C++ target:
uv run --project /mnt/ssd/projects/meme meme test tests/meme/ --target cpp
```

### Test Suite Structure

- `01_hash_oracle_test.meme`: NIST SHA-256 test vectors, newline normalization, test block sorting, and validation against real lockfile hashes.
- `02_check_locked_fresh_test.meme`: Real `.meme` and `.meme.lock` fixtures verifying `LOCKED-FRESH` verdicts and suffix key-matching rules.
- `03_check_lexical_fresh_test.meme`: Layout modifications (spaces vs tabs, blank lines) and comment edits verifying `LEXICAL-FRESH` and `[layout-only changes]`.
- `04_check_drifted_test.meme`: Substantive edits (identifiers, literals, added/deleted statements) verifying `DRIFTED`.
- `05_check_errors_test.meme`: Missing source files, missing lockfiles (`NO LOCK`), missing entries (`NO ENTRY`), and corrupt JSON (`ERROR`).
- `06_multi_file_check_test.meme`: Multi-file aggregate exit code semantics (exits 0 iff all files are fresh).
- `07_parse_emit_roundtrip_test.meme`: Self-parse and emitter invariant `parse(emit(parse(x))) == parse(x)` across all repo modules and real examples.

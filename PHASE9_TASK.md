# PHASE9_TASK.md — Native IR embedding in `meme-tools lock` (self-hosting step 7 extension)

**Status:** foundation and use_spec hardening committed in meme-tools (pending remote push).
**One engine per repo:** agy works `projects/meme-tools/` only; opencode did
the foundation and stays out. Coordinator verifies + commits.

## Ground rules (binding)

- `uv run pytest -q` (repo root) green after every task step; NO commits —
  leave the working tree for coordinator review.
- Existing examples must not change output. Corpus locks are untouched.
- The deterministic heuristic parser is the single source of truth; every
  lowering decision is verified against the **Python reference**, never
  invented.
- USER-LOCKED decisions (verbatim, do not relitigate): error channel is
  `Optional<T>`, NOT `Result<T, E>`; C++ contract is `g++ -std=c++20`.

## What already exists (verify, then build on it — do not rewrite)

In `projects/meme-tools/` (all under `tests/meme/09_lock_writer_test.meme`,
34-case suite green on python target):

- `lock.meme`:
  - `json_escape` — pydantic-core-exact JSON string escaping (short forms
    `\b \f \n \r \t \" \\`, other <0x20 as lowercase `\u00xx`, 0x7f and
    non-ASCII raw). Oracle: 0x01..0x1f full-range round-trip test.
  - `build_lock_document(source_key, source_sha, canonical, mod_keys,
    mod_hashes)` — assembles the single-entry document **byte-identical** to
    `LockfileManager._save_doc` (`model_dump_json(indent=2) + "\n"`) for
    `"ir": null` entries. Field order: source_sha256, provider, resolutions,
    pending_ambiguities, draft_items, canonical_meme, ir, module_files.
  - `use_spec_from_line` / `parent_dir` — top-level `use` scanning
    (`("..\")*[A-Za-z_]\w*`, trailing whitespace/comment tolerated,
    digit-leading names refused), module path derivation.
- `main.meme` `lock` command: reads + tokenizes + parses + emits canonical
  (full diagnostics), then **refuses honestly** with exit 1:
  `Error: native lock cannot yet embed compiled IR (entries without IR are
  verdict INCOMPLETE LOCK)` + Python-toolchain pointer. It must keep refusing
  until this batch makes it write complete locks.
- `emit.meme` fix (opencode): `emit_program` no longer inserts blank lines
  between top-level statements — canonical is the plain `"\n".join`,
  byte-identical to Python `to_canonical_meme`. Suite green (34/34 python).
- **Live byte-parity already proven vs the real Python writer** on scratch
  sources with and without imports: `source_sha256`, `provider`,
  `canonical_meme`, `module_files` all MATCH. Method: native lock doc vs
  `meme build --lockfile py.lock` entry, field-by-field compare.

## The contract you are closing

The ecosystem (Python `LockfileManager`, `meme-lock-check`, native
`checker.meme`) requires **compiled IR in every lock entry**; an entry
without `ir` is verdict `INCOMPLETE LOCK` by design
(`projects/meme-lock-check/tests/meme/06_multi_file_and_cli_test.meme`
asserts `r_null.verdict == "INCOMPLETE LOCK"`). The missing piece is:

> Lower the native parse tree (`Node`, meme-tools `stmt`/`expr` modules) to
> the Python `ProgramIR`/`SynthesisItem` JSON — **byte-identical** to
> pydantic's `model_dump_json(indent=2)` — so `lock` writes entries whose
> `ir`, `draft_items`, and (if the source is clean) empty
> `pending_ambiguities`/`resolutions` match the Python heuristic provider's
> synthesis exactly.

Schema: `src/memelang/ir/schema.py` (1146 lines, **121 discriminated
Literal kinds**, `Annotated` discriminators, `IRNode` base). Dump format:
pydantic-core with `indent=2`; discriminator key/values in Python
declaration order; absent optional fields serialize per pydantic defaults —
**mirror the reference by generating oracle dumps from Python, never by
guessing** (same discipline as the NIST hash oracle and the C-oracle tables).

## Tasks (7-artifact discipline applies — a construct is done only when all
of: lowering + oracle fixture + document-builder wiring + docs + locked
example + six-target green)

1. **Read the schema first.** Map every `Literal[...]` kind in schema.py to
   the meme-tools `Node` kinds (`stmt.meme`/`expr.meme`). Produce the kind
   matrix as `docs/IR_KIND_MATRIX.md` inside the submodule (or note gaps).
   Any Node kind with no IR equivalent, or IR kind unreachable from a
   heuristic parse, goes in an explicit refuse-list (clean refusal, message
   format `<file>: Error: <kind> is outside the native lock subset (line L)`
   — mirror the transpiler's refusal contract).
2. **Lower + oracle per kind.** Extend `lock.meme` with a
   `lower_ir(tree) -> Optional<String>` (JSON text) built kind by kind.
   For each kind: a RED test in `09_lock_writer_test.meme` (or a new
   `10_lower_ir_test.meme`) asserting the lowered JSON equals a fixture dump
   generated from the Python reference (`LockEntry` with
   `draft_items=[SynthesisItem...]` / `ProgramIR`). Include `source_line`
   fidelity (1-based, matching Python) and expression nesting
   (`expressions`, `expr_type`, `data_type`, `value` conventions).
3. **Byte-parity gate (the real acceptance test).** For the 7 canonical
   programs (`examples/hello.meme`, `fizzbuzz`, `advanced/512`,
   `538_recursive_optional`, `539_json_record_collections`,
   `540_json_nested_records`, `projects/meme-parser/examples/541_sha256.meme`)
   plus a module-import program: run the Python writer
   (`meme build --lockfile py.lock`) and the finished native `lock` on the
   SAME source, then compare the entries' `ir` JSON byte-for-byte after
   normalizing only the known difference (Python entry has IR; the native
   entry must be identical INCLUDING `"ir"` fully populated, so the docs
   must be byte-identical except nothing — target: byte-identical docs).
   Any mismatch: fix the lowering, never the schema.
4. **Flip the CLI.** Replace the refusal in `main.meme` with the full write
   path: cwd-relative/absolute key derivation, module_files digests
   (first-use order), refuse-if-target-exists (no read-modify-write merge —
   document it), write `doc + "\n"` atomically, print `<target>: LOCKED`.
   The Python reader contract must hold:
   `LockFileDocument.model_validate_json` parses it and
   `get_cached_program` returns a verified program (cache HIT — this is the
   proof the IR is real, not just well-formed).
5. **Verifier-backed acceptance.** Run `meme-verify` (native static
   checker) on each source at lock time; refuse to lock sources it rejects
   (lock = "this exact source parsed, verified, and canonicalized" — keep
   the provenance story honest). Record the exact meme-verify invocation
   contract you use in the submodule README.
6. **Six targets + full suite.** `meme test tests/meme/` green on all six
   targets; repo-root `uv run pytest -q` green; `check` verdicts
   `LOCKED-FRESH` on natively locked copies (round-trip: lock, check, verify
   verdict + exit code table in README).
7. **Docs.** Update the submodule README (lock contract section — replace
   the "current contract" refusal text), usage line in `main.meme`, and
   this brief's status; leave the tree uncommitted.

## Explicit non-goals (recorded, do not expand)

- No read-modify-write merge of existing multi-entry lockfiles (Python keeps
  that capability; the native writer owns single-entry sibling locks).
- No lockfile *reading* changes; the checker contract (verdicts incl.
  `INCOMPLETE LOCK`) stays exactly as is.
- No changes to `src/memelang/` (Python reference is the oracle, untouched).
- No corpus/example lock regeneration from the native writer yet — that is
  a coordinator decision after byte-parity is proven.

## Blocking umbrella findings surfaced by the foundation work (2026-12-22)

Found via byte-parity oracles; **umbrella-compiler scope, not meme-tools**.
Reported to the coordinator — agy/coordinator to triage against the
in-flight Wave S1/S2 tree before the Phase 9 batch starts:

1. **go `char at i of` vs `length of string` byte/rune mismatch on
   multibyte strings.** Repro: `json_escape_passthrough_test`
   (projects/meme-tools tests/meme/09, target go) crashes at runtime with
   `Error: string index 3 out of range` on input `"é 中"` — `length of
   string` counts bytes (6) while `char at i` indexes runes, so any loop
   `for i from 0 to length-1: char at i of s` crashes on multibyte input.
   Consequence: NO native go-target program can iterate a multibyte string
   safely; this also crashes any lock writer on non-ASCII canonical forms.
   python/rust/cpp/c targets agree (byte semantics); go diverges.
2. **go codegen: indexing an `Optional<Map<K,V>>` field** generates
   `*map[string]string` indexed directly — `cannot index rec.module_files
   (variable of type *map[string]string)` at go build time
   (checker.meme `LockEntryFull.ir.module_files` usage; repro: `meme
   compile projects/meme-tools/tests/meme/06_multi_file_check_test.meme
   --target go`). Fails 06×2 + 08 on go in the PRISTINE submodule tree
   (verified via stash baseline 2026-12-22) — pre-existing or introduced by
   in-flight src/memelang edits.
3. **ts target: `repo_self_modules_invariant_test` times out at 60s**
   (node, same test name as go's slowness) — pre-existing in the pristine
   tree as well; needs triage (perf or hang).

Known state impact on the meme-tools suite (34 cases): go 4 failed
(3 pre-existing + the deliberate multibyte oracle), ts timeout
(pre-existing), rust/cpp/c/python 34/34 green.

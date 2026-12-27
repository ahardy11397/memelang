# Security Model & Hardening

Memelang treats deterministic compilation, memory safety, filesystem integrity,
subprocess isolation, and supply-chain verification as first-class design
requirements.

---

## 1. Deterministic Compilation

- **No hidden `eval`, no dynamic code loading, no silent coercion:** every
  `.meme` file must pass static parsing and type checking before C11 codegen.
- **Explicit ambiguity refusal:** unparseable or ambiguous constructs halt
  compilation with line-attributed diagnostics rather than guessing.
- **No implicit widening:** `Int` and `Float` are distinct at call boundaries.

---

## 2. Static & Runtime Bounds

- **Recursion depth caps:**
  - Shared frontend (`expr.meme`, `stmt.meme`, `checker.meme`): **128 levels**
  - Module import chains (`use`): **64 levels**
  - `memesh` runtime `Value` helpers and AST evaluator: **256 levels**
- **Collection & string bounds:** Out-of-range reads/writes on lists print
  `Error: list index out of range` and exit `1`. Out-of-range `char at` prints
  `Error: string index <index> out of range` and exits `1`. Out-of-range
  `argument <n>` prints `Error: argument index <n> out of range` and exits `1`.
- **Static negative index rejection:** Negative literal indices on lists,
  strings, and argv are rejected at check time (negative keys on `Map<Int, V>`
  remain allowed).

---

## 3. Arithmetic & Parsing Safety

- **Checked `int64_t` operations** and static + runtime division/modulo-by-zero
  rejection.
- **Math domain/range guards (exit `1`):** non-finite or out-of-range values
  in `int of`, `floor`, `ceil`, `round`, `abs(INT64_MIN)`, invalid `clamp`
  bounds, `sqrt(x < 0)`, `log(x <= 0)`, invalid/non-finite `pow`, non-finite
  `exp`, and non-finite `hypot`.
- **JSON integer bounds:** JSON integer decoding enforces finite 64-bit signed
  integer limits; schema mismatches and malformed input yield `nothing` for
  optional JSON readers.
- **Safe C11 escaping:** string literals and emitted identifiers are properly
  escaped against injection and trigraph hazards.

---

## 4. Filesystem & Symlink Hardening

- **Atomic writes with `O_NOFOLLOW`:** `write file`, `append ... to file`,
  `write ... as json`, `copy file`, `move file`, and `rename file` write via
  temporary files and `rename` with `O_NOFOLLOW`, refusing symlink destinations.
- **Module symlink refusal:** `use` rejects symlink segments in module paths.
- **`meme-tools lock` hardening:** refuses symlinked source files, symlinked
  (including dangling) lockfile targets, and overwrites of existing lockfiles.
  Uses cached module ASTs to avoid double-read TOCTOU.
- **`meme-tui` save hardening:** performs pre-save directory, symlink, and
  writability validation before atomic writes.

---

## 5. Subprocess & Environment Isolation

- **Zero shell interpolation:** `run command <argv>` and
  `run interactive <argv>` execute `argv[0]` directly via `execvp` using a
  `List<String>` argv array. Empty `argv`, empty `argv[0]`, and arguments
  containing interior NUL bytes return `nothing`.
- **`memesh` environment bridge denylist:** when bridging scalar Memelang
  variables to POSIX commands via `/usr/bin/env` and `/bin/sh -c --`, `memesh`
  excludes dynamic-linker variables (`LD_*`, `DYLD_*`), shell startup
  variables, interpreter flags, and `MEME_*`/`MEMESH_*`.
- **Environment validation:** `set environment variable` rejects empty names or
  `'='` with exit `1`.

---

## 6. Terminal & TUI Hardening

- **Control-byte sanitization:** `meme-tui` sanitizes C0/C1/ESC control bytes
  from untrusted files and subprocess output before rendering to prevent
  terminal escape-sequence injection.
- **Bounded escape decoding:** `read key` caps CSI/SS3 sequences at **16 bytes**
  after `ESC` and enforces a **25 ms** follow-up timeout so malformed input
  cannot hang or exhaust memory.
- **Automatic TTY restoration:** `enter raw mode` registers an exit-restore
  hook (`atexit`) so normal exit, `exit with code`, `fail with`, assertions,
  and runtime errors never leave the terminal stuck in raw mode.

---

## 7. Verification & Supply-Chain Security

- **ASan + UBSan gate:** `scripts/run_sanitizers.sh` runs AddressSanitizer and
  UndefinedBehaviorSanitizer over representative corpus programs and tools in
  CI and before every release.
- **Pinned CI actions:** every third-party action in `.github/workflows/` is
  pinned to a full commit SHA.
- **Release integrity:** every release publishes `SHA256SUMS`, a CycloneDX 1.5
  SBOM (`memelang-v<VER>-sbom.cdx.json`), and GitHub SLSA build provenance
  attestations (`actions/attest-build-provenance`).
- **Clean-container verification:** `release.yml` smoke-tests the packaged
  `linux-x86_64` tarball inside a fresh `ubuntu:24.04` container before
  publishing.
- **3-gate Milestone Review:** every release requires independent Code,
  Streamline, and Security reviews prior to tagging (see
  [Contributing](contributing.md)).

# Track 1A / Batch C1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Bring the native C transpiler (`projects/meme-transpiler-c`) and synced Python transpiler (`projects/meme-transpiler`) to full oracle parity on Batch C1 (3 correctness/safety fixes, 10 string/char builtins, 6 numeric conversions & compound assignments), proven by the three-way oracle and reflexive self-compilation.

**Architecture:** Sync `projects/meme-transpiler-c` to `origin/master` (Batch B `3e850d3`+), apply additive-only edits to the vendored frontend (`expr.meme`, `stmt.meme`, `checker.meme`) and C codegen (`cgen.meme`, reusing existing `cgen_prelude.meme` helpers), prove reflexive self-compilation and C oracle parity, then sync the byte-identical frontend and matching Python emitters to `projects/meme-transpiler`.

**Tech Stack:** Memelang (100% `.meme` compiler sources), C11 (`gcc -O2 -lm`), Python reference oracle (`uv run meme compile --provider heuristic`), bash oracle harness.

**Spec:** [2026-11-30-post-v050-roadmap-and-batch-c1-design.md](../specs/2026-11-30-post-v050-roadmap-and-batch-c1-design.md)

## Global Constraints

- All `.meme` source strings must be strictly ASCII (vendored lexer rejects non-ASCII characters such as em-dashes).
- Vendored frontend edits (`expr.meme`, `stmt.meme`, `checker.meme`) are strictly additive — no broad refactoring.
- Scope guard: `abs`, `min`, `max`, `floor`, `ceil`, and `round` are NOT in `src/memelang/ir/schema.py` and are excluded from Batch C1.
- Do NOT add common identifier words (`upper`, `lower`, `number`, `character`, `float`, `integer`, `replace`, `subtract`, `multiply`, `divide`) to `keywords.meme`; disambiguate in `expr.meme`/`stmt.meme` so existing user variables with those names keep compiling.
- Work on submodules lives inside `projects/meme-transpiler-c` and `projects/meme-transpiler`; never commit (leave working trees uncommitted for coordinator verification per `AGENTS.md` Rule 4).
- Run oracle binaries in isolated per-target scratch directories; check `$?` on its own line (never after `&&`).

## Review Focus

- **Lazy fallback evaluation in `integer value of s or else d`**: when `s` parses cleanly, `d` must not execute (pinned in Task 4).
- **`ends with` case-insensitivity vs `starts with` case-sensitivity**: `"Report.JSON" ends with ".json"` evaluates to `true` (trimming trailing whitespace via `_meme_ends_with_ci`), while `"Hello" starts with "hello"` evaluates to `false` (pinned in Task 3).
- **User variable names colliding with builtin words (`upper`, `lower`, `number`, `float`, `integer`)**: `define number: Int as 5`, `define upper: Int as 10`, `print number + upper` must parse as identifier references, not broken prefix builtins (pinned in Task 3).
- **Runtime negative and out-of-bounds list indices**: `xs[idx]` where `idx` evaluates at runtime to `-1` or `length of xs` prints `Error: list index out of range` and exits `1` in C (matching `c_gen.py`), never returning garbage (pinned in Task 2).
- **Truncating integer division in `divide x by e` across C and Python**: `divide x by 2` on `Int` `-7` yields `-3` in both C (`/=`) and Python (`_meme_int_div`), while `Float` `7.0` yields `3.5` (pinned in Task 4 and Task 6).

---

### Task 1: Sync `projects/meme-transpiler-c` to `origin/master` & Verify Baseline

**Files:**
- Inspect/Sync: `projects/meme-transpiler-c/` (git sync + build artifact check)

**Interfaces:**
- Consumes: upstream `origin/master` of `projects/meme-transpiler-c`.
- Produces: an up-to-date `projects/meme-transpiler-c` working tree at `origin/master` (Batch B `3e850d3`+) with baseline `./transpiler_c_bin` passing `./tests/run_oracle_tests.sh`.

- [ ] **Step 1: Fetch and fast-forward `projects/meme-transpiler-c` to `origin/master`**

```bash
git -C projects/meme-transpiler-c fetch origin
git -C projects/meme-transpiler-c merge --ff-only origin/master
```
Expected: fast-forward completes cleanly (exit 0) and `HEAD` advances to `origin/master` (Batch B+).

- [ ] **Step 2: Verify vendored frontend alignment with `projects/meme-transpiler`**

```bash
diff -q projects/meme-transpiler-c/expr.meme projects/meme-transpiler/expr.meme
diff -q projects/meme-transpiler-c/stmt.meme projects/meme-transpiler/stmt.meme
diff -q projects/meme-transpiler-c/checker.meme projects/meme-transpiler/checker.meme
diff -q projects/meme-transpiler-c/keywords.meme projects/meme-transpiler/keywords.meme
```
Expected: all four files match (or check any remaining Batch B delta before editing). Also grep `projects/meme-transpiler-c/cgen.meme` for `"starts with"` / `"ends with"` to confirm whether C emission for those two operators was already added in Batch B or needs adding in Task 3.

- [ ] **Step 3: Build baseline `./transpiler_c_bin` and run existing oracle suite**

```bash
cd projects/meme-transpiler-c
uv run --project /mnt/ssd/projects/meme meme build main.meme -o transpiler_c_bin
./tests/run_oracle_tests.sh
```
Expected: build succeeds and `ALL ORACLE TESTS PASSED.` with `Total failed: 0`.

---

### Task 2: Correctness & Safety Fixes (`cgen.meme`, `checker.meme`)

**Files:**
- Modify: `projects/meme-transpiler-c/cgen.meme` (`transpile_expr` `index` and `contains` branches)
- Modify: `projects/meme-transpiler-c/checker.meme` (`infer_expr` `contains` and `opaque` branches, statement/block & module `opaque` checking)
- Test fixtures (Create):
  - `projects/meme-transpiler-c/tests/fixtures/batch_c1_oob_neg.meme`
  - `projects/meme-transpiler-c/tests/fixtures/batch_c1_oob_hi.meme`
  - `projects/meme-transpiler-c/tests/fixtures/batch_c1_opaque.meme`
  - `projects/meme-transpiler-c/tests/fixtures/batch_c1_list_contains.meme`

**Interfaces:**
- Consumes: synced Task 1 codebase and existing `_meme_list_<mangle>_get` helpers in `cgen.meme`.
- Produces: bounds-checked `_meme_list_<mangle>_get(tgt, idx)` reads, static `TypeError` on `opaque` nodes during `check`, and static `TypeError` on `List<T> contains ...` (matching `src/memelang/analyzer/verifier.py`).

- [ ] **Step 1: Write the 4 failing Batch C1 safety probes**

Create in `projects/meme-transpiler-c/tests/fixtures/`:
- `batch_c1_oob_neg.meme`: `define xs: List<Int> as [10, 20, 30]`, `define idx: Int as 0 - 1`, `print xs[idx]` (tests runtime negative index — Review Focus #4).
- `batch_c1_oob_hi.meme`: `define xs: List<Int> as [10, 20, 30]`, `define idx: Int as length of xs`, `print xs[idx]` (tests runtime out-of-bounds upper index — Review Focus #4).
- `batch_c1_opaque.meme`: `define x: Int as 1` followed by an unrecognized statement line (e.g. `frobnicate x`).
- `batch_c1_list_contains.meme`: `define xs: List<Int> as [1, 2, 3]`, `print xs contains 2`.

- [ ] **Step 2: Run current `./transpiler_c_bin` to confirm all 4 fail expectations**

Run in isolated scratch dirs `/tmp/c1_t2_a` and `/tmp/c1_t2_b`:
- `batch_c1_oob_neg.meme` and `batch_c1_oob_hi.meme` currently return garbage with exit `0` instead of exit `1` (`Error: list index out of range`).
- `./transpiler_c_bin check tests/fixtures/batch_c1_opaque.meme` currently exits `0` (`OK`) instead of `1`.
- `./transpiler_c_bin transpile tests/fixtures/batch_c1_list_contains.meme -o /tmp/c1_t2_b/out.c` currently emits `_meme_list_Int_contains` (fails at `gcc` link stage instead of static checker rejection exit `1`).

- [ ] **Step 3: Fix `cgen.meme` list indexing and remove broken `List` `contains` emission**

In `projects/meme-transpiler-c/cgen.meme`:
- In `transpile_expr` (`ekind == "index"`, `tt starts with "List<"`): emit `_meme_list_<mangle_type(elem_t)>_get(<tgt_res.code>, <idx_res.code>)` instead of `<tgt_res.code>.data[<idx_res.code>]`.
- In `transpile_expr` (`ekind == "binary_op"`, `op == "contains"`): remove the `lt starts with "List<"` branch emitting `_meme_list_<m_el>_contains` so `contains` is emitted only for `Set<T>`, `Map<K, V>`, and `String` (returning an explicit error otherwise).

- [ ] **Step 4: Fix `checker.meme` for `opaque` refusal and `List` `contains` rejection**

In `projects/meme-transpiler-c/checker.meme`:
- In `infer_expr`: change `ekind == "opaque"` to append `TypeError(line=expr.line, message="unrecognized expression: " + expr.value)` instead of returning `ok_infer("unknown")`.
- In statement/block checking and module-level checking: emit `TypeError(line=stmt.line, message="unrecognized statement: " + stmt.value)` whenever `stmt.kind == "opaque"` (and recurse into `stmt.children` if the opaque block has children so inner errors are not masked).
- In `infer_expr` (`op == "contains"`): split `Set<` from `List<`; keep `Set<` element type checking, and for `List<` (or non-String/Set/Map types) append `TypeError(line=expr.line, message="contains requires String, Set, or Map, got " + left_t)`.

- [ ] **Step 5: Rebuild `./transpiler_c_bin` and verify all 4 probes pass**

```bash
cd projects/meme-transpiler-c
uv run --project /mnt/ssd/projects/meme meme build main.meme -o transpiler_c_bin
```
Verify in isolated scratch dirs `/tmp/c1_t2_ref` vs `/tmp/c1_t2_nat`:
- `batch_c1_oob_neg.meme` and `batch_c1_oob_hi.meme`: both reference C and native transpiled C print `Error: list index out of range` and exit `1` (check `$?` on its own line).
- `./transpiler_c_bin check tests/fixtures/batch_c1_opaque.meme`: exits `1` with static error on the opaque line.
- `./transpiler_c_bin check tests/fixtures/batch_c1_list_contains.meme` and `transpile`: both exit `1` with static `TypeError` (never reaching `gcc` link).

---

### Task 3: String & Character Builtins (`expr.meme`, `checker.meme`, `cgen.meme`)

**Files:**
- Modify: `projects/meme-transpiler-c/expr.meme`
- Modify: `projects/meme-transpiler-c/checker.meme`
- Modify: `projects/meme-transpiler-c/cgen.meme`
- Test fixture (Create): `projects/meme-transpiler-c/tests/fixtures/batch_c1_strings.meme`

**Interfaces:**
- Consumes: C helpers in `cgen_prelude.meme` (`_meme_starts_with`, `_meme_ends_with_ci`, `_meme_str_upper`, `_meme_str_lower`, `_meme_str_replace`, `_meme_is_digit`, `_meme_is_upper`, `_meme_is_lower`, `_meme_number_of`, `_meme_character_of`).
- Produces:
  - AST nodes in `expr.meme`: `builtin("upper")`, `builtin("lower")`, `builtin("number_of")`, `builtin("character_of")` (unary `child`), `builtin("replace")` (`children = [target, old, new]`), and infix `binary_op("starts with")` / `binary_op("ends with")`.
  - Static type checking in `checker.meme` and C emission in `cgen.meme` for all 10 string/char builtins.

- [ ] **Step 1: Write failing oracle probe `batch_c1_strings.meme`**

Include in `projects/meme-transpiler-c/tests/fixtures/batch_c1_strings.meme`:
- `starts with` / `ends with` including Review Focus #2: `"Hello" starts with "hello"` (`false`), `"Hello" starts with "He"` (`true`), `"Report.JSON" ends with ".json"` (`true`), `"Report.JSON " ends with ".json"` (`true`), `"Report.JSON" ends with ".txt"` (`false`).
- `upper "abc123"`, `lower "AbC123"`, `upper of "hi"`, `lower of "HI"`.
- `replace "foo" with "bar" in "foo baz foo"` and `replace "foo" in "foo baz foo" with "qux"`.
- `is digit "7"`, `is digit "a"`, `is digit "12"`, `is upper "Z"`, `is upper "z"`, `is lower "m"`, `is lower "M"`.
- `number of "A"`, `number of "a"`, `character of 65`, `character of 97`.
- Identifier collision guard (Review Focus #3): `define number: Int as 5`, `define upper: Int as 10`, `define lower: Int as 2`, `print number + upper + lower`.

- [ ] **Step 2: Run against current `./transpiler_c_bin` to confirm failure**

Run `./transpiler_c_bin check tests/fixtures/batch_c1_strings.meme` and verify exit `1` (unsupported/opaque constructs).

- [ ] **Step 3: Add string/char parsing rules in `expr.meme`**

In `projects/meme-transpiler-c/expr.meme`:
- In the unary prefix loop (matching `trim` and `is ...` patterns):
  - `upper` / `uppercase` (and optional `of`) -> `builtin("upper")` **only** when not shadowed and when the next token can start an operand (not end-of-expr, not punctuation `)`/`]`/`,`, not a binary operator like `+`/`-`/`==`/`and`/`or`, not `to`/`as`/`from`/`in`/`with`).
  - `lower` / `lowercase` (and optional `of`) -> `builtin("lower")` with the same operand-start guard.
  - `number` followed by `of` or `from` -> `builtin("number_of")`.
  - `character` or `char` followed by `of` or `from` -> `builtin("character_of")`.
- In the primary parser (matching `split` / `join` boundary scanning):
  - `replace <old> with <new> in <target>` and `replace <old> in <target> with <new>` -> `make_block("builtin", "replace", tok.line, [tgt_node, old_node, new_node])` (respecting paren depth and relational/logical boundaries when scanning the trailing operand).
- Verify `starts with` / `ends with` are already in the binary operator table and handled in `split`/`slice`/`join` scan boundaries; add `starts with` / `ends with` checks to any new `replace` boundary scan too.

- [ ] **Step 4: Add static type checking in `checker.meme` and C emission in `cgen.meme`**

- In `checker.meme` (`infer_expr` `ekind == "builtin"`):
  - `upper` / `lower`: require `String` operand, return `"String"`.
  - `replace`: require 3 `String` children (`target`, `old`, `new`), return `"String"`.
  - `number_of`: require `String` operand, return `"Int"`.
  - `character_of`: require `Int` operand, return `"String"`.
  - Confirm `is_digit`, `is_upper`, `is_lower` (require `String`, return `"Bool"`) and `starts with` / `ends with` (require `String`, return `"Bool"`) are present and accurate.
- In `cgen.meme`:
  - In `transpile_expr` (`ekind == "binary_op"`): emit `_meme_starts_with(l, r)` for `op == "starts with"` and `_meme_ends_with_ci(l, r)` for `op == "ends with"` returning `"Bool"` (if not already present post-sync).
  - In `transpile_expr` (`ekind == "builtin"`): emit `_meme_str_upper(t)`, `_meme_str_lower(t)`, `_meme_str_replace(t, old, new)`, `_meme_number_of(t)`, `_meme_character_of(n)`.
  - Confirm `is_digit` / `is_upper` / `is_lower` already emit `_meme_is_digit` / `_meme_is_upper` / `_meme_is_lower`.

- [ ] **Step 5: Rebuild `./transpiler_c_bin` and verify C oracle parity on `batch_c1_strings.meme`**

Rebuild `./transpiler_c_bin`, compile `batch_c1_strings.meme` with both `uv run --project /mnt/ssd/projects/meme meme compile --provider heuristic --target c` and `./transpiler_c_bin transpile`, run both binaries in separate scratch dirs, and verify `diff -u` on stdout is empty and exit codes are both `0`.

---

### Task 4: Numeric Conversions & Compound Assignment (`expr.meme`, `stmt.meme`, `checker.meme`, `cgen.meme`)

**Files:**
- Modify: `projects/meme-transpiler-c/expr.meme`
- Modify: `projects/meme-transpiler-c/stmt.meme`
- Modify: `projects/meme-transpiler-c/checker.meme`
- Modify: `projects/meme-transpiler-c/cgen.meme`
- Test fixtures (Create):
  - `projects/meme-transpiler-c/tests/fixtures/batch_c1_numbers.meme`
  - `projects/meme-transpiler-c/tests/fixtures/batch_c1_parse_int_err.meme`

**Interfaces:**
- Consumes: `_meme_parse_int` and `_meme_try_parse_int` in `cgen_prelude.meme`.
- Produces:
  - AST expression nodes `builtin("parse_int")` and `builtin("float_of")` (unary `child`).
  - AST statement nodes `kind = "subtract"`, `kind = "multiply"`, `kind = "divide"` with `value = target_name` and `child = optional rhs_expr` (mirroring `add` in `stmt.meme`).
  - Type checking and C emission for `integer value of`, `integer value of ... or else ...`, `float of`, `subtract`, `multiply`, `divide`.

- [ ] **Step 1: Write failing numeric & compound-assignment probes**

Create in `projects/meme-transpiler-c/tests/fixtures/`:
- `batch_c1_numbers.meme`:
  - Helper `function boom() -> Int:` that prints `"BOOM"` and returns `-999`.
  - `integer value of " 42 "`, `integer value of "-17"`, `integer of "7"`.
  - Lazy fallback (Review Focus #1): `integer value of "42" or else boom()` (must NOT print `BOOM`, yields `42`), plus `integer value of "nope" or else 99` (yields `99`).
  - `float of 125` formatted with `format (float of 125) / 100.0 with 2 decimals` (`1.25`).
  - `subtract`, `multiply`, `divide` on `Int` (including negative `Int` `-7`: `divide neg by 2` -> `-3`, Review Focus #5) and on `Float` (`divide flt by 2.0` -> `3.5`).
  - Identifier collision guard: `define integer: Int as 3`, `define float: Float as 1.5`, `print integer`, `print float`.
- `batch_c1_parse_int_err.meme`:
  - `define bad: Int as integer value of "not_a_number"`, `print bad` (must fail exit `1`).

- [ ] **Step 2: Run against current `./transpiler_c_bin` to confirm failure**

Confirm `batch_c1_numbers.meme` fails `check`/`transpile` with exit `1`.

- [ ] **Step 3: Add `parse_int` and `float_of` parsing in `expr.meme` and compound statements in `stmt.meme`**

- In `expr.meme` (unary prefix loop):
  - `integer value of` (3 tokens) or `integer of` (2 tokens) -> `builtin("parse_int")`. Because unary binds tighter than infix `or else` (precedence 3), `integer value of s or else d` parses cleanly as `binary_op("or else", [builtin("parse_int", child=s), d])` without special precedence hacks.
  - `float` followed by `of` or `from` -> `builtin("float_of")`.
- In `stmt.meme` (matching `# 15. add ...` before opaque fallback):
  - `subtract <expr> from <ident>` -> `make_node("subtract", target_name, stmt_line, optional rhs_expr, empty_nodes)`.
  - `multiply <ident> by <expr>` -> `make_node("multiply", target_name, stmt_line, optional rhs_expr, empty_nodes)`.
  - `divide <ident> by <expr>` -> `make_node("divide", target_name, stmt_line, optional rhs_expr, empty_nodes)`.

- [ ] **Step 4: Add type checking in `checker.meme` and C emission in `cgen.meme`**

- In `checker.meme`:
  - `infer_expr` (`ekind == "builtin"`): `parse_int` requires `String` operand and returns `"Int"`; `float_of` requires `Int` operand and returns `"Float"`.
  - `infer_expr` (`ekind == "binary_op"`, `op == "or else"`): when `expr.children[0].kind == "builtin"` and `expr.children[0].value == "parse_int"`, check `left_t` is `"Int"` (returned by `parse_int`), `right_t` is `"Int"` (or compatible), and return `"Int"` (do NOT raise `or else requires Optional operand`!).
  - Statement checker: handle `skind == "subtract" or skind == "multiply" or skind == "divide"` — verify target exists in `symbols` with `Int` or `Float`, infer RHS type, require `types_compatible(tgt_t, rhs_t)` (allowing `Int` RHS for `Float` target), and verify no errors.
- In `cgen.meme`:
  - `transpile_expr` (`ekind == "builtin"`): `parse_int` -> `_meme_parse_int(<t>)` (`"Int"`); `float_of` -> `((double)(<t>))` (`"Float"`).
  - `transpile_expr` (`ekind == "binary_op"`, `op == "or else"`): when `expr.children[0].kind == "builtin"` and `expr.children[0].value == "parse_int"` and `expr.children[0].child is not nothing`, transpile the inner `parse_int` child `s_res` and emit `"__extension__ ({ int64_t _val; _meme_try_parse_int(" + s_res.code + ", &_val) ? _val : (" + r_res.code + "); })"` with `inferred_type="Int"`.
  - `transpile_stmt`: handle `skind == "subtract"` (`-=`), `"multiply"` (`*=`), `"divide"` (`/=`) emitting `pad + c_ident(stmt.value) + " " + op_sym + "= " + val_res.code + ";"`.

- [ ] **Step 5: Rebuild `./transpiler_c_bin` and verify C oracle parity on `batch_c1_numbers.meme` and `batch_c1_parse_int_err.meme`**

Compile both probes with reference `meme compile --provider heuristic --target c` and `./transpiler_c_bin transpile`, run each in separate scratch dirs, check exit codes on their own lines (`0` for `batch_c1_numbers.meme`, `1` for `batch_c1_parse_int_err.meme`), and verify `diff -u` on stdout is empty for both.

---

### Task 5: Reflexive Self-Hosting Proof & C Oracle Regression Suite (`projects/meme-transpiler-c`)

**Files:**
- Modify: `projects/meme-transpiler-c/tests/run_oracle_tests.sh`

**Interfaces:**
- Consumes: completed Tasks 2–4 in `projects/meme-transpiler-c`.
- Produces: stage-2 self-hosted `transpiler_c_bin` with 0-diff reflexive C output and passing oracle harness covering all Batch C1 happy and error paths.

- [ ] **Step 1: Extend `tests/run_oracle_tests.sh` with Batch C1 oracle & negative checks**

Add to `projects/meme-transpiler-c/tests/run_oracle_tests.sh`:
- Oracle parity cases (`run_oracle_case`): `batch_c1_strings.meme`, `batch_c1_numbers.meme`, `batch_c1_oob_neg.meme`, `batch_c1_oob_hi.meme`, `batch_c1_parse_int_err.meme`.
- Negative static-check cases (assert `./transpiler_c_bin check` exits `1` without invoking `gcc`): `batch_c1_opaque.meme`, `batch_c1_list_contains.meme`.

- [ ] **Step 2: Run the two-stage reflexive self-compilation proof**

```bash
cd projects/meme-transpiler-c
rm -rf /tmp/c1_s1 /tmp/c1_s2 && mkdir -p /tmp/c1_s1 /tmp/c1_s2
./transpiler_c_bin transpile main.meme -o /tmp/c1_s1/main.c
gcc -O2 /tmp/c1_s1/*.c -lm -o /tmp/c1_s2/stage2_bin
/tmp/c1_s2/stage2_bin transpile main.meme -o /tmp/c1_s2/main.c
diff -ru -x stage2_bin /tmp/c1_s1 /tmp/c1_s2
```
Expected: `diff -ru` exits `0` with zero differences across all generated `.c` modules; copy `/tmp/c1_s2/stage2_bin` to `./transpiler_c_bin` (or verify both match).

- [ ] **Step 3: Run full C oracle suite and Memelang unit tests**

```bash
cd projects/meme-transpiler-c
./tests/run_oracle_tests.sh
uv run --project /mnt/ssd/projects/meme meme test --target python
```
Expected: `ALL ORACLE TESTS PASSED.` (`Total failed: 0`) and `meme test --target python` green.

---

### Task 6: Sync Vendored Frontend & Python Emitters to `projects/meme-transpiler` + Umbrella Verification

**Files:**
- Modify: `projects/meme-transpiler/expr.meme` (byte-identical copy from `projects/meme-transpiler-c`)
- Modify: `projects/meme-transpiler/stmt.meme` (byte-identical copy from `projects/meme-transpiler-c`)
- Modify: `projects/meme-transpiler/checker.meme` (byte-identical copy from `projects/meme-transpiler-c`)
- Modify: `projects/meme-transpiler/transpile.meme` (Python runtime helper + `transpile_expr`/`transpile_stmt` Batch C1 cases)

**Interfaces:**
- Consumes: verified `expr.meme`, `stmt.meme`, `checker.meme` from Task 5.
- Produces: byte-identical vendored frontend across both transpilers and Python-target parity on Batch C1, with clean uncommitted state and green umbrella `pytest`.

- [ ] **Step 1: Sync vendored frontend modules from `projects/meme-transpiler-c` to `projects/meme-transpiler`**

```bash
cp projects/meme-transpiler-c/expr.meme projects/meme-transpiler/expr.meme
cp projects/meme-transpiler-c/stmt.meme projects/meme-transpiler/stmt.meme
cp projects/meme-transpiler-c/checker.meme projects/meme-transpiler/checker.meme
```
Verify `diff -q` returns 0 for all three files.

- [ ] **Step 2: Add Batch C1 Python emitters and runtime helper to `projects/meme-transpiler/transpile.meme`**

In `projects/meme-transpiler/transpile.meme`:
- Add `_meme_parse_int_or_else(s: str, dflt_fn) -> int` in the generated Python runtime helpers (`try: return _meme_parse_int(s)` / `except SystemExit: return dflt_fn()` — note `_meme_parse_int` raises `SystemExit` on bad input in Python, matching `src/memelang/codegen/python_gen.py`!). Check `src/memelang/codegen/python_gen.py` for `_meme_parse_int_or_else` to match its exact implementation.
- In `transpile_expr` (`ekind == "builtin"`): add `upper` (`t + ".upper()"`), `lower` (`t + ".lower()"`), `replace` (`t + ".replace(" + old + ", " + new + ")"`), `number_of` (`"_meme_number_of(" + t + ")"`), `character_of` (`"_meme_character_of(" + n + ")"`), `parse_int` (`"_meme_parse_int(" + t + ")"`), `float_of` (`"_meme_builtins.float(" + t + ")"`).
- In `transpile_expr` (`ekind == "binary_op"`, `op == "or else"`): when `expr.children[0].kind == "builtin"` and `expr.children[0].value == "parse_int"`, emit `"_meme_parse_int_or_else(" + s_res.code + ", lambda: " + r_res.code + ")"` with `inferred_type="Int"`.
- In `transpile_expr` (`ekind == "binary_op"`, `op == "contains"`): reject `List<` (keep `String`, `Set<`, `Map<` only, matching `checker.meme`).
- In `transpile_stmt`: handle `skind == "subtract"`, `"multiply"`, `"divide"` — for `"divide"` when target symbol type is `"Int"`, emit `tgt + " = _meme_int_div(" + tgt + ", " + val + ")"` (Review Focus #5); otherwise emit `tgt + " = (" + tgt + " " + op + " " + val + ")"`.

- [ ] **Step 3: Build `projects/meme-transpiler` and run Python oracle parity + `meme test`**

```bash
cd projects/meme-transpiler
uv run --project /mnt/ssd/projects/meme meme build main.meme -o transpiler_bin
uv run --project /mnt/ssd/projects/meme meme test --target python
```
Run Python oracle parity (`meme compile --provider heuristic --target python` vs `./transpiler_bin transpile`) in isolated scratch dirs `/tmp/py_c1_ref` and `/tmp/py_c1_nat` on:
- `../meme-transpiler-c/tests/fixtures/batch_c1_strings.meme` (0-diff stdout, exit 0)
- `../meme-transpiler-c/tests/fixtures/batch_c1_numbers.meme` (0-diff stdout, exit 0)
- `../meme-transpiler-c/tests/fixtures/batch_c1_parse_int_err.meme` (exit code match: 1)
- `./transpiler_bin check` on `batch_c1_opaque.meme` and `batch_c1_list_contains.meme` (both exit 1)

- [ ] **Step 4: Run umbrella test suite and verify clean git status (no commits)**

From `/mnt/ssd/projects/meme`:
```bash
uv run pytest -q
git status --short
git -C projects/meme-transpiler-c status --short
git -C projects/meme-transpiler status --short
```
Expected: `uv run pytest -q` passes 100%; `git status --short` shows only intended modified/fixture files (remove any temporary test binaries like `transpiler_c_bin` / `transpiler_bin` only if untracked and not gitignored — check `.gitignore` first); zero commits made by the agent.

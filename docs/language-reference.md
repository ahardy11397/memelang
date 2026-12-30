# Language Reference

This document is the authoritative specification for **Canonical Structured
English** as compiled by the native self-hosted Memelang compiler.

---

## 1. Program Structure & Lexical Rules

- **Top-level execution:** Executable statements live at top level. Defining
  `function main()` is statically rejected (`Error: do not define main()`).
- **Indentation & colons:** Block headers (`function`, `record`, `if`,
  `else if`, `else`, `match`, `when`, `otherwise`, `for`, `while`) end with
  `:`. Consistent indentation delimits blocks.
- **Comments:** `#` begins a comment to end of line (full-line or inline
  trailing outside string literals).
- **One statement per line.**
- **Identifiers:** ASCII letters, digits, and underscores (cannot start with a
  digit). Contextual words such as `enter`, `sleep`, `math`, `pi`, `abs`,
  `min`, `max`, `round`, `floor`, `ceil`, `exp`, `log`, `terminal`, and `size`
  remain valid variable/parameter names. However, defining a user `function`
  with one of the 16 math builtin names is rejected statically, and naming a
  function after a statement keyword (`add`, `remove`, `print`, …) is rejected
  as an opaque construct.
- **Literals:**
  - `Int`: signed 64-bit decimal literals (e.g. `0`, `42`, `-7`).
  - `Float`: IEEE-754 double literals (e.g. `3.14`, `-0.5`).
  - `Bool`: `true`, `false`.
  - `String`: double-quoted UTF-8 strings with escapes (`\n`, `\r`, `\t`,
    `\\`, `\"`, `\xHH`).
  - `List<T>`: `[1, 2, 3]`, nested `[[1, 2], [3, 4]]`.
  - `Set<T>`: `{5, 1, 5}` (empty `{}` is rejected statically).
  - `Map<K, V>`: `{"a": 1, "b": 2}` (empty `{}` is rejected statically).

---

## 2. Type System

| Type | Representation | Notes |
|---|---|---|
| `Int` | 64-bit signed integer (`int64_t`) | Checked arithmetic in runtime helpers |
| `Float` | IEEE-754 binary64 (`double`) | Deterministic formatting via `format ... with N decimals` |
| `Bool` | Boolean | `true` / `false` |
| `String` | UTF-8 byte sequence | NUL-terminated in C11 backend |
| `Bytes` | Refcounted CoW raw byte buffer | NUL-safe; supports `==`/`!=` (no ordering, `Map` key, `Set`, `match`, or JSON) |
| `FloatBuffer` | Refcounted CoW contiguous `f64` buffer | IEEE 754 `==`/`!=` (no ordering, `Map` key, `Set`, `match`, or JSON) |
| `Void` | No value | Allowed only as a function return type |
| `List<T>` | Refcounted CoW dynamic array | Supports nested `List<List<T>>` |
| `Set<T>` | Ordered unique element set | Element type: `Int`, `Float`, `Bool`, `String`, or `record` |
| `Map<K, V>` | Ordered key-value map | Deterministic sorted key iteration |
| `Optional<T>` | Tagged present/absent value | Error channel; cannot nest `Optional<Optional<T>>` or `Optional<Void>` |
| `record Name` | User-defined product type | Supports collections and recursive `Optional<Record>` |
| `ProcessResult` | Built-in record | `{ exit_code: Int, stdout: String, stderr: String }` |
| `TerminalSize` | Built-in record | `{ rows: Int, cols: Int }` |
| `FileStat` | Built-in record | `{ size: Int, mtime: Int, ctime: Int, is_file: Bool, is_dir: Bool, is_symlink: Bool }` |

Redefining built-in records `ProcessResult`, `TerminalSize`, or `FileStat` is
rejected statically (`cannot redefine built-in record <Name>`).

### Type Inference & Strictness

- Untyped `define x as <expr>` infers from literals, expressions, and declared
  function return types.
- Explicit annotations are **required** for:
  - Empty collections (`empty List<T>`, `empty Set<T>`, `empty set of <T>`, `empty Map<K, V>`)
  - Bare `nothing` (`define x: Optional<Int> as nothing`)
  - Stdin reads (`read <Int|Float|Bool|String> with prompt "..."`)
  - All `function` parameters and return types
- **No implicit numeric widening:** `Int` is not silently promoted to `Float`
  at function call boundaries or record field initializers. Convert explicitly
  with `float of <Int>` or `int of <Float>`.

---

## 3. Operators & Semantics

| Category | Operators | Rules |
|---|---|---|
| Arithmetic | `+`, `-`, `*`, `/`, `//`, `%`, unary `-` | `+` also concatenates `String`. On `Int`, `/` and `//` both perform truncating integer division (`7 // 2 == 3`, `-7 // 2 == -3`). `//` rejects `Float` operands statically. `%` is Euclidean modulo. Literal division/modulo by `0` is rejected statically. |
| Comparisons | `==`, `!=`, `<`, `<=`, `>`, `>=`, `is within` | Yield `Bool` (`is within` performs symlink-safe canonical path containment) |
| Logical | `and`, `or`, `not` | Short-circuiting boolean operators |

---

## 4. Statements & Control Flow

- **Bindings:** `define x as <expr>` / `define x: T as <expr>`.
- **Assignment:** `set x to <expr>` (never `set x as`).
- **Compound assignment:** `add <expr> to x`, `subtract <expr> from x`,
  `multiply x by <expr>`, `divide x by <expr>`. When `x` is `List<T>`,
  `add <expr> to x` appends.
- **Conditionals:** `if <Bool>:` / `else if <Bool>:` / `else:`.
- **Match:** `match <expr>:` with `when <literal>:` arms and optional
  `otherwise:`. Target must be scalar (`Int`, `String`, or `Bool`). Case labels
  must be unique literals of the matching type. No fallthrough.
- **Counted loop:** `for i from <start> to <end>:` — **inclusive on both ends**.
- **For-each loop:** `for each x in <col-expr>:`,
  `for each index i item x in <col-expr>:`, or `for each i, x in <col-expr>:`.
  Always two-word `for each`.
- **While loop:** `while <Bool>:`.
- **Loop control:** `break` and `continue` are statically rejected outside a
  loop. A `function` definition establishes a scope boundary — `break` and
  `continue` inside a function must be enclosed by a loop inside that function.
- **Call statement:** `call fn(args...)` invokes a function for side effects
  and discards any return value.
- **Return & diverging exits:**
  - `return <expr>` must match the enclosing function's declared return type.
  - `fail with <String>` prints to stdout and exits with status `1`.
  - `exit with code <Int>` exits with `code & 0xFF` (`-1` → `255`, `256` → `0`).
  - Both `fail with` and `exit with code` count as diverging paths in the
    static verifier.
- **Assertions:** `assert <Bool>` writes
  `ASSERT FAILED line <lineno>: <expr>` to stderr and exits `1` on failure.

---

## 5. Collections Semantics

- **Copy-on-write value semantics:** Lists behave as values; assigning a list
  copies logically without mutating the original when modified.
- **0-based indexing & bounds checking:** Out-of-range reads or writes print
  `Error: list index out of range` and exit `1`.
- **Negative literal index rejection:** Negative literal indices are rejected
  statically for lists (`xs[-1]`, `set xs[-1] to 0`, `remove item -1 from xs`),
  strings (`slice s from -1 to 2`, `char at -1 of s`), and argv (`argument -1`).
  Negative keys on `Map<Int, V>` remain allowed.
- **Set literals:** `{5, 1, 5}` infers `Set<Int>`. Duplicate elements are
  ignored. Empty `{}` is statically rejected — use `empty Set<T>` or
  `empty Map<K, V>`.
- **Deterministic sorted iteration:** `Set<T>` and `Map<K, V>` always iterate
  in sorted order (numeric for numbers, lexicographic byte order for strings,
  field order for records).
- **2D Lists (`List<List<T>>`):** Nested literals, jagged rows, `empty List<List<T>>`,
  and reads `grid[i][j]` are fully native. Direct nested indexed assignment
  (`set grid[i][j] to v`) is not yet supported natively — extract the row into
  a variable, mutate `row[j]`, and write back `set grid[i] to row`:

<!-- meme:skip-native reason="nested 2D indexed assignment (set grid[1][0] to 9)" -->
```meme
define grid: List<List<Int>> as [[1, 2], [3, 4]]
print grid[0][1]
set grid[1][0] to 9
print grid[1][0]
```

Native row-reassignment workaround:

```meme
define grid: List<List<Int>> as [[1, 2], [3, 4]]
define row: List<Int> as grid[1]
set row[0] to 9
set grid[1] to row
print grid[0][1], grid[1][0]
```

---

## 6. `Optional<T>` Rules

Memelang uses `Optional<T>` (not `Result<T, E>`) as its single null-safety and
error channel:

- `Optional<T>` and `T` are incompatible types — unwrap explicitly with
  `value of x` or `value of x or else <default>`.
- `Optional<Optional<T>>` and `Optional<Void>` are rejected statically.
- Untyped `define x as nothing` is rejected statically.
- `return nothing` is valid only in functions returning `-> Optional<T>`.
- `value of x or else <default>` is **lazy**: `<default>` executes only when
  `x` is `nothing`.
- Strict `value of x` prints `Unwrap failed: Optional value is nothing` and
  exits `1` when `x` is absent.

```meme
define present: Optional<Int> as optional 42
define absent: Optional<Int> as nothing
print value of present, value of absent or else 99
```

---

## 7. Module System (`use`)

- `use <module>` must be a top-level statement using a bare path (no quotes,
  no `.meme` extension).
- Relative resolution is anchored to the directory containing the importing
  file. Multi-segment relative paths and hyphenated non-final directory
  segments (e.g. `use ../common-lib/helpers`) are supported; the final segment
  must be a valid identifier.
- **Symlink refusal:** Symlink segments in module paths are rejected.
- **Module-only declarations:** Imported files may contain only `function`,
  `record`, and `use` statements — no top-level executable code.
- **Flat namespace & hard collisions:** Duplicate symbols across imports halt
  with an error (no silent shadowing).
- **Non-transitive exports:** If `B` imports `A`, file `C` importing `B` does
  not gain `A`'s symbols directly (`C` must `use A` itself), though functions
  inside `B` may still call `A`.
- **Cycle detection:** Circular imports halt at compile time with the cycle
  path.

---

## 8. Functions, Recursion & Forward References

- Verification resolves all top-level function signatures before checking
  bodies, and the C11 backend emits forward declarations automatically.
- Forward calls and mutual recursion require no pre-declarations.
- A function has one static return type; diverging branches use `fail with` or
  `exit with code`.

---

## 9. Writing Unambiguous English

The native compiler refuses to guess on unparseable or ambiguous input:

1. **Name the target of mutations:** `sort xs ascending`, not bare `sort`.
2. **One statement per line:** keep each statement focused and clear.
3. **Prefer canonical verbs:** `define`, `set ... to`, `add ... to`, `remove`,
   `sort`, `filter`, `match`, `for each`.
4. **Keep identifier names consistent** and avoid naming functions after
   statement keywords or math builtins.
5. **Match types explicitly** at call sites (`float of` / `int of`).

---

## Quick Rules Card

| I want to... | Write |
|---|---|
| Import module | `use <module>` / `use ../dir-name/helpers` |
| Declare variable | `define x as <expr>` / `define x: <Type> as <expr>` |
| Reassign variable | `set x to <expr>` |
| Compound assignment | `add <expr> to x` / `subtract <expr> from x` / `multiply x by <expr>` / `divide x by <expr>` |
| Empty collections | `empty List<T>` / `empty Set<T>` / `empty set of <T>` / `empty Map<K, V>` |
| Literals | `[1, 2]` / `{5, 1}` / `{"a": 1}` |
| Print stdout / stderr | `print a, b` / `print error "msg"` |
| Print without newline | `print without newline a, b` |
| Read stdin | `read <Int\|Float\|Bool\|String> with prompt "..."` / `read line or else <default\|nothing>` |
| Branch / Match | `if <c>:` / `else if <c>:` / `else:` / `match <e>:` / `when <lit>:` / `otherwise:` |
| Loops | `for i from 1 to N:` / `for each x in col:` / `for each index i item x in col:` / `while <c>:` |
| Loop control | `break` / `continue` |
| Integer division | `a // b` (rejects `Float` statically) or `a / b` on `Int` |
| Lists | `add x to xs` / `append x to xs` / `xs[i]` / `set xs[i] to v` / `remove item i from xs` / `remove last item from xs` / `length of xs` |
| Sort / Filter | `sort xs ascending` / `sort xs descending` / `filter xs where item >= 0` |
| Sets | `add x to set s` / `remove x from set s` / `s contains x` / `length of s` |
| Maps | `m["k"]` / `m["k"] default v` / `m has key "k"` / `set m["k"] to v` |
| Strings | `length of string s` / `char at i of s` / `slice s from a to b` / `split s by sep` / `join xs with sep` / `index of sub in s` / `s contains sub` / `s starts with p` / `s ends with suf` / `upper s` / `lower s` / `trim s` / `replace old with new in s` |
| String/Char conversions | `text of n` / `integer value of s` (+ `or else`) / `number of s` / `character of n` / `is letter` / `is digit` / `is upper` / `is lower` |
| Functions | `function f(a: Int) -> Int:` / `call f(1)` |
| Records | `record R:` / `R(field=val)` / `r.field` / `set r.field to v` |
| Optionals | `nothing` / `optional v` / `x is nothing` / `x is not nothing` / `value of x` / `value of x or else d` |
| Math & hashing | `float of n` / `int of f` / `math pi` / `abs` / `min` / `max` / `clamp` / `floor` / `ceil` / `round` / `sqrt` / `exp` / `log` / `tanh` / `sin` / `cos` / `pow` / `atan2` / `hypot` / `format f with N decimals` / `sha256 of s` |
| Random & CSPRNG | `seed random with n` / `random float` / `random float between lo and hi` / `random integer between lo and hi` / `secure random hex n` / `secure random integer between lo and hi` / `random uuid` |
| Bytes & binary I/O | `empty Bytes` / `bytes of size n` / `bytes from string s` / `bytes from list xs` / `string from bytes b` / `hex of bytes b` / `length of bytes b` / `b[i]` / `set b[i] to v` / `slice bytes b from a to b` / `sha256 of b` / `sha256 of file p` / `read bytes from file p` / `read n bytes from file p at off` / `write bytes b to file p` / `base64 encode b` / `base64 decode s` |
| FloatBuffer | `empty FloatBuffer` / `float buffer of size n` / `float buffer from list xs` / `list from float buffer fb` / `bytes from float buffer fb` / `float buffer from bytes b` / `length of float buffer fb` / `fb[i]` / `set fb[i] to v` / `fill float buffer fb with v` / `slice float buffer fb from a to b` / `dot product of a and b` / `sum of float buffer fb` |
| File I/O | `file exists p` / `write file p with s` / `append s to file p` / `read string from file p` (+ `or else`) / `read lines from file p` (+ `or else`) |
| File metadata & clock | `file stat p` (`FileStat`) / `realpath of p` / `p is within root` / `monotonic ms` (`monotonic milliseconds`) |
| File management | `copy file a to b` / `move file a to b` / `rename file a to b` / `delete file p` / `create directory p` / `list files in p` |
| JSON | `write x as json to file p` / `read json record T from file p or else nothing` / `read json records T from file p or else nothing` / `read json file p as List<T>` |
| CLI, Clock & Env | `argument count` / `argument n` / `current epoch seconds` / `environment variable k` / `set environment variable k to v` |
| Subprocess & cwd | `run command argv` / `run interactive argv` / `current directory` / `change directory p` / `try change directory p` |
| Terminal & timing | `enter raw mode` / `exit raw mode` / `is terminal` / `terminal size` / `read key` / `read key within ms milliseconds` / `sleep ms milliseconds` |
| Assert / Fail / Exit | `assert cond` / `fail with "msg"` / `exit with code n` |
| Comment | `# ignored` |

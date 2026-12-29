# Standard Library Reference

All builtins documented here are built directly into the native Memelang
compiler with zero external dependencies beyond libc and `libm`.

---

## 1. Strings & Characters

```meme
define s: String as "  Hello World  "
define cleaned: String as trim s
define parts: List<String> as split cleaned by " "
define joined: String as join parts with "|"

print length of string cleaned
print char at 0 of cleaned
print slice cleaned from 0 to 5
print index of "World" in cleaned
print cleaned contains "World"
print cleaned starts with "Hello"
print cleaned ends with "world"        # case-insensitive
print upper cleaned, lower cleaned
print replace "World" with "Memelang" in cleaned
print joined
```

### Semantics & Edge Cases

- **0-based byte indexing:** `length of string`, `char at`, `slice ... from ... to ...`,
  and `index of` operate on 0-based byte positions.
- **Bounds check:** `char at` out of range prints
  `Error: string index <index> out of range` and exits `1`.
- **Case sensitivity:** `contains` and `starts with` are case-sensitive;
  `ends with` is case-insensitive (convenient for file-extension checks).
- **`replace <old> with <new> in <target>`:** replaces all non-overlapping
  occurrences; empty `<old>` returns `<target>` unchanged.
- **`trim`:** strips leading and trailing ASCII whitespace (`' '`, `'\t'`,
  `'\n'`, `'\r'`, `'\v'`, `'\f'`).
- **`split <target> by <sep>`:** empty literal separators are rejected
  statically; dynamic empty separators print `Error: empty separator in split`
  and exit `1`.
- **`join <items> with <sep>`:** joins `List<String>` with `<sep>`.
- **`index of <sub> in <target>`:** returns 0-based first match index, or `-1`.

### Conversions & ASCII Character Predicates

```meme
define n: Int as integer value of "42"
define safe_n: Int as integer value of "oops" or else -1
define txt: String as text of n
define code: Int as number of "A"
define ch: String as character of 65

print n, safe_n, txt, code, ch
print is letter "Z", is digit "7", is upper "A", is lower "z"
```

- `integer value of <s>` trims ASCII whitespace and parses signed 64-bit
  decimal; invalid text exits `1` with `Error parsing integer: <original>`.
  Adding `or else <default>` evaluates `<default>` lazily on failure.
- `is letter`, `is digit`, `is upper`, `is lower` use ASCII-only byte
  semantics and return `false` for strings whose length is not `1`.

---

## 2. Collections

```meme
define xs: List<Int> as [3, 1, 2]
add 4 to xs
append 5 to xs
remove last item from xs
remove item 0 from xs
sort xs ascending
filter xs where item >= 2
print "len:", length of xs, "first:", xs[0]

define s: Set<String> as {"banana", "apple", "apple"}
add "cherry" to set s
remove "banana" from set s
print "set:", length of s, s contains "apple"

define m: Map<String, Int> as {"a": 1, "b": 2}
set m["c"] to 3
print "map:", m has key "a", m["missing"] default 0
```

- `sort <list> ascending` / `descending` and `filter <list> where ...` mutate
  in place. To keep the original, assign a copy first (`define ys: List<Int> as xs`).
- `remove <value> from set <set>` is a no-op if absent.
- `Set<T>` and `Map<K, V>` always iterate in deterministic sorted order.

---

## 3. Math & Hashing

All 18 math builtins (Wave S3A) plus `float of`, `format`, and `sha256 of` are
native:

```meme
define pi_val: Float as math pi
define f_from_i: Float as float of 42
define i_from_f: Int as int of 3.9
define clamped: Int as clamp(25, 0, 10)
define rounded: Int as round(2.5)          # half away from zero -> 3
define root: Float as sqrt(2.0)
define hyp: Float as hypot(3.0, 4.0)
define digest: String as sha256 of "hello"

print format pi_val with 4 decimals
print f_from_i, i_from_f, clamped, rounded
print format root with 4 decimals, format hyp with 1 decimals
print abs(-7), min(3, 9), max(3, 9), floor(3.9), ceil(3.1)
print format sin(0.0) with 1 decimals, format cos(0.0) with 1 decimals
print format pow(2.0, 8.0) with 1 decimals, format exp(0.0) with 1 decimals
print format log(1.0) with 1 decimals, format tanh(0.0) with 1 decimals
print format atan2(1.0, 1.0) with 4 decimals
print digest
```

- **Conversion & constant:** `float of <Int>` → `Float`, `int of <Float>` →
  `Int` (truncates toward zero), `math pi` → `Float`.
- **Polymorphic (`Int` or `Float`, exact type match across args):**
  `abs(x)`, `min(a, b)`, `max(a, b)`, `clamp(x, lo, hi)`.
- **Rounding (`Float` → `Int`):** `floor(x)`, `ceil(x)`, `round(x)` (half away
  from zero: `round(2.5) == 3`, `round(-2.5) == -3`).
- **Transcendentals (`Float` → `Float`):** `sqrt(x)`, `exp(x)`, `log(x)`,
  `tanh(x)`, `sin(x)`, `cos(x)`, `pow(base, exp)`, `atan2(y, x)`, `hypot(a, b)`.
- **Domain/range guards (exit 1):** non-finite/out-of-`Int`-range values in
  `int of`/`floor`/`ceil`/`round`, `abs(INT64_MIN)`, `lo > hi` or NaN bounds in
  `clamp`, `sqrt(x < 0)`, `log(x <= 0)`, invalid/non-finite `pow`, non-finite
  `exp`, and non-finite `hypot`.
- **`format <Float> with <N> decimals`:** deterministic half-away-from-zero
  rounding.
- **`sha256 of <String>`:** 64-character lowercase hex digest of UTF-8 bytes.

---

## 4. Files & Filesystem

```meme
define path: String as "demo_notes.txt"
write file path with "line1\n"
append "line2\n" to file path

if file exists path:
    define text: String as read string from file path
    define lines: List<String> as read lines from file path
    print length of string text, length of lines

define missing: Optional<String> as read string from file "nope.txt" or else nothing
define missing_lines: Optional<List<String>> as read lines from file "nope.txt" or else nothing
print missing is nothing, missing_lines is nothing
delete file path
```

All write/copy/move/rename/append operations use atomic temp files with
`O_NOFOLLOW`, refusing symlink destinations.

| Operation | Signature / Behavior |
|---|---|
| `file exists <path>` | Returns `Bool`; never fails |
| `write file <path> with <content>` | Overwrites atomically (`O_NOFOLLOW`) |
| `append <content> to file <path>` | Appends atomically (`O_NOFOLLOW`) |
| `read string from file <path>` | Reads UTF-8 text; exits `1` if missing unless `or else nothing` / `or else <default>` |
| `read lines from file <path>` | Splits on `\n` (trailing `\r` kept on CRLF); supports `or else nothing` |
| `copy file <src> to <dst>` | Copies to existing parent dir; exits `1` on missing source |
| `move file <src> to <dst>` | Moves across directories, overwriting destination |
| `rename file <path> to <name>` | Renames within same directory (`<name>` must have no `/` or `\`) |
| `delete file <path>` | Deletes file; exits `1` if missing |
| `create directory <path>` | Recursive, idempotent (`mkdir -p`) |
| `list files in <path>` | Sorted `List<String>` of entry names |

---

## 5. Typed JSON

```meme
record Service:
    host: String
    port: Int

define svc: Service as Service(host="localhost", port=8080)
write svc as json to file "service.json"
define loaded: Optional<Service> as read json record Service from file "service.json" or else nothing
if loaded is not nothing:
    define s: Service as value of loaded
    print s.host, s.port

define list_out: List<Service> as [svc]
write list_out as json to file "services.json"
define loaded_list: Optional<List<Service>> as read json records Service from file "services.json" or else nothing
if loaded_list is not nothing:
    print length of (value of loaded_list)

write file "nums.json" with "[1, 2, 3]"
define nums: List<Int> as read json file "nums.json" as List<Int>
print length of nums
```

- Missing files, invalid JSON, schema mismatches, and out-of-range integers
  safely return `nothing` for `read json record` / `read json records` and
  `read json file ... as List<T> or else nothing`.
- Supports primitives, collections, nested records, optional records, and
  recursive records (`parent: Optional<Node>`).
- JSON integer parsing enforces finite 64-bit signed integer bounds.

---

## 6. CLI Arguments, Clock & Environment

```meme
define argc: Int as argument count
define prog: String as argument 0
define now: Int as current epoch seconds
assert now > 1700000000

set environment variable "MEME_DOC_DEMO" to "ok"
define val: Optional<String> as environment variable "MEME_DOC_DEMO"
print argc >= 1, length of string prog > 0, value of val or else "missing"
```

- `argument count` includes the program name at index `0`; user arguments are
  1-based (`argument 1`, `argument 2`, …). Out-of-range prints
  `Error: argument index <n> out of range` and exits `1`.
- `current epoch seconds` returns POSIX UTC epoch seconds (`Int`).
- `environment variable <name>` returns `Optional<String>`.
- `set environment variable <name> to <value>` rejects empty names or `'='`
  with exit `1`. Avoid embedded NUL bytes in environment values (C strings are
  NUL-terminated).
- `read line or else nothing` / `read line or else <default>` reads one line
  from stdin without over-buffering ahead of `run interactive`; blank lines
  return `optional ""` / `""`, while EOF returns `nothing` or evaluates
  `<default>`.

---

## 7. Subprocess & Process Control (Wave S1)

Built-in record `ProcessResult` is always available with fields
`exit_code: Int`, `stdout: String`, `stderr: String`.

```meme
define res_opt: Optional<ProcessResult> as run command ["printf", "%s", "ok"]
if res_opt is not nothing:
    define res: ProcessResult as value of res_opt
    print res.exit_code, res.stdout, res.stderr

define rc_opt: Optional<Int> as run interactive ["true"]
print value of rc_opt or else -1

define cwd: String as current directory
if try change directory "/tmp":
    change directory cwd
print length of string cwd > 0
```

- **`run command <argv>`** (`List<String>` → `Optional<ProcessResult>`):
  invokes `argv[0]` directly via `execvp` with **no shell** and child stdin
  redirected to `/dev/null`. Returns `nothing` on empty `argv`, empty `argv[0]`,
  interior NUL bytes, or spawn failure. Signal terminations normalize to
  `128 + signal`.
- **`run interactive <argv>`** (`List<String>` → `Optional<Int>`): inherits
  parent stdin/stdout/stderr; returns `nothing` if unspawnable.
- **`current directory`:** returns OS working directory (`getcwd`), or exits `1`.
- **`change directory <path>`:** trims `<path>`, calls `chdir`, exits `1` on
  failure.
- **`try change directory <path>`:** trims `<path>`, returns `Bool` without
  exiting.

---

## 8. Terminal Control, Key Input & Timing (Wave S2)

Built-in record `TerminalSize` is always available with fields `rows: Int`,
`cols: Int`.

```meme
define tty: Bool as is terminal
define sz: TerminalSize as terminal size or else TerminalSize(rows=24, cols=80)
print tty, sz.rows, sz.cols

enter raw mode
print without newline "progress:", 1, "/", 2
print ""
sleep 10 milliseconds
define key: String as read key within 10 milliseconds or else "none"
print "key:", key
exit raw mode
```

- **`enter raw mode` / `exit raw mode`:** safe idempotent no-ops when stdin is
  not a TTY. Saves and restores POSIX `termios` (leaving `c_oflag` intact so
  `OPOST`/`ONLCR` prevent staircased output) and registers an `atexit` hook so
  normal exit, `exit with code`, `fail with`, assertions, and runtime errors
  restore the terminal automatically. (Uncatchable `SIGKILL` or external
  `SIGTERM`/`SIGHUP` cannot run exit hooks.)
- **`is terminal`:** `true` iff both stdin and stdout are interactive TTYs.
- **`terminal size`:** queries `TIOCGWINSZ` on stdout then stdin; returns
  `Optional<TerminalSize>`.
- **`read key` / `read key within <ms> milliseconds`:** reads one decoded key
  from unbuffered stdin using a monotonic `EINTR`-safe deadline. Negative
  timeouts clamp to `0`. After `ESC` (`0x1b`), waits up to `25 ms` per
  follow-up byte and caps CSI/SS3 sequences at **16 bytes**.
- **`print without newline <e1>, ...`:** formats identically to `print`, omits
  trailing `\n`, and flushes stdout immediately. Combine with `character of 27`
  for ANSI escape sequences.
- **`sleep <ms> milliseconds`:** `<= 0` is a no-op; positive durations retry
  on `EINTR`.

### Canonical Key Names

| Input Bytes | Returned String |
|---|---|
| `0x0d` (`\r`), `0x0a` (`\n`) | `"enter"` |
| `0x09` (`\t`) | `"tab"` |
| `0x7f`, `0x08` (`\b`) | `"backspace"` |
| `0x00` | `"ctrl+space"` |
| `0x01..0x1a` (excluding above) | `"ctrl+a"` .. `"ctrl+z"` |
| `0x1b` alone (25 ms timeout) | `"escape"` |
| `ESC [ A/B/C/D` or `ESC O A/B/C/D` | `"up"`, `"down"`, `"right"`, `"left"` |
| `ESC [ H/F`, `ESC O H/F`, `ESC [ 1/4/7/8 ~` | `"home"`, `"end"` |
| `ESC [ 2/3/5/6 ~` | `"insert"`, `"delete"`, `"page_up"`, `"page_down"` |
| `ESC [ Z` | `"shift+tab"` |
| `ESC O P..S`, `ESC [ 11..12 ~`, `ESC [ 15/17/18/19/20/21/23/24 ~` | `"f1"` .. `"f12"` |
| `ESC` + printable ASCII `0x20..0x7e` | `"alt+<ch>"` |
| Printable ASCII `0x20..0x7e` | 1-char string |
| Valid UTF-8 sequence | decoded UTF-8 character |
| Invalid / truncated / >16-byte CSI | `"unknown"` |

### Disambiguation Notes

- `enter` and `sleep` remain valid variable/function names.
- `exit raw mode` matches before `exit with code <expr>`.
- `is terminal` matches before `is digit` / `is upper` / `is lower` / `is letter`.
- `read key within <ms> milliseconds` scans for `milliseconds` at paren/bracket
  depth `0`.

---

## 9. Random & CSPRNG (Wave S3B)

Memelang provides both a deterministic seeded PRNG (SplitMix64, initial state
`88172645463325252`) and an independent OS-backed CSPRNG (`getrandom` /
`arc4random_buf` / `/dev/urandom` / `secrets` / `crypto/rand` /
`node:crypto`). Seeding the PRNG never affects CSPRNG outputs.

```meme
seed random with 42
define roll: Int as random integer between 1 and 6
define unit: Float as random float
define temp: Float as random float between -5.0 and 5.0

define nonce: String as secure random hex 16
define pin: Int as secure random integer between 1000 and 9999
define id: String as random uuid

assert roll >= 1 and roll <= 6
assert unit >= 0.0 and unit < 1.0
assert temp >= -5.0 and temp < 5.0
assert length of string nonce == 32
assert pin >= 1000 and pin <= 9999
assert length of string id == 36
print "ok"
```

- **`seed random with <Int>`:** sets the global SplitMix64 state to
  `(uint64_t)seed`.
- **`random float`:** returns a uniform `Float` in `[0.0, 1.0)`.
- **`random float between <lo> and <hi>`:** returns a `Float` in `[lo, hi)`;
  rejects non-finite bounds, `lo > hi`, or infinite `hi - lo` (`exit 1`).
- **`random integer between <lo> and <hi>`:** inclusive `[lo, hi]` using
  unbiased rejection sampling; rejects `hi < lo` (`exit 1`).
- **`secure random hex <n_bytes>`:** returns `2 * n_bytes` lowercase hex
  characters from the OS CSPRNG. Negative literals are rejected statically;
  runtime bounds are `0..1048576` (`0` returns `""`).
- **`secure random integer between <lo> and <hi>`:** inclusive `[lo, hi]`
  unbiased OS CSPRNG integer; rejects `hi < lo` (`exit 1`).
- **`random uuid`:** returns a lowercase RFC 9562 UUID v4 (36 characters).
- The words `seed`, `random`, `secure`, and `uuid` are contextual and remain
  valid variable names.

---

## 10. Bytes, Binary File I/O & Base64 (Wave S3C-1)

```meme
define buf: Bytes as bytes from list [0, 1, 127, 255]
define slice_mid: Bytes as slice bytes buf from 1 to 3
define b64: String as base64 encode buf
define dec: Optional<Bytes> as base64 decode b64

assert length of bytes buf == 4
assert hex of bytes slice_mid == "017f"
assert dec is not nothing
assert (value of dec) == buf
assert (string from bytes buf) is nothing
assert (sha256 of buf) != (sha256 of "")
print "ok", buf, b64
```

- **`Bytes`** is a copy-on-write binary buffer type valid in variables,
  parameters, returns, `Optional<Bytes>`, `List<Bytes>`, `Map<K, Bytes>`, and
  record fields. It cannot be a `Map` key, `Set` element, `match` target, or
  JSON record field. `==`/`!=` compare bytewise; ordering (`<`, `<=`, `>`, `>=`)
  is rejected statically. Printing formats as `Bytes(<len>)`.
- **Construction & conversion:** `empty Bytes`, `bytes of size <n>` (`0..268435456`),
  `bytes from string <s>` (UTF-8), `bytes from list <xs>` (`0..255`),
  `string from bytes <b>` (`Optional<String>`, rejecting NUL and invalid
  RFC 3629 UTF-8), `hex of bytes <b>` (lowercase hex).
- **Access & mutation:** `length of bytes <b>` (or `length of <b>`), `b[i]`,
  `set b[i] to <v>` (CoW detach, `0..255`), `slice bytes <b> from <start> to <end>`
  (clamped to `[0, len]`, empty when `end <= start`).
- **Hashing & Base64:** `sha256 of <Bytes>` hashes all bytes including `0x00`;
  `sha256 of file <path>` streams in 64 KB chunks and returns `Optional<String>`;
  `base64 encode <b>` emits standard RFC 4648 with `=` padding (no wrapping);
  `base64 decode <s>` is strict RFC 4648 (`""` succeeds with empty `Bytes`;
  rejects bad length, whitespace, invalid chars, bad `=` placement, or non-zero
  pad bits).
- **NUL-safe binary file I/O (symlink-hardened):** `read bytes from file <path>`
  and `read <n> bytes from file <path> at <offset>` return `Optional<Bytes>`
  (`O_NOFOLLOW`, symlink-ancestor and non-regular file rejection; valid EOF or
  zero-count reads return `optional (empty Bytes)`). `write bytes <data> to file <path>`
  writes atomically via temp file + `rename` and exits `1` on error.
- The words `bytes`, `base64`, `encode`, `decode`, `offset`, `hex`, and `size`
  are contextual and remain valid variable names.

---

## 11. FloatBuffer Contiguous Numeric Buffers (Wave S3C-2)

```meme
define a: FloatBuffer as float buffer from list [1.5, -2.0, 3.25]
define b: FloatBuffer as float buffer from list [2.0, 4.0, -1.0]
define d: Float as dot product of a and b
define raw: Bytes as bytes from float buffer a
define rt: Optional<FloatBuffer> as float buffer from bytes raw

assert length of float buffer a == 3
assert (sum of float buffer a) == 2.75
assert rt is not nothing
assert (value of rt) == a
print "ok", a, format d with 2 decimals
```

- **`FloatBuffer`** is a contiguous refcounted copy-on-write IEEE 754 `f64`
  buffer valid in variables, parameters, returns, `Optional<FloatBuffer>`,
  `List<FloatBuffer>`, `Map<K, FloatBuffer>`, and record fields. It cannot be a
  `Map` key, `Set` element, `match` target, or JSON record field. `==`/`!=`
  compare elementwise using IEEE 754 equality (`-0.0 == 0.0` is `true`,
  `NaN == NaN` is `false`); ordering (`<`, `<=`, `>`, `>=`) is rejected
  statically. Printing formats as `FloatBuffer(<len>)`.
- **Construction & conversion:** `empty FloatBuffer`, `float buffer of size <n>`
  (zero-filled, `0..33554432`), `float buffer from list <xs>` (`List<Float>`),
  `list from float buffer <fb>` (`List<Float>`), `bytes from float buffer <fb>`
  (little-endian IEEE 754 `f64`), `float buffer from bytes <b>`
  (`Optional<FloatBuffer>`, returns `nothing` when `len % 8 != 0`).
- **Access, mutation & reductions:** `length of float buffer <fb>` (or
  `length of <fb>`), `fb[i]`, `set fb[i] to <v>` (CoW detach, strictly `Float`),
  `fill float buffer <name> with <v>` (CoW detach, strictly `Float`),
  `slice float buffer <fb> from <start> to <end>` (clamped to `[0, len]`),
  `dot product of <a> and <b>` (deterministic left-to-right, exits `1` on length
  mismatch), and `sum of float buffer <fb>`.
- The words `buffer`, `dot`, `product`, `sum`, and `fill` are contextual and
  remain valid variable names.

---

## 12. Filesystem Metadata, Realpath & Monotonic Clock (Wave S3D)

```meme
write file "sample.txt" with "hello"
define info_opt: Optional<FileStat> as file stat "sample.txt"
assert info_opt is not nothing
define info: FileStat as value of info_opt
assert info.is_file and info.size == 5
assert "sample.txt" is within "."
define t0: Int as monotonic ms
sleep 5 milliseconds
define t1: Int as monotonic ms
assert t1 >= t0
delete file "sample.txt"
print "ok"
```

- **`FileStat`** is a built-in record (cannot be redefined) with fields:
  - `size: Int` — entry size in bytes
  - `mtime: Int` — last modification time (epoch seconds)
  - `ctime: Int` — metadata status change time (epoch seconds)
  - `is_file: Bool` — true for regular files
  - `is_dir: Bool` — true for directories
  - `is_symlink: Bool` — true for symbolic links (does **not** follow final symlink)
- **`file stat <path>`** → `Optional<FileStat>`: calls `lstat` on the trimmed
  path without rewriting via `MEME_SOURCE_DIR`. Returns `nothing` for empty,
  NUL-containing, or missing paths.
- **`realpath of <path>`** → `Optional<String>`: resolves all symlinks and `..`
  segments to a canonical absolute path. Returns `nothing` for empty,
  NUL-containing, missing, or dangling symlink paths.
  *(Note: on C11 targets, strings are NUL-terminated C strings, so avoid
  embedded `\0` escapes in string literals; runtime `string from bytes` rejects
  NUL bytes across all targets.)*
- **`<path> is within <root>`** → `Bool`: resolves both operands via `realpath`
  and checks segment-boundary containment (`rp == rr`, `rr == "/"`, or `rp`
  starts with `rr + "/"`). Rejects symlink escapes, sibling prefix tricks
  (e.g. `/tmp/foo2` vs `/tmp/foo`), dangling symlinks, and missing paths.
- **`monotonic ms`** (alias: `monotonic milliseconds`) → `Int`: returns a
  non-negative monotonically non-decreasing millisecond timestamp suitable for
  measuring elapsed durations (`t1 - t0`). Its zero origin is process/OS-defined.
- The words `stat`, `realpath`, `within`, `monotonic`, `ms`, and `milliseconds`
  are contextual and remain valid variable names.

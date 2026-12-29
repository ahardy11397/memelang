# Cookbook — Practical Native Recipes

Ready-to-copy Memelang recipes written in Canonical Structured English. Every
runnable recipe is compiled and executed natively by
`scripts/verify_doc_snippets.py`.

---

## 1. Parse a CSV line into fields

```meme
define line as "2023,Apple,10"
define parts as split line by ","
print parts[0]   # -> 2023
print parts[1]   # -> Apple
print parts[2]   # -> 10
```

---

## 2. Generate a zero-padded ID

```meme
function pad_id(n: Int) -> String:
    define raw as text of n
    define padded as raw
    while length of string padded < 6:
        set padded to "0" + padded
    return padded

print pad_id(42)   # -> 000042
```

---

## 3. Validate integer input

<!-- meme:check-only -->
```meme
define val: Int as read Int with prompt "Enter a positive integer: "
print "You entered: " + text of val
if val <= 0:
    print error "must be positive"
    exit with code 1
print "accepted"
```

Note: natively, the prompt text is accepted without displaying it (stdin is
read silently). Invalid integers fail with `Error parsing integer: <input>` and
exit `1`.

---

## 4. Safe optional handling with lazy fallback

```meme
define maybe: Optional<Int> as optional 42
define result: Int as value of maybe or else 100
print text of result   # -> 42 (or 100 if nothing)
```

---

## 5. Key-value store with maps

```meme
define roles: Map<String, String> as {"alice": "admin", "bob": "editor"}
set roles["carol"] to "viewer"

if roles has key "bob":
    print roles["bob"]                         # -> editor

define guest as roles["dave"] default "guest"
print guest                                    # -> guest

for each user in roles:                        # sorted key order
    print user, roles[user]
```

---

## 6. File existence check

```meme
define path as "config.yaml"
if file exists path:
    print "Config present"
else:
    print "Missing config"
```

---

## 7. Command-line argument routing

```meme
define argc as argument count
if argc > 1:
    define sub as argument 1
    print "Running subcommand: " + sub
else:
    print "No subcommand supplied"
```

Run with `./memelang run route.meme serve` or build with
`./memelang build route.meme -o route && ./route serve`.

---

## 8. Exit-code contracts

<!-- meme:check-only -->
```meme
if false:
    exit with code 0
else:
    exit with code 2
```

Exit codes wrap modulo 256 (`exit with code 258` exits `2`).

---

## 9. Multi-module layout

Create `utils.meme`:

<!-- meme:module=utils.meme -->
```meme
# utils.meme – reusable helpers
function greet(name: String) -> String:
    return "Hello, " + name
```

Main program `app.meme`:

```meme
use utils

define msg as greet("World")
print msg   # -> Hello, World
```

A module may contain only `function` definitions, `record` definitions, and
`use` statements.

---

## 10. Typed JSON record persistence

```meme
record Item:
    name: String
    price: Int

define it: Item as Item(name="coin", price=25)
write it as json to file "item.json"
define back as read json record Item from file "item.json" or else nothing
if back is not nothing:
    print (value of back).price    # -> 25
if back is nothing:
    print "could not load item"
```

Schema mismatches, missing files, and out-of-range integers return `nothing`
instead of crashing.

---

## 11. Sort and filter a list

```meme
define xs: List<Int> as [3, 1, 2]
sort xs ascending
filter xs where item >= 2
for each n in xs:
    print n
```

`sort` and `filter` mutate in place. To keep the original intact, copy first
(`define ys: List<Int> as xs`) and sort the copy.

---

## 12. Match on a status code

```meme
define status_code: Int as 200
match status_code:
    when 200:
        print "Success"
    when 404:
        print "Not Found"
    otherwise:
        print "Other"
```

---

## 13. Run an external command safely (argv list, zero shell)

<!-- meme:check-only -->
```meme
define pdf_path: String as "report.pdf"
define res_opt: Optional<ProcessResult> as run command ["pdftotext", pdf_path, "-"]
if res_opt is nothing:
    print error "could not launch pdftotext"
    exit with code 1

define res: ProcessResult as value of res_opt
if res.exit_code != 0:
    print error "pdftotext failed:", res.stderr
    exit with code 1

print res.stdout
```

Passing a `List<String>` argv array invokes the binary directly without a
shell, eliminating shell injection. Always handle `is nothing` for missing
binaries or permission errors.

---

## 14. Interactive shell / REPL loop

```meme
while true:
    define cwd: String as current directory
    define line_opt: Optional<String> as read line or else nothing
    if line_opt is nothing:
        break

    define line: String as trim (value of line_opt)
    if length of string line == 0:
        continue
    if line == "exit":
        break

    define parts: List<String> as split line by " "
    if parts[0] == "cd" and length of parts > 1:
        if not (try change directory parts[1]):
            print error "cd failed:", parts[1]
    else if parts[0] == "export" and length of parts >= 3:
        set environment variable parts[1] to parts[2]
    else if parts[0] == "pwd":
        print cwd
    else:
        define rc_opt: Optional<Int> as run interactive parts
        if rc_opt is nothing:
            print error "command not found:", parts[0]
```

---

## 15. ANSI colors & inline progress

```meme
define tty: Bool as is terminal
define esc: String as character of 27
define green: String as esc + "[32m"
define reset: String as esc + "[0m"

define step: Int as 1
while step <= 3:
    if tty:
        print without newline green, "step", step, reset, " "
    else:
        print without newline "step", step, " "
    sleep 20 milliseconds
    set step to step + 1
print ""
```

---

## 16. Raw-TTY key input loop (TUI starter)

```meme
if not (is terminal):
    print "not a terminal"
    exit with code 0

define sz: TerminalSize as terminal size or else TerminalSize(rows=24, cols=80)
print "terminal:", sz.rows, "x", sz.cols

enter raw mode
while true:
    define key_opt: Optional<String> as read key within 100 milliseconds
    if key_opt is nothing:
        continue
    define key: String as value of key_opt
    if key == "q" or key == "ctrl+c" or key == "escape":
        break
    if key == "up" or key == "down" or key == "enter":
        print "action:", key
exit raw mode
```

Raw mode restores the terminal automatically on normal exit, `exit with code`,
`fail with`, assertions, and runtime errors.

---

## 17. Math & deterministic formatting (Wave S3A)

```meme
define dx: Float as 3.0
define dy: Float as 4.0
define dist: Float as hypot(dx, dy)
define angle_deg: Float as atan2(dy, dx) * 180.0 / math pi
define pct: Int as clamp(round(dist * 20.0), 0, 100)

print "distance:", format dist with 2 decimals
print "angle:", format angle_deg with 1 decimals
print "clamped pct:", pct
```

---

## 18. Seeded sampling & CSPRNG nonces/UUIDs (Wave S3B)

```meme
seed random with 42
define sample: Int as random integer between 1 and 100
define weight: Float as random float between -0.5 and 0.5
define nonce: String as secure random hex 16
define req_id: String as random uuid

print "sample:", sample, "weight:", format weight with 4 decimals
print "nonce len:", length of string nonce, "uuid len:", length of string req_id
```

---

## 19. Binary Files, Streaming SHA-256 & Base64 (Wave S3C-1)

```meme
define payload: Bytes as bytes from list [0, 65, 66, 255]
write bytes payload to file "payload.bin"

define digest: Optional<String> as sha256 of file "payload.bin"
define header: Optional<Bytes> as read 2 bytes from file "payload.bin" at 0
define encoded: String as base64 encode payload
define decoded: Optional<Bytes> as base64 decode encoded

assert digest is not nothing
assert (value of digest) == (sha256 of payload)
assert header is not nothing
assert hex of bytes (value of header) == "0041"
assert decoded is not nothing
assert (value of decoded) == payload
delete file "payload.bin"
print "encoded:", encoded
```

---

## 20. Contiguous FloatBuffers, Dot Products & Binary Weights (Wave S3C-2)

```meme
define weights: FloatBuffer as float buffer from list [0.25, -0.5, 1.0, 2.0]
define input: FloatBuffer as float buffer from list [4.0, 2.0, 3.0, -0.5]
define score: Float as dot product of weights and input

write bytes (bytes from float buffer weights) to file "weights.bin"
define raw: Optional<Bytes> as read bytes from file "weights.bin"
assert raw is not nothing
define restored: Optional<FloatBuffer> as float buffer from bytes (value of raw)
assert restored is not nothing
assert (value of restored) == weights
delete file "weights.bin"
print "score:", format score with 2 decimals, "sum:", format (sum of float buffer weights) with 2 decimals
```

---

## 21. Safe File Metadata, Symlink Containment & Elapsed Timing (Wave S3D)

```meme
write file "sample.txt" with "hello"
define t0: Int as monotonic ms
define info_opt: Optional<FileStat> as file stat "sample.txt"
assert info_opt is not nothing
define info: FileStat as value of info_opt
define resolved: Optional<String> as realpath of "sample.txt"
assert resolved is not nothing
assert (value of resolved) is within "."
define elapsed: Int as monotonic ms - t0
delete file "sample.txt"
print "file:", info.is_file, "elapsed_ok:", elapsed >= 0
```

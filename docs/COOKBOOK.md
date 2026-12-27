# Memelang Cookbook — Practical Recipes

Ready-to-copy Memelang snippets for common tasks. Every recipe tagged
**native** uses Canonical Structured English supported by both the native
compiler (`./memelang run recipe.meme`) and all six targets of the Python
toolchain (see the
[Writing Guide](WRITING_GUIDE.md#appendix-the-python-toolchain)).

---

## 1. Parse a CSV line into fields — native

```meme
define line as "2023,Apple,10"
define parts as split line by ","
print parts[0]   # → 2023
print parts[1]   # → Apple
print parts[2]   # → 10
```

---

## 2. Generate a zero-padded ID — native

```meme
function pad_id(n: Int) -> String:
    define raw as text of n
    define padded as raw
    while length of string padded < 6:
        set padded to "0" + padded
    return padded

print pad_id(42)   # → 000042
```

---

## 3. Validate user input (integer prompt) — native

<!-- meme:check-only -->
```meme
define val: Int as read Int with prompt "Enter a positive integer: "
print "You entered: " + text of val
if val <= 0:
    print error "must be positive"
    exit with code 1
print "accepted"
```

Note: with the native compiler the prompt text is read but not displayed
(stdin is read silently). A non-integer line fails with
`Error parsing integer: <input>` and exit code 1.

---

## 4. Safe numeric handling with fallback — native

```meme
# Optional value with a default

define maybe as optional 42   # could also be `nothing`

define result: Int as value of maybe or else 100
print text of result   # → 42 (or 100 if `nothing`)
```

---

## 5. Key-value store with maps — native

Maps (`Map<K, V>`) are first-class natively with literals, `empty Map<K, V>`,
lookup with defaults, membership checks, and deterministic sorted-key iteration:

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

## 6. File existence check — native

```meme
define path as "config.yaml"
if file exists path:
    print "Config present"
else:
    print "Missing config"
```

---

## 7. Command-line argument routing — native

```meme
define argc as argument count
if argc > 1:
    define sub as argument 1
    print "Running subcommand: " + sub
else:
    print "No subcommand supplied"
```

Run it: `./memelang run route.meme serve` (argv after the `.meme` file is
forwarded to the program), or build first: `./memelang build route.meme -o
route && ./route serve`.

---

## 8. Exit-code contracts — native

<!-- meme:check-only -->
```meme
# Exit with a specific status code (0-255 range)
if false:
    exit with code 0
else:
    exit with code 2   # signals an error condition
```

Exit codes wrap modulo 256 (`exit with code 258` exits `2`). Verify from the
shell: `./memelang run contract.meme; echo $?` → `2`.

---

## 9. Multi-module layout — native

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
print msg   # → Hello, World
```

Run or build the main file; the compiler automatically pulls in `utils.meme`
(and modules it imports, transitively). Remember: a module may contain only
`function` definitions, `record` definitions, and `use` statements.

---

## 10. Typed JSON record persistence — native

```meme
record Item:
    name: String
    price: Int

define it: Item as Item(name="coin", price=25)
write it as json to file "item.json"
define back as read json record Item from file "item.json" or else nothing
if back is not nothing:
    print (value of back).price    # → 25
if back is nothing:
    print "could not load item"
```

The JSON is a real typed record — schema mismatches and missing files return
`nothing` instead of crashing. Lists of records (`read json records Item ...`
and `write items as json to file ...`) and primitive lists
(`read json file "nums.json" as List<Int>`) are also supported natively.

---

## 11. Sort and filter a list — native

```meme
define xs: List<Int> as [3, 1, 2]
sort xs ascending
filter xs where item >= 2
for each n in xs:
    print n
```

`sort ... ascending` / `descending` and `filter ... where ...` mutate the list
in place. To keep the original list intact, copy it first (`define ys: List<Int> as xs`)
and sort the copy (`sort ys ascending`).

---

## 12. Match on a status code — native

<!-- meme:fragment -->
```meme
match status_code:
    when 200:
        print "Success"
    when 404:
        print "Not Found"
    otherwise:
        print "Other"
```

---

## 13. Run an external command safely (pdftotext / exiftool) — native

Pass an explicit `List<String>` argv array to `run command` — Memelang invokes
the binary directly without a shell, eliminating shell injection:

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

The same pattern works for `exiftool`, `git`, `rg`, or any CLI utility returning
text on stdout. Always check `is nothing` first to handle missing binaries or
permission errors cleanly.

---

## 14. Interactive shell / REPL loop — native

Combine `current directory`, `read line or else nothing` (to exit cleanly on EOF),
`try change directory`, `set environment variable`, and `run interactive` (which
inherits stdin/stdout/stderr):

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

## 15. ANSI colors & inline progress with non-newline output

Combine `is terminal`, `print without newline`, `character of 27` (ASCII `ESC`),
and `sleep <ms> milliseconds` to render clean ANSI colors on interactive TTYs
while keeping piped stdout plain:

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

Use `enter raw mode`, `terminal size`, `read key within <ms> milliseconds`,
and `exit raw mode` to build a non-blocking terminal event loop. Raw mode
automatically restores the terminal on exit, `fail with`, or runtime errors:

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

---

All recipes use Canonical Structured English supported across the native compiler
and all six Python toolchain targets. Copy, adapt, and combine them to build
richer applications.

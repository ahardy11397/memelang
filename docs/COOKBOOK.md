# Memelang Cookbook — Practical Recipes

Ready-to-copy Memelang snippets for common tasks. Every recipe tagged
**native** was compiled and run with the shipped native compiler
(`./memelang run recipe.meme`); recipes tagged **Python toolchain** use
language features the native build does not expose yet (see the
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

## 5. Key-value store without maps (native-safe idiom)

Maps (`Map<K, V>`) are Python toolchain only. The portable idiom is two
parallel lists and an `Optional`-returning lookup:

```meme
function lookup(ks: List<String>, vs: List<String>, k: String) -> Optional<String>:
    for i from 0 to length of ks - 1:
        if ks[i] == k:
            return optional vs[i]
    return nothing

define ks: List<String> as empty List<String>
define vs: List<String> as empty List<String>
append "alice" to ks
append "admin" to vs
append "bob" to ks
append "editor" to vs

define role as lookup(ks, vs, "bob")
if role is not nothing:
    print value of role        # → editor
define guest as lookup(ks, vs, "carol")
if guest is nothing:
    print "guest"              # → guest
```

If you *do* have the Python toolchain, prefer real maps —
`define m as {"a": 1}`, `m[k]`, `m[k] default <d>`, `m has key k`, and
deterministic sorted-key iteration.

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
`nothing` instead of crashing. (JSON *lists* of records and
`read json file ... as List<T>` are Python toolchain only.)

---

## 11. Sort and filter a list — Python toolchain

```meme
define xs: List<Int> as [3, 1, 2]
sort xs ascending
filter xs where item >= 2
for each n in xs:
    print n
```

Sorting, filtering, and the `sort A into B` copy idiom are not yet in the
native subset. Natively, build a new list by iteration and `append`.

---

## 12. Match on a status code — Python toolchain

```meme
match status_code:
    when 200:
        print "Success"
    when 404:
        print "Not Found"
    otherwise:
        print "Other"
```

`match` / `when` / `otherwise` are not yet native; use an `if` / `else if` /
`else` chain in native programs.

---

All recipes marked **native** were verified against the shipped v0.5.0-beta
binary. Copy, adapt, and combine them to build richer applications.

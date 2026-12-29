#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
FIXTURES_DIR="$ROOT_DIR/tests/compiler/fixtures"
cd "$ROOT_DIR"

TRANSPILER_BIN="${TRANSPILER_BIN:-$ROOT_DIR/build/bin/memelang-compiler}"
DRIVER_BIN="${DRIVER_BIN:-$ROOT_DIR/build/bin/memelang}"
MEME_BIN="${MEME_BIN:-$ROOT_DIR/legacy/python-workshop/.venv/bin/meme}"
if [ -z "${PYTHON_BIN:-}" ]; then
    if [ -x "$ROOT_DIR/legacy/python-workshop/.venv/bin/python" ]; then
        PYTHON_BIN="$ROOT_DIR/legacy/python-workshop/.venv/bin/python"
    else
        PYTHON_BIN="python3"
    fi
fi

if [ ! -x "$TRANSPILER_BIN" ]; then
    echo "$TRANSPILER_BIN not found; run scripts/build.sh first." >&2
    exit 1
fi

TMP_DIR=$(mktemp -d -t meme_oracle_XXXXXX)
trap 'rm -rf "$TMP_DIR"' EXIT

passed=0
failed=0

run_oracle_case() {
    local name="$1"
    local source_file="$2"
    shift 2
    local argv=("$@")

    echo -n "Running oracle test: $name ... "

    rm -rf "$TMP_DIR/ref" "$TMP_DIR/nat"
    mkdir -p "$TMP_DIR/ref" "$TMP_DIR/nat"

    # 1. Reference compile & build
    "$MEME_BIN" compile "$source_file" --provider heuristic --target c -o "$TMP_DIR/ref/a.c" --lockfile "$TMP_DIR/oracle.lock"
    gcc -O2 "$TMP_DIR/ref/a.c" -lm -o "$TMP_DIR/ref/a"

    # 2. Transpiler compile & build
    "$TRANSPILER_BIN" transpile "$source_file" -o "$TMP_DIR/nat/b.c"
    gcc -O2 "$TMP_DIR/nat/b.c" -lm -o "$TMP_DIR/nat/b"

    # 3. Execute reference in isolated ref subdir
    set +e
    if [ ${#argv[@]} -gt 0 ]; then
        (cd "$TMP_DIR/ref" && ./a "${argv[@]}") > "$TMP_DIR/a.out" 2> "$TMP_DIR/a.err"
        local a_code=$?
    else
        (cd "$TMP_DIR/ref" && ./a) > "$TMP_DIR/a.out" 2> "$TMP_DIR/a.err"
        local a_code=$?
    fi

    # 4. Execute transpiled binary in isolated nat subdir
    if [ ${#argv[@]} -gt 0 ]; then
        (cd "$TMP_DIR/nat" && ./b "${argv[@]}") > "$TMP_DIR/b.out" 2> "$TMP_DIR/b.err"
        local b_code=$?
    else
        (cd "$TMP_DIR/nat" && ./b) > "$TMP_DIR/b.out" 2> "$TMP_DIR/b.err"
        local b_code=$?
    fi
    set -e

    # 5. Compare stdout
    if ! diff -u "$TMP_DIR/a.out" "$TMP_DIR/b.out" > "$TMP_DIR/diff.log"; then
        echo "FAILED (stdout mismatch)"
        cat "$TMP_DIR/diff.log"
        failed=$((failed + 1))
        return 1
    fi

    # 6. Compare exit code
    if [ "$a_code" -ne "$b_code" ]; then
        echo "FAILED (exit code mismatch: reference=$a_code, transpiled=$b_code)"
        failed=$((failed + 1))
        return 1
    fi

    echo "PASS"
    passed=$((passed + 1))
}

run_oracle_case_stdin() {
    local name="$1"
    local source_file="$2"
    local stdin_data="$3"
    shift 3
    local argv=("$@")

    echo -n "Running oracle test: $name ... "

    rm -rf "$TMP_DIR/ref" "$TMP_DIR/nat"
    mkdir -p "$TMP_DIR/ref" "$TMP_DIR/nat"

    # 1. Reference compile & build
    "$MEME_BIN" compile "$source_file" --provider heuristic --target c -o "$TMP_DIR/ref/a.c" --lockfile "$TMP_DIR/oracle.lock"
    gcc -std=c11 -O2 "$TMP_DIR/ref/a.c" -lm -o "$TMP_DIR/ref/a"

    # 2. Transpiler compile & build
    "$TRANSPILER_BIN" transpile "$source_file" -o "$TMP_DIR/nat/b.c"
    gcc -std=c11 -O2 "$TMP_DIR/nat/b.c" -lm -o "$TMP_DIR/nat/b"

    # 3. Execute reference in isolated ref subdir
    printf '%b' "$stdin_data" > "$TMP_DIR/in.txt"
    set +e
    if [ ${#argv[@]} -gt 0 ]; then
        (cd "$TMP_DIR/ref" && ./a "${argv[@]}") < "$TMP_DIR/in.txt" > "$TMP_DIR/a.out" 2> "$TMP_DIR/a.err"
        local a_code=$?
    else
        (cd "$TMP_DIR/ref" && ./a) < "$TMP_DIR/in.txt" > "$TMP_DIR/a.out" 2> "$TMP_DIR/a.err"
        local a_code=$?
    fi

    # 4. Execute transpiled binary in isolated nat subdir
    if [ ${#argv[@]} -gt 0 ]; then
        (cd "$TMP_DIR/nat" && ./b "${argv[@]}") < "$TMP_DIR/in.txt" > "$TMP_DIR/b.out" 2> "$TMP_DIR/b.err"
        local b_code=$?
    else
        (cd "$TMP_DIR/nat" && ./b) < "$TMP_DIR/in.txt" > "$TMP_DIR/b.out" 2> "$TMP_DIR/b.err"
        local b_code=$?
    fi
    set -e

    # 5. Compare stdout
    if ! diff -u "$TMP_DIR/a.out" "$TMP_DIR/b.out" > "$TMP_DIR/diff.log"; then
        echo "FAILED (stdout mismatch)"
        cat "$TMP_DIR/diff.log"
        failed=$((failed + 1))
        return 1
    fi

    # 6. Compare exit code
    if [ "$a_code" -ne "$b_code" ]; then
        echo "FAILED (exit code mismatch: reference=$a_code, transpiled=$b_code)"
        failed=$((failed + 1))
        return 1
    fi

    echo "PASS"
    passed=$((passed + 1))
}

run_negative_check_case() {
    local name="$1"
    local source_file="$2"

    echo -n "Running negative check test: $name ... "
    set +e
    "$TRANSPILER_BIN" check "$source_file" > "$TMP_DIR/neg_chk.out" 2> "$TMP_DIR/neg_chk.err"
    local chk_code=$?
    set -e

    if [ "$chk_code" -ne 1 ]; then
        echo "FAILED (expected exit 1, got $chk_code)"
        cat "$TMP_DIR/neg_chk.out" "$TMP_DIR/neg_chk.err"
        failed=$((failed + 1))
        return 1
    fi

    echo "PASS"
    passed=$((passed + 1))
}

echo "=== MEMELANG C-TRANSPILER ORACLE ACCEPTANCE SUITE ==="

# 1. Hello World
run_oracle_case "hello" "$ROOT_DIR/corpus/hello.meme"

# 2. FizzBuzz
run_oracle_case "fizzbuzz" "$ROOT_DIR/corpus/fizzbuzz.meme"

# 3. 512 CLI Argument Router (no args, 1 arg, 2 args)
run_oracle_case "512_cli_router_no_args" "$ROOT_DIR/corpus/advanced/512_cli_argument_router.meme"
run_oracle_case "512_cli_router_1_arg" "$ROOT_DIR/corpus/advanced/512_cli_argument_router.meme" "deploy"
run_oracle_case "512_cli_router_2_args" "$ROOT_DIR/corpus/advanced/512_cli_argument_router.meme" "deploy" "prod"

# 4. 538 Recursive Optional Record
run_oracle_case "538_recursive_optional" "$ROOT_DIR/corpus/advanced/538_recursive_optional.meme"

# 5. 539 JSON Record Collections
run_oracle_case "539_json_record_collections" "$ROOT_DIR/corpus/advanced/539_json_record_collections.meme"

# 6. 540 JSON Nested Records
run_oracle_case "540_json_nested_records" "$ROOT_DIR/corpus/advanced/540_json_nested_records.meme"

# 7. 541 SHA256
run_oracle_case "541_sha256" "$ROOT_DIR/corpus/advanced/541_sha256.meme"

# 8. 527 JSON Records (format with decimals)
run_oracle_case "527_json_records" "$ROOT_DIR/corpus/advanced/527_json_records.meme"

# 9. Parent-relative use
run_oracle_case "parent_relative_probe" "$FIXTURES_DIR/parent_relative/nested/probe.meme"

# 10. Batch C1 oracle & negative static-check cases
run_oracle_case "batch_c1_strings" "$FIXTURES_DIR/batch_c1_strings.meme"
run_oracle_case "batch_c1_numbers" "$FIXTURES_DIR/batch_c1_numbers.meme"
run_oracle_case "batch_c1_compositions" "$FIXTURES_DIR/batch_c1_compositions.meme"
run_oracle_case "batch_c1_oob_neg" "$FIXTURES_DIR/batch_c1_oob_neg.meme"
run_oracle_case "batch_c1_oob_hi" "$FIXTURES_DIR/batch_c1_oob_hi.meme"
run_oracle_case "batch_c1_parse_int_err" "$FIXTURES_DIR/batch_c1_parse_int_err.meme"
run_negative_check_case "batch_c1_opaque" "$FIXTURES_DIR/batch_c1_opaque.meme"
run_negative_check_case "batch_c1_record_opaque" "$FIXTURES_DIR/batch_c1_record_opaque.meme"
run_negative_check_case "batch_c1_list_contains" "$FIXTURES_DIR/batch_c1_list_contains.meme"
run_negative_check_case "batch_c1_or_else_non_opt" "$FIXTURES_DIR/batch_c1_or_else_non_opt.meme"

# 11. Batch C2 canonical examples & oracle/negative cases
run_oracle_case "505_rbac_policy_lookup" "$ROOT_DIR/corpus/advanced/505_rbac_policy_lookup.meme"
run_oracle_case "513_typed_json_ingestion" "$ROOT_DIR/corpus/advanced/513_typed_json_ingestion.meme"
run_oracle_case "516_map_iteration_and_indexed_loops" "$ROOT_DIR/corpus/advanced/516_map_iteration_and_indexed_loops.meme"
run_oracle_case "518_switch_match" "$ROOT_DIR/corpus/advanced/518_switch_match.meme"
run_oracle_case "528_json_roundtrip" "$ROOT_DIR/corpus/advanced/528_json_roundtrip.meme"
run_oracle_case "531_sets" "$ROOT_DIR/corpus/advanced/531_sets.meme"
run_oracle_case "537_records_with_collections" "$ROOT_DIR/corpus/advanced/537_records_with_collections.meme"
run_oracle_case "306_filter_slow_requests" "$ROOT_DIR/corpus/cs104/306_filter_slow_requests.meme"
run_oracle_case "361_report_select_top_n" "$ROOT_DIR/corpus/cs104/361_report_select_top_n.meme"
run_oracle_case "batch_c2_maps" "$FIXTURES_DIR/batch_c2_maps.meme"
run_oracle_case "batch_c2_map_missing_key" "$FIXTURES_DIR/batch_c2_map_missing_key.meme"
run_oracle_case "batch_c2_json_opt" "$FIXTURES_DIR/batch_c2_json_opt.meme"
run_oracle_case "batch_c2_sort_filter" "$FIXTURES_DIR/batch_c2_sort_filter.meme"
run_oracle_case "batch_c2_match" "$FIXTURES_DIR/batch_c2_match.meme"
run_negative_check_case "batch_c2_empty_map_err" "$FIXTURES_DIR/batch_c2_empty_map_err.meme"
# Note: batch_c2_set_lit_err.meme (`define s as {1, 2}`) became valid in v0.8.0 Batch 1;
# set literals are now verified end-to-end by 544_set_literals_and_int_div and 08_v080_parity_test.meme.
run_negative_check_case "batch_c2_match_dup_err" "$FIXTURES_DIR/batch_c2_match_dup_err.meme"
run_negative_check_case "batch_c2_match_nonlit_err" "$FIXTURES_DIR/batch_c2_match_nonlit_err.meme"
run_negative_check_case "batch_c2_match_noreturn_err" "$FIXTURES_DIR/batch_c2_match_noreturn_err.meme"
run_negative_check_case "batch_c2_filter_nonbool_err" "$FIXTURES_DIR/batch_c2_filter_nonbool_err.meme"
run_negative_check_case "batch_c2_sort_nonlist_err" "$FIXTURES_DIR/batch_c2_sort_nonlist_err.meme"
run_oracle_case "batch_c2_review_oracle" "$FIXTURES_DIR/batch_c2_review_oracle.meme"
run_negative_check_case "batch_c2_json_map_bool_err" "$FIXTURES_DIR/batch_c2_json_map_bool_err.meme"

# 12. Batch C3 canonical examples & oracle/negative cases
run_oracle_case "510_file_io_persistence" "$ROOT_DIR/corpus/advanced/510_file_io_persistence.meme"
run_oracle_case "521_modules" "$ROOT_DIR/corpus/advanced/521_modules/main.meme"
run_oracle_case "529_clock_and_env" "$ROOT_DIR/corpus/advanced/529_clock_and_env.meme"
run_oracle_case "530_optional_file_io" "$ROOT_DIR/corpus/advanced/530_optional_file_io.meme"
run_oracle_case "batch_c3_fs_ops" "$FIXTURES_DIR/batch_c3_fs_ops.meme"
run_oracle_case "batch_c3_fail" "$FIXTURES_DIR/batch_c3_fail.meme"
run_oracle_case "batch_c3_kw_funcs" "$FIXTURES_DIR/batch_c3_kw_funcs.meme"
run_oracle_case "batch_c3_review_fixes" "$FIXTURES_DIR/batch_c3_review_fixes.meme"
run_negative_check_case "batch_c3_fail_nonstring_err" "$FIXTURES_DIR/batch_c3_fail_nonstring_err.meme"
run_negative_check_case "batch_c3_env_nonstring_err" "$FIXTURES_DIR/batch_c3_env_nonstring_err.meme"
run_negative_check_case "batch_c3_fs_nonstring_err" "$FIXTURES_DIR/batch_c3_fs_nonstring_err.meme"

echo -n "Running native regression test: batch_c2_review_native ... "
"$TRANSPILER_BIN" transpile "$FIXTURES_DIR/batch_c2_review_native.meme" -o "$TMP_DIR/rev_nat.c"
gcc -O2 "$TMP_DIR/rev_nat.c" -lm -o "$TMP_DIR/rev_nat"
"$TMP_DIR/rev_nat" > "$TMP_DIR/rev_nat.out"
cat > "$TMP_DIR/rev_nat.exp" <<'EOF'
[1, 2, 3]
[1, 2]
[]
[]
5
9
ok
EOF
if ! diff -u "$TMP_DIR/rev_nat.exp" "$TMP_DIR/rev_nat.out" > "$TMP_DIR/diff.log"; then
    echo "FAILED (stdout mismatch)"
    cat "$TMP_DIR/diff.log"
    failed=$((failed + 1))
else
    echo "PASS"
    passed=$((passed + 1))
fi

# 13. Security audit regressions & Batch C3 review native checks (C11 trigraphs, keyword calls, symlink/FS hardening)
run_negative_check_case "security_read_json_inj" "$FIXTURES_DIR/security_read_json_inj.meme"
run_negative_check_case "security_empty_coll_inj" "$FIXTURES_DIR/security_empty_coll_inj.meme"
run_oracle_case "security_json_bounds" "$FIXTURES_DIR/security_json_bounds.meme"
rm -f "$TMP_DIR"/sec_*.json

echo -n "Running native C11 regression test: batch_c3_review_native ... "
cat > "$TMP_DIR/c3_rev_nat.meme" <<'EOF'
function join(a: String, b: String) -> String:
    return a + ":" + b

function format(n: Int) -> String:
    return "#" + text of n

define epfx: String as "MEME_"
define env_miss: String as environment variable "MEME_C3_MISS_A" or else environment variable (epfx + "C3_MISS_B") or else "chained_ok"
print env_miss

if join("a", "b") starts with "a":
    print "starts_ok"

print join("a", "b") + "|" + join ["c", "d"] with ","
print format(7) + " " + format 3.14159 with 2 decimals
define trig: String as "??/" + "plain"
print trig
EOF
"$TRANSPILER_BIN" transpile "$TMP_DIR/c3_rev_nat.meme" -o "$TMP_DIR/c3_rev_nat.c"
gcc -std=c11 -O2 "$TMP_DIR/c3_rev_nat.c" -lm -o "$TMP_DIR/c3_rev_nat"
"$TMP_DIR/c3_rev_nat" > "$TMP_DIR/c3_rev_nat.out"
cat > "$TMP_DIR/c3_rev_nat.exp" <<'EOF'
chained_ok
starts_ok
a:b|c,d
#7 3.14
??/plain
EOF
if ! diff -u "$TMP_DIR/c3_rev_nat.exp" "$TMP_DIR/c3_rev_nat.out" > "$TMP_DIR/diff.log"; then
    echo "FAILED (stdout mismatch)"
    cat "$TMP_DIR/diff.log"
    failed=$((failed + 1))
else
    echo "PASS"
    passed=$((passed + 1))
fi

# Runtime symlink & filesystem hardening check on transpiled C binary
cat > "$TMP_DIR/sec_sym.meme" <<'EOF'
record Item:
    name: String

define cmd: String as argument 1
define cwd: String as current directory
if cmd == "write":
    write file "sec_link.txt" with "pwned"
else if cmd == "append":
    append "pwned" to file "sec_link.txt"
else if cmd == "copy":
    copy file "sec_payload.txt" to "sec_link.txt"
else if cmd == "move":
    move file "sec_payload.txt" to "sec_link.txt"
else if cmd == "rename":
    rename file "sec_rn_src.txt" to "sec_link.txt"
else if cmd == "json":
    write Item(name="pwned") as json to file "sec_link.txt"
else if cmd == "dangling_write":
    write file "sec_dangling.txt" with "pwned"
else if cmd == "dangling_append":
    append "pwned" to file "sec_dangling.txt"
else if cmd == "dangling_copy":
    copy file "sec_payload.txt" to "sec_dangling.txt"
else if cmd == "rename_sep_dotdot":
    rename file "sec_rn_src.txt" to "../sec_escaped.txt"
else if cmd == "rename_sep_abs":
    rename file "sec_rn_src.txt" to "/tmp/sec_abs_escaped.txt"
else if cmd == "rename_sep_slash":
    rename file "sec_rn_src.txt" to "sub/sec_slash.txt"
else if cmd == "mkdir_file":
    create directory "sec_victim.txt"
else if cmd == "mkdir_symlink":
    create directory "sec_dir_link"
else if cmd == "ancestor_write":
    write file "sec_dir_link/escaped.txt" with "pwned"
else if cmd == "ancestor_append":
    append "pwned" to file "sec_dir_link/escaped.txt"
else if cmd == "delete_link":
    delete file "sec_link.txt"
else if cmd == "delete_ancestor":
    delete file "sec_dir_link/inside.txt"
else if cmd == "abs_ancestor_write":
    write file cwd + "/sec_dir_link/escaped.txt" with "pwned"
else if cmd == "abs_ancestor_append":
    append "pwned" to file cwd + "/sec_dir_link/escaped.txt"
else if cmd == "abs_ancestor_copy":
    copy file "sec_payload.txt" to cwd + "/sec_dir_link/escaped.txt"
else if cmd == "abs_ancestor_move":
    move file "sec_payload.txt" to cwd + "/sec_dir_link/escaped.txt"
else if cmd == "abs_ancestor_mkdir":
    create directory cwd + "/sec_dir_link/escaped_dir"
else if cmd == "abs_ancestor_delete":
    delete file cwd + "/sec_dir_link/inside.txt"
EOF
"$TRANSPILER_BIN" transpile "$TMP_DIR/sec_sym.meme" -o "$TMP_DIR/sec_sym.c"
gcc -std=c11 -O2 "$TMP_DIR/sec_sym.c" -lm -o "$TMP_DIR/sec_sym"
mkdir -p "$TMP_DIR/sec_real_dir"
echo -n "SAFE_TARGET" > "$TMP_DIR/sec_victim.txt"
echo -n "KEEP_ME" > "$TMP_DIR/sec_real_dir/inside.txt"
echo -n "pwned" > "$TMP_DIR/sec_payload.txt"
echo -n "rn_orig" > "$TMP_DIR/sec_rn_src.txt"
ln -sf "$TMP_DIR/sec_victim.txt" "$TMP_DIR/sec_link.txt"
ln -sf "$TMP_DIR/sec_missing_target.txt" "$TMP_DIR/sec_dangling.txt"
ln -sfn "$TMP_DIR/sec_real_dir" "$TMP_DIR/sec_dir_link"
for op in write append copy move rename json dangling_write dangling_append dangling_copy rename_sep_dotdot rename_sep_abs rename_sep_slash mkdir_file mkdir_symlink ancestor_write ancestor_append delete_link delete_ancestor abs_ancestor_write abs_ancestor_append abs_ancestor_copy abs_ancestor_move abs_ancestor_mkdir abs_ancestor_delete; do
    echo -n "Running symlink security test ($op) ... "
    set +e
    (cd "$TMP_DIR" && ./sec_sym "$op") >/dev/null 2>&1
    rc=$?
    set -e
    if [ "$rc" -eq 0 ] || [ "$(cat "$TMP_DIR/sec_victim.txt")" != "SAFE_TARGET" ] || [ "$(cat "$TMP_DIR/sec_real_dir/inside.txt")" != "KEEP_ME" ] || [ ! -L "$TMP_DIR/sec_link.txt" ] || [ -e "$TMP_DIR/sec_missing_target.txt" ] || [ -e "$TMP_DIR/sec_real_dir/escaped.txt" ] || [ -e "$TMP_DIR/sec_real_dir/escaped_dir" ] || [ ! -f "$TMP_DIR/sec_payload.txt" ] || [ ! -f "$TMP_DIR/sec_rn_src.txt" ]; then
        echo "FAILED ($op rc=$rc)"
        failed=$((failed + 1))
    else
        echo "PASS"
        passed=$((passed + 1))
    fi
done

# 14. Wave S1: Subprocess Execution and Process Control
run_oracle_case_stdin "542_subprocess_and_process_control" "$ROOT_DIR/corpus/advanced/542_subprocess_and_process_control.meme" ""
run_oracle_case_stdin "wave_s1_process" "$FIXTURES_DIR/wave_s1_process.meme" ""
run_oracle_case_stdin "wave_s1_cwd_env_stdin" "$FIXTURES_DIR/wave_s1_cwd_env_stdin.meme" "alpha\r\n\nbeta"
run_oracle_case_stdin "wave_s1_record_only" "$FIXTURES_DIR/wave_s1_record_only.meme" ""
run_oracle_case_stdin "wave_s1_interactive_stdin" "$FIXTURES_DIR/wave_s1_interactive_stdin.meme" "one\ntwo\nthree\n"

run_negative_check_case "wave_s1_redefine_process_result_err" "$FIXTURES_DIR/wave_s1_redefine_process_result_err.meme"
run_negative_check_case "wave_s1_redefine_mod_err" "$FIXTURES_DIR/wave_s1_redefine_mod_err/main.meme"
run_negative_check_case "wave_s1_bad_argv_err" "$FIXTURES_DIR/wave_s1_bad_argv_err.meme"
run_negative_check_case "wave_s1_bad_interactive_err" "$FIXTURES_DIR/wave_s1_bad_interactive_err.meme"
run_negative_check_case "wave_s1_bad_setenv_err" "$FIXTURES_DIR/wave_s1_bad_setenv_err.meme"
run_negative_check_case "wave_s1_bad_chdir_err" "$FIXTURES_DIR/wave_s1_bad_chdir_err.meme"
run_negative_check_case "wave_s1_bad_readline_err" "$FIXTURES_DIR/wave_s1_bad_readline_err.meme"

# Verify GCC -std=c11 -Wall -Wextra cleanliness on Wave S1 transpiled C11 output
for wf in wave_s1_process wave_s1_cwd_env_stdin wave_s1_record_only; do
    echo -n "Running C11 -Wall -Wextra check ($wf) ... "
    "$TRANSPILER_BIN" transpile "$FIXTURES_DIR/$wf.meme" -o "$TMP_DIR/${wf}_wall.c"
    wall_err=$(gcc -std=c11 -fsyntax-only -Wall -Wextra "$TMP_DIR/${wf}_wall.c" 2>&1 || true)
    if ! gcc -std=c11 -fsyntax-only -Wall -Wextra "$TMP_DIR/${wf}_wall.c" 2>/dev/null || [ -n "$wall_err" ]; then
        echo "FAILED"
        echo "$wall_err"
        failed=$((failed + 1))
    else
        echo "PASS"
        passed=$((passed + 1))
    fi
done

# Verify runtime fatal error stream & exit 1 parity for change directory / set environment variable
cat > "$TMP_DIR/s1_fatal.meme" <<'EOF'
define mode: String as argument 1
if mode == "cd_missing":
    change directory "/nonexistent/wave_s1_fatal_dir"
else if mode == "cd_blank":
    change directory "   "
else if mode == "env_eq":
    set environment variable "BAD=KEY" to "val"
else if mode == "env_empty":
    set environment variable "" to "val"
EOF
"$MEME_BIN" compile "$TMP_DIR/s1_fatal.meme" --provider heuristic --target c -o "$TMP_DIR/s1_fatal_ref.c" --lockfile "$TMP_DIR/oracle.lock"
gcc -std=c11 -O2 "$TMP_DIR/s1_fatal_ref.c" -lm -o "$TMP_DIR/s1_fatal_ref"
"$TRANSPILER_BIN" transpile "$TMP_DIR/s1_fatal.meme" -o "$TMP_DIR/s1_fatal_nat.c"
gcc -std=c11 -O2 "$TMP_DIR/s1_fatal_nat.c" -lm -o "$TMP_DIR/s1_fatal_nat"
for fmode in cd_missing cd_blank env_eq env_empty; do
    echo -n "Running Wave S1 fatal diagnostic parity ($fmode) ... "
    set +e
    "$TMP_DIR/s1_fatal_ref" "$fmode" > "$TMP_DIR/fref.out" 2> "$TMP_DIR/fref.err"
    rc_ref=$?
    "$TMP_DIR/s1_fatal_nat" "$fmode" > "$TMP_DIR/fnat.out" 2> "$TMP_DIR/fnat.err"
    rc_nat=$?
    set -e
    if [ "$rc_ref" -ne 1 ] || [ "$rc_nat" -ne 1 ] || ! diff -u "$TMP_DIR/fref.out" "$TMP_DIR/fnat.out" > "$TMP_DIR/fdiff.log" || [ -s "$TMP_DIR/fnat.err" ]; then
        echo "FAILED ($fmode rc_ref=$rc_ref rc_nat=$rc_nat)"
        cat "$TMP_DIR/fdiff.log" "$TMP_DIR/fnat.err"
        failed=$((failed + 1))
    else
        echo "PASS"
        passed=$((passed + 1))
    fi
done

# 15. Batch 4 Remediation Tests: unbuffered stdin (>5000B), .slice member, module symlinks, gated headers, FIFO JSON, trigraphs
cat > "$TMP_DIR/b4_mixed_stdin.meme" <<'EOF'
define long_line: String as read String
define long_len: Int as length of string long_line
print long_len
print char at 0 of long_line
print char at (long_len - 1) of long_line
define line2: String as read line or else "NO_LINE2"
print line2
define rc_opt: Optional<Int> as run interactive ["sh", "-c", "IFS= read -r child_l; echo child:$child_l"]
if rc_opt is not nothing:
    print value of rc_opt
define line4: String as read line or else "EOF_LINE4"
print line4
define eof_s: String as read String
print "eof_len=" + text of (length of string eof_s)
EOF
b4_long=$(printf '%5500s' '' | tr ' ' 'A')
run_oracle_case_stdin "b4_mixed_stdin" "$TMP_DIR/b4_mixed_stdin.meme" "${b4_long}\nsecond_line\nthird_for_child\nfourth_after_child\n"

cat > "$TMP_DIR/b4_slice_member.meme" <<'EOF'
record Cfg:
    slice: String

define cfg: Cfg as Cfg(slice="init.txt")
set cfg.slice to slice "xxb4_slice_out.txt" from 2 to 18
write file "b4_src.txt" with "hello-slice"
copy file "b4_src.txt" to cfg.slice
append "!" to file cfg.slice
define items: List<String> as empty List<String>
add cfg.slice to items
define alt: Cfg as Cfg(slice="unused.txt")
set alt.slice to "b4_mv_dst.txt"
move file cfg.slice to alt.slice
define got: String as read string from file alt.slice
print items[0] + ":" + got
EOF
run_oracle_case "b4_slice_member" "$TMP_DIR/b4_slice_member.meme"

cat > "$TMP_DIR/b4_trigraphs.meme" <<'EOF'
define a: String as "??/??!??=??(??)"
define b: String as "line1\t\"quote\"\\slash\n"
print a
print b
EOF
run_oracle_case "b4_trigraphs" "$TMP_DIR/b4_trigraphs.meme"
echo -n "Running Batch 4 trigraphs C11 -trigraphs -Wall -Wextra -Werror check ... "
"$TRANSPILER_BIN" transpile "$TMP_DIR/b4_trigraphs.meme" -o "$TMP_DIR/b4_tri.c"
if ! grep -qF '??' "$TMP_DIR/b4_tri.c" && gcc -std=c11 -trigraphs -Wall -Wextra -Werror -Wno-unused-function "$TMP_DIR/b4_tri.c" -o "$TMP_DIR/b4_tri_bin" -lm && [ "$("$TMP_DIR/b4_tri_bin" | head -n 1)" = "??/??!??=??(??)" ]; then
    echo "PASS"
    passed=$((passed + 1))
else
    echo "FAILED"
    failed=$((failed + 1))
fi

mkdir -p "$TMP_DIR/b4_sym_mods/real_sub"
cat > "$TMP_DIR/b4_sym_mods/real_mod.meme" <<'EOF'
function greet() -> String:
    return "hi"
EOF
cat > "$TMP_DIR/b4_sym_mods/real_sub/sub_mod.meme" <<'EOF'
function greet() -> String:
    return "sub_hi"
EOF
cat > "$TMP_DIR/b4_sym_mods/real_sub/main_dir.meme" <<'EOF'
use sub_mod
print greet()
EOF
ln -sf "$TMP_DIR/b4_sym_mods/real_mod.meme" "$TMP_DIR/b4_sym_mods/sym_mod.meme"
ln -sfn "$TMP_DIR/b4_sym_mods/real_sub" "$TMP_DIR/b4_sym_mods/sym_sub"
cat > "$TMP_DIR/b4_sym_mods/main_file.meme" <<'EOF'
use sym_mod
print greet()
EOF
for mod_entry in "$TMP_DIR/b4_sym_mods/main_file.meme" "$TMP_DIR/b4_sym_mods/sym_sub/main_dir.meme"; do
    mod_label=$(basename "$(dirname "$mod_entry")")/$(basename "$mod_entry")
    for subcmd in check transpile; do
        echo -n "Running Batch 4 module symlink rejection ($mod_label/$subcmd) ... "
        set +e
        if [ "$subcmd" = "transpile" ]; then
            "$TRANSPILER_BIN" transpile "$mod_entry" -o "$TMP_DIR/b4_sym_mods/out.c" > "$TMP_DIR/b4_mod.out" 2> "$TMP_DIR/b4_mod.err"
        else
            "$TRANSPILER_BIN" check "$mod_entry" > "$TMP_DIR/b4_mod.out" 2> "$TMP_DIR/b4_mod.err"
        fi
        mod_rc=$?
        set -e
        if [ "$mod_rc" -ne 0 ] && grep -qi "symlinked module" "$TMP_DIR/b4_mod.out" "$TMP_DIR/b4_mod.err"; then
            echo "PASS"
            passed=$((passed + 1))
        else
            echo "FAILED ($mod_label/$subcmd rc=$mod_rc)"
            cat "$TMP_DIR/b4_mod.out" "$TMP_DIR/b4_mod.err"
            failed=$((failed + 1))
        fi
    done
done
echo -n "Running Batch 4 relative module symlink dir rejection ... "
set +e
(cd "$TMP_DIR/b4_sym_mods" && "$TRANSPILER_BIN" transpile "sym_sub/main_dir.meme" -o "$TMP_DIR/b4_sym_mods/out_rel.c") > "$TMP_DIR/b4_mod.out" 2> "$TMP_DIR/b4_mod.err"
mod_rel_rc=$?
set -e
if [ "$mod_rel_rc" -ne 0 ] && grep -qi "symlinked module" "$TMP_DIR/b4_mod.out" "$TMP_DIR/b4_mod.err"; then
    echo "PASS"
    passed=$((passed + 1))
else
    echo "FAILED (rel rc=$mod_rel_rc)"
    cat "$TMP_DIR/b4_mod.out" "$TMP_DIR/b4_mod.err"
    failed=$((failed + 1))
fi

echo -n "Running Batch 4 gated headers check ... "
"$TRANSPILER_BIN" transpile "$ROOT_DIR/corpus/hello.meme" -o "$TMP_DIR/b4_plain.c"
if ! grep -q -E '<poll\.h>|<signal\.h>|<sys/wait\.h>' "$TMP_DIR/b4_plain.c" && grep -q '<poll\.h>' "$TMP_DIR/wave_s1_process_wall.c" && grep -q '<signal\.h>' "$TMP_DIR/wave_s1_process_wall.c" && grep -q '<sys/wait\.h>' "$TMP_DIR/wave_s1_process_wall.c"; then
    echo "PASS"
    passed=$((passed + 1))
else
    echo "FAILED"
    failed=$((failed + 1))
fi

echo -n "Running Batch 4 FIFO JSON rejection test ... "
mkdir -p "$TMP_DIR/b4_fifo"
mkfifo "$TMP_DIR/b4_fifo/fifo.json"
cat > "$TMP_DIR/b4_fifo_test.meme" <<'EOF'
record Item:
    name: String

define mode: String as argument 1
if mode == "rec_opt":
    define r: Item as read json record Item from file "fifo.json" or else Item(name="fallback")
    print r.name
else:
    define xs: List<String> as read json file "fifo.json" as List<String>
    print length of xs
EOF
"$TRANSPILER_BIN" transpile "$TMP_DIR/b4_fifo_test.meme" -o "$TMP_DIR/b4_fifo/a.c"
gcc -std=c11 -O2 "$TMP_DIR/b4_fifo/a.c" -lm -o "$TMP_DIR/b4_fifo/a"
set +e
fifo_out=$(cd "$TMP_DIR/b4_fifo" && timeout 3 ./a rec_opt 2>&1)
fifo_rc1=$?
(cd "$TMP_DIR/b4_fifo" && timeout 3 ./a tok_arr) >/dev/null 2>&1
fifo_rc2=$?
set -e
if [ "$fifo_rc1" -eq 0 ] && [ "$fifo_out" = "fallback" ] && [ "$fifo_rc2" -ne 0 ] && [ "$fifo_rc2" -ne 124 ]; then
    echo "PASS"
    passed=$((passed + 1))
else
    echo "FAILED (rc1=$fifo_rc1 out=$fifo_out rc2=$fifo_rc2)"
    failed=$((failed + 1))
fi

cat > "$TMP_DIR/track1_cow.meme" <<'EOF'
record Holder:
    rows: List<List<Int>>

function mutate_param(xs: List<List<Int>>, opt_r: Optional<List<Int>>) -> Int:
    append [7, 8] to xs
    define u: List<Int> as (opt_r or else [0])
    append 99 to u
    return length of xs + length of u

define row: List<Int> as [1, 2]
define grid: List<List<Int>> as empty List<List<Int>>
append row to grid
append 3 to row

define h: Holder as Holder(rows=grid)
define extracted: List<List<Int>> as h.rows
append [4, 5] to extracted
set h.rows to empty List<List<Int>>

define mp: Map<String, List<Int>> as {"a": row}
define got_m: List<Int> as mp["a"]
append 6 to got_m
for each k in mp:
    define fv: List<Int> as mp[k]
    append 10 to fv

define o_list: Optional<List<Int>> as optional row
define ret_n: Int as mutate_param(grid, o_list)
set grid[0] to row
set grid to empty List<List<Int>>

print row
print h.rows
print extracted
print mp["a"]
print value of o_list
print ret_n
print length of grid
EOF
run_oracle_case "track1_cow_parity" "$TMP_DIR/track1_cow.meme"
echo -n "Running Track 1 CoW ASan/UBSan test ... "
"$TRANSPILER_BIN" transpile "$TMP_DIR/track1_cow.meme" -o "$TMP_DIR/track1_cow.c"
if gcc -std=c11 -O1 -g -fsanitize=address,undefined "$TMP_DIR/track1_cow.c" -lm -o "$TMP_DIR/track1_cow_asan" && ASAN_OPTIONS=detect_leaks=0 "$TMP_DIR/track1_cow_asan" > "$TMP_DIR/track1_cow_asan.out"; then
    if diff -u "$TMP_DIR/a.out" "$TMP_DIR/track1_cow_asan.out"; then
        echo "PASS"
        passed=$((passed + 1))
    else
        echo "FAILED (ASan output diff)"
        failed=$((failed + 1))
    fi
else
    echo "FAILED (ASan/UBSan build or run)"
    failed=$((failed + 1))
fi

cat > "$TMP_DIR/track1_json_nested.meme" <<'EOF'
record Payload:
    scores: Map<String, Float>
    tags: Optional<List<String>>
    missing_tags: Optional<List<String>>
    buckets: Map<Int, List<String>>

write file "nested.json" with "{\"scores\":{\"alpha\":1.5,\"beta\":2.25},\"tags\":[\"one\",\"two\"],\"missing_tags\":null,\"buckets\":{\"7\":[\"x\",\"y\"]}}"
define p: Payload as read json record Payload from file "nested.json" or else Payload(scores={"z":0.0}, tags=nothing, missing_tags=nothing, buckets={0:["z"]})
print p.scores["alpha"]
print p.scores["beta"]
if p.tags is not nothing:
    print value of p.tags
print p.missing_tags is nothing
print p.buckets[7]
EOF
run_oracle_case "track1_json_nested_record" "$TMP_DIR/track1_json_nested.meme"

echo -n "Running Track 1 move/rename symlink source rejection test ... "
mkdir -p "$TMP_DIR/track1_mv_sym"
printf 'real\n' > "$TMP_DIR/track1_mv_sym/real.txt"
ln -sf "$TMP_DIR/track1_mv_sym/real.txt" "$TMP_DIR/track1_mv_sym/link.txt"
cat > "$TMP_DIR/track1_mv_sym/prog.meme" <<'EOF'
move file "link.txt" to "moved.txt"
EOF
"$TRANSPILER_BIN" transpile "$TMP_DIR/track1_mv_sym/prog.meme" -o "$TMP_DIR/track1_mv_sym/prog.c"
gcc -std=c11 -O2 "$TMP_DIR/track1_mv_sym/prog.c" -lm -o "$TMP_DIR/track1_mv_sym/prog"
set +e
(cd "$TMP_DIR/track1_mv_sym" && ./prog) >/dev/null 2>"$TMP_DIR/track1_mv_sym/err.txt"
mv_sym_rc=$?
set -e
if [ "$mv_sym_rc" -ne 0 ] && [ ! -e "$TMP_DIR/track1_mv_sym/moved.txt" ] && [ -e "$TMP_DIR/track1_mv_sym/real.txt" ]; then
    echo "PASS"
    passed=$((passed + 1))
else
    echo "FAILED (rc=$mv_sym_rc)"
    cat "$TMP_DIR/track1_mv_sym/err.txt"
    failed=$((failed + 1))
fi

cat > "$TMP_DIR/track1_syntax_fixes.meme" <<'EOF'
define s: String as read line
define n: Int as read Int with prompt "Enter: "
define xs: List<Int> as [10, 20, 30]
remove item 0 from xs
print s
print n
print xs
EOF
run_oracle_case_stdin "track1_syntax_fixes" "$TMP_DIR/track1_syntax_fixes.meme" "hello-world\n42\n"

echo -n "Running Track 1 native set-empty-list test ... "
cat > "$TMP_DIR/track1_set_empty.meme" <<'EOF'
define xs: List<String> as ["aa", "bb"]
set xs to []
print length of xs
EOF
"$TRANSPILER_BIN" transpile "$TMP_DIR/track1_set_empty.meme" -o "$TMP_DIR/track1_set_empty.c"
if gcc -std=c11 -O2 "$TMP_DIR/track1_set_empty.c" -lm -o "$TMP_DIR/track1_set_empty" && [ "$("$TMP_DIR/track1_set_empty")" = "0" ]; then
    echo "PASS"
    passed=$((passed + 1))
else
    echo "FAILED"
    failed=$((failed + 1))
fi

echo -n "Running Track 1 driver flags + sha256 + libm build test ... "
cat > "$TMP_DIR/track1_driver.meme" <<'EOF'
define h: String as sha256 of "abc"
define r: String as format 1.25 with 2 decimals
print h
print r
EOF
if MEMELANG_CFLAGS="-std=c11 -O2 -Wl,--as-needed" "$DRIVER_BIN" build "$TMP_DIR/track1_driver.meme" -o "$TMP_DIR/track1_driver_bin"; then
    drv_out=$("$TMP_DIR/track1_driver_bin")
    exp_out=$(printf 'ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad\n1.25')
    if [ "$drv_out" = "$exp_out" ]; then
        echo "PASS"
        passed=$((passed + 1))
    else
        echo "FAILED (unexpected output: $drv_out)"
        failed=$((failed + 1))
    fi
else
    echo "FAILED (driver build failed)"
    failed=$((failed + 1))
fi

# 16. Wave S2: Terminal Control, Key Input, Non-Newline Output & Millisecond Sleep
if [ -f "$ROOT_DIR/corpus/advanced/543_terminal_and_timing.meme" ]; then
    run_oracle_case_stdin "543_terminal_and_timing" "$ROOT_DIR/corpus/advanced/543_terminal_and_timing.meme" ""
fi
if [ -f "$ROOT_DIR/corpus/advanced/544_set_literals_and_int_div.meme" ]; then
    run_oracle_case_stdin "544_set_literals_and_int_div" "$ROOT_DIR/corpus/advanced/544_set_literals_and_int_div.meme" ""
fi
run_oracle_case_stdin "v080_map_neg_key" "$FIXTURES_DIR/v080_map_neg_key.meme" ""
run_negative_check_case "v080_neg_list_idx_err" "$FIXTURES_DIR/v080_neg_list_idx_err.meme"
run_negative_check_case "v080_float_int_div_err" "$FIXTURES_DIR/v080_float_int_div_err.meme"
run_negative_check_case "v080_zero_int_div_err" "$FIXTURES_DIR/v080_zero_int_div_err.meme"
run_oracle_case_stdin "wave_s2_terminal" "$FIXTURES_DIR/wave_s2_terminal.meme" "a\nb"
run_oracle_case_stdin "wave_s2_record_only" "$FIXTURES_DIR/wave_s2_record_only.meme" ""

run_negative_check_case "wave_s2_redefine_terminal_size_err" "$FIXTURES_DIR/wave_s2_redefine_terminal_size_err.meme"
run_negative_check_case "wave_s2_bad_timeout_err" "$FIXTURES_DIR/wave_s2_bad_timeout_err.meme"
run_negative_check_case "wave_s2_bad_sleep_err" "$FIXTURES_DIR/wave_s2_bad_sleep_err.meme"
run_negative_check_case "wave_s2_bare_print_raw_err" "$FIXTURES_DIR/wave_s2_bare_print_raw_err.meme"

echo -n "Running Wave S2 negative diagnostic checks ... "
s2_err1=$("$TRANSPILER_BIN" check "$FIXTURES_DIR/wave_s2_redefine_terminal_size_err.meme" 2>&1 || true)
s2_err2=$("$TRANSPILER_BIN" check "$FIXTURES_DIR/wave_s2_bad_timeout_err.meme" 2>&1 || true)
s2_err3=$("$TRANSPILER_BIN" check "$FIXTURES_DIR/wave_s2_bad_sleep_err.meme" 2>&1 || true)
s2_err4=$("$TRANSPILER_BIN" check "$FIXTURES_DIR/wave_s2_bare_print_raw_err.meme" 2>&1 || true)
if printf '%s' "$s2_err1" | grep -qF "cannot redefine built-in record TerminalSize" && \
   printf '%s' "$s2_err2" | grep -qF '`read_key` timeout must be Int' && \
   printf '%s' "$s2_err3" | grep -qF '`sleep_ms` duration must be Int' && \
   printf '%s' "$s2_err4" | grep -qF '`print without newline` requires at least one expression'; then
    echo "PASS"
    passed=$((passed + 1))
else
    echo "FAILED"
    printf 'redef=%s\ntmo=%s\nslp=%s\nbare=%s\n' "$s2_err1" "$s2_err2" "$s2_err3" "$s2_err4"
    failed=$((failed + 1))
fi

for wf in wave_s2_terminal wave_s2_record_only wave_s2_key_matrix; do
    echo -n "Running C11 -Wall -Wextra check ($wf) ... "
    "$TRANSPILER_BIN" transpile "$FIXTURES_DIR/$wf.meme" -o "$TMP_DIR/${wf}_wall.c"
    wall_err=$(gcc -std=c11 -fsyntax-only -Wall -Wextra "$TMP_DIR/${wf}_wall.c" 2>&1 || true)
    if ! gcc -std=c11 -fsyntax-only -Wall -Wextra "$TMP_DIR/${wf}_wall.c" 2>/dev/null || [ -n "$wall_err" ]; then
        echo "FAILED"
        echo "$wall_err"
        failed=$((failed + 1))
    else
        echo "PASS"
        passed=$((passed + 1))
    fi
done

echo -n "Running Wave S2 gated headers check ... "
if ! grep -q -E '<termios\.h>|<sys/ioctl\.h>|<poll\.h>' "$TMP_DIR/b4_plain.c" && \
   grep -q 'struct TerminalSize {' "$TMP_DIR/wave_s2_record_only_wall.c" && \
   ! grep -q -E '<termios\.h>|<sys/ioctl\.h>|<poll\.h>|struct ProcessResult \{' "$TMP_DIR/wave_s2_record_only_wall.c" && \
   grep -q '<poll\.h>' "$TMP_DIR/wave_s2_key_matrix_wall.c" && \
   ! grep -q -E '<termios\.h>|<sys/ioctl\.h>|<sys/wait\.h>|<signal\.h>' "$TMP_DIR/wave_s2_key_matrix_wall.c" && \
   grep -q '<termios\.h>' "$TMP_DIR/wave_s2_terminal_wall.c" && \
   grep -q '<sys/ioctl\.h>' "$TMP_DIR/wave_s2_terminal_wall.c" && \
   grep -q '<poll\.h>' "$TMP_DIR/wave_s2_terminal_wall.c" && \
   ! grep -q -E '<sys/wait\.h>|<signal\.h>' "$TMP_DIR/wave_s2_terminal_wall.c"; then
    echo "PASS"
    passed=$((passed + 1))
else
    echo "FAILED"
    failed=$((failed + 1))
fi

echo -n "Running Wave S2 piped key-decoder matrix parity ... "
"$MEME_BIN" compile "$FIXTURES_DIR/wave_s2_key_matrix.meme" --provider heuristic --target c -o "$TMP_DIR/s2_km_ref.c" --lockfile "$TMP_DIR/oracle.lock"
gcc -std=c11 -O2 "$TMP_DIR/s2_km_ref.c" -lm -o "$TMP_DIR/s2_km_ref"
"$TRANSPILER_BIN" transpile "$FIXTURES_DIR/wave_s2_key_matrix.meme" -o "$TMP_DIR/s2_km_nat.c"
gcc -std=c11 -O2 "$TMP_DIR/s2_km_nat.c" -lm -o "$TMP_DIR/s2_km_nat"
if "$PYTHON_BIN" - "$TMP_DIR/s2_km_ref" "$TMP_DIR/s2_km_nat" <<'PY'
import subprocess, sys, time, os

ref_bin, nat_bin = sys.argv[1], sys.argv[2]

chunks = [
    (b"a ~", ["a", " ", "~"]),
    (b"\r\n\t\x7f\x08\x00\x01\x03\x1a", ["enter", "enter", "tab", "backspace", "backspace", "ctrl+space", "ctrl+a", "ctrl+c", "ctrl+z"]),
    (b"\x1b[A\x1b[B\x1b[C\x1b[D\x1b[H\x1b[1~\x1b[7~\x1b[F\x1b[4~\x1b[8~", ["up", "down", "right", "left", "home", "home", "home", "end", "end", "end"]),
    (b"\x1b[2~\x1b[3~\x1b[5~\x1b[6~\x1b[Z", ["insert", "delete", "page_up", "page_down", "shift+tab"]),
    (b"\x1b[11~\x1b[12~\x1b[13~\x1b[14~\x1b[15~\x1b[17~\x1b[18~\x1b[19~\x1b[20~\x1b[21~\x1b[23~\x1b[24~", [f"f{i}" for i in range(1, 13)]),
    (b"\x1bOA\x1bOB\x1bOC\x1bOD\x1bOH\x1bOF\x1bOP\x1bOQ\x1bOR\x1bOS", ["up", "down", "right", "left", "home", "end", "f1", "f2", "f3", "f4"]),
    (b"\x1bx\x1b[999~\x1b[12345678901234A\x1b[123456789012345Z", ["alt+x", "unknown", "unknown", "unknown", "Z"]),
    (b"\xc3\xa9\xe2\x82\xac\xf0\x9f\x98\x80", ["\u00e9", "\u20ac", "\U0001f600"]),
    (b"\x1c\x80\xc0\xaf\xed\xa0\x80\xf4\x90\x80\x80\xff", ["unknown"] * 7),
    (b"\x1b\x01", ["unknown"]),
]

def run_seq(binary, payload):
    p = subprocess.run([binary], input=payload, capture_output=True, timeout=5)
    assert p.returncode == 0, f"{binary} rc={p.returncode} err={p.stderr!r}"
    return p.stdout.decode("utf-8").splitlines()

for data, expected in chunks:
    r_out = run_seq(ref_bin, data)
    n_out = run_seq(nat_bin, data)
    assert r_out == expected, f"ref mismatch for {data!r}: got {r_out!r}, exp {expected!r}"
    assert n_out == expected, f"nat mismatch for {data!r}: got {n_out!r}, exp {expected!r}"

def run_delayed(binary, seqs):
    rfd, wfd = os.pipe()
    p = subprocess.Popen([binary], stdin=rfd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    os.close(rfd)
    try:
        for s in seqs:
            os.write(wfd, s)
            time.sleep(0.055)
    finally:
        os.close(wfd)
    out, err = p.communicate(timeout=5)
    assert p.returncode == 0, f"{binary} delayed rc={p.returncode} err={err!r}"
    return out.decode("utf-8").splitlines()

delayed_seqs = [b"\x1b", b"\x1b[", b"\x1bO", b"\x1b[A"]
delayed_exp = ["escape", "alt+[", "alt+O", "up"]
r_del = run_delayed(ref_bin, delayed_seqs)
n_del = run_delayed(nat_bin, delayed_seqs)
assert r_del == delayed_exp, f"ref delayed mismatch: {r_del!r} != {delayed_exp!r}"
assert n_del == delayed_exp, f"nat delayed mismatch: {n_del!r} != {delayed_exp!r}"
PY
then
    echo "PASS"
    passed=$((passed + 1))
else
    echo "FAILED"
    failed=$((failed + 1))
fi

echo -n "Running Wave S2 flush + sleep timing test ... "
cat > "$TMP_DIR/s2_flush_sleep.meme" <<'EOF'
print without newline "START"
sleep 0 milliseconds
sleep -10 milliseconds
sleep 45 milliseconds
print without newline ":END"
EOF
"$TRANSPILER_BIN" transpile "$TMP_DIR/s2_flush_sleep.meme" -o "$TMP_DIR/s2_flush_sleep.c"
gcc -std=c11 -O2 "$TMP_DIR/s2_flush_sleep.c" -lm -o "$TMP_DIR/s2_flush_sleep"
if "$PYTHON_BIN" - "$TMP_DIR/s2_flush_sleep" <<'PY'
import subprocess, sys, time
t0 = time.monotonic()
p = subprocess.Popen([sys.argv[1]], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
first = p.stdout.read(5)
t_first = time.monotonic() - t0
rest = p.stdout.read()
t_end = time.monotonic() - t0
rc = p.wait(timeout=5)
assert rc == 0, f"rc={rc}"
assert first == b"START", f"first={first!r}"
assert rest == b":END", f"rest={rest!r}"
assert t_end >= 0.035, f"sleep too short: {t_end:.4f}s"
assert t_end - t_first >= 0.025, f"flush did not precede sleep: t_first={t_first:.4f}s t_end={t_end:.4f}s"
PY
then
    echo "PASS"
    passed=$((passed + 1))
else
    echo "FAILED"
    failed=$((failed + 1))
fi

echo -n "Running Wave S2 real-PTY + abnormal exit restore test ... "
cat > "$TMP_DIR/s2_pty.meme" <<'EOF'
define mode: String as argument 1
define tty: Bool as is terminal
define sz: TerminalSize as terminal size or else TerminalSize(rows=0, cols=0)
if tty:
    print "tty=true,rows=" + text of sz.rows + ",cols=" + text of sz.cols
else:
    print "tty=false,rows=" + text of sz.rows + ",cols=" + text of sz.cols
enter raw mode
if mode == "abort":
    exit with code 7
define k1: String as read key within 200 milliseconds or else "none"
define k2: String as read key within 200 milliseconds or else "none"
define k3: String as read key within 200 milliseconds or else "none"
define k4: String as read key within 200 milliseconds or else "none"
print "keys=" + k1 + "," + k2 + "," + k3 + "," + k4
exit raw mode
EOF
"$MEME_BIN" compile "$TMP_DIR/s2_pty.meme" --provider heuristic --target c -o "$TMP_DIR/s2_pty_ref.c" --lockfile "$TMP_DIR/oracle.lock"
gcc -std=c11 -O2 "$TMP_DIR/s2_pty_ref.c" -lm -o "$TMP_DIR/s2_pty_ref"
"$TRANSPILER_BIN" transpile "$TMP_DIR/s2_pty.meme" -o "$TMP_DIR/s2_pty_nat.c"
gcc -std=c11 -O2 "$TMP_DIR/s2_pty_nat.c" -lm -o "$TMP_DIR/s2_pty_nat"
if "$PYTHON_BIN" - "$TMP_DIR/s2_pty_ref" "$TMP_DIR/s2_pty_nat" <<'PY'
import fcntl, os, pty, select, struct, subprocess, sys, termios, time

def run_pty(binary, mode, send_seqs):
    mfd, sfd = pty.openpty()
    fcntl.ioctl(sfd, termios.TIOCSWINSZ, struct.pack("HHHH", 33, 99, 0, 0))
    orig = termios.tcgetattr(sfd)
    p = subprocess.Popen([binary, mode], stdin=sfd, stdout=sfd, stderr=sfd, close_fds=True)
    os.close(sfd)
    raw_seen = False
    opost_kept = False
    out = bytearray()
    try:
        # Wait briefly for process to enter raw mode
        deadline = time.monotonic() + 1.0
        while time.monotonic() < deadline and p.poll() is None:
            cur = termios.tcgetattr(mfd)
            if (cur[3] & termios.ICANON) == 0 and (cur[3] & termios.ECHO) == 0:
                raw_seen = True
                opost_kept = (cur[1] & termios.OPOST) != 0 and (cur[1] & termios.ONLCR) != 0
                break
            time.sleep(0.01)
        for s in send_seqs:
            if p.poll() is not None:
                break
            os.write(mfd, s)
            time.sleep(0.055)
        end_d = time.monotonic() + 3.0
        while time.monotonic() < end_d:
            r, _, _ = select.select([mfd], [], [], 0.05)
            if r:
                try:
                    chunk = os.read(mfd, 4096)
                except OSError:
                    break
                if not chunk:
                    break
                out.extend(chunk)
            elif p.poll() is not None:
                break
        rc = p.wait(timeout=3)
        after = termios.tcgetattr(mfd)
    finally:
        os.close(mfd)
    return rc, out.decode("utf-8", errors="replace").replace("\r\n", "\n"), orig, after, raw_seen, opost_kept

for label, binary in [("ref", sys.argv[1]), ("nat", sys.argv[2])]:
    rc, out, orig, after, raw_seen, opost_kept = run_pty(binary, "normal", [b"\x1b[A", b"\x1b", b"\x1b[", b"\x1bO"])
    assert rc == 0, f"{label} normal rc={rc} out={out!r}"
    assert raw_seen and opost_kept, f"{label} normal raw_seen={raw_seen} opost_kept={opost_kept}"
    assert after == orig, f"{label} normal termios not restored"
    assert "tty=true,rows=33,cols=99" in out, f"{label} normal missing size: {out!r}"
    assert "keys=up,escape,alt+[,alt+O" in out, f"{label} normal missing keys: {out!r}"

    rc_a, out_a, orig_a, after_a, raw_a, opost_a = run_pty(binary, "abort", [])
    assert rc_a == 7, f"{label} abort rc={rc_a} out={out_a!r}"
    assert after_a == orig_a, f"{label} abort termios NOT restored!"
    assert "tty=true,rows=33,cols=99" in out_a, f"{label} abort missing size: {out_a!r}"
PY
then
    echo "PASS"
    passed=$((passed + 1))
else
    echo "FAILED"
    failed=$((failed + 1))
fi

echo ""
echo "=== Wave S3A: Core & Transcendental Math Builtins ==="
run_oracle_case "wave_s3a_math" "$ROOT_DIR/corpus/advanced/545_math_builtins.meme"

cat > "$TMP_DIR/s3a_neg_redef.meme" <<'EOF'
function sqrt(x: Float) -> Float:
    return x
EOF
run_negative_check_case "wave_s3a_redef_sqrt" "$TMP_DIR/s3a_neg_redef.meme"

cat > "$TMP_DIR/s3a_neg_mix.meme" <<'EOF'
define x: Int as min(1, 2.0)
EOF
run_negative_check_case "wave_s3a_mix_min" "$TMP_DIR/s3a_neg_mix.meme"

for case_spec in \
    "sqrt_neg|print sqrt(-1.0)|Error: sqrt requires non-negative value" \
    "log_zero|print log(0.0)|Error: log requires positive value" \
    "clamp_bad|print clamp(5, 10, 1)|Error: clamp requires low <= high"
do
    IFS='|' read -r cname csrc cmsg <<< "$case_spec"
    echo -n "Running native math domain error: wave_s3a_${cname} ... "
    printf '%s\n' "$csrc" > "$TMP_DIR/s3a_${cname}.meme"
    "$TRANSPILER_BIN" transpile "$TMP_DIR/s3a_${cname}.meme" -o "$TMP_DIR/s3a_${cname}.c"
    gcc -std=c11 -O2 "$TMP_DIR/s3a_${cname}.c" -lm -o "$TMP_DIR/s3a_${cname}_bin"
    set +e
    err_out="$("$TMP_DIR/s3a_${cname}_bin" 2>&1)"
    err_rc=$?
    set -e
    if [ "$err_rc" -eq 1 ] && echo "$err_out" | grep -qF "$cmsg"; then
        echo "PASS"
        passed=$((passed + 1))
    else
        echo "FAILED (rc=$err_rc out='$err_out')"
        failed=$((failed + 1))
    fi
done

echo ""
echo "=== Wave S3B: Seeded PRNG & OS-Backed CSPRNG ==="
run_oracle_case "546_random_and_csprng" "$ROOT_DIR/corpus/advanced/546_random_and_csprng.meme"

if [ -x "$ROOT_DIR/build/bin/meme-tools" ]; then
    echo -n "Running Wave S3B emit roundtrip: 546_random_and_csprng ... "
    "$ROOT_DIR/build/bin/meme-tools" emit "$ROOT_DIR/corpus/advanced/546_random_and_csprng.meme" > "$TMP_DIR/s3b_emit_546.meme"
    if "$TRANSPILER_BIN" check "$TMP_DIR/s3b_emit_546.meme" > "$TMP_DIR/s3b_emit_chk.log" 2>&1 && \
       "$DRIVER_BIN" run "$ROOT_DIR/corpus/advanced/546_random_and_csprng.meme" > "$TMP_DIR/s3b_orig_546.out" && \
       "$DRIVER_BIN" run "$TMP_DIR/s3b_emit_546.meme" > "$TMP_DIR/s3b_emit_546.out" && \
       diff -u "$TMP_DIR/s3b_orig_546.out" "$TMP_DIR/s3b_emit_546.out" > "$TMP_DIR/s3b_emit_diff.log"; then
        echo "PASS"
        passed=$((passed + 1))
    else
        echo "FAILED"
        cat "$TMP_DIR/s3b_emit_chk.log" "$TMP_DIR/s3b_emit_diff.log"
        failed=$((failed + 1))
    fi
fi

cat > "$TMP_DIR/s3b_neg_hex.meme" <<'EOF'
define h: String as secure random hex -1
EOF
run_negative_check_case "wave_s3b_neg_hex" "$TMP_DIR/s3b_neg_hex.meme"

cat > "$TMP_DIR/s3b_neg_int_range.meme" <<'EOF'
define n: Int as random integer between 10 and 2
EOF
run_negative_check_case "wave_s3b_neg_int_range" "$TMP_DIR/s3b_neg_int_range.meme"

for case_spec in \
    "float_range|define lo: Float as 5.0\ndefine hi: Float as 1.0\nprint random float between lo and hi|Error: random float range invalid" \
    "int_range|define lo: Int as 10\ndefine hi: Int as 2\nprint random integer between lo and hi|Error: random integer range invalid" \
    "sec_hex_neg|define n: Int as -1\nprint secure random hex n|Error: secure random byte count out of range (0..1048576)" \
    "sec_hex_big|define n: Int as 1048577\nprint secure random hex n|Error: secure random byte count out of range (0..1048576)" \
    "sec_int_range|define lo: Int as 10\ndefine hi: Int as 2\nprint secure random integer between lo and hi|Error: secure random range invalid"
do
    IFS='|' read -r cname csrc cmsg <<< "$case_spec"
    echo -n "Running native random error: wave_s3b_${cname} ... "
    printf '%b\n' "$csrc" > "$TMP_DIR/s3b_${cname}.meme"
    "$TRANSPILER_BIN" transpile "$TMP_DIR/s3b_${cname}.meme" -o "$TMP_DIR/s3b_${cname}.c"
    gcc -std=c11 -O2 "$TMP_DIR/s3b_${cname}.c" -lm -o "$TMP_DIR/s3b_${cname}_bin"
    set +e
    err_out="$("$TMP_DIR/s3b_${cname}_bin" 2>&1)"
    err_rc=$?
    set -e
    if [ "$err_rc" -eq 1 ] && echo "$err_out" | grep -qF "$cmsg"; then
        echo "PASS"
        passed=$((passed + 1))
    else
        echo "FAILED (rc=$err_rc out='$err_out')"
        failed=$((failed + 1))
    fi
done

echo ""
echo "=== Wave S3C-1: First-Class Bytes, Binary I/O, Streaming SHA-256 & Base64 ==="
run_oracle_case "547_bytes_and_binary_io" "$ROOT_DIR/corpus/advanced/547_bytes_and_binary_io.meme"

if [ -x "$ROOT_DIR/build/bin/meme-tools" ]; then
    echo -n "Running Wave S3C-1 emit roundtrip: 547_bytes_and_binary_io ... "
    "$ROOT_DIR/build/bin/meme-tools" emit "$ROOT_DIR/corpus/advanced/547_bytes_and_binary_io.meme" > "$TMP_DIR/s3c_emit_547.meme"
    if "$TRANSPILER_BIN" check "$TMP_DIR/s3c_emit_547.meme" > "$TMP_DIR/s3c_emit_chk.log" 2>&1 && \
       (cd "$TMP_DIR" && "$DRIVER_BIN" run "$ROOT_DIR/corpus/advanced/547_bytes_and_binary_io.meme") > "$TMP_DIR/s3c_orig_547.out" && \
       (cd "$TMP_DIR" && "$DRIVER_BIN" run "$TMP_DIR/s3c_emit_547.meme") > "$TMP_DIR/s3c_emit_547.out" && \
       diff -u "$TMP_DIR/s3c_orig_547.out" "$TMP_DIR/s3c_emit_547.out" > "$TMP_DIR/s3c_emit_diff.log"; then
        echo "PASS"
        passed=$((passed + 1))
    else
        echo "FAILED"
        cat "$TMP_DIR/s3c_emit_chk.log" "$TMP_DIR/s3c_emit_diff.log"
        failed=$((failed + 1))
    fi
fi

cat > "$TMP_DIR/s3c_neg_size.meme" <<'EOF'
define b: Bytes as bytes of size -1
EOF
run_negative_check_case "wave_s3c_neg_size" "$TMP_DIR/s3c_neg_size.meme"

cat > "$TMP_DIR/s3c_neg_idx.meme" <<'EOF'
define b: Bytes as bytes of size 4
print b[-1]
EOF
run_negative_check_case "wave_s3c_neg_idx" "$TMP_DIR/s3c_neg_idx.meme"

cat > "$TMP_DIR/s3c_set_bytes.meme" <<'EOF'
define s: Set<Bytes> as empty Set<Bytes>
EOF
run_negative_check_case "wave_s3c_set_bytes" "$TMP_DIR/s3c_set_bytes.meme"

cat > "$TMP_DIR/s3c_set_rec_bytes.meme" <<'EOF'
record P:
    data: Bytes
define s: Set<P> as empty Set<P>
EOF
run_negative_check_case "wave_s3c_set_rec_bytes" "$TMP_DIR/s3c_set_rec_bytes.meme"

cat > "$TMP_DIR/s3c_set_rec_bytes_tr.meme" <<'EOF'
record Inner:
    data: Bytes
record Outer:
    inner: Inner
define s: Set<Outer> as empty Set<Outer>
EOF
run_negative_check_case "wave_s3c_set_rec_bytes_transitive" "$TMP_DIR/s3c_set_rec_bytes_tr.meme"

cat > "$TMP_DIR/s3c_shadow.meme" <<'EOF'
define bytes: String as "abc"
define file: String as "hello"
print length of bytes == 3
print slice bytes from 1 to 3
print sha256 of file
EOF
echo -n "Running Wave S3C-1 contextual shadowing ... "
"$TRANSPILER_BIN" transpile "$TMP_DIR/s3c_shadow.meme" -o "$TMP_DIR/s3c_shadow.c"
gcc -std=c11 -O2 "$TMP_DIR/s3c_shadow.c" -lm -o "$TMP_DIR/s3c_shadow_bin"
set +e
shadow_out="$("$TMP_DIR/s3c_shadow_bin" 2>&1)"
shadow_rc=$?
set -e
if [ "$shadow_rc" -eq 0 ] && echo "$shadow_out" | grep -qF "true" && echo "$shadow_out" | grep -qF "bc" && echo "$shadow_out" | grep -qF "2cf24dba5fb0a30e26e83b2ac5b9e29e1b161e5c1fa7425e73043362938b9824"; then
    echo "PASS"
    passed=$((passed + 1))
else
    echo "FAILED (rc=$shadow_rc out='$shadow_out')"
    failed=$((failed + 1))
fi

cat > "$TMP_DIR/s3c_cow.meme" <<'EOF'
record Box:
    data: Bytes
define orig: Bytes as bytes from string "abc"
define lst: List<Bytes> as [orig]
define mp: Map<String, Bytes> as {"k": orig}
define bx: Box as Box(data=orig)
define opt_b: Optional<Bytes> as optional orig
set orig[0] to 88
print orig[0], lst[0][0], mp["k"][0], bx.data[0], (value of opt_b)[0]
EOF
echo -n "Running Wave S3C-1 CoW containers ... "
"$TRANSPILER_BIN" transpile "$TMP_DIR/s3c_cow.meme" -o "$TMP_DIR/s3c_cow.c"
gcc -std=c11 -O2 "$TMP_DIR/s3c_cow.c" -lm -o "$TMP_DIR/s3c_cow_bin"
set +e
cow_out="$("$TMP_DIR/s3c_cow_bin" 2>&1)"
cow_rc=$?
set -e
if [ "$cow_rc" -eq 0 ] && [ "$cow_out" = "88 97 97 97 97" ]; then
    echo "PASS"
    passed=$((passed + 1))
else
    echo "FAILED (rc=$cow_rc out='$cow_out')"
    failed=$((failed + 1))
fi

if [ -x "$ROOT_DIR/build/bin/meme-tools" ]; then
    cat > "$TMP_DIR/s3c_prec.meme" <<'EOF'
define b: Bytes as bytes of size (1 + 2)
define a: String as "aGVs"
define c: String as "bG8="
define d: Optional<Bytes> as base64 decode (a + c)
define sl: Bytes as slice bytes (value of d) from (0 + 1) to (1 + 2)
print length of bytes b, hex of bytes sl
EOF
    echo -n "Running Wave S3C-1 emit precedence roundtrip ... "
    "$ROOT_DIR/build/bin/meme-tools" emit "$TMP_DIR/s3c_prec.meme" > "$TMP_DIR/s3c_prec_emit.meme"
    if "$TRANSPILER_BIN" check "$TMP_DIR/s3c_prec_emit.meme" > "$TMP_DIR/s3c_prec_chk.log" 2>&1 && \
       (cd "$TMP_DIR" && "$DRIVER_BIN" run "$TMP_DIR/s3c_prec.meme") > "$TMP_DIR/s3c_prec_orig.out" && \
       (cd "$TMP_DIR" && "$DRIVER_BIN" run "$TMP_DIR/s3c_prec_emit.meme") > "$TMP_DIR/s3c_prec_emit.out" && \
       diff -u "$TMP_DIR/s3c_prec_orig.out" "$TMP_DIR/s3c_prec_emit.out" > "$TMP_DIR/s3c_prec_diff.log"; then
        echo "PASS"
        passed=$((passed + 1))
    else
        echo "FAILED"
        cat "$TMP_DIR/s3c_prec_chk.log" "$TMP_DIR/s3c_prec_diff.log"
        failed=$((failed + 1))
    fi
fi

cat > "$TMP_DIR/s3c_map_key_bytes.meme" <<'EOF'
define m: Map<Bytes, Int> as empty Map<Bytes, Int>
EOF
run_negative_check_case "wave_s3c_map_key_bytes" "$TMP_DIR/s3c_map_key_bytes.meme"

cat > "$TMP_DIR/s3c_order_bytes.meme" <<'EOF'
define a: Bytes as bytes of size 2
define b: Bytes as bytes of size 2
print a < b
EOF
run_negative_check_case "wave_s3c_order_bytes" "$TMP_DIR/s3c_order_bytes.meme"

cat > "$TMP_DIR/s3c_neg_chunk.meme" <<'EOF'
define c: Optional<Bytes> as read -1 bytes from file "x.bin" at 0
EOF
run_negative_check_case "wave_s3c_neg_chunk" "$TMP_DIR/s3c_neg_chunk.meme"

for case_spec in \
    "oob_idx|define b: Bytes as bytes of size 2\nprint b[2]|Error: bytes index out of range" \
    "byte_val_hi|define b: Bytes as bytes from list [256]\nprint b|Error: byte value out of range (0..255)" \
    "size_neg_rt|define n: Int as -1\nprint bytes of size n|Error: bytes size out of range (0..268435456)"
do
    IFS='|' read -r cname csrc cmsg <<< "$case_spec"
    echo -n "Running native bytes error: wave_s3c_${cname} ... "
    printf '%b\n' "$csrc" > "$TMP_DIR/s3c_${cname}.meme"
    "$TRANSPILER_BIN" transpile "$TMP_DIR/s3c_${cname}.meme" -o "$TMP_DIR/s3c_${cname}.c"
    gcc -std=c11 -O2 "$TMP_DIR/s3c_${cname}.c" -lm -o "$TMP_DIR/s3c_${cname}_bin"
    set +e
    err_out="$("$TMP_DIR/s3c_${cname}_bin" 2>&1)"
    err_rc=$?
    set -e
    if [ "$err_rc" -eq 1 ] && echo "$err_out" | grep -qF "$cmsg"; then
        echo "PASS"
        passed=$((passed + 1))
    else
        echo "FAILED (rc=$err_rc out='$err_out')"
        failed=$((failed + 1))
    fi
done

# Symlink rejection for read bytes / sha256 of file / write bytes
echo -n "Running Wave S3C-1 symlink hardening ... "
mkdir -p "$TMP_DIR/s3c_sym"
printf 'secret' > "$TMP_DIR/s3c_sym/real.bin"
ln -sfn "$TMP_DIR/s3c_sym/real.bin" "$TMP_DIR/s3c_sym/link.bin"
cat > "$TMP_DIR/s3c_sym/test.meme" <<'EOF'
define rb: Optional<Bytes> as read bytes from file "link.bin"
assert rb is nothing
define sh: Optional<String> as sha256 of file "link.bin"
assert sh is nothing
print "sym_read_ok"
EOF
cat > "$TMP_DIR/s3c_sym/write_link.meme" <<'EOF'
write bytes (bytes from string "x") to file "link.bin"
EOF
"$TRANSPILER_BIN" transpile "$TMP_DIR/s3c_sym/test.meme" -o "$TMP_DIR/s3c_sym/test.c"
gcc -std=c11 -O2 "$TMP_DIR/s3c_sym/test.c" -lm -o "$TMP_DIR/s3c_sym/test_bin"
"$TRANSPILER_BIN" transpile "$TMP_DIR/s3c_sym/write_link.meme" -o "$TMP_DIR/s3c_sym/write_link.c"
gcc -std=c11 -O2 "$TMP_DIR/s3c_sym/write_link.c" -lm -o "$TMP_DIR/s3c_sym/write_link_bin"
set +e
sym_r_out="$(cd "$TMP_DIR/s3c_sym" && ./test_bin 2>&1)"
sym_r_rc=$?
sym_w_out="$(cd "$TMP_DIR/s3c_sym" && ./write_link_bin 2>&1)"
sym_w_rc=$?
set -e
if [ "$sym_r_rc" -eq 0 ] && echo "$sym_r_out" | grep -qF "sym_read_ok" && [ "$sym_w_rc" -eq 1 ] && echo "$sym_w_out" | grep -qF "Error writing file:"; then
    echo "PASS"
    passed=$((passed + 1))
else
    echo "FAILED (r_rc=$sym_r_rc r_out='$sym_r_out' w_rc=$sym_w_rc w_out='$sym_w_out')"
    failed=$((failed + 1))
fi

echo ""
echo "=== Wave S3C-2: First-Class FloatBuffer ==="
run_oracle_case "548_float_buffer" "$ROOT_DIR/corpus/advanced/548_float_buffer.meme"

if [ -x "$ROOT_DIR/build/bin/meme-tools" ]; then
    echo -n "Running Wave S3C-2 emit roundtrip: 548_float_buffer ... "
    "$ROOT_DIR/build/bin/meme-tools" emit "$ROOT_DIR/corpus/advanced/548_float_buffer.meme" > "$TMP_DIR/s3c2_emit_548.meme"
    if "$TRANSPILER_BIN" check "$TMP_DIR/s3c2_emit_548.meme" > "$TMP_DIR/s3c2_emit_chk.log" 2>&1 && \
       (cd "$TMP_DIR" && "$DRIVER_BIN" run "$ROOT_DIR/corpus/advanced/548_float_buffer.meme") > "$TMP_DIR/s3c2_orig_548.out" && \
       (cd "$TMP_DIR" && "$DRIVER_BIN" run "$TMP_DIR/s3c2_emit_548.meme") > "$TMP_DIR/s3c2_emit_548.out" && \
       diff -u "$TMP_DIR/s3c2_orig_548.out" "$TMP_DIR/s3c2_emit_548.out" > "$TMP_DIR/s3c2_emit_diff.log"; then
        echo "PASS"
        passed=$((passed + 1))
    else
        echo "FAILED"
        cat "$TMP_DIR/s3c2_emit_chk.log" "$TMP_DIR/s3c2_emit_diff.log"
        failed=$((failed + 1))
    fi
fi

cat > "$TMP_DIR/s3c2_neg_size.meme" <<'EOF'
define f: FloatBuffer as float buffer of size -1
EOF
run_negative_check_case "wave_s3c2_neg_size" "$TMP_DIR/s3c2_neg_size.meme"

cat > "$TMP_DIR/s3c2_neg_idx.meme" <<'EOF'
define f: FloatBuffer as float buffer of size 2
print f[-1]
EOF
run_negative_check_case "wave_s3c2_neg_idx" "$TMP_DIR/s3c2_neg_idx.meme"

cat > "$TMP_DIR/s3c2_set_fbuf.meme" <<'EOF'
define s: Set<FloatBuffer> as empty Set<FloatBuffer>
EOF
run_negative_check_case "wave_s3c2_set_fbuf" "$TMP_DIR/s3c2_set_fbuf.meme"

cat > "$TMP_DIR/s3c2_map_key_fbuf.meme" <<'EOF'
define m: Map<FloatBuffer, Int> as empty Map<FloatBuffer, Int>
EOF
run_negative_check_case "wave_s3c2_map_key_fbuf" "$TMP_DIR/s3c2_map_key_fbuf.meme"

cat > "$TMP_DIR/s3c2_order_fbuf.meme" <<'EOF'
define a: FloatBuffer as empty FloatBuffer
define b: FloatBuffer as empty FloatBuffer
print a < b
EOF
run_negative_check_case "wave_s3c2_order_fbuf" "$TMP_DIR/s3c2_order_fbuf.meme"

cat > "$TMP_DIR/s3c2_int_assign.meme" <<'EOF'
define f: FloatBuffer as float buffer of size 2
set f[0] to 1
EOF
run_negative_check_case "wave_s3c2_int_assign" "$TMP_DIR/s3c2_int_assign.meme"

cat > "$TMP_DIR/s3c2_set_rec_tr.meme" <<'EOF'
record Inner:
    fb: FloatBuffer
record Outer:
    inner: Inner
define s: Set<Outer> as empty Set<Outer>
EOF
run_negative_check_case "wave_s3c2_set_rec_transitive" "$TMP_DIR/s3c2_set_rec_tr.meme"

cat > "$TMP_DIR/s3c2_empty_list_unannot.meme" <<'EOF'
define xs as empty List<FloatBuffer>
print length of xs
EOF
echo -n "Running Wave S3C-2 unannotated empty List<FloatBuffer> ... "
"$TRANSPILER_BIN" transpile "$TMP_DIR/s3c2_empty_list_unannot.meme" -o "$TMP_DIR/s3c2_empty_list_unannot.c"
gcc -std=c11 -O2 "$TMP_DIR/s3c2_empty_list_unannot.c" -lm -o "$TMP_DIR/s3c2_empty_list_unannot_bin"
set +e
ul_out="$("$TMP_DIR/s3c2_empty_list_unannot_bin" 2>&1)"
ul_rc=$?
set -e
if [ "$ul_rc" -eq 0 ] && [ "$ul_out" = "0" ]; then
    echo "PASS"
    passed=$((passed + 1))
else
    echo "FAILED (rc=$ul_rc out='$ul_out')"
    failed=$((failed + 1))
fi

cat > "$TMP_DIR/s3c2_nested_cow.meme" <<'EOF'
define sum: Int as 4
define dot: Int as 2
define a: FloatBuffer as float buffer from list [1.0, 2.0]
define xs: List<FloatBuffer> as [a]
for each fb in xs:
    set fb[0] to 99.0
define sl: FloatBuffer as slice float buffer of size 3 from 0 to 1
print sum, dot, length of float buffer of size 3, length of sl, xs[0][0], a[0]
EOF
echo -n "Running Wave S3C-2 nested ctor, pre-declared shadow & foreach CoW ... "
"$TRANSPILER_BIN" transpile "$TMP_DIR/s3c2_nested_cow.meme" -o "$TMP_DIR/s3c2_nested_cow.c"
gcc -std=c11 -O2 "$TMP_DIR/s3c2_nested_cow.c" -lm -o "$TMP_DIR/s3c2_nested_cow_bin"
set +e
nc_out="$("$TMP_DIR/s3c2_nested_cow_bin" 2>&1)"
nc_rc=$?
set -e
if [ "$nc_rc" -eq 0 ] && [ "$nc_out" = "4 2 3 1 1 1" ]; then
    echo "PASS"
    passed=$((passed + 1))
else
    echo "FAILED (rc=$nc_rc out='$nc_out')"
    failed=$((failed + 1))
fi

if [ -x "$ROOT_DIR/build/bin/memesh" ]; then
    echo -n "Running Wave S3C-2 memesh smoke: 548_float_buffer ... "
    mkdir -p "$TMP_DIR/s3c2_memesh"
    set +e
    ms_out="$(cd "$TMP_DIR/s3c2_memesh" && "$ROOT_DIR/build/bin/memesh" "$ROOT_DIR/corpus/advanced/548_float_buffer.meme" 2>&1)"
    ms_rc=$?
    set -e
    if [ "$ms_rc" -eq 0 ] && echo "$ms_out" | grep -qF "fbuf_ok"; then
        echo "PASS"
        passed=$((passed + 1))
    else
        echo "FAILED (rc=$ms_rc out='$ms_out')"
        failed=$((failed + 1))
    fi
fi

for case_spec in \
    "size_neg_rt|define n: Int as -1\nprint float buffer of size n|Error: float buffer size out of range (0..33554432)" \
    "oob_get|define f: FloatBuffer as float buffer of size 2\nprint f[2]|Error: float buffer index out of range" \
    "oob_set|define f: FloatBuffer as float buffer of size 2\nset f[2] to 1.0|Error: float buffer index out of range" \
    "dot_len|define a: FloatBuffer as float buffer of size 2\ndefine b: FloatBuffer as float buffer of size 3\nprint dot product of a and b|Error: float buffer length mismatch"
do
    IFS='|' read -r cname csrc cmsg <<< "$case_spec"
    echo -n "Running native fbuf error: wave_s3c2_${cname} ... "
    printf '%b\n' "$csrc" > "$TMP_DIR/s3c2_${cname}.meme"
    "$TRANSPILER_BIN" transpile "$TMP_DIR/s3c2_${cname}.meme" -o "$TMP_DIR/s3c2_${cname}.c"
    gcc -std=c11 -O2 "$TMP_DIR/s3c2_${cname}.c" -lm -o "$TMP_DIR/s3c2_${cname}_bin"
    set +e
    err_out="$("$TMP_DIR/s3c2_${cname}_bin" 2>&1)"
    err_rc=$?
    set -e
    if [ "$err_rc" -eq 1 ] && echo "$err_out" | grep -qF "$cmsg"; then
        echo "PASS"
        passed=$((passed + 1))
    else
        echo "FAILED (rc=$err_rc out='$err_out')"
        failed=$((failed + 1))
    fi
done

echo ""
echo "Running Wave S3D native oracle & static checks ... "
echo -n "Running native oracle: 549_file_stat_and_monotonic_clock ... "
"$TRANSPILER_BIN" transpile "$ROOT_DIR/corpus/advanced/549_file_stat_and_monotonic_clock.meme" -o "$TMP_DIR/s3d_549.c"
gcc -std=c11 -O2 "$TMP_DIR/s3d_549.c" -lm -o "$TMP_DIR/s3d_549_bin"
mkdir -p "$TMP_DIR/s3d_549_run"
set +e
s3d_out="$(cd "$TMP_DIR/s3d_549_run" && "$TMP_DIR/s3d_549_bin" 2>&1)"
s3d_rc=$?
set -e
if [ "$s3d_rc" -eq 0 ] && [ "$s3d_out" = "$(printf 'file_sz=11 link=true esc=false ctx=28\nstat_clock_ok')" ]; then
    echo "PASS"
    passed=$((passed + 1))
else
    echo "FAILED (rc=$s3d_rc out='$s3d_out')"
    failed=$((failed + 1))
fi

echo -n "Running native negative check: redefine FileStat ... "
printf 'record FileStat:\n    size: Int\n' > "$TMP_DIR/s3d_redef.meme"
set +e
"$TRANSPILER_BIN" check "$TMP_DIR/s3d_redef.meme" >/dev/null 2>&1
redef_rc=$?
set -e
if [ "$redef_rc" -ne 0 ]; then
    echo "PASS"
    passed=$((passed + 1))
else
    echo "FAILED (expected non-zero exit)"
    failed=$((failed + 1))
fi

echo -n "Running Wave S3D standalone is within & symlink dotdot escape ... "
mkdir -p "$TMP_DIR/s3d_dd/root" "$TMP_DIR/s3d_dd/outside/deep"
printf 'in' > "$TMP_DIR/s3d_dd/root/ok.txt"
printf 'out' > "$TMP_DIR/s3d_dd/outside/ok.txt"
ln -sfn "$TMP_DIR/s3d_dd/outside/deep" "$TMP_DIR/s3d_dd/root/sub"
cat > "$TMP_DIR/s3d_within_only.meme" <<'EOF'
print "." is within "/" == true
EOF
cat > "$TMP_DIR/s3d_dotdot.meme" <<EOF
define rp_sym: Optional<String> as realpath of "$TMP_DIR/s3d_dd/root/sub/../ok.txt"
define rp_out: Optional<String> as realpath of "$TMP_DIR/s3d_dd/outside/ok.txt"
assert rp_sym is not nothing
assert rp_out is not nothing
assert (value of rp_sym) == (value of rp_out)
assert not ("$TMP_DIR/s3d_dd/root/sub/../ok.txt" is within "$TMP_DIR/s3d_dd/root")
assert (realpath of "$TMP_DIR/s3d_dd/root/no_such_dir/../ok.txt") is nothing
assert not ("$TMP_DIR/s3d_dd/root/no_such_dir/../ok.txt" is within "$TMP_DIR/s3d_dd/root")
print "s3d_dd_ok"
EOF
"$TRANSPILER_BIN" transpile "$TMP_DIR/s3d_within_only.meme" -o "$TMP_DIR/s3d_within_only.c"
gcc -std=c11 -O2 "$TMP_DIR/s3d_within_only.c" -lm -o "$TMP_DIR/s3d_within_only_bin"
"$TRANSPILER_BIN" transpile "$TMP_DIR/s3d_dotdot.meme" -o "$TMP_DIR/s3d_dotdot.c"
gcc -std=c11 -O2 "$TMP_DIR/s3d_dotdot.c" -lm -o "$TMP_DIR/s3d_dotdot_bin"
set +e
wo_out="$("$TMP_DIR/s3d_within_only_bin" 2>&1)"
wo_rc=$?
dd_out="$("$TMP_DIR/s3d_dotdot_bin" 2>&1)"
dd_rc=$?
set -e
if [ "$wo_rc" -eq 0 ] && [ "$wo_out" = "true" ] && [ "$dd_rc" -eq 0 ] && [ "$dd_out" = "s3d_dd_ok" ]; then
    echo "PASS"
    passed=$((passed + 1))
else
    echo "FAILED (wo_rc=$wo_rc wo_out='$wo_out' dd_rc=$dd_rc dd_out='$dd_out')"
    failed=$((failed + 1))
fi

if [ -x "$ROOT_DIR/build/bin/meme-tools" ]; then
    echo -n "Running native emit roundtrip: wave_s3d ... "
    cat > "$TMP_DIR/s3d_emit.meme" <<'EOF'
define s: Optional<FileStat> as file stat "a.txt"
define r: Optional<String> as realpath of "a.txt"
define w: Bool as "a.txt" is within "."
define t0: Int as monotonic ms
define t1: Int as monotonic milliseconds
print "ok"
EOF
    if "$ROOT_DIR/build/bin/meme-tools" emit "$TMP_DIR/s3d_emit.meme" > "$TMP_DIR/s3d_emit_out.meme" 2>&1 \
        && grep -qF "file stat" "$TMP_DIR/s3d_emit_out.meme" \
        && grep -qF "realpath of" "$TMP_DIR/s3d_emit_out.meme" \
        && grep -qF "is within" "$TMP_DIR/s3d_emit_out.meme" \
        && grep -qF "monotonic ms" "$TMP_DIR/s3d_emit_out.meme" \
        && "$TRANSPILER_BIN" check "$TMP_DIR/s3d_emit_out.meme" >/dev/null 2>&1; then
        echo "PASS"
        passed=$((passed + 1))
    else
        echo "FAILED"
        cat "$TMP_DIR/s3d_emit_out.meme"
        failed=$((failed + 1))
    fi

    echo -n "Running Wave S3D emit roundtrip: 549_file_stat_and_monotonic_clock ... "
    "$ROOT_DIR/build/bin/meme-tools" emit "$ROOT_DIR/corpus/advanced/549_file_stat_and_monotonic_clock.meme" > "$TMP_DIR/s3d_emit_549.meme"
    if "$TRANSPILER_BIN" check "$TMP_DIR/s3d_emit_549.meme" > "$TMP_DIR/s3d_emit_chk.log" 2>&1 && \
       (cd "$TMP_DIR" && "$DRIVER_BIN" run "$ROOT_DIR/corpus/advanced/549_file_stat_and_monotonic_clock.meme") > "$TMP_DIR/s3d_orig_549.out" && \
       (cd "$TMP_DIR" && "$DRIVER_BIN" run "$TMP_DIR/s3d_emit_549.meme") > "$TMP_DIR/s3d_emit_549.out" && \
       diff -u "$TMP_DIR/s3d_orig_549.out" "$TMP_DIR/s3d_emit_549.out" > "$TMP_DIR/s3d_emit_diff.log"; then
        echo "PASS"
        passed=$((passed + 1))
    else
        echo "FAILED"
        cat "$TMP_DIR/s3d_emit_chk.log" "$TMP_DIR/s3d_emit_diff.log"
        failed=$((failed + 1))
    fi
fi

echo ""
echo "=== Summary ==="
echo "Total passed: $passed"
echo "Total failed: $failed"

if [ "$failed" -gt 0 ]; then
    exit 1
fi

echo "ALL ORACLE TESTS PASSED."
exit 0

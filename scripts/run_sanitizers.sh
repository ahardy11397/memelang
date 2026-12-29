#!/usr/bin/env bash
# Run ASan + UBSan over C11 emitted by the self-hosted Memelang compiler.
# detect_leaks=0 is intentional because generated C11 uses CLI-lifetime heap allocation.
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
COMPILER="${COMPILER:-$ROOT_DIR/build/bin/memelang-compiler}"
CC="${MEMELANG_CC:-${CC:-cc}}"

if [ ! -x "$COMPILER" ]; then
    echo "error: compiler not found at $COMPILER; run ./scripts/build.sh first." >&2
    exit 1
fi

SAN_FLAGS=(-std=c11 -O1 -g -fsanitize=address,undefined -fno-omit-frame-pointer)
export ASAN_OPTIONS="detect_leaks=0:halt_on_error=1"
export UBSAN_OPTIONS="print_stacktrace=1:halt_on_error=1"

WORK_DIR="$(cd "$(mktemp -d "${TMPDIR:-/tmp}/memelang_san.XXXXXX")" && pwd -P)"
trap 'rm -rf "$WORK_DIR"' EXIT

cd "$ROOT_DIR"

passed=0
failed=0

run_san_case() {
    local label="$1"
    local src="$2"
    shift 2
    local argv=("$@")

    local case_dir="$WORK_DIR/$label"
    local run_dir="$case_dir/run"
    mkdir -p "$case_dir" "$run_dir"

    printf "ASAN/UBSAN %-42s ... " "$label"
    if ! "$COMPILER" transpile "$src" -o "$case_dir/prog.c" >"$case_dir/transpile.log" 2>&1; then
        echo "FAIL (transpile)"
        cat "$case_dir/transpile.log" >&2
        failed=$((failed + 1))
        return 0
    fi
    if ! "$CC" "${SAN_FLAGS[@]}" "$case_dir/prog.c" -o "$case_dir/prog" -lm >"$case_dir/cc.log" 2>&1; then
        echo "FAIL (compile)"
        cat "$case_dir/cc.log" >&2
        failed=$((failed + 1))
        return 0
    fi

    set +e
    if [ "${#argv[@]}" -gt 0 ]; then
        (cd "$run_dir" && "$case_dir/prog" "${argv[@]}") </dev/null >"$case_dir/out.txt" 2>"$case_dir/err.txt"
    else
        (cd "$run_dir" && "$case_dir/prog") </dev/null >"$case_dir/out.txt" 2>"$case_dir/err.txt"
    fi
    local rc=$?
    set -e

    if [ "$rc" -ne 0 ]; then
        echo "FAIL (exit $rc)"
        cat "$case_dir/err.txt" >&2
        failed=$((failed + 1))
        return 0
    fi
    echo "PASS"
    passed=$((passed + 1))
}

# Representative corpus programs across all native runtime subsystems
run_san_case "hello" "corpus/hello.meme"
run_san_case "fizzbuzz" "corpus/fizzbuzz.meme"
run_san_case "505_rbac_policy_lookup" "corpus/advanced/505_rbac_policy_lookup.meme"
run_san_case "510_file_io_persistence" "corpus/advanced/510_file_io_persistence.meme"
run_san_case "512_cli_argument_router" "corpus/advanced/512_cli_argument_router.meme" "deploy" "prod"
run_san_case "516_map_iteration" "corpus/advanced/516_map_iteration_and_indexed_loops.meme"
run_san_case "518_switch_match" "corpus/advanced/518_switch_match.meme"
run_san_case "521_modules" "corpus/advanced/521_modules/main.meme"
run_san_case "528_json_roundtrip" "corpus/advanced/528_json_roundtrip.meme"
run_san_case "531_sets" "corpus/advanced/531_sets.meme"
run_san_case "536_mutual_recursion" "corpus/advanced/536_mutual_recursion.meme"
run_san_case "538_recursive_optional" "corpus/advanced/538_recursive_optional.meme"
run_san_case "539_json_record_collections" "corpus/advanced/539_json_record_collections.meme"
run_san_case "540_json_nested_records" "corpus/advanced/540_json_nested_records.meme"
run_san_case "541_sha256" "corpus/advanced/541_sha256.meme"
run_san_case "542_subprocess" "corpus/advanced/542_subprocess_and_process_control.meme"
run_san_case "543_terminal_and_timing" "corpus/advanced/543_terminal_and_timing.meme"
run_san_case "544_set_literals_and_int_div" "corpus/advanced/544_set_literals_and_int_div.meme"
run_san_case "545_math_builtins" "corpus/advanced/545_math_builtins.meme"
run_san_case "546_random_and_csprng" "corpus/advanced/546_random_and_csprng.meme"
run_san_case "547_bytes_and_binary_io" "corpus/advanced/547_bytes_and_binary_io.meme"
run_san_case "548_float_buffer" "corpus/advanced/548_float_buffer.meme"
run_san_case "549_file_stat_and_monotonic_clock" "corpus/advanced/549_file_stat_and_monotonic_clock.meme"

# Self-hosted toolchain smoke checks under ASan + UBSan
for tool_spec in \
    "tool_memesh|tools/memesh/main.meme|-c|print 2 + 3 * 4|14" \
    "tool_meme_tools_hash|tools/meme-tools/main.meme|hash|$ROOT_DIR/corpus/hello.meme|" \
    "tool_meme_tools_emit|tools/meme-tools/main.meme|emit|$ROOT_DIR/corpus/hello.meme|Hello, World!" \
    "tool_meme_tui_inspect|tools/meme-tui/main.meme|--inspect|$ROOT_DIR/corpus/hello.meme|STATUS: OK"
do
    IFS='|' read -r tlabel tsrc targ1 targ2 texpect <<< "$tool_spec"
    case_dir="$WORK_DIR/$tlabel"
    run_dir="$case_dir/run"
    mkdir -p "$case_dir" "$run_dir"
    printf "ASAN/UBSAN %-42s ... " "$tlabel"
    if ! "$COMPILER" transpile "$tsrc" -o "$case_dir/prog.c" >"$case_dir/transpile.log" 2>&1; then
        echo "FAIL (transpile)"
        cat "$case_dir/transpile.log" >&2
        failed=$((failed + 1))
        continue
    fi
    if ! "$CC" "${SAN_FLAGS[@]}" "$case_dir/prog.c" -o "$case_dir/prog" -lm >"$case_dir/cc.log" 2>&1; then
        echo "FAIL (compile)"
        cat "$case_dir/cc.log" >&2
        failed=$((failed + 1))
        continue
    fi
    set +e
    (cd "$run_dir" && "$case_dir/prog" "$targ1" "$targ2") </dev/null >"$case_dir/out.txt" 2>"$case_dir/err.txt"
    rc=$?
    set -e
    if [ "$rc" -ne 0 ]; then
        echo "FAIL (exit $rc)"
        cat "$case_dir/err.txt" >&2
        failed=$((failed + 1))
        continue
    fi
    if [ -n "$texpect" ] && ! grep -Fq "$texpect" "$case_dir/out.txt"; then
        echo "FAIL (missing expected output '$texpect')"
        cat "$case_dir/out.txt" >&2
        failed=$((failed + 1))
        continue
    fi
    echo "PASS"
    passed=$((passed + 1))
done

echo "Sanitizer summary: $passed passed, $failed failed"
if [ "$failed" -ne 0 ]; then
    exit 1
fi

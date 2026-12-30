#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "$SCRIPT_DIR/../.." && pwd)"

MEMESH_BIN="${MEMESH_BIN:-$ROOT_DIR/build/bin/memesh}"
COMPILER_BIN="${COMPILER_BIN:-$ROOT_DIR/build/bin/memelang-compiler}"

TMP_DIR="$(mktemp -d -t memesh_oracle_XXXXXX)"
trap 'rm -rf "$TMP_DIR"' EXIT

passed=0
failed=0

pass_case() {
    local name="$1"
    echo "PASS: $name"
    passed=$((passed + 1))
}

fail_case() {
    local name="$1"
    local reason="$2"
    echo "FAIL: $name -- $reason" >&2
    failed=$((failed + 1))
}

if [ ! -x "$MEMESH_BIN" ]; then
    echo "FAIL: memesh binary missing or not executable: $MEMESH_BIN" >&2
    exit 1
fi

if [ ! -x "$COMPILER_BIN" ]; then
    echo "FAIL: memelang-compiler binary missing or not executable: $COMPILER_BIN" >&2
    exit 1
fi

oracle_idx=0
run_parity_case() {
    local name="$1"
    local source_file="$2"
    shift 2
    local argv=("$@")

    oracle_idx=$((oracle_idx + 1))
    local case_dir="$TMP_DIR/parity_$oracle_idx"
    local ref_dir="$case_dir/ref"
    local int_dir="$case_dir/int"
    mkdir -p "$ref_dir" "$int_dir"

    if ! "$COMPILER_BIN" transpile "$source_file" -o "$case_dir/prog.c" >"$case_dir/transpile.log" 2>&1; then
        fail_case "parity:$name" "transpile failed: $(cat "$case_dir/transpile.log")"
        return 0
    fi
    if ! "${CC:-cc}" -std=c11 -O2 "$case_dir/prog.c" -lm -o "$case_dir/prog_bin" >"$case_dir/gcc.log" 2>&1; then
        fail_case "parity:$name" "gcc failed: $(cat "$case_dir/gcc.log")"
        return 0
    fi

    local abs_source
    abs_source="$(cd "$(dirname "$source_file")" && pwd)/$(basename "$source_file")"

    local ref_rc=0
    local int_rc=0
    set +e
    if [ "${#argv[@]}" -gt 0 ]; then
        (cd "$ref_dir" && "$case_dir/prog_bin" "${argv[@]}") </dev/null >"$case_dir/ref.out" 2>"$case_dir/ref.err"
        ref_rc=$?
        (cd "$int_dir" && "$MEMESH_BIN" "$abs_source" "${argv[@]}") </dev/null >"$case_dir/int.out" 2>"$case_dir/int.err"
        int_rc=$?
    else
        (cd "$ref_dir" && "$case_dir/prog_bin") </dev/null >"$case_dir/ref.out" 2>"$case_dir/ref.err"
        ref_rc=$?
        (cd "$int_dir" && "$MEMESH_BIN" "$abs_source") </dev/null >"$case_dir/int.out" 2>"$case_dir/int.err"
        int_rc=$?
    fi
    set -e

    if [ "$ref_rc" -ne "$int_rc" ]; then
        fail_case "parity:$name" "exit code mismatch (compiled=$ref_rc memesh=$int_rc) stderr=$(cat "$case_dir/int.err")"
        return 0
    fi
    if ! cmp -s "$case_dir/ref.out" "$case_dir/int.out"; then
        echo "--- stdout diff for $name ---" >&2
        diff -u "$case_dir/ref.out" "$case_dir/int.out" >&2 || true
        fail_case "parity:$name" "stdout mismatch"
        return 0
    fi
    pass_case "parity:$name"
}

echo "=== Section A: Compiled vs memesh Byte-Parity Oracle ==="
run_parity_case "hello" "$ROOT_DIR/corpus/hello.meme"
run_parity_case "fizzbuzz" "$ROOT_DIR/corpus/fizzbuzz.meme"
run_parity_case "recursion" "$ROOT_DIR/corpus/advanced/536_mutual_recursion.meme"
run_parity_case "lists_maps_indexed" "$ROOT_DIR/corpus/advanced/516_map_iteration_and_indexed_loops.meme"
run_parity_case "sets" "$ROOT_DIR/corpus/advanced/531_sets.meme"
run_parity_case "json_records" "$ROOT_DIR/corpus/advanced/527_json_records.meme"
run_parity_case "json_roundtrip" "$ROOT_DIR/corpus/advanced/528_json_roundtrip.meme"
run_parity_case "json_record_collections" "$ROOT_DIR/corpus/advanced/539_json_record_collections.meme"
run_parity_case "json_nested_records" "$ROOT_DIR/corpus/advanced/540_json_nested_records.meme"
run_parity_case "use_modules" "$ROOT_DIR/corpus/advanced/521_modules/main.meme"
run_parity_case "wave_s1_subprocess" "$ROOT_DIR/corpus/advanced/542_subprocess_and_process_control.meme"
run_parity_case "exit_code_gate" "$ROOT_DIR/corpus/advanced/511_exit_code_gate.meme"
run_parity_case "cli_args" "$ROOT_DIR/corpus/advanced/512_cli_argument_router.meme" "deploy" "prod"

# Relative path invocation parity for use-module script
set +e
rel_mod_out="$(cd "$ROOT_DIR" && "$MEMESH_BIN" corpus/advanced/521_modules/main.meme 2>"$TMP_DIR/rel_mod.err")"
rel_mod_rc=$?
set -e
if [ "$rel_mod_rc" -eq 0 ] && [ "$rel_mod_out" = "$(printf '25\n7\n169\n17')" ]; then
    pass_case "parity:relative_use_module"
else
    fail_case "parity:relative_use_module" "rc=$rel_mod_rc out='$rel_mod_out' err='$(cat "$TMP_DIR/rel_mod.err")'"
fi

echo "=== Section B: CLI Modes, Shebang & Error Handling ==="

# 1. --version and --help
set +e
ver_out="$("$MEMESH_BIN" --version 2>"$TMP_DIR/ver.err")"
ver_rc=$?
help_out="$("$MEMESH_BIN" --help 2>"$TMP_DIR/help.err")"
help_rc=$?
set -e
EXPECTED_VER="$(tr -d ' \r\n' < "$ROOT_DIR/VERSION")"
if [ "$ver_rc" -eq 0 ] && [ "$ver_out" = "memesh $EXPECTED_VER" ]; then
    pass_case "cli:version"
else
    fail_case "cli:version" "rc=$ver_rc out='$ver_out'"
fi
if [ "$help_rc" -eq 0 ] && echo "$help_out" | grep -q "Usage:"; then
    pass_case "cli:help"
else
    fail_case "cli:help" "rc=$help_rc out='$help_out'"
fi

# 2. Unknown flag, missing -c arg, missing script file
set +e
"$MEMESH_BIN" --unknown-flag >"$TMP_DIR/unk.out" 2>"$TMP_DIR/unk.err"
unk_rc=$?
"$MEMESH_BIN" -c >"$TMP_DIR/c_miss.out" 2>"$TMP_DIR/c_miss.err"
c_miss_rc=$?
"$MEMESH_BIN" "$TMP_DIR/does_not_exist.meme" >"$TMP_DIR/nofile.out" 2>"$TMP_DIR/nofile.err"
nofile_rc=$?
set -e
if [ "$unk_rc" -eq 1 ] && [ -s "$TMP_DIR/unk.err" ]; then
    pass_case "cli:unknown_flag"
else
    fail_case "cli:unknown_flag" "rc=$unk_rc"
fi
if [ "$c_miss_rc" -eq 1 ] && [ -s "$TMP_DIR/c_miss.err" ]; then
    pass_case "cli:c_missing_arg"
else
    fail_case "cli:c_missing_arg" "rc=$c_miss_rc"
fi
if [ "$nofile_rc" -eq 1 ] && [ -s "$TMP_DIR/nofile.err" ]; then
    pass_case "cli:missing_file"
else
    fail_case "cli:missing_file" "rc=$nofile_rc"
fi

# 3. -c single hybrid execution without history persistence
c_hist="$TMP_DIR/c_should_not_exist_hist.txt"
set +e
c_expr_out="$(MEMESH_HISTORY_FILE="$c_hist" "$MEMESH_BIN" -c ": 2 + 3 * 4" 2>"$TMP_DIR/c1.err")"
c_expr_rc=$?
c_posix_out="$(MEMESH_HISTORY_FILE="$c_hist" "$MEMESH_BIN" -c "printf 'posix_c_ok\n'" 2>"$TMP_DIR/c2.err")"
c_posix_rc=$?
MEMESH_HISTORY_FILE="$c_hist" "$MEMESH_BIN" -c "exit 9" >"$TMP_DIR/c3.out" 2>"$TMP_DIR/c3.err"
c_exit_rc=$?
MEMESH_HISTORY_FILE="$c_hist" "$MEMESH_BIN" -c "sh -c 'exit 4'" >"$TMP_DIR/c4.out" 2>"$TMP_DIR/c4.err"
c_sh_rc=$?
MEMESH_HISTORY_FILE="$c_hist" "$MEMESH_BIN" -c 'fail with "c_boom"' >"$TMP_DIR/c5.out" 2>"$TMP_DIR/c5.err"
c_err_rc=$?
set -e
if [ "$c_expr_rc" -eq 0 ] && [ "$c_expr_out" = "14" ] && \
   [ "$c_posix_rc" -eq 0 ] && [ "$c_posix_out" = "posix_c_ok" ] && \
   [ "$c_exit_rc" -eq 9 ] && [ "$c_sh_rc" -eq 4 ] && \
   [ "$c_err_rc" -eq 1 ] && [ -s "$TMP_DIR/c5.err" ] && \
   [ ! -e "$c_hist" ]; then
    pass_case "cli:dash_c"
else
    fail_case "cli:dash_c" "rc=($c_expr_rc,$c_posix_rc,$c_exit_rc,$c_sh_rc,$c_err_rc) out=('$c_expr_out','$c_posix_out') hist_exists=$(test -e "$c_hist" && echo yes || echo no)"
fi

# 4. Executable #!/usr/bin/env memesh .meme shebang with CLI args
mkdir -p "$TMP_DIR/bin"
ln -sf "$MEMESH_BIN" "$TMP_DIR/bin/memesh"
shebang_ok="$TMP_DIR/shebang_args.meme"
cat > "$shebang_ok" << 'EOF'
#!/usr/bin/env memesh
define n: Int as argument count
define a1: String as argument 1
define a2: Int as integer value of argument 2
print n, a1, a2 + 5
exit with code 6
EOF
chmod +x "$shebang_ok"

set +e
sb_out="$(PATH="$TMP_DIR/bin:$PATH" "$shebang_ok" "alpha" "37" 2>"$TMP_DIR/sb.err")"
sb_rc=$?
set -e
if [ "$sb_rc" -eq 6 ] && [ "$sb_out" = "3 alpha 42" ]; then
    pass_case "shebang:exec_with_args"
else
    fail_case "shebang:exec_with_args" "rc=$sb_rc out='$sb_out' err='$(cat "$TMP_DIR/sb.err")'"
fi

# 5. Review Focus #3: Shebang line-number preservation (static + runtime error on line 3)
shebang_static_err="$TMP_DIR/shebang_static_line3.meme"
cat > "$shebang_static_err" << 'EOF'
#!/usr/bin/env memesh

define bad: Int as "wrong"
EOF
chmod +x "$shebang_static_err"

shebang_rt_err="$TMP_DIR/shebang_rt_line3.meme"
cat > "$shebang_rt_err" << 'EOF'
#!/usr/bin/env memesh
define ok: Int as 1
fail with "rt_line3"
EOF
chmod +x "$shebang_rt_err"

set +e
PATH="$TMP_DIR/bin:$PATH" "$shebang_static_err" >"$TMP_DIR/sbs.out" 2>"$TMP_DIR/sbs.err"
sbs_rc=$?
PATH="$TMP_DIR/bin:$PATH" "$shebang_rt_err" >"$TMP_DIR/sbr.out" 2>"$TMP_DIR/sbr.err"
sbr_rc=$?
set -e
if [ "$sbs_rc" -eq 1 ] && grep -q "line 3" "$TMP_DIR/sbs.err"; then
    pass_case "shebang:static_line3"
else
    fail_case "shebang:static_line3" "rc=$sbs_rc err='$(cat "$TMP_DIR/sbs.err")'"
fi
if [ "$sbr_rc" -eq 1 ] && grep -q "line 3" "$TMP_DIR/sbr.err"; then
    pass_case "shebang:runtime_line3"
else
    fail_case "shebang:runtime_line3" "rc=$sbr_rc err='$(cat "$TMP_DIR/sbr.err")'"
fi

# 6. .meme opaque syntax / static check refusal before any execution
opaque_meme="$TMP_DIR/opaque_bad.meme"
cat > "$opaque_meme" << 'EOF'
print "SHOULD_NOT_RUN"
this is invalid opaque syntax
EOF
set +e
"$MEMESH_BIN" "$opaque_meme" >"$TMP_DIR/opq.out" 2>"$TMP_DIR/opq.err"
opq_rc=$?
set -e
if [ "$opq_rc" -eq 1 ] && [ -s "$TMP_DIR/opq.err" ] && ! grep -q "SHOULD_NOT_RUN" "$TMP_DIR/opq.out"; then
    pass_case "meme:opaque_refusal"
else
    fail_case "meme:opaque_refusal" "rc=$opq_rc out='$(cat "$TMP_DIR/opq.out")'"
fi

# 7. .msh and --hybrid script execution (including col-0 continuation headers, POSIX + Memelang, error halt, symlink refusal)
msh_ok="$TMP_DIR/script_ok.msh"
msh_work="$TMP_DIR/msh_work"
mkdir -p "$msh_work"
cat > "$msh_ok" << EOF
#!/usr/bin/env memesh
define flag: Bool as false
if flag:
    print "no"
else if not flag:
    print "branch_ok"
else:
    print "never"
define payload: String as "\$(echo INJECT); safe_msh"
printf '%s\n' "\$payload" > "$msh_work/bridged.txt"
print "arg1=" + argument 1
cd $msh_work
pwd
sh -c 'exit 3'
EOF

set +e
"$MEMESH_BIN" "$msh_ok" "msh_cli_arg" >"$TMP_DIR/msh_ok.out" 2>"$TMP_DIR/msh_ok.err"
msh_ok_rc=$?
set -e
printf 'branch_ok\narg1=msh_cli_arg\n%s\n' "$msh_work" >"$TMP_DIR/msh_ok.exp"
got_bridged="$(cat "$msh_work/bridged.txt" 2>/dev/null || true)"
if [ "$msh_ok_rc" -eq 3 ] && [ "$got_bridged" = '$(echo INJECT); safe_msh' ] && \
   cmp -s "$TMP_DIR/msh_ok.exp" "$TMP_DIR/msh_ok.out"; then
    pass_case "hybrid:msh_script"
else
    fail_case "hybrid:msh_script" "rc=$msh_ok_rc bridged='$got_bridged' out='$(cat "$TMP_DIR/msh_ok.out")' err='$(cat "$TMP_DIR/msh_ok.err")'"
fi

hyb_txt="$TMP_DIR/forced_hybrid.txt"
cat > "$hyb_txt" << 'EOF'
define v: Int as 21
print v * 2
echo posix_in_hybrid
EOF
set +e
hyb_out="$("$MEMESH_BIN" --hybrid "$hyb_txt" 2>"$TMP_DIR/hyb.err")"
hyb_rc=$?
set -e
if [ "$hyb_rc" -eq 0 ] && [ "$hyb_out" = "$(printf '42\nposix_in_hybrid')" ]; then
    pass_case "hybrid:flag_forced"
else
    fail_case "hybrid:flag_forced" "rc=$hyb_rc out='$hyb_out'"
fi

msh_err="$TMP_DIR/msh_err.msh"
cat > "$msh_err" << 'EOF'
print "before_err"
fail with "msh_boom"
echo AFTER_ERROR
EOF
set +e
"$MEMESH_BIN" "$msh_err" >"$TMP_DIR/msh_err.out" 2>"$TMP_DIR/msh_err.err"
msh_err_rc=$?
set -e
if [ "$msh_err_rc" -eq 1 ] && [ -s "$TMP_DIR/msh_err.err" ] && \
   grep -q "before_err" "$TMP_DIR/msh_err.out" && ! grep -q "AFTER_ERROR" "$TMP_DIR/msh_err.out"; then
    pass_case "hybrid:error_halts"
else
    fail_case "hybrid:error_halts" "rc=$msh_err_rc out='$(cat "$TMP_DIR/msh_err.out")'"
fi

ln -sf "$msh_ok" "$TMP_DIR/sym_script.msh"
ln -sf "$shebang_ok" "$TMP_DIR/sym_script.meme"
set +e
"$MEMESH_BIN" "$TMP_DIR/sym_script.msh" >"$TMP_DIR/msym.out" 2>"$TMP_DIR/msym.err"
msym_rc=$?
"$MEMESH_BIN" "$TMP_DIR/sym_script.meme" >"$TMP_DIR/mmeme_sym.out" 2>"$TMP_DIR/mmeme_sym.err"
mmeme_sym_rc=$?
set -e
if [ "$msym_rc" -eq 1 ] && [ -s "$TMP_DIR/msym.err" ]; then
    pass_case "hybrid:symlink_refusal"
else
    fail_case "hybrid:symlink_refusal" "rc=$msym_rc"
fi
if [ "$mmeme_sym_rc" -eq 1 ] && [ -s "$TMP_DIR/mmeme_sym.err" ]; then
    pass_case "meme:symlink_refusal"
else
    fail_case "meme:symlink_refusal" "rc=$mmeme_sym_rc"
fi

# 8. -c option injection protection (-- before raw_cmd in /bin/sh -c)
set +e
"$MEMESH_BIN" -c "-x" >"$TMP_DIR/cinj_x.out" 2>"$TMP_DIR/cinj_x.err"
cinj_x_rc=$?
"$MEMESH_BIN" -c "-n" >"$TMP_DIR/cinj_n.out" 2>"$TMP_DIR/cinj_n.err"
cinj_n_rc=$?
"$MEMESH_BIN" -c "+e" >"$TMP_DIR/cinj_e.out" 2>"$TMP_DIR/cinj_e.err"
cinj_e_rc=$?
set -e
if [ "$cinj_x_rc" -eq 127 ] && [ "$cinj_n_rc" -eq 127 ] && [ "$cinj_e_rc" -eq 127 ]; then
    pass_case "cli:dash_c_no_sh_option_injection"
else
    fail_case "cli:dash_c_no_sh_option_injection" "rc=($cinj_x_rc,$cinj_n_rc,$cinj_e_rc)"
fi

echo "=== Section C: Piped Interactive REPL Session Tests ==="

# 1. Prompt format: <basename(cwd)>$  and ... 
prompt_dir="$TMP_DIR/repl_prompt_dir"
mkdir -p "$prompt_dir"
prompt_hist="$TMP_DIR/prompt_hist.txt"
set +e
(
    cd "$prompt_dir"
    MEMESH_HISTORY_FILE="$prompt_hist" "$MEMESH_BIN" << 'EOF' >"$TMP_DIR/prompt.out" 2>"$TMP_DIR/prompt.err"
if true:
    print "prompt_block_ok"

exit 0
EOF
)
prompt_rc=$?
set -e
if [ "$prompt_rc" -eq 0 ] && grep -q 'repl_prompt_dir\$ ' "$TMP_DIR/prompt.out" && \
   grep -q '\.\.\. ' "$TMP_DIR/prompt.out" && grep -q 'prompt_block_ok' "$TMP_DIR/prompt.out"; then
    pass_case "repl:prompts"
else
    fail_case "repl:prompts" "rc=$prompt_rc out='$(cat "$TMP_DIR/prompt.out")'"
fi

# 2. Comprehensive piped REPL session
repl_a="$TMP_DIR/repl_a"
repl_b="$TMP_DIR/repl_b"
mkdir -p "$repl_a" "$repl_b"
repl_hist="$TMP_DIR/repl_hist.txt"
repl_redir="$TMP_DIR/repl_redir.txt"

set +e
MEME_QUIET_PROMPTS=1 MEMESH_HISTORY_FILE="$repl_hist" "$MEMESH_BIN" << EOF >"$TMP_DIR/repl.out" 2>"$TMP_DIR/repl.err"
cd $repl_a
pwd
cd $repl_b
pwd
cd -
echo OLDPWD=\$OLDPWD
cd /nonexistent_memesh_dir_xyz
: last_status
define p: String as "\$(rm -rf /); echo safe"
echo "\$p" > "$repl_a/meta.txt"
define exp_v: Int as 77
export exp_v
sh -c 'echo EXPORTED_INT=\$exp_v'
export DIRECT_ENV="quoted ok"
sh -c 'echo DIRECT_VAL=\$DIRECT_ENV'
define exp_sync_s: String as "stale_s"
export exp_sync_s="fresh_s"
sh -c 'echo SYNC_S=\$exp_sync_s'
define exp_sync_n: Int as 10
export exp_sync_n=20
sh -c 'echo SYNC_N=\$exp_sync_n'
unset exp_v
echo __BEGIN_UNSET_VARS__
vars
echo __END_UNSET_VARS__
printf 'b\na\n' | sort
echo redir_ok > "$repl_redir"
define nums: List<Int> as [3, 1, 2]
sort nums
: nums
filter nums where x >= 2
: nums
function dbl(x: Int) -> Int:
    return x * 2

function noop_void(s: String) -> Void:
    define tmp_len: Int as length of string s

function say_call(s: String) -> Void:
    print "CALL_OK=" + s

: call say_call("prefixed")
call say_call("unprefixed")
: noop_void("no_blank_line")
if false:
    print "no_branch"
else:
    print "repl_else_ok"

for each item in [1, 2, 3]:
    print dbl(item)

define max_cnt: Int as 0
for mi from 9223372036854775806 to 9223372036854775807:
    add 1 to max_cnt

: "MAX_FOR=" + text of max_cnt
funcs
: 2 + 2
! echo forced
echo hist_marker
!!
history 3
history
define keep_var: Int as 999
fail with "boom"
define opt_n: Optional<Int> as nothing
: value of opt_n
: keep_var
exit not_a_number
: last_status
echo __AFTER_RESET__
reset
vars
funcs
help
exit 7
EOF
repl_rc=$?
set -e

repl_out_txt="$(cat "$TMP_DIR/repl.out")"
repl_err_txt="$(cat "$TMP_DIR/repl.err")"
meta_got="$(cat "$repl_a/meta.txt" 2>/dev/null || true)"
redir_got="$(cat "$repl_redir" 2>/dev/null || true)"
after_reset_txt="$(echo "$repl_out_txt" | sed -n '/^__AFTER_RESET__$/,$p')"
unset_vars_txt="$(echo "$repl_out_txt" | sed -n '/^__BEGIN_UNSET_VARS__$/,/^__END_UNSET_VARS__$/p')"

if [ "$repl_rc" -ne 7 ]; then
    fail_case "repl:full_session_exit" "expected exit 7, got $repl_rc err='$repl_err_txt'"
elif [ "$meta_got" != '$(rm -rf /); echo safe' ]; then
    fail_case "repl:bridged_metachars" "expected literal metachars, got '$meta_got'"
elif [ "$redir_got" != "redir_ok" ]; then
    fail_case "repl:redirect" "expected redir_ok, got '$redir_got'"
elif ! echo "$repl_out_txt" | grep -q "^$repl_a$" || \
     ! echo "$repl_out_txt" | grep -q "^$repl_b$" || \
     ! echo "$repl_out_txt" | grep -q "^OLDPWD=$repl_b$" || \
     ! echo "$repl_out_txt" | grep -q "^1$" || \
     ! echo "$repl_out_txt" | grep -q "^EXPORTED_INT=77$" || \
     ! echo "$repl_out_txt" | grep -q "^DIRECT_VAL=quoted ok$" || \
     ! echo "$repl_out_txt" | grep -q "^SYNC_S=fresh_s$" || \
     ! echo "$repl_out_txt" | grep -q "^SYNC_N=20$" || \
     ! printf '%s\n' "$repl_out_txt" | grep -Pzo '(?s)\na\nb\n' >/dev/null 2>&1 || \
     ! echo "$repl_out_txt" | grep -q '^\[1, 2, 3\]$' || \
     ! echo "$repl_out_txt" | grep -q '^\[2, 3\]$' || \
     ! echo "$repl_out_txt" | grep -q '^CALL_OK=prefixed$' || \
     ! echo "$repl_out_txt" | grep -q '^CALL_OK=unprefixed$' || \
     ! echo "$repl_out_txt" | grep -q '^MAX_FOR=2$' || \
     ! echo "$repl_out_txt" | grep -q '^repl_else_ok$' || \
     ! printf '%s\n' "$repl_out_txt" | grep -Pzo '(?s)\n2\n4\n6\n' >/dev/null 2>&1 || \
     ! echo "$repl_out_txt" | grep -q '^dbl(x: Int) -> Int$' || \
     ! echo "$repl_out_txt" | grep -q '^4$' || \
     ! echo "$repl_out_txt" | grep -q '^forced$' || \
     ! echo "$repl_out_txt" | grep -q '^999$' || \
     ! echo "$repl_err_txt" | grep -q 'boom' || \
     [ ! -s "$repl_hist" ]; then
    fail_case "repl:full_session_assertions" "missing expected output/error; out='$repl_out_txt' err='$repl_err_txt'"
else
    # Verify !! expanded and printed echo hist_marker, unset removed exp_v, export synced, and reset cleared vars & funcs
    hist_count="$(echo "$repl_out_txt" | grep -c '^hist_marker$' || true)"
    if [ "$hist_count" -lt 2 ]; then
        fail_case "repl:bang_bang" "expected >=2 hist_marker lines, got $hist_count"
    elif [ -z "$unset_vars_txt" ] || echo "$unset_vars_txt" | grep -q 'exp_v:' || \
         echo "$unset_vars_txt" | grep -q 'exp_sync_n:' || echo "$unset_vars_txt" | grep -q 'DIRECT_ENV:' || \
         ! echo "$unset_vars_txt" | grep -q 'exp_sync_s: String = fresh_s' || \
         ! echo "$repl_err_txt" | grep -q "unset: notice:.*'exp_v'"; then
        fail_case "repl:unset_and_export_sync" "unset_vars='$unset_vars_txt' err='$repl_err_txt'"
    elif [ -z "$after_reset_txt" ] || \
         ! echo "$after_reset_txt" | grep -q '^Session reset\.$' || \
         ! echo "$after_reset_txt" | grep -q '^(no functions defined)$' || \
         echo "$after_reset_txt" | grep -q 'keep_var' || \
         echo "$after_reset_txt" | grep -q 'dbl('; then
        fail_case "repl:reset_clears_vars_and_funcs" "after_reset='$after_reset_txt'"
    elif ! echo "$repl_out_txt" | grep -q '  echo hist_marker$'; then
        fail_case "repl:history_records_expanded" "history missing echo hist_marker"
    elif echo "$repl_out_txt" | grep -q '  !!$'; then
        fail_case "repl:history_excludes_raw_bang" "history unexpectedly recorded raw !!"
    elif grep -q '^    ' "$repl_hist"; then
        fail_case "repl:history_excludes_multiline_blocks" "history leaked indented multiline block lines"
    else
        pass_case "repl:full_session"
    fi
fi

# 3. REPL history reload (!1), EOF flush of open block, and symlink history safety
set +e
MEME_QUIET_PROMPTS=1 MEMESH_HISTORY_FILE="$repl_hist" "$MEMESH_BIN" << 'EOF' >"$TMP_DIR/hist_reload.out" 2>"$TMP_DIR/hist_reload.err"
!1
EOF
hr_rc=$?
set -e
first_hist_cmd=""
if [ -s "$repl_hist" ]; then
    first_hist_cmd="$(head -n 1 "$repl_hist")"
fi
if [ "$hr_rc" -eq 0 ] && [ -n "$first_hist_cmd" ] && grep -Fq "$first_hist_cmd" "$TMP_DIR/hist_reload.out"; then
    pass_case "repl:history_reload_bang_n"
else
    fail_case "repl:history_reload_bang_n" "rc=$hr_rc first='$first_hist_cmd' out='$(cat "$TMP_DIR/hist_reload.out")'"
fi

set +e
MEME_QUIET_PROMPTS=1 MEMESH_HISTORY_FILE="$TMP_DIR/eof_hist.txt" "$MEMESH_BIN" << 'EOF' >"$TMP_DIR/eof_blk.out" 2>"$TMP_DIR/eof_blk.err"
if true:
    print "eof_flushed_ok"
EOF
eb_rc=$?
set -e
if [ "$eb_rc" -eq 0 ] && [ "$(cat "$TMP_DIR/eof_blk.out")" = "eof_flushed_ok" ]; then
    pass_case "repl:eof_flushes_open_block"
else
    fail_case "repl:eof_flushes_open_block" "rc=$eb_rc out='$(cat "$TMP_DIR/eof_blk.out")'"
fi

echo "SAFE_ORIGINAL" > "$TMP_DIR/real_hist.txt"
ln -sf "$TMP_DIR/real_hist.txt" "$TMP_DIR/sym_hist.txt"
set +e
MEME_QUIET_PROMPTS=1 MEMESH_HISTORY_FILE="$TMP_DIR/sym_hist.txt" "$MEMESH_BIN" << 'EOF' >"$TMP_DIR/sym_h.out" 2>"$TMP_DIR/sym_h.err"
echo test_sym_hist
exit 5
EOF
sh_rc=$?
set -e
if [ "$sh_rc" -eq 5 ] && [ -s "$TMP_DIR/sym_h.err" ] && [ "$(cat "$TMP_DIR/real_hist.txt")" = "SAFE_ORIGINAL" ]; then
    pass_case "repl:symlink_history_safe_exit"
else
    fail_case "repl:symlink_history_safe_exit" "rc=$sh_rc err='$(cat "$TMP_DIR/sym_h.err")' real='$(cat "$TMP_DIR/real_hist.txt")'"
fi

# 4. Void expr_eval prints no extra blank line; empty history !! and out-of-range !999 stay alive
set +e
MEME_QUIET_PROMPTS=1 MEMESH_HISTORY_FILE="$TMP_DIR/void_hist.txt" "$MEMESH_BIN" << 'EOF' >"$TMP_DIR/void_expr.out" 2>"$TMP_DIR/void_expr.err"
!!
!999
function side_v() -> Void:
    define x: Int as 1

: side_v()
print "after_void"
EOF
ve_rc=$?
set -e
if [ "$ve_rc" -eq 0 ] && [ "$(cat "$TMP_DIR/void_expr.out")" = "after_void" ] && [ -s "$TMP_DIR/void_expr.err" ]; then
    pass_case "repl:void_expr_no_blank_line_and_bad_hist_survives"
else
    fail_case "repl:void_expr_no_blank_line_and_bad_hist_survives" "rc=$ve_rc out='$(cat "$TMP_DIR/void_expr.out")' err='$(cat "$TMP_DIR/void_expr.err")'"
fi

# 5. Relative MEMESH_HISTORY_FILE anchored to startup cwd across cd
rel_hist_start="$TMP_DIR/rel_hist_start"
rel_hist_other="$TMP_DIR/rel_hist_other"
mkdir -p "$rel_hist_start" "$rel_hist_other"
set +e
(
    cd "$rel_hist_start"
    MEME_QUIET_PROMPTS=1 MEMESH_HISTORY_FILE="anchored_hist.txt" "$MEMESH_BIN" << EOF >"$TMP_DIR/rel_hist.out" 2>"$TMP_DIR/rel_hist.err"
cd $rel_hist_other
echo anchored_hist_cmd
exit 0
EOF
)
rh_rc=$?
set -e
if [ "$rh_rc" -eq 0 ] && [ -f "$rel_hist_start/anchored_hist.txt" ] && \
   grep -q "echo anchored_hist_cmd" "$rel_hist_start/anchored_hist.txt" && \
   [ ! -e "$rel_hist_other/anchored_hist.txt" ]; then
    pass_case "repl:relative_history_anchored_across_cd"
else
    fail_case "repl:relative_history_anchored_across_cd" "rc=$rh_rc start=$(test -e "$rel_hist_start/anchored_hist.txt" && echo yes || echo no) other=$(test -e "$rel_hist_other/anchored_hist.txt" && echo yes || echo no)"
fi

# 6. Non-fatal append on 0444 and copy on 0000 in REPL keep session alive with last_status=1
perm_dir="$TMP_DIR/perm_dir"
mkdir -p "$perm_dir"
printf 'ro_data' > "$perm_dir/ro.txt"
printf 'unreadable' > "$perm_dir/un.txt"
chmod 0444 "$perm_dir/ro.txt"
chmod 0000 "$perm_dir/un.txt"
set +e
MEME_QUIET_PROMPTS=1 MEMESH_HISTORY_FILE="$TMP_DIR/perm_hist.txt" "$MEMESH_BIN" << EOF >"$TMP_DIR/perm.out" 2>"$TMP_DIR/perm.err"
append "x" to file "$perm_dir/ro.txt"
: "S1=" + text of last_status
copy file "$perm_dir/un.txt" to "$perm_dir/dst.txt"
: "S2=" + text of last_status
echo still_alive
EOF
perm_rc=$?
set -e
chmod 0644 "$perm_dir/ro.txt" "$perm_dir/un.txt"
if [ "$perm_rc" -eq 0 ] && \
   grep -q '^S1=1$' "$TMP_DIR/perm.out" && \
   grep -q '^S2=1$' "$TMP_DIR/perm.out" && \
   grep -q '^still_alive$' "$TMP_DIR/perm.out" && \
   [ ! -e "$perm_dir/dst.txt" ] && \
   [ "$(cat "$perm_dir/ro.txt")" = "ro_data" ]; then
    pass_case "repl:nonfatal_io_perm_0444_0000"
else
    fail_case "repl:nonfatal_io_perm_0444_0000" "rc=$perm_rc out='$(cat "$TMP_DIR/perm.out")' err='$(cat "$TMP_DIR/perm.err")'"
fi

# 7. -c 'pwd | wc -c' & 'pwd badarg'
set +e
pwd_wc_out="$(cd "$TMP_DIR" && "$MEMESH_BIN" -c 'pwd | wc -c' 2>"$TMP_DIR/pwd_wc.err" | tr -d ' \r\n')"
pwd_wc_rc=$?
"$MEMESH_BIN" -c 'pwd badarg' >"$TMP_DIR/pwd_bad.out" 2>"$TMP_DIR/pwd_bad.err"
pwd_bad_rc=$?
set -e
pwd_wc_exp="$(printf '%s\n' "$TMP_DIR" | wc -c | tr -d ' \r\n')"
if [ "$pwd_wc_rc" -eq 0 ] && [ "$pwd_wc_out" = "$pwd_wc_exp" ]; then
    pass_case "cli:pwd_pipe_wc"
else
    fail_case "cli:pwd_pipe_wc" "rc=$pwd_wc_rc out='$pwd_wc_out' exp='$pwd_wc_exp' err='$(cat "$TMP_DIR/pwd_wc.err")'"
fi
if [ "$pwd_bad_rc" -eq 1 ] && [ ! -s "$TMP_DIR/pwd_bad.out" ] && [ -s "$TMP_DIR/pwd_bad.err" ]; then
    pass_case "cli:pwd_badarg_rejected"
else
    fail_case "cli:pwd_badarg_rejected" "rc=$pwd_bad_rc out='$(cat "$TMP_DIR/pwd_bad.out")' err='$(cat "$TMP_DIR/pwd_bad.err")'"
fi

# 8. REPL: cd "/tmp", cd "", pwd badarg, write file onto 0444, create directory nonexistent/../ro_dir/sub, 0600 dir survival, oversized String + POSIX (no E2BIG)
mkdir -p "$perm_dir/ro_sub_dir" "$perm_dir/dir_0600"
printf 'init_0444' > "$perm_dir/ro_overwrite.txt"
chmod 0444 "$perm_dir/ro_overwrite.txt"
chmod 0555 "$perm_dir/ro_sub_dir"
chmod 0600 "$perm_dir/dir_0600"

set +e
(
    cd "$perm_dir"
    MEME_QUIET_PROMPTS=1 MEMESH_HISTORY_FILE="$TMP_DIR/hard_hist.txt" "$MEMESH_BIN" << EOF >"$TMP_DIR/hard.out" 2>"$TMP_DIR/hard.err"
cd "/tmp"
pwd
cd ""
: "CD_EMPTY=" + text of last_status
cd "$perm_dir"
pwd badarg
: "PWD_BAD=" + text of last_status
write file "$perm_dir/ro_overwrite.txt" with "overwritten_0444_ok"
: "WF_0444=" + text of last_status
create directory "nonexistent/../ro_sub_dir/sub"
: "MKD_TRAV=" + text of last_status
write file "$perm_dir/dir_0600/no.txt" with "x"
: "D0600_W=" + text of last_status
create directory "$perm_dir/dir_0600/sub"
: "D0600_M=" + text of last_status
print list files in "$perm_dir/dir_0600"
: "D0600_L=" + text of last_status
define big_s: String as "0123456789abcdef"
define bi: Int as 0
while bi < 11:
    set big_s to big_s + big_s
    set bi to bi + 1

printf 'BIG_LEN=%s;POS=ok\n' "\${#big_s}"
: "POS_BIG=" + text of last_status
echo hard_alive
EOF
)
hard_rc=$?
set -e

ro_ow_content="$(cat "$perm_dir/ro_overwrite.txt" 2>/dev/null || true)"
chmod 0644 "$perm_dir/ro_overwrite.txt"
chmod 0755 "$perm_dir/ro_sub_dir" "$perm_dir/dir_0600"
hard_out="$(cat "$TMP_DIR/hard.out")"

if [ "$hard_rc" -eq 0 ] && \
   echo "$hard_out" | grep -q '^/tmp$' && \
   echo "$hard_out" | grep -q '^CD_EMPTY=1$' && \
   echo "$hard_out" | grep -q '^PWD_BAD=1$' && \
   echo "$hard_out" | grep -q '^WF_0444=0$' && \
   [ "$ro_ow_content" = "overwritten_0444_ok" ] && \
   echo "$hard_out" | grep -q '^MKD_TRAV=1$' && \
   [ ! -e "$perm_dir/nonexistent" ] && \
   [ ! -e "$perm_dir/ro_sub_dir/sub" ] && \
   echo "$hard_out" | grep -q '^D0600_W=1$' && \
   echo "$hard_out" | grep -q '^D0600_M=1$' && \
   echo "$hard_out" | grep -q '^D0600_L=1$' && \
   echo "$hard_out" | grep -q '^BIG_LEN=0;POS=ok$' && \
   echo "$hard_out" | grep -q '^POS_BIG=0$' && \
   echo "$hard_out" | grep -q '^hard_alive$'; then
    pass_case "repl:hardening_cd_0444_traversal_0600_oversized_bridge"
else
    fail_case "repl:hardening_cd_0444_traversal_0600_oversized_bridge" "rc=$hard_rc nonex=$(test -e "$perm_dir/nonexistent" && echo yes || echo no) ro_ow='$ro_ow_content' out='$hard_out' err='$(cat "$TMP_DIR/hard.err")'"
fi

# 9. 0600 history directory survival on REPL exit
d0600_hdir="$TMP_DIR/hist_0600_dir"
mkdir -p "$d0600_hdir"
chmod 0600 "$d0600_hdir"
set +e
MEME_QUIET_PROMPTS=1 MEMESH_HISTORY_FILE="$d0600_hdir/memesh_hist.txt" "$MEMESH_BIN" << 'EOF' >"$TMP_DIR/h0600.out" 2>"$TMP_DIR/h0600.err"
echo hist_0600_alive
exit 0
EOF
h0600_rc=$?
set -e
chmod 0755 "$d0600_hdir"
if [ "$h0600_rc" -eq 0 ] && grep -q '^hist_0600_alive$' "$TMP_DIR/h0600.out" && [ -s "$TMP_DIR/h0600.err" ]; then
    pass_case "repl:history_0600_dir_survival"
else
    fail_case "repl:history_0600_dir_survival" "rc=$h0600_rc out='$(cat "$TMP_DIR/h0600.out")' err='$(cat "$TMP_DIR/h0600.err")'"
fi

# 10. .msh sibling use resolved from script parent directory when invoked from different cwd
msh_mod_dir="$TMP_DIR/msh_mod_dir"
msh_other_cwd="$TMP_DIR/msh_other_cwd"
mkdir -p "$msh_mod_dir" "$msh_other_cwd"
cat > "$msh_mod_dir/helper.meme" << 'EOF'
function msh_add(a: Int, b: Int) -> Int:
    return a + b
EOF
cat > "$msh_mod_dir/use_sibling.msh" << 'EOF'
use helper
define ans: Int as msh_add(19, 23)
print "MSH_USE=" + text of ans
EOF
set +e
msh_sib_out="$(cd "$msh_other_cwd" && "$MEMESH_BIN" "$msh_mod_dir/use_sibling.msh" 2>"$TMP_DIR/msh_sib.err")"
msh_sib_rc=$?
set -e
if [ "$msh_sib_rc" -eq 0 ] && [ "$msh_sib_out" = "MSH_USE=42" ]; then
    pass_case "hybrid:sibling_use_from_other_cwd"
else
    fail_case "hybrid:sibling_use_from_other_cwd" "rc=$msh_sib_rc out='$msh_sib_out' err='$(cat "$TMP_DIR/msh_sib.err")'"
fi

# 11. Zero-arg builtins reject trailing args & multi-line block buffer cap (262144 chars) in REPL and .msh
set +e
MEME_QUIET_PROMPTS=1 MEMESH_HISTORY_FILE="$TMP_DIR/zarg_hist.txt" "$MEMESH_BIN" << 'EOF' >"$TMP_DIR/zarg.out" 2>"$TMP_DIR/zarg.err"
define keep_z: Int as 11
vars extra
: "ZV=" + text of last_status
funcs extra
: "ZF=" + text of last_status
reset extra
: "ZR=" + text of last_status
help extra
: "ZH=" + text of last_status
: keep_z
EOF
zarg_rc=$?
set -e
zarg_out="$(cat "$TMP_DIR/zarg.out")"
if [ "$zarg_rc" -eq 0 ] && \
   echo "$zarg_out" | grep -q '^ZV=1$' && \
   echo "$zarg_out" | grep -q '^ZF=1$' && \
   echo "$zarg_out" | grep -q '^ZR=1$' && \
   echo "$zarg_out" | grep -q '^ZH=1$' && \
   echo "$zarg_out" | grep -q '^11$' && \
   [ -s "$TMP_DIR/zarg.err" ]; then
    pass_case "repl:zero_arg_builtins_reject_args"
else
    fail_case "repl:zero_arg_builtins_reject_args" "rc=$zarg_rc out='$zarg_out' err='$(cat "$TMP_DIR/zarg.err")'"
fi

big_pad="$(printf '%*s' 135000 '' | tr ' ' 'a')"
{
    printf 'if true:\n'
    printf '    define s1: String as "%s"\n' "$big_pad"
    printf '    define s2: String as "%s"\n' "$big_pad"
    printf '\n'
    printf ': "BLK_CAP_S=" + text of last_status\n'
    printf 'print "blk_cap_repl_alive"\n'
} > "$TMP_DIR/blk_cap_repl.in"
set +e
MEME_QUIET_PROMPTS=1 MEMESH_HISTORY_FILE="$TMP_DIR/blk_cap_hist.txt" "$MEMESH_BIN" < "$TMP_DIR/blk_cap_repl.in" >"$TMP_DIR/blk_cap_repl.out" 2>"$TMP_DIR/blk_cap_repl.err"
bcr_rc=$?
set -e
if [ "$bcr_rc" -eq 0 ] && \
   grep -q '^BLK_CAP_S=1$' "$TMP_DIR/blk_cap_repl.out" && \
   grep -q '^blk_cap_repl_alive$' "$TMP_DIR/blk_cap_repl.out" && \
   grep -q '262144' "$TMP_DIR/blk_cap_repl.err"; then
    pass_case "repl:block_cap_262144"
else
    fail_case "repl:block_cap_262144" "rc=$bcr_rc out='$(cat "$TMP_DIR/blk_cap_repl.out")' err='$(cat "$TMP_DIR/blk_cap_repl.err")'"
fi

{
    printf 'if true:\n'
    printf '    define s1: String as "%s"\n' "$big_pad"
    printf '    define s2: String as "%s"\n' "$big_pad"
    printf 'print "SHOULD_NOT_RUN"\n'
} > "$TMP_DIR/blk_cap.msh"
set +e
"$MEMESH_BIN" "$TMP_DIR/blk_cap.msh" >"$TMP_DIR/blk_cap_msh.out" 2>"$TMP_DIR/blk_cap_msh.err"
bcm_rc=$?
set -e
if [ "$bcm_rc" -eq 1 ] && [ ! -s "$TMP_DIR/blk_cap_msh.out" ] && grep -q '262144' "$TMP_DIR/blk_cap_msh.err"; then
    pass_case "hybrid:block_cap_262144"
else
    fail_case "hybrid:block_cap_262144" "rc=$bcm_rc out='$(cat "$TMP_DIR/blk_cap_msh.out")' err='$(cat "$TMP_DIR/blk_cap_msh.err")'"
fi

# Wave S3B-S3D end-to-end execution parity in memesh
for s3_spec in \
    "546_random_and_csprng|csprng_ok" \
    "547_bytes_and_binary_io|bytes_ok" \
    "548_float_buffer|fbuf_ok" \
    "549_file_stat_and_monotonic_clock|stat_clock_ok"
do
    IFS='|' read -r s3_ex s3_marker <<< "$s3_spec"
    s3_dir="$TMP_DIR/s3_${s3_ex}"
    mkdir -p "$s3_dir"
    set +e
    s3_out="$(cd "$s3_dir" && "$MEMESH_BIN" "$ROOT_DIR/corpus/advanced/${s3_ex}.meme" 2>"$TMP_DIR/s3_${s3_ex}.err")"
    s3_rc=$?
    set -e
    if [ "$s3_rc" -eq 0 ] && echo "$s3_out" | grep -qF "$s3_marker"; then
        pass_case "wave_s3:${s3_ex}"
    else
        fail_case "wave_s3:${s3_ex}" "rc=$s3_rc out='$s3_out' err='$(cat "$TMP_DIR/s3_${s3_ex}.err")'"
    fi
done

echo "Summary: $passed passed, $failed failed"
if [ "$failed" -ne 0 ]; then
    exit 1
fi
echo "ALL MEMESH ORACLE TESTS PASSED"

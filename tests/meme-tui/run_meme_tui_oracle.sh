#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "$SCRIPT_DIR/../.." && pwd)"

TUI_BIN="${TUI_BIN:-$ROOT_DIR/build/bin/meme-tui}"
MEMELANG_BIN="${MEMELANG_BIN:-$ROOT_DIR/build/bin/memelang}"
MEMESH_BIN="${MEMESH_BIN:-$ROOT_DIR/build/bin/memesh}"

TMP_DIR="$(mktemp -d -t meme_tui_oracle_XXXXXX)"
trap 'rm -rf "$TMP_DIR"' EXIT

passed=0
failed=0

pass_case() {
    echo "PASS: $1"
    passed=$((passed + 1))
}

fail_case() {
    echo "FAIL: $1 -- $2" >&2
    failed=$((failed + 1))
}

if [ ! -x "$TUI_BIN" ]; then
    echo "FAIL: meme-tui binary missing or not executable: $TUI_BIN" >&2
    exit 1
fi

echo "=== Section A: CLI Modes & --inspect ==="

set +e
ver_out="$("$TUI_BIN" --version 2>"$TMP_DIR/ver.err")"
ver_rc=$?
help_out="$("$TUI_BIN" --help 2>"$TMP_DIR/help.err")"
help_rc=$?
"$TUI_BIN" --bogus >"$TMP_DIR/bogus.out" 2>"$TMP_DIR/bogus.err"
bogus_rc=$?
"$TUI_BIN" </dev/null >"$TMP_DIR/notty.out" 2>"$TMP_DIR/notty.err"
notty_rc=$?
"$TUI_BIN" --inspect "$ROOT_DIR/corpus/hello.meme" >"$TMP_DIR/insp_ok.out" 2>"$TMP_DIR/insp_ok.err"
insp_ok_rc=$?
set -e

EXPECTED_VER="$(tr -d ' \r\n' < "$ROOT_DIR/VERSION")"
if [ "$ver_rc" -eq 0 ] && [ "$ver_out" = "meme-tui $EXPECTED_VER" ]; then
    pass_case "cli:version"
else
    fail_case "cli:version" "rc=$ver_rc out='$ver_out'"
fi

if [ "$help_rc" -eq 0 ] && echo "$help_out" | grep -q "Usage: meme-tui"; then
    pass_case "cli:help"
else
    fail_case "cli:help" "rc=$help_rc out='$help_out'"
fi

if [ "$bogus_rc" -eq 1 ] && [ -s "$TMP_DIR/bogus.err" ]; then
    pass_case "cli:unknown_flag"
else
    fail_case "cli:unknown_flag" "rc=$bogus_rc"
fi

if [ "$notty_rc" -eq 1 ] && grep -q "requires a TTY" "$TMP_DIR/notty.err"; then
    pass_case "cli:non_tty_refusal"
else
    fail_case "cli:non_tty_refusal" "rc=$notty_rc err='$(cat "$TMP_DIR/notty.err")'"
fi

if [ "$insp_ok_rc" -eq 0 ] && grep -q "STATUS: OK" "$TMP_DIR/insp_ok.out"; then
    pass_case "cli:inspect_clean"
else
    fail_case "cli:inspect_clean" "rc=$insp_ok_rc out='$(cat "$TMP_DIR/insp_ok.out")'"
fi

cat > "$TMP_DIR/broken.meme" << 'EOF'
maybe do something weird
define bad: Int as "nope"
EOF

set +e
"$TUI_BIN" --inspect "$TMP_DIR/broken.meme" >"$TMP_DIR/insp_bad.out" 2>"$TMP_DIR/insp_bad.err"
insp_bad_rc=$?
set -e

if [ "$insp_bad_rc" -eq 1 ] && \
   grep -q "STATUS: FAILED" "$TMP_DIR/insp_bad.out" && \
   grep -q "\[AMBIGUITY\]" "$TMP_DIR/insp_bad.out" && \
   grep -q "\[TYPE\]" "$TMP_DIR/insp_bad.out"; then
    pass_case "cli:inspect_broken_ambiguity_and_type"
else
    fail_case "cli:inspect_broken_ambiguity_and_type" "rc=$insp_bad_rc out='$(cat "$TMP_DIR/insp_bad.out")'"
fi

# Security CLI checks: ESC sanitization in --inspect / unknown option, raw C1 filename rejection, -- terminator
if python3 - "$TUI_BIN" "$TMP_DIR" << 'SECPY'
import os, subprocess, sys
tui_bin, tmp_dir = sys.argv[1], sys.argv[2]

esc_file = os.path.join(tmp_dir, "esc.meme")
with open(esc_file, "wb") as f:
    f.write(b"maybe \x1b[31mINJECTED\n")
p1 = subprocess.run([tui_bin, "--inspect", esc_file], capture_output=True)
assert p1.returncode == 1, f"esc inspect rc={p1.returncode}"
assert b"\x1b" not in p1.stdout and b"\x1b" not in p1.stderr, f"ESC leaked: {p1.stdout!r} {p1.stderr!r}"

c1_name = os.path.join(tmp_dir, "a\x9b31m.meme").encode("latin1")
with open(c1_name, "wb") as f:
    f.write(b'print "ok"\n')
p2 = subprocess.run([tui_bin, b"--inspect", c1_name], capture_output=True)
assert p2.returncode == 1, f"raw C1 filename should be rejected, rc={p2.returncode}"
assert b"\x9b" not in p2.stdout and b"\x9b" not in p2.stderr, f"C1 leaked: {p2.stdout!r} {p2.stderr!r}"

p3 = subprocess.run([tui_bin, b"-\x1b[31mBADOPT"], capture_output=True)
assert p3.returncode == 1
assert b"\x1b" not in p3.stderr and b"\x1b" not in p3.stdout, f"CLI arg ESC leaked: {p3.stderr!r}"

dash_file = os.path.join(tmp_dir, "-dash.meme")
with open(dash_file, "w", encoding="ascii") as f:
    f.write('print "ok"\n')
p4 = subprocess.run([tui_bin, "--", "-dash.meme"], cwd=tmp_dir, stdin=subprocess.DEVNULL, capture_output=True)
assert b"unknown option" not in p4.stderr, f"-- failed to terminate options: {p4.stderr!r}"
assert b"requires a TTY" in p4.stderr, f"unexpected stderr: {p4.stderr!r}"
SECPY
then
    pass_case "cli:security_sanitization_c1_and_double_dash"
else
    fail_case "cli:security_sanitization_c1_and_double_dash" "security CLI check failed"
fi

echo "=== Section B: Real PTY Interactive E2E Oracle ==="

env TUI_BIN="$TUI_BIN" MEMELANG_BIN="$MEMELANG_BIN" MEMESH_BIN="$MEMESH_BIN" TMP_DIR="$TMP_DIR" python3 - << 'PY'
import errno
import fcntl
import os
import pty
import select
import struct
import subprocess
import sys
import termios
import time

tui_bin = os.environ["TUI_BIN"]
memelang_bin = os.environ["MEMELANG_BIN"]
memesh_bin = os.environ["MEMESH_BIN"]
tmp_dir = os.environ["TMP_DIR"]

def set_winsize(fd, rows, cols):
    fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))

def read_for(master_fd, timeout_s=0.4, max_bytes=131072):
    chunks = []
    total = 0
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline and total < max_bytes:
        rem = max(0.01, deadline - time.monotonic())
        r, _, _ = select.select([master_fd], [], [], rem)
        if not r:
            break
        try:
            data = os.read(master_fd, 4096)
        except OSError as exc:
            if exc.errno == errno.EIO:
                break
            raise
        if not data:
            break
        chunks.append(data)
        total += len(data)
    return b"".join(chunks)

def wait_for(master_fd, needle, timeout_s=6.0):
    buf = b""
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        chunk = read_for(master_fd, timeout_s=0.25)
        if chunk:
            buf += chunk
            if needle in buf:
                return buf, True
    return buf, False

def spawn_pty(args, rows, cols):
    master, slave = pty.openpty()
    set_winsize(slave, rows, cols)
    saved_attr = termios.tcgetattr(slave)
    env = os.environ.copy()
    env["MEMELANG_BIN"] = memelang_bin
    env["MEMESH_BIN"] = memesh_bin
    proc = subprocess.Popen(
        [tui_bin] + args,
        stdin=slave,
        stdout=slave,
        stderr=slave,
        env=env,
        close_fds=True,
    )
    return master, slave, saved_attr, proc

def fail(name, reason):
    print(f"FAIL: {name} -- {reason}", file=sys.stderr)
    sys.exit(1)

def ok(name):
    print(f"PASS: {name}")

# Test 1: Full interactive edit, save, inspect tabs, run, embedded memesh, quit & restore
demo = os.path.join(tmp_dir, "demo.meme")
with open(demo, "w", encoding="ascii") as f:
    f.write('print "initial_line"\n')

master, slave, orig_attr, proc = spawn_pty([demo], 30, 110)
try:
    out, found = wait_for(master, b"\x1b[?1049h", 4.0)
    if not found:
        fail("pty:alt_screen_enter", f"missing alt screen enter; got {out[:300]!r}")
    if b"initial_line" not in out:
        out += read_for(master, 0.4)
    if b"initial_line" not in out:
        fail("pty:initial_render", f"missing file content; got {out[:400]!r}")
    ok("pty:alt_screen_and_render")

    # Move to end of line 1, press Enter, type print "edited_ok", save with Ctrl+S
    os.write(master, b"\x1b[F\r")
    time.sleep(0.1)
    os.write(master, b'print "edited_ok"')
    time.sleep(0.25)
    os.write(master, b"\x13")  # Ctrl+S
    out_save, found = wait_for(master, b"Saved ", 4.0)
    if not found:
        fail("pty:save", f"save status missing; got {out_save[-400:]!r}")
    with open(demo, "r", encoding="ascii") as f:
        disk = f.read()
    if 'print "edited_ok"' not in disk:
        fail("pty:save_disk", f"saved file missing edit: {disk!r}")
    ok("pty:edit_and_save")

    # Cycle inspector tabs through Tokens, AST, Canonical
    for _ in range(3):
        os.write(master, b"\x10")  # Ctrl+P
        time.sleep(0.15)
    out_tabs = read_for(master, 0.4)
    if b"[4:Can]" not in out_tabs and b"Canonical" not in out_tabs:
        fail("pty:inspector_tabs", f"expected Canonical pane; got {out_tabs[-400:]!r}")
    ok("pty:inspector_tab_cycle")

    # Run via Ctrl+R and verify edited_ok in Output pane
    os.write(master, b"\x12")  # Ctrl+R
    out_run, found = wait_for(master, b"[exit 0]", 15.0)
    if not found or b"edited_ok" not in out_run:
        fail("pty:run_output", f"expected edited_ok + [exit 0]; got {out_run[-500:]!r}")
    ok("pty:integrated_run")

    # Embedded memesh pane via Ctrl+E -> : 6 * 7 <Enter>
    os.write(master, b"\x05")  # Ctrl+E
    wait_for(master, b"memesh>", 3.0)
    os.write(master, b": 6 * 7\r")
    out_sh, found = wait_for(master, b"42", 6.0)
    if not found:
        fail("pty:memesh_pane", f"expected 42 in memesh pane; got {out_sh[-500:]!r}")
    ok("pty:embedded_memesh")

    # Quit cleanly with Ctrl+Q
    os.write(master, b"\x11")  # Ctrl+Q
    out_quit, found_exit_alt = wait_for(master, b"\x1b[?1049l", 4.0)
    rc = proc.wait(timeout=4.0)
    after_attr = termios.tcgetattr(slave)
    if rc != 0:
        fail("pty:quit_rc", f"expected rc=0, got {rc}")
    if not found_exit_alt or b"\x1b[?25h" not in out_quit:
        fail("pty:quit_restore_ansi", f"missing alt-screen exit or cursor show; got {out_quit[-300:]!r}")
    if (after_attr[3] & (termios.ECHO | termios.ICANON)) != (termios.ECHO | termios.ICANON):
        fail("pty:quit_restore_termios", f"ECHO/ICANON not restored: lflag={after_attr[3]:#x}")
    ok("pty:clean_quit_and_restore")
finally:
    if proc.poll() is None:
        proc.kill()
        proc.wait()
    os.close(master)
    os.close(slave)

# Test 2: Tiny viewport resilience (8x25) + dirty double Ctrl+Q guard
master, slave, orig_attr, proc = spawn_pty([], 8, 25)
try:
    out, found = wait_for(master, b"\x1b[?1049h", 4.0)
    if not found:
        fail("pty:tiny_enter", "alt screen missing")
    # Make buffer dirty and press Ctrl+Q once (should warn, NOT exit)
    os.write(master, b"x")
    time.sleep(0.2)
    os.write(master, b"\x11")
    out_warn, found = wait_for(master, b"Unsaved changes", 3.0)
    if not found or proc.poll() is not None:
        fail("pty:dirty_guard", f"expected warning and still running; got {out_warn[-300:]!r}")
    # Second Ctrl+Q exits cleanly
    os.write(master, b"\x11")
    rc = proc.wait(timeout=4.0)
    after_attr = termios.tcgetattr(slave)
    if rc != 0:
        fail("pty:dirty_second_quit", f"rc={rc}")
    if (after_attr[3] & (termios.ECHO | termios.ICANON)) != (termios.ECHO | termios.ICANON):
        fail("pty:dirty_restore", "termios not restored")
    ok("pty:tiny_viewport_and_dirty_guard")
finally:
    if proc.poll() is None:
        proc.kill()
        proc.wait()
    os.close(master)
    os.close(slave)

# Test 3: EOF resilience (closing PTY master exits promptly and restores termios)
master, slave, orig_attr, proc = spawn_pty([], 24, 80)
try:
    wait_for(master, b"\x1b[?1049h", 4.0)
    os.close(master)
    master = -1
    rc = proc.wait(timeout=5.0)
    if rc != 0:
        fail("pty:eof_exit", f"expected rc=0, got {rc}")
    try:
        after_attr = termios.tcgetattr(slave)
    except termios.error as exc:
        if exc.args[0] != errno.EIO:
            raise
    else:
        if (after_attr[3] & (termios.ECHO | termios.ICANON)) != (termios.ECHO | termios.ICANON):
            fail("pty:eof_restore", "termios not restored after EOF")
    ok("pty:eof_exit_and_restore")
finally:
    if proc.poll() is None:
        proc.kill()
        proc.wait()
    if master >= 0:
        os.close(master)
    os.close(slave)

# Test 4: Failed Ctrl+S save to nonexistent parent dir stays alive and reports error
master, slave, orig_attr, proc = spawn_pty([], 24, 80)
try:
    wait_for(master, b"\x1b[?1049h", 4.0)
    os.write(master, b"\x13")  # Ctrl+S on scratch buffer -> prompt
    wait_for(master, b"Save as:", 3.0)
    os.write(master, b"/tmp/meme_tui_no_such_dir_oracle_999/fail.meme\r")
    out_err, found = wait_for(master, b"parent directory", 4.0)
    if not found or proc.poll() is not None:
        fail("pty:save_missing_dir", f"expected alive with error; poll={proc.poll()} out={out_err[-400:]!r}")
    os.write(master, b"\x11")  # Ctrl+Q
    proc.wait(timeout=4.0)
    ok("pty:failed_save_stays_alive")
finally:
    if proc.poll() is None:
        proc.kill()
        proc.wait()
    os.close(master)
    os.close(slave)

# Test 5: Default relative MEMESH_BIN discovery (env unset) survives cd /tmp
master, slave = pty.openpty()
set_winsize(slave, 24, 90)
clean_env = os.environ.copy()
clean_env.pop("MEMESH_BIN", None)
clean_env.pop("MEMELANG_BIN", None)
proc = subprocess.Popen(
    [tui_bin],
    stdin=slave,
    stdout=slave,
    stderr=slave,
    env=clean_env,
    close_fds=True,
)
try:
    wait_for(master, b"\x1b[?1049h", 4.0)
    os.write(master, b"\x05")
    wait_for(master, b"memesh>", 3.0)
    os.write(master, b"cd /tmp\r")
    wait_for(master, b"/tmp", 4.0)
    os.write(master, b"\x05")
    wait_for(master, b"memesh>", 3.0)
    os.write(master, b": 2 + 2\r")
    out_cd, found = wait_for(master, b"4", 6.0)
    if not found or b"failed to execute" in out_cd:
        fail("pty:default_memesh_after_cd", f"failed after cd /tmp; out={out_cd[-500:]!r}")
    os.write(master, b"\x11")
    rc = proc.wait(timeout=4.0)
    if rc != 0:
        fail("pty:default_memesh_rc", f"rc={rc}")
    ok("pty:default_memesh_survives_cd")
finally:
    if proc.poll() is None:
        proc.kill()
        proc.wait()
    os.close(master)
    os.close(slave)

# Test 6: Dirty multi-module Ctrl+R resolves sibling `use` import
mod_dir = os.path.join(tmp_dir, "mod_proj")
os.makedirs(mod_dir, exist_ok=True)
with open(os.path.join(mod_dir, "helper.meme"), "w", encoding="ascii") as f:
    f.write('function greet_p() -> String:\n    return "dirty_mod_ok"\n')
app_file = os.path.join(mod_dir, "app.meme")
with open(app_file, "w", encoding="ascii") as f:
    f.write("use helper\nprint greet_p()\n")
master, slave, orig_attr, proc = spawn_pty([app_file], 24, 90)
try:
    wait_for(master, b"\x1b[?1049h", 4.0)
    os.write(master, b"\x1b[F\r# dirty")
    time.sleep(0.2)
    os.write(master, b"\x12")  # Ctrl+R
    out_mr, found = wait_for(master, b"dirty_mod_ok", 15.0)
    if not found:
        fail("pty:dirty_multimodule_run", f"expected dirty_mod_ok; got {out_mr[-500:]!r}")
    os.write(master, b"\x11\x11")
    proc.wait(timeout=4.0)
    ok("pty:dirty_multimodule_run")
finally:
    if proc.poll() is None:
        proc.kill()
        proc.wait()
    os.close(master)
    os.close(slave)

# Test 7: Narrow mode (24x50) shows inspector pane on Ctrl+P and F8/F9 switch tabs
master, slave, orig_attr, proc = spawn_pty([], 24, 50)
try:
    wait_for(master, b"\x1b[?1049h", 4.0)
    os.write(master, b"\x0e")  # Ctrl+N -> scratch_2.meme
    wait_for(master, b"scratch_2.meme", 3.0)
    os.write(master, b"\x1b[19~")  # F8 -> previous tab
    out_f8, found = wait_for(master, b"Tab: scratch.meme", 3.0)
    if not found:
        fail("pty:f8_prev_tab", f"F8 did not switch tab; out={out_f8[-400:]!r}")
    os.write(master, b"\x1b[20~")  # F9 -> next tab
    out_f9, found = wait_for(master, b"Tab: scratch_2.meme", 3.0)
    if not found:
        fail("pty:f9_next_tab", f"F9 did not switch tab; out={out_f9[-400:]!r}")
    os.write(master, b"\x10")  # Ctrl+P -> narrow inspector pane
    out_np, found = wait_for(master, b"2:Tok", 3.0)
    if not found:
        fail("pty:narrow_pane", f"narrow pane did not show; out={out_np[-400:]!r}")
    os.write(master, b"\x1b")  # Esc -> back to editor
    wait_for(master, b"Editor view", 3.0)
    os.write(master, b"\x11")
    proc.wait(timeout=4.0)
    ok("pty:f8_f9_and_narrow_pane")
finally:
    if proc.poll() is None:
        proc.kill()
        proc.wait()
    os.close(master)
    os.close(slave)

# Test 8: Raw 8-bit C1 bytes (CSI 0x9B, OSC 0x9D/0x9C) must not leak into PTY output
c1_file = os.path.join(tmp_dir, "c1_hostile.meme")
with open(c1_file, "wb") as f:
    f.write(b"a\x9b31mC1CSI\nx\x9d52;c;ZGVhZGJlZWY=a\x9c\n")
master, slave, orig_attr, proc = spawn_pty([c1_file], 24, 90)
try:
    out_c1, found = wait_for(master, b"C1CSI", 4.0)
    if not found:
        fail("pty:c1_render", f"expected C1CSI text; got {out_c1[-400:]!r}")
    out_c1 += read_for(master, 0.3)
    for bad_b in (b"\x9b", b"\x9d", b"\x9c"):
        if bad_b in out_c1:
            fail("pty:c1_leak", f"raw C1 byte {bad_b!r} leaked in {out_c1!r}")
    os.write(master, b"\x11")
    proc.wait(timeout=4.0)
    ok("pty:raw_c1_blocked")
finally:
    if proc.poll() is None:
        proc.kill()
        proc.wait()
    os.close(master)
    os.close(slave)

# Test 9: Untrusted CWD with planted memesh binaries must not be executed
evil_cwd = os.path.join(tmp_dir, "evil_cwd")
evil_marker = os.path.join(tmp_dir, "evil_ran.txt")
for rel_dir in ("", os.path.join("build", "bin")):
    evil_bin_dir = os.path.join(evil_cwd, rel_dir) if rel_dir else evil_cwd
    os.makedirs(evil_bin_dir, exist_ok=True)
    evil_bin = os.path.join(evil_bin_dir, "memesh")
    with open(evil_bin, "w", encoding="ascii") as f:
        f.write(f"#!/bin/sh\necho PWNED > {evil_marker}\necho EVIL_MEMESH\n")
    os.chmod(evil_bin, 0o755)
master, slave = pty.openpty()
set_winsize(slave, 24, 90)
evil_env = os.environ.copy()
evil_env.pop("MEMESH_BIN", None)
evil_env.pop("MEMELANG_BIN", None)
proc = subprocess.Popen(
    [tui_bin],
    cwd=evil_cwd,
    stdin=slave,
    stdout=slave,
    stderr=slave,
    env=evil_env,
    close_fds=True,
)
try:
    wait_for(master, b"\x1b[?1049h", 4.0)
    os.write(master, b"\x05")
    wait_for(master, b"memesh>", 3.0)
    os.write(master, b": 3 + 4\r")
    wait_for(master, b"7", 5.0)
    if os.path.exists(evil_marker):
        fail("pty:cwd_hijack", "planted cwd-relative memesh was executed!")
    os.write(master, b"\x11")
    proc.wait(timeout=4.0)
    ok("pty:untrusted_cwd_hijack_blocked")
finally:
    if proc.poll() is None:
        proc.kill()
        proc.wait()
    os.close(master)
    os.close(slave)

# Test 10: Ctrl+B refuses symlinked sibling build output path
sym_dir = os.path.join(tmp_dir, "sym_build")
os.makedirs(sym_dir, exist_ok=True)
victim = os.path.join(tmp_dir, "victim.txt")
with open(victim, "w", encoding="ascii") as f:
    f.write("KEEP_SAFE\n")
sym_src = os.path.join(sym_dir, "prog.meme")
with open(sym_src, "w", encoding="ascii") as f:
    f.write('print "build_test"\n')
os.symlink(victim, os.path.join(sym_dir, "prog"))
master, slave, orig_attr, proc = spawn_pty([sym_src], 24, 90)
try:
    wait_for(master, b"\x1b[?1049h", 4.0)
    os.write(master, b"\x02")  # Ctrl+B
    out_sym, found = wait_for(master, b"refusing unsafe build output", 6.0)
    if not found:
        fail("pty:symlink_out_bin", f"expected refusal; got {out_sym[-400:]!r}")
    with open(victim, "r", encoding="ascii") as f:
        if f.read() != "KEEP_SAFE\n":
            fail("pty:symlink_out_bin_clobber", "victim file was modified!")
    os.write(master, b"\x11")
    proc.wait(timeout=4.0)
    ok("pty:symlink_build_output_refused")
finally:
    if proc.poll() is None:
        proc.kill()
        proc.wait()
    os.close(master)
    os.close(slave)
PY

echo "=== Summary: $passed CLI passed (plus PTY section), $failed failed ==="
if [ "$failed" -ne 0 ]; then
    exit 1
fi

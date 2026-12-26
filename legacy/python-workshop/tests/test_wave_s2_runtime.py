"""Cross-target runtime & real-PTY test suite for Wave S2 (terminal control & timing).

Parameterized over TARGETS so subsequent backend tasks can extend coverage by
adding targets to TARGETS without duplicating test logic.
"""

from __future__ import annotations

import errno
import fcntl
import functools
import os
from pathlib import Path
import pty
import select
import shutil
import struct
import subprocess
import sys
import termios
import time

import pytest

from memelang.analyzer.verifier import verify_synthesis
from memelang.codegen import TargetLang, generate_code
from memelang.ir.schema import ProgramIR
from memelang.llm.heuristic import HeuristicProvider

TARGETS: tuple[TargetLang, ...] = ("python", "c", "cpp", "rust", "go", "ts")


def _tsc_bin() -> str | None:
    found = shutil.which("tsc")
    if found is not None:
        return found
    fallback = Path.home() / ".local" / "bin" / "tsc"
    return str(fallback) if fallback.exists() else None


@functools.lru_cache(maxsize=1)
def _probe_node() -> tuple[bool, str]:
    node_bin = shutil.which("node")
    if node_bin is None:
        return False, "node not installed"
    proc = subprocess.run(
        [node_bin, "-e", "console.log(1)"],
        capture_output=True,
        text=True,
        check=False,
        timeout=5.0,
    )
    if proc.returncode == 0 and proc.stdout.strip() == "1":
        return True, ""
    detail = (proc.stderr or proc.stdout).strip()
    if "libsimdjson.so.39" in detail:
        return (
            False,
            f"TypeScript runtime skipped: host node failed to load libsimdjson.so.39 ({detail})",
        )
    return False, f"TypeScript runtime skipped: host node failed (rc={proc.returncode}): {detail}"


def _has_target(target: TargetLang) -> bool:
    if target == "c":
        return shutil.which("gcc") is not None
    if target == "cpp":
        return shutil.which("g++") is not None
    if target == "rust":
        return shutil.which("rustc") is not None
    if target == "go":
        return shutil.which("go") is not None
    if target == "ts":
        return _tsc_bin() is not None
    return True


def _require_target(target: TargetLang) -> None:
    if not _has_target(target):
        tool = {"c": "gcc", "cpp": "g++", "rust": "rustc", "go": "go", "ts": "tsc"}[target]
        pytest.skip(f"{tool} not installed")


def _require_runtime(target: TargetLang) -> None:
    if target == "ts":
        ok, reason = _probe_node()
        if not ok:
            pytest.skip(reason)


def _parse_verified(source: str) -> ProgramIR:
    outcome = verify_synthesis(HeuristicProvider().synthesize(source))
    assert outcome.is_unambiguous and outcome.program is not None, (
        f"Verification failed: {outcome}"
    )
    return outcome.program


def _compile_target(
    source: str,
    target: TargetLang,
    out_dir: Path,
    name: str,
) -> tuple[list[str], str]:
    """Compile Memelang source for `target` and return (argv, generated_code)."""
    _require_target(target)
    ir = _parse_verified(source)
    code = generate_code(ir, target)
    out_dir.mkdir(parents=True, exist_ok=True)
    if target == "python":
        script = out_dir / f"{name}.py"
        script.write_text(code, encoding="utf-8")
        return [sys.executable, str(script)], code
    if target == "c":
        src_path = out_dir / f"{name}.c"
        bin_path = out_dir / f"{name}_c"
        src_path.write_text(code, encoding="utf-8")
        proc = subprocess.run(
            ["gcc", "-std=c11", "-O2", "-Wall", "-Wextra", str(src_path), "-o", str(bin_path), "-lm"],
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 0, (
            f"gcc failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}\nCODE:\n{code[-2000:]}"
        )
        assert proc.stderr == "", f"Unexpected gcc warnings:\n{proc.stderr}"
        return [str(bin_path)], code
    if target == "cpp":
        src_path = out_dir / f"{name}.cpp"
        bin_path = out_dir / f"{name}_cpp"
        src_path.write_text(code, encoding="utf-8")
        proc = subprocess.run(
            ["g++", "-std=c++20", "-O2", "-Wall", "-Wextra", str(src_path), "-o", str(bin_path)],
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 0, (
            f"g++ failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}\nCODE:\n{code[-2000:]}"
        )
        assert proc.stderr == "", f"Unexpected g++ warnings:\n{proc.stderr}"
        return [str(bin_path)], code
    if target == "rust":
        src_path = out_dir / f"{name}.rs"
        bin_path = out_dir / f"{name}_rs"
        src_path.write_text(code, encoding="utf-8")
        proc = subprocess.run(
            ["rustc", "--edition=2021", "-O", str(src_path), "-o", str(bin_path)],
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 0, (
            f"rustc failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}\nCODE:\n{code[-2000:]}"
        )
        assert proc.stderr == "", f"Unexpected rustc warnings:\n{proc.stderr}"
        return [str(bin_path)], code
    if target == "go":
        src_path = out_dir / f"{name}.go"
        bin_path = out_dir / f"{name}_go"
        src_path.write_text(code, encoding="utf-8")
        proc = subprocess.run(
            ["go", "build", "-o", str(bin_path), str(src_path)],
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 0, (
            f"go build failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}\nCODE:\n{code[-2000:]}"
        )
        assert proc.stderr == "", f"Unexpected go build warnings:\n{proc.stderr}"
        return [str(bin_path)], code
    if target == "ts":
        tsc_bin = _tsc_bin()
        assert tsc_bin is not None
        src_path = out_dir / f"{name}.ts"
        js_path = out_dir / f"{name}.js"
        src_path.write_text(code, encoding="utf-8")
        proc = subprocess.run(
            [
                tsc_bin,
                "--target",
                "es2022",
                "--module",
                "node16",
                "--outDir",
                str(out_dir),
                str(src_path),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode == 127 and "libsimdjson.so.39" in proc.stderr:
            pytest.skip(
                "host node/tsc unavailable (missing libsimdjson.so.39); "
                "TS type-checking & runtime unverified on this host"
            )
        assert proc.returncode == 0, (
            f"tsc failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}\nCODE:\n{code[-2000:]}"
        )
        assert proc.stdout.strip() == "", f"Unexpected tsc diagnostics:\n{proc.stdout}"
        return ["node", str(js_path)], code
    raise ValueError(f"Unsupported target in Wave S2 runtime tests: {target!r}")


def _set_pty_winsize(fd: int, rows: int, cols: int) -> None:
    packed = struct.pack("HHHH", rows, cols, 0, 0)
    fcntl.ioctl(fd, termios.TIOCSWINSZ, packed)


def _read_until_marker(fd: int, marker: bytes, timeout: float = 5.0) -> bytes:
    deadline = time.monotonic() + timeout
    buf = bytearray()
    while marker not in buf:
        rem = deadline - time.monotonic()
        if rem <= 0:
            raise AssertionError(f"Timed out waiting for {marker!r}; got {bytes(buf)!r}")
        r, _, _ = select.select([fd], [], [], rem)
        if not r:
            continue
        try:
            chunk = os.read(fd, 4096)
        except OSError as exc:
            if exc.errno == errno.EIO:
                break
            raise
        if not chunk:
            break
        buf.extend(chunk)
    return bytes(buf)


def _drain_fd(fd: int, timeout: float = 5.0) -> bytes:
    deadline = time.monotonic() + timeout
    buf = bytearray()
    while True:
        rem = deadline - time.monotonic()
        if rem <= 0:
            break
        r, _, _ = select.select([fd], [], [], rem)
        if not r:
            break
        try:
            chunk = os.read(fd, 4096)
        except OSError as exc:
            if exc.errno == errno.EIO:
                break
            raise
        if not chunk:
            break
        buf.extend(chunk)
    return bytes(buf)


def _init_known_termios(fd: int) -> list:
    attrs = termios.tcgetattr(fd)
    attrs[0] |= (
        termios.BRKINT
        | termios.ICRNL
        | termios.INPCK
        | termios.ISTRIP
        | termios.IXON
    )
    attrs[1] |= termios.OPOST
    attrs[2] |= termios.CS8
    attrs[3] |= termios.ECHO | termios.ICANON | termios.IEXTEN | termios.ISIG
    attrs[6][termios.VMIN] = 1
    attrs[6][termios.VTIME] = 0
    termios.tcsetattr(fd, termios.TCSANOW, attrs)
    return termios.tcgetattr(fd)


_KEY_LOOP_SOURCE = """
define running: Bool as true
while running:
    define k: Optional<String> as read key
    if k is nothing:
        set running to false
    else:
        print value of k
""".lstrip()

_SINGLE_KEY_SOURCE = """
define k: Optional<String> as read key
if k is nothing:
    print "<EOF>"
else:
    print value of k
""".lstrip()


@pytest.fixture(scope="module")
def key_loop_cmds(tmp_path_factory: pytest.TempPathFactory):
    base = tmp_path_factory.mktemp("wave_s2_key_loop")
    cache: dict[TargetLang, list[str]] = {}

    def _get(target: TargetLang) -> list[str]:
        if target not in cache:
            cache[target] = _compile_target(_KEY_LOOP_SOURCE, target, base / target, "key_loop")[0]
        return cache[target]

    return _get


@pytest.fixture(scope="module")
def single_key_cmds(tmp_path_factory: pytest.TempPathFactory):
    base = tmp_path_factory.mktemp("wave_s2_single_key")
    cache: dict[TargetLang, list[str]] = {}

    def _get(target: TargetLang) -> list[str]:
        if target not in cache:
            cache[target] = _compile_target(_SINGLE_KEY_SOURCE, target, base / target, "single_key")[0]
        return cache[target]

    return _get


def _run_key_loop(cmd: list[str], data: bytes) -> list[str]:
    proc = subprocess.run(cmd, input=data, capture_output=True, timeout=5.0, check=False)
    assert proc.returncode == 0, f"stderr={proc.stderr!r} stdout={proc.stdout!r}"
    assert proc.stderr == b""
    out = proc.stdout.decode("utf-8")
    return out.splitlines()


def _run_single_key(cmd: list[str], data: bytes) -> str:
    proc = subprocess.run(cmd, input=data, capture_output=True, timeout=5.0, check=False)
    assert proc.returncode == 0, f"stderr={proc.stderr!r} stdout={proc.stdout!r}"
    assert proc.stderr == b""
    return proc.stdout.decode("utf-8").removesuffix("\n")


@pytest.mark.parametrize("target", TARGETS)
def test_key_decoder_full_matrix(
    target: TargetLang,
    key_loop_cmds,
) -> None:
    _require_target(target)
    cmd = key_loop_cmds(target)
    _require_runtime(target)

    cases: list[tuple[bytes, str]] = [
        # Printable ASCII
        (b"a", "a"),
        (b" ", " "),
        (b"~", "~"),
        # Control keys
        (b"\r", "enter"),
        (b"\n", "enter"),
        (b"\t", "tab"),
        (b"\x7f", "backspace"),
        (b"\x08", "backspace"),
        (b"\x00", "ctrl+space"),
        (b"\x01", "ctrl+a"),
        (b"\x03", "ctrl+c"),
        (b"\x1a", "ctrl+z"),
        # Arrows (CSI and SS3)
        (b"\x1b[A", "up"),
        (b"\x1b[B", "down"),
        (b"\x1b[C", "right"),
        (b"\x1b[D", "left"),
        (b"\x1bOA", "up"),
        (b"\x1bOB", "down"),
        (b"\x1bOC", "right"),
        (b"\x1bOD", "left"),
        # Home / End (all variants)
        (b"\x1b[H", "home"),
        (b"\x1bOH", "home"),
        (b"\x1b[1~", "home"),
        (b"\x1b[7~", "home"),
        (b"\x1b[F", "end"),
        (b"\x1bOF", "end"),
        (b"\x1b[4~", "end"),
        (b"\x1b[8~", "end"),
        # Navigation / Shift+Tab
        (b"\x1b[2~", "insert"),
        (b"\x1b[3~", "delete"),
        (b"\x1b[5~", "page_up"),
        (b"\x1b[6~", "page_down"),
        (b"\x1b[Z", "shift+tab"),
        # Function keys F1..F12 (SS3 + CSI)
        (b"\x1bOP", "f1"),
        (b"\x1bOQ", "f2"),
        (b"\x1bOR", "f3"),
        (b"\x1bOS", "f4"),
        (b"\x1b[11~", "f1"),
        (b"\x1b[12~", "f2"),
        (b"\x1b[13~", "f3"),
        (b"\x1b[14~", "f4"),
        (b"\x1b[15~", "f5"),
        (b"\x1b[17~", "f6"),
        (b"\x1b[18~", "f7"),
        (b"\x1b[19~", "f8"),
        (b"\x1b[20~", "f9"),
        (b"\x1b[21~", "f10"),
        (b"\x1b[23~", "f11"),
        (b"\x1b[24~", "f12"),
        # Alt + printable
        (b"\x1bx", "alt+x"),
        # Unknown CSI / SS3 / non-printable alt
        (b"\x1b[99~", "unknown"),
        (b"\x1bOX", "unknown"),
        (b"\x1b\x01", "unknown"),
        # Valid UTF-8 (2-, 3-, and 4-byte)
        ("é".encode("utf-8"), "é"),
        ("€".encode("utf-8"), "€"),
        ("😀".encode("utf-8"), "😀"),
    ]

    payload = b"".join(raw for raw, _ in cases)
    expected = [name for _, name in cases]
    assert _run_key_loop(cmd, payload) == expected


@pytest.mark.parametrize("target", TARGETS)
@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (b"\x1b", "escape"),
        (b"\x1b[", "alt+["),
        (b"\x1bO", "alt+O"),
        # Hostile 20-byte CSI (>16 bytes after ESC)
        (b"\x1b[1;2;3;4;5;6;7;8;9m", "unknown"),
        # Invalid UTF-8 sequences
        (b"\xc0\xaf", "unknown"),            # overlong 2-byte
        (b"\xe0\x80\xaf", "unknown"),        # overlong 3-byte
        (b"\xf0\x80\x80\xaf", "unknown"),    # overlong 4-byte
        (b"\xed\xa0\x80", "unknown"),        # UTF-16 surrogate U+D800
        (b"\xf4\x90\x80\x80", "unknown"),    # > U+10FFFF
        (b"\x80", "unknown"),                # lone continuation byte
        (b"\xe2\x82", "unknown"),            # truncated 3-byte UTF-8
        (b"\xf5\x80\x80\x80", "unknown"),    # invalid lead > 0xF4
        (b"\x1c", "unknown"),                # control 0x1c..0x1f
        (b"", "<EOF>"),
    ],
)
def test_key_decoder_eof_hostile_and_invalid_utf8(
    target: TargetLang,
    single_key_cmds,
    raw: bytes,
    expected: str,
) -> None:
    _require_target(target)
    cmd = single_key_cmds(target)
    _require_runtime(target)
    assert _run_single_key(cmd, raw) == expected


@pytest.mark.parametrize("target", TARGETS)
def test_timeout_and_sleep(target: TargetLang, tmp_path: Path) -> None:
    _require_target(target)
    src = (
        "define k_neg: Optional<String> as read key within -5 milliseconds\n"
        "print (k_neg is nothing)\n"
        "sleep -10 milliseconds\n"
        "sleep 0 milliseconds\n"
        'print "OK"\n'
    )
    cmd, _ = _compile_target(src, target, tmp_path, "neg_timeout")
    sleep_src = "sleep 30 milliseconds\n"
    sleep_cmd, _ = _compile_target(sleep_src, target, tmp_path, "sleep_pos")
    pty_src = (
        "define k: Optional<String> as read key within 25 milliseconds\n"
        "print (k is nothing)\n"
    )
    pty_cmd, _ = _compile_target(pty_src, target, tmp_path, "pty_timeout")
    ready_src = (
        "define k0: Optional<String> as read key within 0 milliseconds\n"
        "define k1: Optional<String> as read key within -5 milliseconds\n"
        'print value of k0 or else "NONE"\n'
        'print value of k1 or else "NONE"\n'
    )
    ready_cmd, _ = _compile_target(ready_src, target, tmp_path, "ready_nonblock")
    _require_runtime(target)
    t0 = time.monotonic()
    proc = subprocess.run(cmd, input=b"", capture_output=True, timeout=5.0, check=False)
    elapsed = time.monotonic() - t0
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout == b"true\nOK\n"
    assert elapsed < 1.0

    proc = subprocess.run(ready_cmd, input=b"xy", capture_output=True, timeout=5.0, check=False)
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout == b"x\ny\n"

    t0 = time.monotonic()
    proc = subprocess.run(sleep_cmd, input=b"", capture_output=True, timeout=5.0, check=False)
    elapsed_ms = (time.monotonic() - t0) * 1000.0
    assert proc.returncode == 0, proc.stderr
    assert elapsed_ms >= 25.0

    # Idle PTY timeout: read key within 25 milliseconds
    master_fd, slave_fd = pty.openpty()
    try:
        t0 = time.monotonic()
        proc = subprocess.Popen(
            pty_cmd,
            stdin=slave_fd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        os.close(slave_fd)
        slave_fd = -1
        out, err = proc.communicate(timeout=5.0)
        elapsed_ms = (time.monotonic() - t0) * 1000.0
        assert proc.returncode == 0, err
        assert out == b"true\n"
        assert 20.0 <= elapsed_ms < 500.0
    finally:
        if slave_fd >= 0:
            os.close(slave_fd)
        os.close(master_fd)


@pytest.mark.parametrize("target", TARGETS)
def test_print_without_newline_and_ansi_round_trip(target: TargetLang, tmp_path: Path) -> None:
    _require_target(target)
    src = (
        'print without newline "A", 1\n'
        'print without newline "B"\n'
    )
    cmd, _ = _compile_target(src, target, tmp_path, "raw_print")
    ansi_src = (
        'define esc: String as character of 27\n'
        'print without newline esc + "[31mhi" + esc + "[0m"\n'
    )
    ansi_cmd, _ = _compile_target(ansi_src, target, tmp_path, "raw_ansi")
    _require_runtime(target)
    proc = subprocess.run(cmd, capture_output=True, timeout=5.0, check=False)
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout == b"A 1B"

    proc = subprocess.run(ansi_cmd, capture_output=True, timeout=5.0, check=False)
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout == b"\x1b[31mhi\x1b[0m"


@pytest.mark.parametrize("target", TARGETS)
def test_terminal_size_record_only_and_declaration_ordering(
    target: TargetLang,
    tmp_path: Path,
) -> None:
    _require_target(target)
    # Transitive TerminalSize without any `terminal size` expression
    rec_only_src = (
        "define sz: TerminalSize as TerminalSize(rows=24, cols=80)\n"
        "define sizes: List<TerminalSize> as [sz]\n"
        "print sz.rows, sz.cols, length of sizes\n"
    )
    cmd1, _ = _compile_target(rec_only_src, target, tmp_path, "rec_only")
    # `terminal size` with NO user-defined records (checks C struct/typedef ordering)
    expr_only_src = (
        "define sz: Optional<TerminalSize> as terminal size\n"
        "print (sz is nothing)\n"
    )
    cmd2, _ = _compile_target(expr_only_src, target, tmp_path, "expr_only")
    _require_runtime(target)
    proc1 = subprocess.run(cmd1, capture_output=True, timeout=5.0, check=False)
    assert proc1.returncode == 0, proc1.stderr
    assert proc1.stdout == b"24 80 1\n"

    proc2 = subprocess.run(cmd2, input=b"", capture_output=True, timeout=5.0, check=False)
    assert proc2.returncode == 0, proc2.stderr
    assert proc2.stdout == b"true\n"


@pytest.mark.parametrize("target", TARGETS)
def test_non_tty_piped_behavior(target: TargetLang, tmp_path: Path) -> None:
    _require_target(target)
    src = (
        "enter raw mode\n"
        "enter raw mode\n"
        "print is terminal\n"
        "define sz: Optional<TerminalSize> as terminal size\n"
        "print (sz is nothing)\n"
        "exit raw mode\n"
        "exit raw mode\n"
        'print "CLEAN"\n'
    )
    cmd, _ = _compile_target(src, target, tmp_path, "non_tty")
    _require_runtime(target)
    proc = subprocess.run(cmd, input=b"", capture_output=True, timeout=5.0, check=False)
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout == b"false\ntrue\nCLEAN\n"


@pytest.mark.parametrize("target", TARGETS)
def test_real_pty_size_and_raw_mode_flags(target: TargetLang, tmp_path: Path) -> None:
    _require_target(target)
    src = (
        "print is terminal\n"
        "define sz: Optional<TerminalSize> as terminal size\n"
        "if sz is nothing:\n"
        '    print "NONE"\n'
        "else:\n"
        "    define s: TerminalSize as value of sz\n"
        "    print s.rows, s.cols\n"
        "enter raw mode\n"
        "enter raw mode\n"
        'print "RAW_READY"\n'
        "define k1: Optional<String> as read key\n"
        "exit raw mode\n"
        "exit raw mode\n"
        'print "EXITED"\n'
        "define k2: Optional<String> as read key\n"
        'print "DONE"\n'
    )
    cmd, _ = _compile_target(src, target, tmp_path, "pty_flags")
    _require_runtime(target)
    master_fd, slave_fd = pty.openpty()
    try:
        _set_pty_winsize(slave_fd, 40, 120)
        orig = _init_known_termios(slave_fd)
        proc = subprocess.Popen(
            cmd,
            stdin=slave_fd,
            stdout=slave_fd,
            stderr=subprocess.PIPE,
        )
        raw_out = _read_until_marker(master_fd, b"RAW_READY", timeout=5.0)
        assert b"true" in raw_out
        assert b"40 120" in raw_out

        raw_attrs = termios.tcgetattr(slave_fd)
        in_mask = (
            termios.BRKINT
            | termios.ICRNL
            | termios.INPCK
            | termios.ISTRIP
            | termios.IXON
        )
        local_mask = termios.ECHO | termios.ICANON | termios.IEXTEN | termios.ISIG
        assert (raw_attrs[0] & in_mask) == 0
        assert (raw_attrs[2] & termios.CSIZE) == termios.CS8
        assert (raw_attrs[3] & local_mask) == 0
        assert raw_attrs[1] == orig[1]  # OPOST preserved untouched
        assert raw_attrs[6][termios.VMIN] == 1
        assert raw_attrs[6][termios.VTIME] == 0

        os.write(master_fd, b"q")
        _read_until_marker(master_fd, b"EXITED", timeout=5.0)
        restored = termios.tcgetattr(slave_fd)
        assert restored[:4] == orig[:4]
        assert restored[6][termios.VMIN] == orig[6][termios.VMIN]
        assert restored[6][termios.VTIME] == orig[6][termios.VTIME]

        os.write(master_fd, b"z\n")
        _read_until_marker(master_fd, b"DONE", timeout=5.0)
        proc.wait(timeout=5.0)
        stderr = proc.stderr.read() if proc.stderr else b""
        assert proc.returncode == 0, stderr
        assert stderr == b""
    finally:
        os.close(slave_fd)
        os.close(master_fd)


@pytest.mark.parametrize("target", TARGETS)
@pytest.mark.parametrize(
    ("exit_stmt", "expected_rc"),
    [
        ("exit with code 7\n", 7),
        ('fail with "boom"\n', 1),
    ],
)
def test_real_pty_auto_restore_on_abnormal_exit(
    target: TargetLang,
    tmp_path: Path,
    exit_stmt: str,
    expected_rc: int,
) -> None:
    _require_target(target)
    src = f"enter raw mode\n{exit_stmt}"
    cmd, _ = _compile_target(src, target, tmp_path, f"pty_exit_{expected_rc}")
    _require_runtime(target)
    master_fd, slave_fd = pty.openpty()
    try:
        orig = _init_known_termios(slave_fd)
        proc = subprocess.Popen(
            cmd,
            stdin=slave_fd,
            stdout=slave_fd,
            stderr=subprocess.PIPE,
        )
        proc.wait(timeout=5.0)
        _drain_fd(master_fd, timeout=0.2)
        assert proc.returncode == expected_rc
        after = termios.tcgetattr(slave_fd)
        assert after[:4] == orig[:4]
        assert after[6][termios.VMIN] == orig[6][termios.VMIN]
        assert after[6][termios.VTIME] == orig[6][termios.VTIME]
    finally:
        os.close(slave_fd)
        os.close(master_fd)


@pytest.mark.parametrize("target", TARGETS)
@pytest.mark.parametrize(
    ("panic_kind", "body"),
    [
        ("oob", "define xs: List<Int> as [1]\nprint xs[5]\n"),
        ("unwrap_nothing", "define x: Optional<Int> as nothing\nprint value of x\n"),
    ],
)
def test_real_pty_auto_restore_on_runtime_panic(
    target: TargetLang,
    tmp_path: Path,
    panic_kind: str,
    body: str,
) -> None:
    _require_target(target)
    src = f"enter raw mode\n{body}"
    cmd, _ = _compile_target(src, target, tmp_path, f"pty_panic_{panic_kind}")
    _require_runtime(target)
    master_fd, slave_fd = pty.openpty()
    try:
        orig = _init_known_termios(slave_fd)
        proc = subprocess.Popen(
            cmd,
            stdin=slave_fd,
            stdout=slave_fd,
            stderr=subprocess.PIPE,
        )
        proc.wait(timeout=5.0)
        _drain_fd(master_fd, timeout=0.2)
        assert proc.returncode != 0
        after = termios.tcgetattr(slave_fd)
        assert after[:4] == orig[:4]
        assert after[6][termios.VMIN] == orig[6][termios.VMIN]
        assert after[6][termios.VTIME] == orig[6][termios.VTIME]
    finally:
        os.close(slave_fd)
        os.close(master_fd)


@pytest.mark.parametrize("target", TARGETS)
def test_read_key_timeout_does_not_steal_subsequent_read_line(
    target: TargetLang,
    tmp_path: Path,
) -> None:
    _require_target(target)
    src = (
        "define k: Optional<String> as read key within 30 milliseconds\n"
        "print (k is nothing)\n"
        "define line: String as read line\n"
        "print line\n"
    )
    cmd, _ = _compile_target(src, target, tmp_path, "key_then_readline")
    _require_runtime(target)
    rfd, wfd = os.pipe()
    try:
        proc = subprocess.Popen(
            cmd,
            stdin=rfd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        os.close(rfd)
        rfd = -1
        time.sleep(0.08)
        os.write(wfd, b"hello\n")
        os.close(wfd)
        wfd = -1
        out, err = proc.communicate(timeout=5.0)
        assert proc.returncode == 0, err
        assert out == b"true\nhello\n"
    finally:
        if rfd >= 0:
            os.close(rfd)
        if wfd >= 0:
            os.close(wfd)


@pytest.mark.parametrize("target", TARGETS)
def test_real_pty_realtime_esc_and_chunked_csi(target: TargetLang, tmp_path: Path) -> None:
    _require_target(target)
    src = (
        "enter raw mode\n"
        'print without newline "READY"\n'
        "define k1: Optional<String> as read key within 1000 milliseconds\n"
        "define k2: Optional<String> as read key within 1000 milliseconds\n"
        "exit raw mode\n"
        'print value of k1 + "," + value of k2\n'
    )
    cmd, _ = _compile_target(src, target, tmp_path, "pty_esc")
    _require_runtime(target)
    master_fd, slave_fd = pty.openpty()
    try:
        _init_known_termios(slave_fd)
        proc = subprocess.Popen(
            cmd,
            stdin=slave_fd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        assert proc.stdout is not None
        ready = proc.stdout.read(5)
        assert ready == b"READY"

        # Standalone ESC followed by 60 ms silence -> "escape" via 25 ms poll
        os.write(master_fd, b"\x1b")
        time.sleep(0.06)

        # Chunked CSI arrow sequence -> "up"
        os.write(master_fd, b"\x1b")
        time.sleep(0.005)
        os.write(master_fd, b"[")
        time.sleep(0.005)
        os.write(master_fd, b"A")

        rest, err = proc.communicate(timeout=5.0)
        assert proc.returncode == 0, err
        assert rest == b"escape,up\n"
    finally:
        os.close(slave_fd)
        os.close(master_fd)


@pytest.mark.parametrize("target", TARGETS)
def test_read_key_huge_timeout_no_overflow(target: TargetLang, tmp_path: Path) -> None:
    _require_target(target)
    src = (
        "define k: Optional<String> as read key within 9223372036854775807 milliseconds\n"
        "print value of k\n"
    )
    cmd, _ = _compile_target(src, target, tmp_path, "huge_timeout")
    _require_runtime(target)
    proc = subprocess.run(cmd, input=b"x", capture_output=True, timeout=5.0, check=False)
    assert proc.returncode == 0, proc.stderr
    assert proc.stderr == b""
    assert proc.stdout == b"x\n"


@pytest.mark.parametrize("target", TARGETS)
def test_no_wave_s2_runtime_bloat_when_unused(target: TargetLang, tmp_path: Path) -> None:
    _require_target(target)
    _, code = _compile_target("print 42\n", target, tmp_path, "plain")
    for marker in (
        "_meme_enter_raw_mode",
        "_meme_exit_raw_mode",
        "_meme_terminal_size",
        "_meme_read_key",
        "_meme_sleep_ms",
        "termios",
        "sys/ioctl.h",
        "poll.h",
    ):
        assert marker not in code, f"Unexpected Wave S2 helper {marker!r} in plain {target} output"

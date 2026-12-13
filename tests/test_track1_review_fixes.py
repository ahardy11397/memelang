"""Regression tests for Track 1 (v0.6.0-beta) code, streamline, and security review fixes."""

from __future__ import annotations

import os
from pathlib import Path
import shutil
import stat
import subprocess

import pytest

from memelang.analyzer.verifier import verify_program, verify_synthesis
from memelang.codegen import TargetLang, generate_code
from memelang.llm.heuristic import HeuristicProvider
from memelang.runner.executor import execute_ir

ALL_TARGETS: tuple[TargetLang, ...] = ("python", "c", "cpp", "rust", "go", "ts")


def _compile_meme(src: str) -> object:
    prov = HeuristicProvider()
    syn = prov.synthesize(src)
    outcome = verify_synthesis(syn)
    assert outcome.program is not None, f"Verification failed: {outcome}"
    return verify_program(outcome.program)


def _have_target_toolchain(target: TargetLang) -> bool:
    cmds = {
        "python": "python3",
        "c": "gcc",
        "cpp": "g++",
        "rust": "rustc",
        "go": "go",
        "ts": "node",
    }
    if target == "ts":
        return shutil.which("node") is not None and shutil.which("tsc") is not None
    return shutil.which(cmds[target]) is not None


def test_c_cow_list_aliasing_asan_ubsan(tmp_path: Path) -> None:
    src = """
record Box:
    items: List<Int>

function bump_param(xs: List<Int>) -> List<Int>:
    append 99 to xs
    return xs

define a: List<Int> as [1, 2]
define grid: List<List<Int>> as empty List<List<Int>>
append a to grid
append 3 to a
append 4 to a
append 5 to a
print grid

define literal_grid: List<List<Int>> as [a]
append 6 to a
print literal_grid

define b: Box as Box(items=a)
define extracted: List<Int> as b.items
append 77 to extracted
print b.items
print extracted

define m: Map<String, List<Int>> as {"k": a}
define mv: List<Int> as m["k"]
append 88 to mv
print m["k"]

define opt_l: Optional<List<Int>> as optional a
define unwr: List<Int> as value of opt_l
append 66 to unwr
print value of opt_l

define or_def: List<Int> as opt_l or else [10, 20]
append 55 to or_def
print value of opt_l

for each row in grid:
    append 44 to row
print grid

define param_out: List<Int> as bump_param(b.items)
print b.items
print param_out
"""
    ir = _compile_meme(src)
    cpp_dir = tmp_path / "cpp"
    cpp_dir.mkdir()
    cpp_res = execute_ir(ir, target="cpp", cwd=cpp_dir)
    assert cpp_res.returncode == 0, cpp_res.stderr

    c_code = generate_code(ir, target="c")
    c_file = tmp_path / "cow_asan.c"
    c_bin = tmp_path / "cow_asan"
    c_file.write_text(c_code, encoding="utf-8")

    comp = subprocess.run(
        ["gcc", "-std=c11", "-O1", "-g", "-fsanitize=address,undefined", "-fno-omit-frame-pointer", str(c_file), "-lm", "-o", str(c_bin)],
        capture_output=True,
        text=True,
    )
    assert comp.returncode == 0, f"ASan compile failed:\n{comp.stderr}"

    env = dict(os.environ)
    env["ASAN_OPTIONS"] = "detect_leaks=0"
    run = subprocess.run([str(c_bin)], capture_output=True, text=True, env=env)
    assert run.returncode == 0, f"ASan run failed:\n{run.stderr}"
    assert run.stdout == cpp_res.stdout
    assert run.stdout.splitlines()[0] == "[[1, 2]]"


@pytest.mark.parametrize("target", ALL_TARGETS)
def test_optional_string_equality_parity(tmp_path: Path, target: TargetLang) -> None:
    if not _have_target_toolchain(target):
        pytest.skip(f"Toolchain for {target} missing")
    src = """
define line_opt: Optional<String> as read line or else nothing
print line_opt == optional "hello"
print line_opt == optional "other"
define built: Optional<String> as optional ("a" + "b")
print built == optional "ab"
"""
    ir = _compile_meme(src)
    work = tmp_path / target
    work.mkdir()
    res = execute_ir(ir, target=target, cwd=work, stdin_text="hello\n")
    assert res.returncode == 0, res.stderr
    assert res.stdout == "true\nfalse\ntrue\n"


def test_rust_arm_nofollow_constant() -> None:
    src = """
write file "x.txt" with "ok"
"""
    ir = _compile_meme(src)
    rs_code = generate_code(ir, target="rust")
    assert 'any(target_arch = "aarch64", target_arch = "arm"' in rs_code
    assert "const FLAG: i32 = 0x8000;" in rs_code
    assert "0x40000" not in rs_code


def test_fifo_rejection_c_json_and_go_reads(tmp_path: Path) -> None:
    if not hasattr(os, "mkfifo"):
        pytest.skip("FIFO unsupported on this platform")

    fifo_path = tmp_path / "pipe.json"
    os.mkfifo(fifo_path)

    if _have_target_toolchain("c"):
        src_c = """
record Item:
    name: String

define r: Item as read json record Item from file "pipe.json" or else Item(name="fallback")
print r.name
"""
        ir_c = _compile_meme(src_c)
        c_dir = tmp_path / "c_run"
        c_dir.mkdir()
        os.mkfifo(c_dir / "pipe.json")
        c_code = generate_code(ir_c, target="c")
        c_file = c_dir / "fifo.c"
        c_bin = c_dir / "fifo"
        c_file.write_text(c_code, encoding="utf-8")
        subprocess.run(["gcc", "-std=c11", "-O2", str(c_file), "-lm", "-o", str(c_bin)], check=True)
        res = subprocess.run([str(c_bin)], cwd=c_dir, capture_output=True, text=True, timeout=3)
        assert res.returncode == 0
        assert res.stdout == "fallback\n"

    if _have_target_toolchain("go"):
        src_go = """
print file exists "pipe.json"
define s: Optional<String> as read string from file "pipe.json" or else nothing
print s is nothing
"""
        ir_go = _compile_meme(src_go)
        go_dir = tmp_path / "go_run"
        go_dir.mkdir()
        os.mkfifo(go_dir / "pipe.json")
        res = execute_ir(ir_go, target="go", cwd=go_dir)
        assert res.returncode == 0, res.stderr
        assert res.stdout == "false\ntrue\n"


@pytest.mark.parametrize("target", ALL_TARGETS)
def test_move_and_rename_reject_symlink_source(tmp_path: Path, target: TargetLang) -> None:
    if not _have_target_toolchain(target):
        pytest.skip(f"Toolchain for {target} missing")

    work_move = tmp_path / f"{target}_move"
    work_move.mkdir()
    (work_move / "real.txt").write_text("secret", encoding="utf-8")
    (work_move / "link.txt").symlink_to(work_move / "real.txt")

    ir_move = _compile_meme('move file "link.txt" to "dest.txt"')
    res_move = execute_ir(ir_move, target=target, cwd=work_move)
    assert res_move.returncode != 0
    assert not (work_move / "dest.txt").exists()
    assert (work_move / "real.txt").read_text(encoding="utf-8") == "secret"

    work_ren = tmp_path / f"{target}_ren"
    work_ren.mkdir()
    (work_ren / "real.txt").write_text("secret", encoding="utf-8")
    (work_ren / "link.txt").symlink_to(work_ren / "real.txt")

    ir_ren = _compile_meme('rename file "link.txt" to "renamed.txt"')
    res_ren = execute_ir(ir_ren, target=target, cwd=work_ren)
    assert res_ren.returncode != 0
    assert not (work_ren / "renamed.txt").exists()


@pytest.mark.parametrize("target", ("c", "cpp", "python"))
def test_atomic_write_honors_umask_0077(tmp_path: Path, target: TargetLang) -> None:
    if not _have_target_toolchain(target):
        pytest.skip(f"Toolchain for {target} missing")

    ir = _compile_meme('write file "secret.txt" with "classified"')
    work = tmp_path / target
    work.mkdir()

    old_umask = os.umask(0o077)
    try:
        res = execute_ir(ir, target=target, cwd=work)
    finally:
        os.umask(old_umask)
    assert res.returncode == 0, res.stderr
    mode = stat.S_IMODE((work / "secret.txt").stat().st_mode)
    assert mode == 0o600, f"Expected 0600 under umask 0077, got {oct(mode)}"


def test_user_function_named_format_parses_and_runs(tmp_path: Path) -> None:
    src = """
function format(x: Int) -> String:
    return "v=" + text of x

print format(42)
"""
    ir = _compile_meme(src)
    res = execute_ir(ir, target="python", cwd=tmp_path)
    assert res.returncode == 0
    assert res.stdout == "v=42\n"


@pytest.mark.parametrize("target", ALL_TARGETS)
def test_test_block_and_assert_string_escaping(tmp_path: Path, target: TargetLang) -> None:
    if not _have_target_toolchain(target):
        pytest.skip(f"Toolchain for {target} missing")

    src = """
test my_escape_test:
    assert "??/" != "\U0001f600"
print "ok"
"""
    ir = _compile_meme(src)
    work = tmp_path / target
    work.mkdir()
    res = execute_ir(ir, target=target, cwd=work)
    assert res.returncode == 0, res.stderr
    assert res.stdout == "ok\n"

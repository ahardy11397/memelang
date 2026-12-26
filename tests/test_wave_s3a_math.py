"""Tests for Wave S3A: core & transcendental math builtins (18 builtins)."""

from __future__ import annotations

import functools
import shutil
import subprocess
from pathlib import Path

import pytest

from memelang.analyzer import StaticVerificationError, verify_program
from memelang.codegen import generate_code
from memelang.ir import IntOfExpr, MathConstExpr, MathFuncExpr, ProgramIR, to_canonical_meme
from memelang.llm.heuristic import HeuristicProvider

TARGETS = ("python", "rust", "cpp", "go", "c", "ts")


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
    return False, f"TypeScript runtime skipped: {detail}"


def _parse(src: str) -> ProgramIR:
    return ProgramIR(statements=HeuristicProvider().synthesize(src).items)


def _compile_and_run_rc(target: str, src: str, tmp_path: Path) -> tuple[int, str, str]:
    prog = _parse(src)
    verify_program(prog)
    code = generate_code(prog, target)
    run_dir = tmp_path / target
    run_dir.mkdir(parents=True, exist_ok=True)

    if target == "python":
        f = run_dir / "prog.py"
        f.write_text(code, encoding="utf-8")
        proc = subprocess.run(["python3", str(f)], cwd=run_dir, capture_output=True, text=True)
    elif target == "rust":
        if not shutil.which("rustc"):
            pytest.skip("rustc not installed")
        f = run_dir / "prog.rs"
        b = run_dir / "prog_rs"
        f.write_text(code, encoding="utf-8")
        build = subprocess.run(["rustc", "-O", str(f), "-o", str(b)], capture_output=True, text=True)
        assert build.returncode == 0, build.stderr
        proc = subprocess.run([str(b)], cwd=run_dir, capture_output=True, text=True)
    elif target == "cpp":
        if not shutil.which("g++"):
            pytest.skip("g++ not installed")
        f = run_dir / "prog.cpp"
        b = run_dir / "prog_cpp"
        f.write_text(code, encoding="utf-8")
        build = subprocess.run(["g++", "-std=c++20", "-O2", str(f), "-o", str(b)], capture_output=True, text=True)
        assert build.returncode == 0, build.stderr
        proc = subprocess.run([str(b)], cwd=run_dir, capture_output=True, text=True)
    elif target == "go":
        if not shutil.which("go"):
            pytest.skip("go not installed")
        f = run_dir / "prog.go"
        b = run_dir / "prog_go"
        f.write_text(code, encoding="utf-8")
        build = subprocess.run(["go", "build", "-o", str(b), str(f)], capture_output=True, text=True)
        assert build.returncode == 0, build.stderr
        proc = subprocess.run([str(b)], cwd=run_dir, capture_output=True, text=True)
    elif target == "c":
        cc = shutil.which("cc") or shutil.which("gcc")
        if not cc:
            pytest.skip("C compiler not installed")
        f = run_dir / "prog.c"
        b = run_dir / "prog_c"
        f.write_text(code, encoding="utf-8")
        build = subprocess.run([cc, "-std=c11", "-O2", str(f), "-lm", "-o", str(b)], capture_output=True, text=True)
        assert build.returncode == 0, build.stderr
        proc = subprocess.run([str(b)], cwd=run_dir, capture_output=True, text=True)
    elif target == "ts":
        f = run_dir / "prog.ts"
        f.write_text(code, encoding="utf-8")
        tsc = _tsc_bin()
        node_ok, node_reason = _probe_node()
        if not node_ok:
            if tsc is not None:
                build = subprocess.run(
                    [tsc, "--noEmit", "--target", "es2020", "--module", "commonjs", str(f)],
                    capture_output=True,
                    text=True,
                )
                assert build.returncode == 0, build.stderr or build.stdout
            pytest.skip(node_reason)
        if tsc is not None:
            js = run_dir / "prog.js"
            build = subprocess.run(
                [tsc, "--target", "es2020", "--module", "commonjs", "--outDir", str(run_dir), str(f)],
                capture_output=True,
                text=True,
            )
            assert build.returncode == 0, build.stderr or build.stdout
            proc = subprocess.run(["node", str(js)], cwd=run_dir, capture_output=True, text=True)
        else:
            pytest.skip("tsc not installed")
    else:
        raise AssertionError(target)
    return proc.returncode, proc.stdout, proc.stderr


ALL_MATH_SRC = """\
define pi_val: Float as math pi
print "pi:", format pi_val with 6 decimals
print "int_of pos:", int of 3.9
print "int_of neg:", int of -3.9
print "abs int:", abs(-42)
print "abs float:", format abs(-3.5) with 2 decimals
print "min int:", min(7, 3)
print "max int:", max(7, 3)
print "min float:", format min(2.5, 1.25) with 2 decimals
print "max float:", format max(2.5, 1.25) with 2 decimals
print "clamp int lo:", clamp(-5, 0, 10)
print "clamp int hi:", clamp(25, 0, 10)
print "clamp int mid:", clamp(6, 0, 10)
print "clamp float:", format clamp(1.75, 0.0, 1.0) with 2 decimals
print "floor pos:", floor(2.9)
print "floor neg:", floor(-2.1)
print "ceil pos:", ceil(2.1)
print "ceil neg:", ceil(-2.9)
print "round pos tie:", round(2.5)
print "round neg tie:", round(-2.5)
print "round below half:", round(0.49999999999999994)
print "sqrt:", format sqrt(2.0) with 6 decimals
print "pow:", format pow(2.0, 10.0) with 2 decimals
print "exp:", format exp(1.0) with 6 decimals
print "log:", format log(exp(3.0)) with 6 decimals
print "tanh:", format tanh(0.0) with 6 decimals
print "sin:", format sin(pi_val / 2.0) with 6 decimals
print "cos:", format cos(pi_val) with 6 decimals
print "atan2:", format atan2(1.0, 1.0) with 6 decimals
print "hypot:", format hypot(3.0, 4.0) with 6 decimals
"""


def test_parse_and_canonical_roundtrip() -> None:
    prog = _parse(ALL_MATH_SRC)
    verify_program(prog)
    assert isinstance(prog.statements[0].value, MathConstExpr)  # type: ignore[union-attr]
    assert isinstance(prog.statements[2].expressions[1], IntOfExpr)  # type: ignore[union-attr]
    assert isinstance(prog.statements[4].expressions[1], MathFuncExpr)  # type: ignore[union-attr]
    canon = to_canonical_meme(prog)
    prog2 = _parse(canon)
    verify_program(prog2)
    assert to_canonical_meme(prog2) == canon

    # int from alias canonicalizes to int of
    alias_prog = _parse("define n: Int as int from 4.7\nprint n\n")
    verify_program(alias_prog)
    assert "int of 4.7" in to_canonical_meme(alias_prog)


def test_math_names_do_not_shadow_variables(tmp_path: Path) -> None:
    src = """\
define pi: Float as 3.14
define floor: Int as 2
define exp: Int as 3
define log: Int as 4
define abs: Int as 5
define min: Int as 6
define max: Int as 7
define round: Int as 8
define math: Int as 9
define sin: Int as 10
define cos: Int as 11
define tanh: Int as 12
define atan2: Int as 13
define fabs: Int as 14
print floor + exp + log + abs + min + max + round + math + sin + cos + tanh + atan2 + fabs
print format pi with 2 decimals, format sin(0.0) with 2 decimals, format cos(0.0) with 2 decimals, format abs(-3.5) with 2 decimals, format tanh(0.0) with 2 decimals, format atan2(0.0, 1.0) with 2 decimals
"""
    prog = _parse(src)
    verify_program(prog)
    for target in TARGETS:
        if target == "ts":
            node_ok, _ = _probe_node()
            if not node_ok:
                continue
        rc, out, err = _compile_and_run_rc(target, src, tmp_path / "shadow")
        assert rc == 0, f"{target} shadow failed (rc={rc}): out={out!r} err={err!r}"
        assert out == "104\n3.14 0.00 1.00 3.50 0.00 0.00\n", f"{target} unexpected: {out!r}"


def test_min_max_float_nan_and_signed_zero_parity(tmp_path: Path) -> None:
    # Signed-zero ordering across all targets (runtime z * -1.0 avoids Go constant folding -0.0 to +0.0).
    sz_src = """\
define z: Float as 0.0
define nz: Float as z * -1.0
print format atan2(min(0.0, nz), -1.0) with 2 decimals
print format atan2(min(nz, 0.0), -1.0) with 2 decimals
print format atan2(max(0.0, nz), -1.0) with 2 decimals
print format atan2(max(nz, 0.0), -1.0) with 2 decimals
"""
    for target in TARGETS:
        if target == "ts":
            node_ok, _ = _probe_node()
            if not node_ok:
                continue
        rc, out, err = _compile_and_run_rc(target, sz_src, tmp_path / "sz")
        assert rc == 0, f"{target} sz failed (rc={rc}): out={out!r} err={err!r}"
        assert out == "-3.14\n-3.14\n3.14\n3.14\n", f"{target} sz unexpected: {out!r}"

    # NaN propagation on targets where 0.0 / 0.0 yields IEEE NaN (Python raises ZeroDivisionError).
    nan_src = """\
define z: Float as 0.0
define nan_v: Float as z / z
print min(nan_v, 1.0)
print min(1.0, nan_v)
print max(nan_v, 1.0)
print max(1.0, nan_v)
"""
    for target in ("c", "cpp", "rust", "go", "ts"):
        if target == "ts":
            node_ok, _ = _probe_node()
            if not node_ok:
                continue
        rc, out, err = _compile_and_run_rc(target, nan_src, tmp_path / "nan")
        assert rc == 0, f"{target} nan failed (rc={rc}): out={out!r} err={err!r}"
        lines = out.strip().splitlines()
        assert [ln.lower().lstrip("-") for ln in lines] == ["nan", "nan", "nan", "nan"], f"{target}: {lines!r}"

    # Verify Python generated helpers propagate NaN identically.
    py_prog = _parse("print format min(1.0, 2.0) with 1 decimals\nprint format max(1.0, 2.0) with 1 decimals\n")
    verify_program(py_prog)
    py_code = generate_code(py_prog, "python")
    ns: dict[str, object] = {}
    exec(compile(py_code, "<s3a_py>", "exec"), ns)
    nan_val = float("nan")
    import math as _m
    assert _m.isnan(ns["_meme_min_float"](nan_val, 1.0))  # type: ignore[operator]
    assert _m.isnan(ns["_meme_min_float"](1.0, nan_val))  # type: ignore[operator]
    assert _m.isnan(ns["_meme_max_float"](nan_val, 1.0))  # type: ignore[operator]
    assert _m.isnan(ns["_meme_max_float"](1.0, nan_val))  # type: ignore[operator]


def test_c_libm_fn_collision_and_ts_global_escaping(tmp_path: Path) -> None:
    fn_src = """\
function fabs(x: Float) -> Float:
    return 999.0
print format fabs(-3.5) with 2 decimals, format abs(-3.5) with 2 decimals
"""
    for target in ("python", "c", "cpp", "rust", "go"):
        rc, out, err = _compile_and_run_rc(target, fn_src, tmp_path / "libm_fn")
        assert rc == 0, f"{target} libm_fn failed (rc={rc}): out={out!r} err={err!r}"
        assert out == "999.00 3.50\n", f"{target} libm_fn unexpected: {out!r}"

    ts_src = "define Math: Int as 99\nprint Math, format sin(0.0) with 2 decimals\n"
    ts_prog = _parse(ts_src)
    verify_program(ts_prog)
    ts_code = generate_code(ts_prog, "ts")
    assert "let _Math: number = 99;" in ts_code
    assert "Math.sin(0.0)" in ts_code

    # Direct stdlib-only sin(x) must not emit _meme_check_i64 helpers in Python/Go/Rust/C++/TS.
    sin_prog = _parse("print format sin(0.0) with 2 decimals\n")
    verify_program(sin_prog)
    for target in ("python", "go", "rust", "cpp", "ts"):
        assert "_meme_check_i64" not in generate_code(sin_prog, target), target


@pytest.mark.parametrize(
    "bad_src, expected_msg",
    [
        ("define n: Int as int of 3\n", "`int of` requires Float target"),
        ("define x: Int as abs(1, 2)\n", "expects 1 argument"),
        ("define x: Int as min(1)\n", "expects 2 argument"),
        ("define x: Int as clamp(1, 2)\n", "expects 3 argument"),
        ("define x: Int as min(1, 2.0)\n", "must match type Int"),
        ("define x: Int as clamp(1, 0.0, 2)\n", "must match type Int"),
        ("define x: Int as floor(3)\n", "`floor` requires Float argument"),
        ("define x: Float as sqrt(4)\n", "`sqrt` requires Float argument"),
        ("define x: Float as pow(2.0)\n", "expects 2 argument"),
        ("define x: Float as abs(\"hi\")\n", "requires Int or Float"),
        ("function sqrt(x: Float) -> Float:\n    return x\n", "cannot redefine built-in math function: sqrt"),
    ],
)
def test_static_errors(bad_src: str, expected_msg: str) -> None:
    prog = _parse(bad_src)
    with pytest.raises(StaticVerificationError, match=expected_msg):
        verify_program(prog)


def test_cross_target_byte_parity(tmp_path: Path) -> None:
    outputs: dict[str, str] = {}
    for target in TARGETS:
        # Always verify codegen emits cleanly even if runtime is unavailable (e.g. node).
        prog = _parse(ALL_MATH_SRC)
        verify_program(prog)
        code = generate_code(prog, target)
        assert len(code) > 50

        if target == "ts":
            node_ok, _ = _probe_node()
            if not node_ok:
                # tsc itself runs on node, so skip typecheck/exec when host node is broken.
                continue

        rc, out, err = _compile_and_run_rc(target, ALL_MATH_SRC, tmp_path)
        assert rc == 0, f"{target} failed (rc={rc}): out={out!r} err={err!r}"
        outputs[target] = out

    ref = outputs["python"]
    assert "hypot: 5.000000" in ref
    assert "round pos tie: 3" in ref
    assert "round neg tie: -3" in ref
    assert "round below half: 0" in ref
    for target, out in outputs.items():
        assert out == ref, f"{target} mismatch:\n{out}\n---\n{ref}"


@pytest.mark.parametrize(
    "case_name, src, expected_err",
    [
        ("sqrt_neg", "print sqrt(-1.0)\n", "Error: sqrt requires non-negative value"),
        ("log_zero", "print log(0.0)\n", "Error: log requires positive value"),
        ("clamp_bad_bounds", "print clamp(5, 10, 1)\n", "Error: clamp requires low <= high"),
        ("pow_neg_frac", "print pow(-2.0, 0.5)\n", "Error: pow domain or range error"),
        ("exp_overflow", "print exp(1000.0)\n", "Error: exp overflow or domain error"),
        ("int_of_overflow", "print int of 9223372036854775808.0\n", "Error: int of requires finite value in Int range"),
        ("floor_overflow", "print floor(9223372036854775808.0)\n", "Error: floor requires finite value in Int range"),
        ("abs_int_min", "define lo: Int as -9223372036854775807 - 1\nprint abs(lo)\n", "Error: integer overflow in abs"),
    ],
)
def test_runtime_domain_errors_parity(
    case_name: str, src: str, expected_err: str, tmp_path: Path
) -> None:
    for target in TARGETS:
        if target == "ts":
            node_ok, _ = _probe_node()
            if not node_ok:
                continue
        rc, out, err = _compile_and_run_rc(target, src, tmp_path / case_name)
        assert rc == 1, f"{target}/{case_name} expected rc=1, got {rc} (out={out!r}, err={err!r})"
        assert expected_err in out, f"{target}/{case_name} missing {expected_err!r} in {out!r}"

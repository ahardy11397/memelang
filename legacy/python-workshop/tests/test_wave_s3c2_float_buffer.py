"""Wave S3C-2: First-class FloatBuffer cross-target parity and static/runtime tests."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from memelang.analyzer.verifier import StaticVerificationError, verify_program
from memelang.codegen.c_gen import generate_c
from memelang.codegen.cpp_gen import generate_cpp
from memelang.codegen.go_gen import generate_go
from memelang.codegen.python_gen import generate_python
from memelang.codegen.rust_gen import generate_rust
from memelang.codegen.ts_gen import generate_ts
from memelang.ir.canonical import to_canonical_meme
from memelang.ir.schema import ProgramIR
from memelang.llm.heuristic import HeuristicProvider


def _node_runnable() -> bool:
    node = shutil.which("node")
    if not node:
        return False
    res = subprocess.run([node, "-e", "console.log('ok')"], capture_output=True, text=True)
    return res.returncode == 0


_TARGETS = ["python", "rust", "cpp", "go", "c"]
if _node_runnable():
    _TARGETS.append("ts")


def _parse_and_verify(src: str):
    provider = HeuristicProvider()
    program = ProgramIR(statements=provider.synthesize(src).items)
    verify_program(program)
    return program


def _compile_and_run(target: str, src: str, tmp_path: Path) -> subprocess.CompletedProcess[str]:
    prog = _parse_and_verify(src)
    run_dir = tmp_path / f"run_{target}"
    run_dir.mkdir(parents=True, exist_ok=True)
    if target == "python":
        out = run_dir / "prog.py"
        out.write_text(generate_python(prog), encoding="utf-8")
        return subprocess.run(["python3", str(out)], cwd=run_dir, capture_output=True, text=True)
    if target == "rust":
        rs = run_dir / "prog.rs"
        bin_p = run_dir / "prog_rs"
        rs.write_text(generate_rust(prog), encoding="utf-8")
        comp = subprocess.run(["rustc", "-O", str(rs), "-o", str(bin_p)], capture_output=True, text=True)
        assert comp.returncode == 0, f"rustc failed:\n{comp.stderr}"
        return subprocess.run([str(bin_p)], cwd=run_dir, capture_output=True, text=True)
    if target == "cpp":
        cpp = run_dir / "prog.cpp"
        bin_p = run_dir / "prog_cpp"
        cpp.write_text(generate_cpp(prog), encoding="utf-8")
        comp = subprocess.run(["g++", "-std=c++20", "-O2", str(cpp), "-o", str(bin_p)], capture_output=True, text=True)
        assert comp.returncode == 0, f"g++ failed:\n{comp.stderr}"
        return subprocess.run([str(bin_p)], cwd=run_dir, capture_output=True, text=True)
    if target == "go":
        go_p = run_dir / "main.go"
        bin_p = run_dir / "prog_go"
        go_p.write_text(generate_go(prog), encoding="utf-8")
        comp = subprocess.run(["go", "build", "-o", str(bin_p), str(go_p)], capture_output=True, text=True)
        assert comp.returncode == 0, f"go build failed:\n{comp.stderr}"
        return subprocess.run([str(bin_p)], cwd=run_dir, capture_output=True, text=True)
    if target == "c":
        c_p = run_dir / "prog.c"
        bin_p = run_dir / "prog_c"
        c_p.write_text(generate_c(prog), encoding="utf-8")
        comp = subprocess.run(["cc", "-std=c11", "-O2", str(c_p), "-lm", "-o", str(bin_p)], capture_output=True, text=True)
        assert comp.returncode == 0, f"cc failed:\n{comp.stderr}"
        return subprocess.run([str(bin_p)], cwd=run_dir, capture_output=True, text=True)
    if target == "ts":
        ts_p = run_dir / "prog.ts"
        ts_p.write_text(generate_ts(prog), encoding="utf-8")
        return subprocess.run(["node", "--experimental-strip-types", str(ts_p)], cwd=run_dir, capture_output=True, text=True)
    raise AssertionError(target)


_FULL_PARITY_SRC = """
record Tensor:
    weights: FloatBuffer

define e: FloatBuffer as empty FloatBuffer
assert length of float buffer e == 0
print "empty:", e
assert length of bytes (bytes from float buffer e) == 0
define e_rt: Optional<FloatBuffer> as float buffer from bytes (empty Bytes)
assert e_rt is not nothing
assert length of float buffer (value of e_rt) == 0

define z: FloatBuffer as float buffer of size 3
assert length of float buffer z == 3
assert z[0] == 0.0 and z[2] == 0.0
print "zeros:", z

define a: FloatBuffer as float buffer from list [1.5, -2.0, 3.25]
define b: FloatBuffer as float buffer from list [2.0, 4.0, -1.0]
assert length of a == 3
assert a[0] == 1.5 and a[1] == -2.0 and a[2] == 3.25
print "a:", a

# Copy-on-write isolation for set and fill
define c: FloatBuffer as a
set c[1] to 9.5
assert a[1] == -2.0 and c[1] == 9.5
assert a != c
fill float buffer c with 0.5
assert a[0] == 1.5
assert c[0] == 0.5 and c[1] == 0.5 and c[2] == 0.5
assert (sum of float buffer c) == 1.5

# Dot product & sum
define d: Float as dot product of a and b
print "dot:", format d with 4 decimals
print "sum:", format (sum of float buffer a) with 4 decimals

# Slice clamping and empty slice
define sl: FloatBuffer as slice float buffer a from 1 to 99
assert length of float buffer sl == 2
assert sl[0] == -2.0 and sl[1] == 3.25
define sl2: FloatBuffer as slice a from 2 to 1
assert length of float buffer sl2 == 0

# Convert back to List<Float>
define xs: List<Float> as list from float buffer a
assert length of xs == 3
assert xs[0] == 1.5 and xs[2] == 3.25

# IEEE 754 little-endian Bytes roundtrip (including -0.0, 0.5, pi)
define specials: FloatBuffer as float buffer from list [-0.0, 0.5, 3.141592653589793, 1024.25]
define raw: Bytes as bytes from float buffer specials
assert length of bytes raw == 32
assert hex of bytes (slice bytes raw from 0 to 8) == "0000000000000080"
define rt: Optional<FloatBuffer> as float buffer from bytes raw
assert rt is not nothing
assert (value of rt) == specials
assert (float buffer from bytes (bytes from list [1, 2, 3])) is nothing
print "le_hex:", hex of bytes (slice bytes raw from 8 to 16)

# Equality in List, Optional, and Record
define t1: Tensor as Tensor(weights=a)
define t2: Tensor as Tensor(weights=float buffer from list [1.5, -2.0, 3.25])
assert t1 == t2
define list_fb: List<FloatBuffer> as [a, b]
assert list_fb[0] == a
define opt_fb: Optional<FloatBuffer> as optional a
assert opt_fb is not nothing
assert (value of opt_fb) == a

# Contextual names remain valid variables
define buffer: Int as 1
define dot: Int as 2
define product: Int as 3
define sum: Int as 4
define fill: Int as 5
print "shadow:", buffer + dot + product + sum + fill
print "fbuf_ok"
"""


@pytest.mark.parametrize("target", _TARGETS)
def test_float_buffer_full_parity(target: str, tmp_path: Path):
    res = _compile_and_run(target, _FULL_PARITY_SRC, tmp_path)
    assert res.returncode == 0, f"{target} failed:\nstdout={res.stdout}\nstderr={res.stderr}"
    expected = (
        "empty: FloatBuffer(0)\n"
        "zeros: FloatBuffer(3)\n"
        "a: FloatBuffer(3)\n"
        "dot: -8.2500\n"
        "sum: 2.7500\n"
        "le_hex: 000000000000e03f\n"
        "shadow: 15\n"
        "fbuf_ok\n"
    )
    assert res.stdout == expected, f"{target} stdout mismatch:\n{res.stdout!r}"


def test_float_buffer_canonical_roundtrip():
    prog = _parse_and_verify(_FULL_PARITY_SRC)
    canon = to_canonical_meme(prog)
    prog2 = _parse_and_verify(canon)
    assert to_canonical_meme(prog2) == canon


@pytest.mark.parametrize(
    "bad_src,msg",
    [
        ("define f: FloatBuffer as float buffer of size -1\n", "negative"),
        ("define f: FloatBuffer as float buffer of size 2\nprint f[-1]\n", "Negative"),
        ("define f: FloatBuffer as float buffer of size 2\nset f[-1] to 1.0\n", "Negative"),
        ("define f: FloatBuffer as float buffer of size 2\nprint slice float buffer f from -1 to 1\n", "negative"),
        ("define s: Set<FloatBuffer> as empty Set<FloatBuffer>\n", "Set element"),
        ("define m: Map<FloatBuffer, Int> as empty Map<FloatBuffer, Int>\n", "Map key"),
        ("define a: FloatBuffer as empty FloatBuffer\ndefine b: FloatBuffer as empty FloatBuffer\nprint a < b\n", "Incompatible"),
        ("define f: FloatBuffer as float buffer of size 2\nset f[0] to 1\n", "Cannot assign Int"),
        ("record Bad:\n    fb: FloatBuffer\ndefine b: Bad as Bad(fb=empty FloatBuffer)\nwrite b as json to file \"x.json\"\n", "JSON"),
        ("record Inner:\n    fb: FloatBuffer\nrecord Outer:\n    inner: Inner\ndefine s: Set<Outer> as empty Set<Outer>\n", "Bytes or FloatBuffer"),
        ("record Inner:\n    fb: FloatBuffer\nrecord Outer:\n    inner: Inner\ndefine o: Outer as Outer(inner=Inner(fb=empty FloatBuffer))\nwrite o as json to file \"x.json\"\n", "JSON"),
        ("define f: FloatBuffer as empty FloatBuffer\nmatch f:\n    otherwise:\n        print 1\n", "match|switch|FloatBuffer"),
        ("define f: FloatBuffer as float buffer of size 2\nfill float buffer f with 1\n", "Float"),
        ("record FloatBuffer:\n    x: Int\n", "cannot redefine built-in type: FloatBuffer"),
    ],
)
def test_float_buffer_static_rejections(bad_src: str, msg: str):
    with pytest.raises((StaticVerificationError, Exception), match=msg):
        _parse_and_verify(bad_src)


def test_gbnf_includes_float_buffer_rules():
    from memelang.llm.llama_cpp import MEMELANG_GBNF

    for token in (
        '"\\"FloatBuffer\\""',
        '"\\"List<FloatBuffer>\\""',
        "empty-float-buffer-expr",
        "float-buffer-of-size-expr",
        "float-buffer-from-list-expr",
        "list-from-float-buffer-expr",
        "bytes-from-float-buffer-expr",
        "float-buffer-from-bytes-expr",
        "float-buffer-length-expr",
        "float-buffer-slice-expr",
        "float-buffer-dot-expr",
        "float-buffer-sum-expr",
        "fill-float-buffer-stmt",
    ):
        assert token in MEMELANG_GBNF, f"missing {token} in MEMELANG_GBNF"


@pytest.mark.parametrize(
    "case_name,src",
    [
        ("opt_nothing", "define x: Optional<FloatBuffer> as nothing\nprint x is nothing\n"),
        ("empty_list", "define xs as empty List<FloatBuffer>\nprint length of xs\n"),
        ("fn_param", "function f(x: FloatBuffer) -> Int:\n    return 1\nprint 0\n"),
    ],
)
def test_single_feature_type_only_compile_parity(case_name: str, src: str, tmp_path: Path):
    prog = _parse_and_verify(src)
    assert generate_ts(prog)
    outputs: dict[str, str] = {}
    for target in _TARGETS:
        res = _compile_and_run(target, src, tmp_path / case_name)
        assert res.returncode == 0, f"{target}/{case_name} failed:\n{res.stderr}"
        outputs[target] = res.stdout
    ref = outputs["python"]
    for target, out in outputs.items():
        assert out == ref, f"{target}/{case_name} mismatch: {out!r} != {ref!r}"


def test_foreach_cow_isolation_parity(tmp_path: Path):
    src = """\
define a: FloatBuffer as float buffer from list [1.0, 2.0]
define xs: List<FloatBuffer> as [a]
for each fb in xs:
    set fb[0] to 99.0
for each i, fb2 in xs:
    fill float buffer fb2 with 55.0
print xs[0][0], a[0]
"""
    prog = _parse_and_verify(src)
    assert "new Float64Array(" in generate_ts(prog)
    outputs: dict[str, str] = {}
    for target in _TARGETS:
        res = _compile_and_run(target, src, tmp_path)
        assert res.returncode == 0, f"{target} failed:\n{res.stderr}"
        outputs[target] = res.stdout
    assert outputs["python"].strip() == "1 1", outputs["python"]
    for target, out in outputs.items():
        assert out == outputs["python"], f"{target} mismatch: {out!r} != {outputs['python']!r}"


def test_ieee754_nan_and_neg_zero_equality_parity(tmp_path: Path):
    src = """\
define nan_opt: Optional<FloatBuffer> as float buffer from bytes (bytes from list [0, 0, 0, 0, 0, 0, 248, 127])
define nan_fb: FloatBuffer as value of nan_opt
define nan_fb2: FloatBuffer as value of nan_opt
define pz: FloatBuffer as float buffer from list [0.0]
define nz: FloatBuffer as float buffer from list [-0.0]
print nan_fb == nan_fb, nan_fb != nan_fb, nan_fb == nan_fb2, pz == nz
"""
    prog = _parse_and_verify(src)
    assert generate_ts(prog)
    outputs: dict[str, str] = {}
    for target in _TARGETS:
        res = _compile_and_run(target, src, tmp_path)
        assert res.returncode == 0, f"{target} failed:\n{res.stderr}"
        outputs[target] = res.stdout
    ref = "false true false true\n"
    for target, out in outputs.items():
        assert out == ref, f"{target} mismatch: {out!r} != {ref!r}"


def test_nested_ctor_and_member_length_and_predeclared_shadowing(tmp_path: Path):
    src = """\
record Weights:
    data: FloatBuffer
define sum: Int as 4
define dot: Int as 2
define a: FloatBuffer as float buffer from list [1.0, 2.0, 3.0]
define b: FloatBuffer as float buffer from list [4.0, 5.0, 6.0]
define w: Weights as Weights(data=a)
define sl: FloatBuffer as slice float buffer of size 3 from 0 to 1
print sum, dot, length of float buffer of size 3, length of float buffer from list [1.0, 2.0], length of sl, length of w.data, format (sum of float buffer w.data) with 1 decimals, format (dot product of a and b) with 1 decimals
"""
    outputs: dict[str, str] = {}
    for target in _TARGETS:
        res = _compile_and_run(target, src, tmp_path)
        assert res.returncode == 0, f"{target} failed:\n{res.stderr}"
        outputs[target] = res.stdout
    expected = "4 2 3 2 1 3 6.0 32.0\n"
    for target, out in outputs.items():
        assert out == expected, f"{target} mismatch: {out!r} != {expected!r}"


@pytest.mark.parametrize("target", _TARGETS)
@pytest.mark.parametrize(
    "err_src,err_msg",
    [
        ("define n: Int as -1\nprint float buffer of size n\n", "Error: float buffer size out of range (0..33554432)"),
        ("define f: FloatBuffer as float buffer of size 2\nprint f[2]\n", "Error: float buffer index out of range"),
        ("define f: FloatBuffer as float buffer of size 2\nset f[2] to 1.0\n", "Error: float buffer index out of range"),
        ("define a: FloatBuffer as float buffer of size 2\ndefine b: FloatBuffer as float buffer of size 3\nprint dot product of a and b\n", "Error: float buffer length mismatch"),
    ],
)
def test_float_buffer_runtime_errors(target: str, err_src: str, err_msg: str, tmp_path: Path):
    res = _compile_and_run(target, err_src, tmp_path)
    assert res.returncode == 1, f"{target} expected exit 1, got {res.returncode}"
    assert err_msg in res.stderr, f"{target} stderr missing {err_msg!r}: {res.stderr!r}"


def test_float_buffer_heuristic_index_and_sort_reject() -> None:
    src_idx = """define fb: FloatBuffer as float buffer from list [1.5, 2.5]
define xs as [fb[0], fb[1]]
assert xs[0] == 1.5 and xs[1] == 2.5
"""
    ir_idx = ProgramIR(statements=HeuristicProvider().synthesize(src_idx).items)
    verify_program(ir_idx)

    src_sort = """define xs: List<FloatBuffer> as [float buffer from list [2.0], float buffer from list [1.0]]
sort xs ascending
"""
    ir_sort = ProgramIR(statements=HeuristicProvider().synthesize(src_sort).items)
    with pytest.raises(StaticVerificationError, match="sort"):
        verify_program(ir_sort)


def test_python_record_named_array_prints_cleanly(tmp_path: Path) -> None:
    for suffix, extra in (
        ("plain", ""),
        ("with_fbuf", "define fb: FloatBuffer as float buffer from list [1.0]\nprint fb\n"),
    ):
        src = f"""record array:
    x: Int
{extra}define a: array as array(x=42)
print a
"""
        res = _compile_and_run("python", src, tmp_path / suffix)
        assert res.returncode == 0, f"{suffix} failed: {res.stderr}"
        assert "42" in res.stdout


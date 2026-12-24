"""Tests for v0.8.0 Batch 1: set literals, explicit //, and Go codegen fixes."""

from __future__ import annotations

import functools
import shutil
import subprocess
from pathlib import Path

import pytest

from memelang.analyzer import StaticVerificationError, verify_program
from memelang.codegen import generate_code
from memelang.ir import BinaryOpExpr, ProgramIR, SetLiteralExpr, to_canonical_meme
from memelang.llm.base import ParseError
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
    if "libsimdjson.so.39" in detail:
        return (
            False,
            f"TypeScript runtime skipped: host node failed to load libsimdjson.so.39 ({detail})",
        )
    return False, f"TypeScript runtime skipped: host node failed (rc={proc.returncode}): {detail}"


def _parse(src: str) -> ProgramIR:
    return ProgramIR(statements=HeuristicProvider().synthesize(src).items)


def _compile_and_run(target: str, src: str, tmp_path: Path) -> str:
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
        build = subprocess.run([cc, "-O2", str(f), "-lm", "-o", str(b)], capture_output=True, text=True)
        assert build.returncode == 0, build.stderr
        proc = subprocess.run([str(b)], cwd=run_dir, capture_output=True, text=True)
    elif target == "ts":
        node_ok, _ = _probe_node()
        if not node_ok:
            pytest.skip("host node unavailable")
        f = run_dir / "prog.ts"
        f.write_text(code, encoding="utf-8")
        tsc = _tsc_bin()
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
            proc = subprocess.run(["node", str(f)], cwd=run_dir, capture_output=True, text=True)
    else:
        raise AssertionError(f"Unknown target {target}")

    assert proc.returncode == 0, f"{target} failed:\nstdout:\n{proc.stdout}\nstderr:\n{proc.stderr}"
    return proc.stdout


def test_parse_and_canonical_set_literals_and_int_div():
    src = """record Point:
    x: Int
    y: Int

function take_set(s: Set<Int>) -> Int:
    return length of set s

define nums: Set<Int> as {5, 1, 5, 3,}
define words: Set<String> as {"b", "a", "b"}
define pts: Set<Point> as {Point(x=2, y=1), Point(x=1, y=2)}
print take_set({10, 20, 10})
print {1, 2} == {2, 1}
print 7 // 2 + 10 // 3 * 2
print 20 // 3 // 2
"""
    prog = _parse(src)
    verify_program(prog)
    assert isinstance(prog.statements[2].value, SetLiteralExpr)
    assert prog.statements[2].value.element_type == "Int"
    canon = to_canonical_meme(prog)
    assert "{5, 1, 5, 3}" in canon
    assert "7 // 2" in canon
    assert "20 // 3 // 2" in canon

    reparsed = _parse(canon)
    verify_program(reparsed)
    assert to_canonical_meme(reparsed) == canon


def test_parse_rejects_empty_and_mixed_brace_literals():
    with pytest.raises(ParseError):
        _parse("define x: Set<Int> as {}\n")

    with pytest.raises(ParseError):
        _parse('define m: Map<String, Int> as {"a": 1, "b"}\n')

    with pytest.raises(ParseError):
        _parse('define s: Set<String> as {"a", "b": 2}\n')


def test_verifier_rejects_invalid_set_literals_and_int_div():
    with pytest.raises(StaticVerificationError, match="element type mismatch"):
        verify_program(_parse('define s: Set<Int> as {1, "oops"}\n'))

    with pytest.raises(StaticVerificationError, match="Set element type must be"):
        verify_program(_parse("define s: Set<List<Int>> as {[1], [2]}\n"))

    with pytest.raises(StaticVerificationError, match="Set element type must be"):
        verify_program(_parse("define s: Set<Optional<Int>> as {optional 1}\n"))

    with pytest.raises(StaticVerificationError, match="//"):
        verify_program(_parse("print 7.0 // 2.0\n"))

    with pytest.raises(StaticVerificationError, match="//"):
        verify_program(_parse("print 7 // 2.0\n"))

    with pytest.raises(StaticVerificationError, match="literal zero"):
        verify_program(_parse("print 7 // 0\n"))

    prog = _parse("print 7 // 2\n")
    assert isinstance(prog.statements[0].expressions[0], BinaryOpExpr)
    assert prog.statements[0].expressions[0].op == "//"


def test_cross_target_parity_set_literals_and_int_div(tmp_path: Path):
    src = Path("examples/advanced/544_set_literals_and_int_div.meme").read_text(encoding="utf-8")
    # Always verify TypeScript codegen emits expected set literal and int div helpers.
    ts_prog = _parse(src)
    verify_program(ts_prog)
    ts_code = generate_code(ts_prog, "ts")
    assert "_meme_set_from(" in ts_code
    assert "Math.trunc(" in ts_code

    node_ok, _ = _probe_node()
    run_targets = TARGETS if node_ok else tuple(t for t in TARGETS if t != "ts")
    outputs = {t: _compile_and_run(t, src, tmp_path) for t in run_targets}
    ref = outputs["python"]
    assert "int set count: 3\n" in ref
    assert "div pos: 3\n" in ref
    assert "div neg_l: -3\n" in ref
    assert "div neg_r: -3\n" in ref
    assert "div neg_both: 3\n" in ref
    assert "div zero: 0\n" in ref
    for t, out in outputs.items():
        assert out == ref, f"{t} diverged from python:\n--- python ---\n{ref}\n--- {t} ---\n{out}"


def test_go_utf8_length_char_at_and_slice_parity(tmp_path: Path):
    src = """define s: String as "é 中"
define n: Int as length of string s
print "len:", n
for i from 0 to n - 1:
    print i, char at i of s
print "slice:", slice s from 1 to 3
"""
    outputs = {t: _compile_and_run(t, src, tmp_path) for t in ("python", "go", "c")}
    assert outputs["go"] == outputs["python"]
    assert outputs["c"] == outputs["python"]


def test_go_optional_map_json_roundtrip(tmp_path: Path):
    src = """record Payload:
    name: String
    module_files: Optional<Map<String, String>>

define m: Map<String, String> as {"a.meme": "abc123", "b.meme": "def456"}
define p: Payload as Payload(name="demo", module_files=optional m)
write p as json to file "opt_map.json"
define loaded_opt: Optional<Payload> as read json record Payload from file "opt_map.json" or else nothing
assert loaded_opt is not nothing
define loaded: Payload as value of loaded_opt
assert loaded.module_files is not nothing
define lm: Map<String, String> as value of loaded.module_files
print loaded.name, lm["a.meme"], lm["b.meme"]
define p2: Payload as Payload(name="empty", module_files=nothing)
write p2 as json to file "opt_map_none.json"
define loaded2_opt: Optional<Payload> as read json record Payload from file "opt_map_none.json" or else nothing
assert loaded2_opt is not nothing
define loaded2: Payload as value of loaded2_opt
print loaded2.name, loaded2.module_files is nothing
"""
    outputs = {t: _compile_and_run(t, src, tmp_path) for t in ("python", "go")}
    assert outputs["go"] == outputs["python"]

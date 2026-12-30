"""Tests for Wave S3B: seeded SplitMix64 PRNG and OS-backed CSPRNG."""

from __future__ import annotations

import functools
import shutil
import subprocess
from pathlib import Path

import pytest

from memelang.analyzer import StaticVerificationError, verify_program
from memelang.codegen import generate_code
from memelang.ir import (
    ProgramIR,
    RandomFloatExpr,
    RandomIntExpr,
    RandomUuidExpr,
    SecureRandomHexExpr,
    SecureRandomIntExpr,
    SeedRandomStmt,
    to_canonical_meme,
)
from memelang.llm.heuristic import HeuristicProvider

TARGETS = ("python", "rust", "cpp", "go", "c", "ts")
CORPUS_PATH = Path(__file__).resolve().parents[3] / "corpus" / "advanced" / "546_random_and_csprng.meme"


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


def test_parse_and_canonical_roundtrip() -> None:
    src = """\
seed random with 42
define rf: Float as random float
define rfr: Float as random float between -5.0 and 5.0
define ri: Int as random integer between 1 and 10
define h: String as secure random hex 16
define si: Int as secure random integer between 10 and 20
define u: String as random uuid
define scaled: Float as (random float between 0.0 and 1.0) * 10.0 + 1.0
print rf, rfr, ri, h, si, u, scaled
"""
    prog = _parse(src)
    verify_program(prog)
    assert isinstance(prog.statements[0], SeedRandomStmt)
    assert isinstance(prog.statements[1].value, RandomFloatExpr)  # type: ignore[union-attr]
    assert isinstance(prog.statements[2].value, RandomFloatExpr)  # type: ignore[union-attr]
    assert isinstance(prog.statements[3].value, RandomIntExpr)  # type: ignore[union-attr]
    assert isinstance(prog.statements[4].value, SecureRandomHexExpr)  # type: ignore[union-attr]
    assert isinstance(prog.statements[5].value, SecureRandomIntExpr)  # type: ignore[union-attr]
    assert isinstance(prog.statements[6].value, RandomUuidExpr)  # type: ignore[union-attr]

    canon = to_canonical_meme(prog)
    prog2 = _parse(canon)
    verify_program(prog2)
    assert prog2 == prog
    assert to_canonical_meme(prog2) == canon


def test_unparenthesized_and_shadowed_expressions() -> None:
    expr_cases = [
        'assert random integer between 1 and 100 == 50\n',
        'assert secure random hex 0 == ""\n',
        'assert random float between 0.0 and 1.0 >= 0.0\n',
        'define s: String as secure random hex 8 + "-" + secure random hex 8\n',
        'define n: Int as secure random number between 1 and 10\n',
        'define random: Int as 2\ndefine x: Int as (random integer between 1 and 10) + random\n',
        'define secure: Int as 4\ndefine h: String as secure random hex secure\n',
    ]
    for src in expr_cases:
        prog = _parse(src)
        verify_program(prog)
        canon = to_canonical_meme(prog)
        prog2 = _parse(canon)
        verify_program(prog2)
        assert prog2 == prog, f"AST round-trip mismatch for {src!r} -> {canon!r}"


def test_gbnf_grammar_has_valid_rule_lhs() -> None:
    from memelang.llm.llama_cpp import _GBNF_COMMON

    for line in _GBNF_COMMON.splitlines():
        if "::=" in line:
            lhs = line.split("::=", 1)[0].strip()
            assert "|" not in lhs, f"Malformed GBNF rule LHS: {lhs!r}"


def test_contextual_words_do_not_collide() -> None:
    src = """\
define seed: Int as 1
define random: Int as 2
define secure: Int as 3
define uuid: Int as 4
seed random with seed + random
print seed + random + secure + uuid
"""
    prog = _parse(src)
    verify_program(prog)


@pytest.mark.parametrize(
    "bad_src, expected_msg",
    [
        ("seed random with \"42\"\n", "must be Int"),
        ("define x: Float as random float between 1 and 2\n", "must be Float"),
        ("define x: Float as random float between 5.0 and 1.0\n", "cannot exceed maximum bound"),
        ("define x: Int as random integer between 1.0 and 2\n", "must be Int"),
        ("define x: Int as random integer between 10 and 2\n", "cannot exceed maximum bound"),
        ("define x: String as secure random hex -1\n", "cannot be negative"),
        ("define x: String as secure random hex \"16\"\n", "must be Int"),
        ("define x: Int as secure random integer between 10 and 2\n", "cannot exceed maximum bound"),
        ("define x: Int as secure random integer between 1 and 2.0\n", "must be Int"),
    ],
)
def test_static_errors(bad_src: str, expected_msg: str) -> None:
    prog = _parse(bad_src)
    with pytest.raises(StaticVerificationError, match=expected_msg):
        verify_program(prog)


def test_cross_target_byte_parity(tmp_path: Path) -> None:
    src = CORPUS_PATH.read_text(encoding="utf-8")
    outputs: dict[str, str] = {}
    for target in TARGETS:
        prog = _parse(src)
        verify_program(prog)
        code = generate_code(prog, target)
        assert len(code) > 50

        if target == "ts":
            node_ok, _ = _probe_node()
            if not node_ok:
                continue

        rc, out, err = _compile_and_run_rc(target, src, tmp_path)
        assert rc == 0, f"{target} failed (rc={rc}): out={out!r} err={err!r}"
        outputs[target] = out

    ref = outputs["python"]
    assert "csprng_ok" in ref
    assert "shadow: 10" in ref
    for target, out in outputs.items():
        assert out == ref, f"{target} mismatch:\n{out}\n---\n{ref}"


def test_csprng_seed_isolation(tmp_path: Path) -> None:
    src = """\
seed random with 12345
define a: String as secure random hex 16
define u1: String as random uuid
seed random with 12345
define b: String as secure random hex 16
define u2: String as random uuid
assert a != b
assert u1 != u2
print "isolated"
"""
    for target in TARGETS:
        if target == "ts":
            node_ok, _ = _probe_node()
            if not node_ok:
                continue
        rc, out, err = _compile_and_run_rc(target, src, tmp_path / "iso")
        assert rc == 0, f"{target} isolation failed (rc={rc}): out={out!r} err={err!r}"
        assert out == "isolated\n", f"{target} unexpected: {out!r}"


@pytest.mark.parametrize(
    "case_name, src, expected_err",
    [
        (
            "rand_float_range",
            "define lo: Float as 5.0\ndefine hi: Float as 1.0\nprint random float between lo and hi\n",
            "Error: random float range invalid",
        ),
        (
            "rand_int_range",
            "define lo: Int as 10\ndefine hi: Int as 2\nprint random integer between lo and hi\n",
            "Error: random integer range invalid",
        ),
        (
            "sec_hex_neg",
            "define n: Int as -1\nprint secure random hex n\n",
            "Error: secure random byte count out of range (0..1048576)",
        ),
        (
            "sec_hex_big",
            "define n: Int as 1048577\nprint secure random hex n\n",
            "Error: secure random byte count out of range (0..1048576)",
        ),
        (
            "sec_int_range",
            "define lo: Int as 10\ndefine hi: Int as 2\nprint secure random integer between lo and hi\n",
            "Error: secure random range invalid",
        ),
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
        assert expected_err in err, f"{target}/{case_name} missing {expected_err!r} in stderr {err!r}"
        assert "Traceback" not in err, f"{target}/{case_name} crashed with traceback: {err!r}"
        assert "NameError" not in err, f"{target}/{case_name} crashed with NameError: {err!r}"


def test_random_between_canonical_roundtrip_precedence() -> None:
    src = """seed random with 42
define opt_lo: Optional<Int> as optional 1
define n: Int as random integer between (value of opt_lo or else 0) and (random integer between 2 and 5)
define f: Float as random float between (1.0 + 0.0) and (random float between 2.0 and 3.0)
define s: Int as secure random integer between (value of opt_lo or else 0) and (random integer between 2 and 5)
print n, format f with 1 decimals, s
"""
    ir = ProgramIR(statements=HeuristicProvider().synthesize(src).items)
    verify_program(ir)
    canon = to_canonical_meme(ir)
    ir2 = ProgramIR(statements=HeuristicProvider().synthesize(canon).items)
    verify_program(ir2)
    assert to_canonical_meme(ir2) == canon


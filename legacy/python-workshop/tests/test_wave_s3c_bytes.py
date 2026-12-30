"""Tests for Wave S3C-1: Bytes buffer, binary I/O, chunked reads, streaming SHA-256, and strict Base64."""

from __future__ import annotations

import functools
import hashlib
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from memelang.analyzer import StaticVerificationError, verify_program
from memelang.codegen import generate_code
from memelang.ir import (
    Base64DecodeExpr,
    Base64EncodeExpr,
    BytesFromListExpr,
    BytesFromStringExpr,
    BytesLengthExpr,
    BytesOfSizeExpr,
    BytesSliceExpr,
    BytesToHexExpr,
    EmptyBytesExpr,
    ProgramIR,
    ReadFileBytesChunkExpr,
    ReadFileBytesExpr,
    Sha256FileExpr,
    StringFromBytesExpr,
    WriteFileBytesStmt,
    to_canonical_meme,
)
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
    return False, f"TypeScript runtime skipped: {(proc.stderr or proc.stdout).strip()}"


def _parse(src: str) -> ProgramIR:
    return ProgramIR(statements=HeuristicProvider().synthesize(src).items)


def _compile_and_run_rc(
    target: str, src: str, tmp_path: Path, setup_fn=None
) -> tuple[int, str, str]:
    prog = _parse(src)
    verify_program(prog)
    code = generate_code(prog, target)
    run_dir = tmp_path / target
    run_dir.mkdir(parents=True, exist_ok=True)
    if setup_fn is not None:
        setup_fn(run_dir)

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


ALL_BYTES_SRC = """\
define b0: Bytes as empty Bytes
define b1: Bytes as bytes of size 4
define b2: Bytes as bytes from string "hello"
define b3: Bytes as bytes from list [0, 65, 0, 255]
print b0, b1, b2, b3
print "hex:", hex of bytes b3
print "len:", length of bytes b2, length of b3

# CoW mutation isolation
define copy_b: Bytes as b1
set copy_b[0] to 72
set copy_b[3] to 254
print "cow:", b1[0], copy_b[0], copy_b[3], b1 == copy_b, b1 != copy_b

# Slice clamping
define sl: Bytes as slice bytes b2 from 1 to 4
define sl2: Bytes as slice b2 from 1 to 4
define sl_empty: Bytes as slice bytes b2 from 4 to 2
define sl_over: Bytes as slice bytes b2 from 3 to 99
print "slice:", hex of bytes sl, sl == sl2, length of bytes sl_empty, hex of bytes sl_over

# Strict UTF-8 + NUL check
define s_ok: Optional<String> as string from bytes b2
define s_nul: Optional<String> as string from bytes b3
define bad_overlong: Bytes as bytes from list [192, 175]
define bad_surrogate: Bytes as bytes from list [237, 160, 128]
define bad_trunc: Bytes as bytes from list [226, 130]
print "utf8:", value of s_ok or else "ERR", s_nul is nothing, (string from bytes bad_overlong) is nothing, (string from bytes bad_surrogate) is nothing, (string from bytes bad_trunc) is nothing

# SHA-256 on Bytes (including NUL bytes)
print "sha_b3:", sha256 of b3

# Strict RFC 4648 Base64 encode/decode
define e0: String as base64 encode b0
define e2: String as base64 encode b2
define e3: String as base64 encode b3
define d0: Optional<Bytes> as base64 decode ""
define d2: Optional<Bytes> as base64 decode e2
define d3: Optional<Bytes> as base64 decode e3
print "b64:", e0, e2, e3
print "b64_ok:", (value of d0) == b0, (value of d2) == b2, (value of d3) == b3
print "b64_bad:", (base64 decode "abc") is nothing, (base64 decode "aGVs bG8=") is nothing, (base64 decode "AB==") is nothing, (base64 decode "AA=A") is nothing, (base64 decode "!!!!") is nothing

# Binary file write/read + chunked streaming reads
write bytes b3 to file "sample.bin"
define rb_opt: Optional<Bytes> as read bytes from file "sample.bin"
print "rb:", (value of rb_opt) == b3
define c_mid: Optional<Bytes> as read 2 bytes from file "sample.bin" at 1
define c_end: Optional<Bytes> as read 10 bytes from file "sample.bin" at 2
define c_past: Optional<Bytes> as read 5 bytes from file "sample.bin" at 100
define c_zero: Optional<Bytes> as read 0 bytes from file "sample.bin" at 0
print "chunks:", hex of bytes (value of c_mid), hex of bytes (value of c_end), length of bytes (value of c_past), length of bytes (value of c_zero)

# Streaming 64 KB sha256 of file (>130 KB binary file)
define big_sha: Optional<String> as sha256 of file "big.bin"
define big_bytes: Optional<Bytes> as read bytes from file "big.bin"
print "big_match:", (value of big_sha) == (sha256 of (value of big_bytes))
print "big_sha:", value of big_sha or else "MISSING"

# Symlink rejection
print "sym_sha:", (sha256 of file "link.bin") is nothing
print "sym_read:", (read bytes from file "link.bin") is nothing
print "sym_chunk:", (read 4 bytes from file "link.bin" at 0) is nothing
delete file "sample.bin"
print "done"
"""


def _setup_binary_fixtures(run_dir: Path) -> None:
    payload = bytes((i * 37 + 13) & 0xFF for i in range(131072 + 123))
    (run_dir / "big.bin").write_bytes(payload)
    link = run_dir / "link.bin"
    if not link.exists() and not link.is_symlink():
        os.symlink(run_dir / "big.bin", link)


def test_parse_and_canonical_roundtrip() -> None:
    src = """\
define b0: Bytes as empty Bytes
define b1: Bytes as bytes of size 8
define b2: Bytes as bytes from string "hi"
define b3: Bytes as bytes from list [0, 255]
define s: Optional<String> as string from bytes b2
define h: String as hex of bytes b3
define n: Int as length of bytes b2
define sl: Bytes as slice bytes b2 from 0 to 1
define sf: Optional<String> as sha256 of file "x.bin"
define rf: Optional<Bytes> as read bytes from file "x.bin"
define rc: Optional<Bytes> as read 4 bytes from file "x.bin" at 2
define e: String as base64 encode b3
define d: Optional<Bytes> as base64 decode e
write bytes b3 to file "x.bin"
print b0, b1, b2, b3, s is not nothing, h, n, sl, sf is nothing, rf is nothing, rc is nothing, e, d is not nothing
"""
    prog = _parse(src)
    verify_program(prog)
    assert isinstance(prog.statements[0].value, EmptyBytesExpr)  # type: ignore[union-attr]
    assert isinstance(prog.statements[1].value, BytesOfSizeExpr)  # type: ignore[union-attr]
    assert isinstance(prog.statements[2].value, BytesFromStringExpr)  # type: ignore[union-attr]
    assert isinstance(prog.statements[3].value, BytesFromListExpr)  # type: ignore[union-attr]
    assert isinstance(prog.statements[4].value, StringFromBytesExpr)  # type: ignore[union-attr]
    assert isinstance(prog.statements[5].value, BytesToHexExpr)  # type: ignore[union-attr]
    assert isinstance(prog.statements[6].value, BytesLengthExpr)  # type: ignore[union-attr]
    assert isinstance(prog.statements[7].value, BytesSliceExpr)  # type: ignore[union-attr]
    assert isinstance(prog.statements[8].value, Sha256FileExpr)  # type: ignore[union-attr]
    assert isinstance(prog.statements[9].value, ReadFileBytesExpr)  # type: ignore[union-attr]
    assert isinstance(prog.statements[10].value, ReadFileBytesChunkExpr)  # type: ignore[union-attr]
    assert isinstance(prog.statements[11].value, Base64EncodeExpr)  # type: ignore[union-attr]
    assert isinstance(prog.statements[12].value, Base64DecodeExpr)  # type: ignore[union-attr]
    assert isinstance(prog.statements[13], WriteFileBytesStmt)

    canon = to_canonical_meme(prog)
    prog2 = _parse(canon)
    verify_program(prog2)
    assert to_canonical_meme(prog2) == canon


def test_contextual_names_do_not_collide() -> None:
    src = """\
define bytes: Int as 1
define base64: Int as 2
define encode: Int as 3
define decode: Int as 4
define offset: Int as 5
define hex: Int as 6
define size: Int as 7
print bytes + base64 + encode + decode + offset + hex + size
"""
    prog = _parse(src)
    verify_program(prog)


@pytest.mark.parametrize(
    "bad_src, expected_msg",
    [
        ("record Bytes:\n    x: Int\n", "cannot redefine built-in type: Bytes"),
        ("define b: Bytes as bytes of size -1\n", "bytes size cannot be negative"),
        ("define b: Bytes as empty Bytes\nprint b[-1]\n", "Negative bytes index"),
        ("define b: Bytes as bytes of size 2\nset b[-1] to 1\n", "Negative bytes index"),
        ("define b: Bytes as bytes of size 2\nprint slice bytes b from -1 to 2\n", "start cannot be negative"),
        ("define b: Bytes as bytes of size 2\nprint slice bytes b from 0 to -1\n", "end cannot be negative"),
        ("define r: Optional<Bytes> as read -1 bytes from file \"a\" at 0\n", "byte count cannot be negative"),
        ("define r: Optional<Bytes> as read 4 bytes from file \"a\" at -1\n", "byte offset cannot be negative"),
        ("define a: Bytes as empty Bytes\ndefine b: Bytes as empty Bytes\nprint a < b\n", "Incompatible comparison"),
        ("define s: Set<Bytes> as empty Set<Bytes>\n", "Set element type"),
        ("define m: Map<Bytes, Int> as empty Map<Bytes, Int>\n", "Map key type"),
    ],
)
def test_static_errors(bad_src: str, expected_msg: str) -> None:
    prog = _parse(bad_src)
    with pytest.raises(StaticVerificationError, match=expected_msg):
        verify_program(prog)


def test_cross_target_byte_parity(tmp_path: Path) -> None:
    big_expected = hashlib.sha256(bytes((i * 37 + 13) & 0xFF for i in range(131072 + 123))).hexdigest()
    b3_expected = hashlib.sha256(bytes([0, 65, 0, 255])).hexdigest()
    outputs: dict[str, str] = {}
    for target in TARGETS:
        prog = _parse(ALL_BYTES_SRC)
        verify_program(prog)
        code = generate_code(prog, target)
        assert len(code) > 50

        if target == "ts":
            node_ok, _ = _probe_node()
            if not node_ok:
                continue

        rc, out, err = _compile_and_run_rc(target, ALL_BYTES_SRC, tmp_path, setup_fn=_setup_binary_fixtures)
        assert rc == 0, f"{target} failed (rc={rc}): out={out!r} err={err!r}"
        outputs[target] = out

    ref = outputs["python"]
    assert f"sha_b3: {b3_expected}" in ref
    assert f"big_sha: {big_expected}" in ref
    assert "big_match: true" in ref
    assert "done" in ref
    for target, out in outputs.items():
        assert out == ref, f"{target} mismatch:\n{out}\n---\n{ref}"


@pytest.mark.parametrize(
    "case_name, src, expected_err",
    [
        ("size_neg", "define n: Int as -1\nprint bytes of size n\n", "Error: bytes size out of range (0..268435456)"),
        ("size_big", "define n: Int as 268435457\nprint bytes of size n\n", "Error: bytes size out of range (0..268435456)"),
        ("list_oob", "print bytes from list [256]\n", "Error: byte value out of range (0..255)"),
        ("get_oob", "define b: Bytes as bytes of size 2\nprint b[2]\n", "Error: bytes index out of range"),
        ("set_oob", "define b: Bytes as bytes of size 2\nset b[2] to 1\n", "Error: bytes index out of range"),
        ("set_val_oob", "define b: Bytes as bytes of size 2\nset b[0] to 300\n", "Error: byte value out of range (0..255)"),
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


@pytest.mark.parametrize(
    "case_name, src",
    [
        (
            "read_bytes_only",
            'define r: Optional<Bytes> as read bytes from file "missing.bin"\nprint r is nothing\n',
        ),
        (
            "sha256_file_only",
            'define h: Optional<String> as sha256 of file "missing.bin"\nprint h is nothing\n',
        ),
        (
            "base64_only",
            'define b: Optional<Bytes> as base64 decode "aGVsbG8="\nprint b is not nothing\n',
        ),
        (
            "record_with_bytes",
            'record Packet:\n    payload: Bytes\n    tag: String\ndefine p: Packet as Packet(payload=bytes from string "ok", tag="t")\nprint p.tag, length of bytes p.payload\n',
        ),
        (
            "bytes_only_print",
            'define b: Bytes as bytes from list [0, 65, 255]\nprint b\n',
        ),
    ],
)
def test_single_feature_compile_and_run_parity(case_name: str, src: str, tmp_path: Path) -> None:
    outputs: dict[str, str] = {}
    for target in TARGETS:
        prog = _parse(src)
        verify_program(prog)
        code = generate_code(prog, target)
        assert code
        if target == "ts":
            node_ok, _ = _probe_node()
            if not node_ok:
                continue
        rc, out, err = _compile_and_run_rc(target, src, tmp_path / case_name)
        assert rc == 0, f"{target}/{case_name} failed (rc={rc}): out={out!r} err={err!r}"
        outputs[target] = out
    ref = outputs["python"]
    for target, out in outputs.items():
        assert out == ref, f"{target}/{case_name} mismatch: {out!r} != {ref!r}"


def test_bytes_cow_inside_containers_and_params(tmp_path: Path) -> None:
    src = """\
record Holder:
    data: Bytes

function mutate_param(x: Bytes) -> Int:
    set x[0] to 90
    return x[0]

define orig: Bytes as bytes from string "abc"
define lst: List<Bytes> as [orig]
define mp: Map<String, Bytes> as {"k": orig}
define bx: Holder as Holder(data=orig)
define opt_b: Optional<Bytes> as optional orig
set orig[0] to 88
define mres: Int as mutate_param(orig)
print orig[0], mres, lst[0][0], mp["k"][0], bx.data[0], (value of opt_b)[0]
"""
    outputs: dict[str, str] = {}
    for target in TARGETS:
        prog = _parse(src)
        verify_program(prog)
        code = generate_code(prog, target)
        assert code
        if target == "ts":
            node_ok, _ = _probe_node()
            if not node_ok:
                continue
        rc, out, err = _compile_and_run_rc(target, src, tmp_path)
        assert rc == 0, f"{target} failed (rc={rc}): out={out!r} err={err!r}"
        outputs[target] = out
    ref = outputs["python"]
    assert ref.strip() == "88 90 97 97 97 97", repr(ref)
    for target, out in outputs.items():
        assert out == ref, f"{target} mismatch: {out!r} != {ref!r}"


def test_fifo_rejection_no_hang(tmp_path: Path) -> None:
    src = """\
define r1: Optional<Bytes> as read bytes from file "pipe.fifo"
define r2: Optional<Bytes> as read 4 bytes from file "pipe.fifo" at 0
define r3: Optional<String> as sha256 of file "pipe.fifo"
print r1 is nothing, r2 is nothing, r3 is nothing
"""
    if not hasattr(os, "mkfifo"):
        pytest.skip("mkfifo not available")

    def _setup_fifo(run_dir: Path) -> None:
        fifo = run_dir / "pipe.fifo"
        if not fifo.exists():
            os.mkfifo(fifo)

    for target in TARGETS:
        if target == "ts":
            node_ok, _ = _probe_node()
            if not node_ok:
                continue
        prog = _parse(src)
        verify_program(prog)
        code = generate_code(prog, target)
        run_dir = tmp_path / f"fifo_{target}"
        run_dir.mkdir(parents=True, exist_ok=True)
        _setup_fifo(run_dir)
        if target == "python":
            f = run_dir / "prog.py"
            f.write_text(code, encoding="utf-8")
            cmd = ["python3", str(f)]
        elif target == "rust":
            if not shutil.which("rustc"):
                continue
            f = run_dir / "prog.rs"
            b = run_dir / "prog_rs"
            f.write_text(code, encoding="utf-8")
            assert subprocess.run(["rustc", "-O", str(f), "-o", str(b)], capture_output=True).returncode == 0
            cmd = [str(b)]
        elif target == "cpp":
            if not shutil.which("g++"):
                continue
            f = run_dir / "prog.cpp"
            b = run_dir / "prog_cpp"
            f.write_text(code, encoding="utf-8")
            assert subprocess.run(["g++", "-std=c++20", "-O2", str(f), "-o", str(b)], capture_output=True).returncode == 0
            cmd = [str(b)]
        elif target == "go":
            if not shutil.which("go"):
                continue
            f = run_dir / "prog.go"
            b = run_dir / "prog_go"
            f.write_text(code, encoding="utf-8")
            assert subprocess.run(["go", "build", "-o", str(b), str(f)], capture_output=True).returncode == 0
            cmd = [str(b)]
        elif target == "c":
            cc = shutil.which("cc") or shutil.which("gcc")
            if not cc:
                continue
            f = run_dir / "prog.c"
            b = run_dir / "prog_c"
            f.write_text(code, encoding="utf-8")
            assert subprocess.run([cc, "-std=c11", "-O2", str(f), "-lm", "-o", str(b)], capture_output=True).returncode == 0
            cmd = [str(b)]
        else:
            continue
        proc = subprocess.run(cmd, cwd=run_dir, capture_output=True, text=True, timeout=3.0)
        assert proc.returncode == 0, f"{target} fifo failed: rc={proc.returncode} err={proc.stderr!r}"
        assert proc.stdout.strip() == "true true true", f"{target} fifo out={proc.stdout!r}"


@pytest.mark.parametrize(
    "bad_src",
    [
        "record P:\n    data: Bytes\ndefine s: Set<P> as empty Set<P>\n",
        "record Inner:\n    data: Bytes\nrecord Outer:\n    inner: Inner\ndefine s: Set<Outer> as empty Set<Outer>\n",
        "record Wrap:\n    items: List<Bytes>\ndefine s: Set<Wrap> as empty Set<Wrap>\n",
    ],
)
def test_set_of_record_containing_bytes_rejected(bad_src: str) -> None:
    prog = _parse(bad_src)
    with pytest.raises(StaticVerificationError, match="cannot contain Bytes"):
        verify_program(prog)


def test_write_bytes_to_file_in_quotes(tmp_path: Path) -> None:
    src = 'write bytes (bytes from string "a to file b") to file "out.bin"\n'
    prog = _parse(src)
    verify_program(prog)
    stmt = prog.statements[0]
    assert isinstance(stmt, WriteFileBytesStmt)
    assert getattr(stmt.filepath, "value", None) == "out.bin"
    rc, out, err = _compile_and_run_rc("python", src, tmp_path)
    assert rc == 0, err
    assert (tmp_path / "python" / "out.bin").read_bytes() == b"a to file b"


def test_contextual_shadowing_vars() -> None:
    src = """\
define bytes: String as "abc"
define file: String as "hello"
print length of bytes == 3, slice bytes from 1 to 3, sha256 of file
"""
    prog = _parse(src)
    verify_program(prog)


def test_gbnf_includes_bytes_rules() -> None:
    from memelang.llm.llama_cpp import MEMELANG_GBNF

    for token in (
        '"\\"Bytes\\""',
        '"\\"List<Bytes>\\""',
        "empty-bytes-expr",
        "bytes-of-size-expr",
        "bytes-from-string-expr",
        "bytes-from-list-expr",
        "string-from-bytes-expr",
        "bytes-to-hex-expr",
        "bytes-length-expr",
        "bytes-slice-expr",
        "file-sha256-expr",
        "read-file-bytes-expr",
        "read-file-bytes-chunk-expr",
        "encode-base64-expr",
        "decode-base64-expr",
        "write-file-bytes-stmt",
    ):
        assert token in MEMELANG_GBNF, f"missing {token} in MEMELANG_GBNF"


def test_go_empty_bytes_container_equality(tmp_path: Path) -> None:
    src = """define a: Bytes as empty Bytes
define b: Bytes as a
assert [empty Bytes] == [b]
assert (optional (empty Bytes)) == (optional b)
print "ok"
"""
    rc, out, err = _compile_and_run_rc("go", src, tmp_path / "go_empty_bytes")
    assert rc == 0, f"go failed: {err}"
    assert out.strip() == "ok"


def test_bytes_heuristic_lookahead_and_index_inference() -> None:
    src_valid = """define b: Bytes as bytes from list [10, 20, 30]
define xs as [b[0], b[1]]
define sl: Bytes as slice bytes of size 4 from 0 to 2
define ln: Int as length of bytes of size 4
assert xs[0] == 10 and xs[1] == 20
assert length of bytes sl == 2
assert ln == 4
"""
    ir = _parse(src_valid)
    verify_program(ir)

    # Verify heuristic parses `length of bytes and ...` without consuming `and` into BytesLengthExpr
    ir_sh = _parse("""define bytes: List<Int> as [1, 2, 3]
if length of bytes > 0 and true:
    print "ok"
""")
    verify_program(ir_sh)


def test_verifier_rejects_sort_bytes_and_json_nested_map_bytes() -> None:
    src_sort = """define xs: List<Bytes> as [bytes from list [2], bytes from list [1]]
sort xs ascending
"""
    ir_sort = _parse(src_sort)
    with pytest.raises(StaticVerificationError, match="sort"):
        verify_program(ir_sort)

    src_json = """record BadMap:
    items: Map<String, List<Bytes>>
define r: BadMap as BadMap(items={"a": [empty Bytes]})
write r as json to file "bad.json"
"""
    ir_json = _parse(src_json)
    with pytest.raises(StaticVerificationError, match="JSON|unsupported"):
        verify_program(ir_json)


def test_read_file_bytes_chunk_canonical_roundtrip() -> None:
    src = """define a: Int as 2
define b: Optional<Bytes> as read 4 bytes from file "x.bin" at (a * 2)
print b is nothing
"""
    ir = _parse(src)
    verify_program(ir)
    canon = to_canonical_meme(ir)
    assert "at (a * 2)" in canon
    ir2 = _parse(canon)
    verify_program(ir2)
    assert to_canonical_meme(ir2) == canon


def test_proc_version_read_bytes_parity(tmp_path: Path) -> None:
    if not Path("/proc/version").is_file():
        pytest.skip("/proc/version not present")
    src = """define b: Optional<Bytes> as read bytes from file "/proc/version"
assert b is not nothing
assert length of bytes (value of b) > 0
print "ok"
"""
    for target in ("python", "c"):
        rc, out, err = _compile_and_run_rc(target, src, tmp_path / f"proc_{target}")
        assert rc == 0, f"{target} failed: {err}"
        assert out.strip() == "ok"


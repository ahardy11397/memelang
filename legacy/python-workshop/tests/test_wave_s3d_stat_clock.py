"""Wave S3D: FileStat, file stat, realpath of, is within, and monotonic ms parity tests."""

from __future__ import annotations

import os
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


def _parse_and_verify(src: str) -> ProgramIR:
    provider = HeuristicProvider()
    program = ProgramIR(statements=provider.synthesize(src).items)
    verify_program(program)
    return program


def _compile_and_run(target: str, src: str, tmp_path: Path, run_dir: Path) -> subprocess.CompletedProcess[str]:
    prog = _parse_and_verify(src)
    build_dir = tmp_path / f"build_{target}"
    build_dir.mkdir(parents=True, exist_ok=True)
    if target == "python":
        out = build_dir / "prog.py"
        out.write_text(generate_python(prog), encoding="utf-8")
        return subprocess.run(["python3", str(out)], cwd=run_dir, capture_output=True, text=True)
    if target == "rust":
        rs = build_dir / "prog.rs"
        bin_p = build_dir / "prog_rs"
        rs.write_text(generate_rust(prog), encoding="utf-8")
        comp = subprocess.run(["rustc", "-O", str(rs), "-o", str(bin_p)], capture_output=True, text=True)
        assert comp.returncode == 0, f"rustc failed:\n{comp.stderr}"
        return subprocess.run([str(bin_p)], cwd=run_dir, capture_output=True, text=True)
    if target == "cpp":
        cpp = build_dir / "prog.cpp"
        bin_p = build_dir / "prog_cpp"
        cpp.write_text(generate_cpp(prog), encoding="utf-8")
        comp = subprocess.run(["g++", "-std=c++20", "-O2", str(cpp), "-o", str(bin_p)], capture_output=True, text=True)
        assert comp.returncode == 0, f"g++ failed:\n{comp.stderr}"
        return subprocess.run([str(bin_p)], cwd=run_dir, capture_output=True, text=True)
    if target == "go":
        go_p = build_dir / "main.go"
        bin_p = build_dir / "prog_go"
        go_p.write_text(generate_go(prog), encoding="utf-8")
        comp = subprocess.run(["go", "build", "-o", str(bin_p), str(go_p)], capture_output=True, text=True)
        assert comp.returncode == 0, f"go build failed:\n{comp.stderr}"
        return subprocess.run([str(bin_p)], cwd=run_dir, capture_output=True, text=True)
    if target == "c":
        c_p = build_dir / "prog.c"
        bin_p = build_dir / "prog_c"
        c_p.write_text(generate_c(prog), encoding="utf-8")
        comp = subprocess.run(["cc", "-std=c11", "-O2", str(c_p), "-lm", "-o", str(bin_p)], capture_output=True, text=True)
        assert comp.returncode == 0, f"cc failed:\n{comp.stderr}"
        return subprocess.run([str(bin_p)], cwd=run_dir, capture_output=True, text=True)
    if target == "ts":
        ts_p = build_dir / "prog.ts"
        ts_p.write_text(generate_ts(prog), encoding="utf-8")
        return subprocess.run(["node", "--experimental-strip-types", str(ts_p)], cwd=run_dir, capture_output=True, text=True)
    raise AssertionError(target)


def _setup_fixture_tree(base: Path) -> dict[str, Path]:
    root = base / "root"
    sub = root / "sub"
    sib = base / "root2"
    sub.mkdir(parents=True, exist_ok=True)
    sib.mkdir(parents=True, exist_ok=True)

    f_in = root / "hello.txt"
    f_in.write_bytes(b"hello world")
    f_out = sib / "secret.txt"
    f_out.write_bytes(b"outside")

    link_in = root / "link_in.txt"
    os.symlink(str(f_in), str(link_in))
    link_escape = root / "link_escape.txt"
    os.symlink(str(f_out), str(link_escape))
    link_dangling = root / "link_dangling.txt"
    os.symlink(str(root / "does_not_exist.txt"), str(link_dangling))

    return {
        "root": root,
        "sub": sub,
        "sib": sib,
        "f_in": f_in,
        "f_out": f_out,
        "link_in": link_in,
        "link_escape": link_escape,
        "link_dangling": link_dangling,
        "missing": root / "missing.txt",
    }


def _make_parity_src(paths: dict[str, Path]) -> str:
    root = str(paths["root"])
    sub = str(paths["sub"])
    f_in = str(paths["f_in"])
    f_out = str(paths["f_out"])
    link_in = str(paths["link_in"])
    link_escape = str(paths["link_escape"])
    link_dangling = str(paths["link_dangling"])
    missing = str(paths["missing"])
    dotdot_in = f"{sub}/../hello.txt"
    dotdot_out = f"{sub}/../../root2/secret.txt"

    return f'''
function b2s(b: Bool) -> String:
    if b:
        return "true"
    return "false"

function describe_stat(st: FileStat) -> String:
    return "sz=" + text of st.size + " f=" + b2s(st.is_file) + " d=" + b2s(st.is_dir) + " l=" + b2s(st.is_symlink)

define st_file_opt: Optional<FileStat> as file stat "{f_in}"
assert st_file_opt is not nothing
define st_file: FileStat as value of st_file_opt
print describe_stat(st_file)
assert st_file.mtime > 0
assert st_file.ctime > 0

define st_dir_opt: Optional<FileStat> as file stat "{sub}"
assert st_dir_opt is not nothing
define st_dir: FileStat as value of st_dir_opt
print "dir=" + b2s(st_dir.is_dir) + " file=" + b2s(st_dir.is_file) + " link=" + b2s(st_dir.is_symlink)

define st_link_opt: Optional<FileStat> as file stat "{link_in}"
assert st_link_opt is not nothing
define st_link: FileStat as value of st_link_opt
print "link=" + b2s(st_link.is_symlink) + " file=" + b2s(st_link.is_file) + " dir=" + b2s(st_link.is_dir)

define st_dang_opt: Optional<FileStat> as file stat "{link_dangling}"
assert st_dang_opt is not nothing
define st_dang: FileStat as value of st_dang_opt
print "dang=" + b2s(st_dang.is_symlink) + " file=" + b2s(st_dang.is_file)

define st_miss: Optional<FileStat> as file stat "{missing}"
print "miss=" + b2s(st_miss is nothing)

define st_empty: Optional<FileStat> as file stat "   "
print "empty=" + b2s(st_empty is nothing)

define rp_file_opt: Optional<String> as realpath of "{f_in}"
define rp_dotdot_opt: Optional<String> as realpath of "{dotdot_in}"
define rp_link_opt: Optional<String> as realpath of "{link_in}"
assert rp_file_opt is not nothing
assert rp_dotdot_opt is not nothing
assert rp_link_opt is not nothing
define rp_file: String as value of rp_file_opt
print "rp_dd_eq=" + b2s(value of rp_dotdot_opt == rp_file)
print "rp_link_eq=" + b2s(value of rp_link_opt == rp_file)

define rp_dang: Optional<String> as realpath of "{link_dangling}"
define rp_miss: Optional<String> as realpath of "{missing}"
define rp_empty: Optional<String> as realpath of ""
print "rp_dang_none=" + b2s(rp_dang is nothing)
print "rp_miss_none=" + b2s(rp_miss is nothing)
print "rp_empty_none=" + b2s(rp_empty is nothing)

print "w_child=" + b2s("{f_in}" is within "{root}")
print "w_self=" + b2s("{root}" is within "{root}")
print "w_dd_in=" + b2s("{dotdot_in}" is within "{root}")
print "w_dd_out=" + b2s("{dotdot_out}" is within "{root}")
print "w_link_in=" + b2s("{link_in}" is within "{root}")
print "w_link_esc=" + b2s("{link_escape}" is within "{root}")
print "w_dang=" + b2s("{link_dangling}" is within "{root}")
print "w_sib_prefix=" + b2s("{f_out}" is within "{root}")
print "w_root_slash=" + b2s("{f_in}" is within "/")
print "w_missing=" + b2s("{missing}" is within "{root}")

define eq_a: FileStat as FileStat(size=11, mtime=100, ctime=200, is_file=true, is_dir=false, is_symlink=false)
define eq_b: FileStat as FileStat(size=11, mtime=100, ctime=200, is_file=true, is_dir=false, is_symlink=false)
define eq_c: FileStat as FileStat(size=12, mtime=100, ctime=200, is_file=true, is_dir=false, is_symlink=false)
print "fs_eq=" + b2s(eq_a == eq_b) + " fs_ne=" + b2s(eq_a != eq_c)
define stats: List<FileStat> as [eq_a, eq_c]
print "stats_len=" + text of (length of stats)

define t0: Int as monotonic ms
sleep 15 milliseconds
define t1: Int as monotonic milliseconds
print "mono_ok=" + b2s(t0 >= 0 and t1 >= t0 and (t1 - t0) >= 5)

define stat: Int as 7
define realpath: Int as 8
define within: Int as 9
define monotonic: Int as 10
define ms: Int as 11
print "ctx=" + text of (stat + realpath + within + monotonic + ms)
print "s3d_done"
'''


@pytest.mark.parametrize("target", _TARGETS)
def test_wave_s3d_parity(target: str, tmp_path: Path) -> None:
    paths = _setup_fixture_tree(tmp_path / "fx")
    src = _make_parity_src(paths)
    res = _compile_and_run(target, src, tmp_path, paths["root"])
    assert res.returncode == 0, f"{target} failed (rc={res.returncode}):\nstdout:\n{res.stdout}\nstderr:\n{res.stderr}"
    expected = "\n".join([
        "sz=11 f=true d=false l=false",
        "dir=true file=false link=false",
        "link=true file=false dir=false",
        "dang=true file=false",
        "miss=true",
        "empty=true",
        "rp_dd_eq=true",
        "rp_link_eq=true",
        "rp_dang_none=true",
        "rp_miss_none=true",
        "rp_empty_none=true",
        "w_child=true",
        "w_self=true",
        "w_dd_in=true",
        "w_dd_out=false",
        "w_link_in=true",
        "w_link_esc=false",
        "w_dang=false",
        "w_sib_prefix=false",
        "w_root_slash=true",
        "w_missing=false",
        "fs_eq=true fs_ne=true",
        "stats_len=2",
        "mono_ok=true",
        "ctx=45",
        "s3d_done",
    ]) + "\n"
    assert res.stdout == expected, f"{target} mismatch:\ngot:\n{res.stdout}\nexpected:\n{expected}"


def test_wave_s3d_json_roundtrip(tmp_path: Path) -> None:
    src = '''
define orig: FileStat as FileStat(size=42, mtime=1700000000, ctime=1700000001, is_file=true, is_dir=false, is_symlink=false)
write orig as json to file "fs.json"
define loaded_opt: Optional<FileStat> as read json record FileStat from file "fs.json" or else nothing
assert loaded_opt is not nothing
define loaded: FileStat as value of loaded_opt
assert loaded == orig
print loaded.size
'''
    for target in _TARGETS:
        run_dir = tmp_path / f"json_{target}"
        run_dir.mkdir(parents=True, exist_ok=True)
        res = _compile_and_run(target, src, tmp_path / f"jb_{target}", run_dir)
        assert res.returncode == 0, f"{target} json failed:\n{res.stdout}\n{res.stderr}"
        assert res.stdout == "42\n"


def test_wave_s3d_canonical_roundtrip() -> None:
    src = '''
define s: Optional<FileStat> as file stat "a.txt"
define r: Optional<String> as realpath of "a.txt"
define w: Bool as "a.txt" is within "."
define t0: Int as monotonic ms
define t1: Int as monotonic milliseconds
print "ok"
'''
    p1 = _parse_and_verify(src)
    c1 = to_canonical_meme(p1)
    assert "monotonic ms" in c1
    assert "file stat" in c1
    assert "realpath of" in c1
    assert "is within" in c1
    p2 = _parse_and_verify(c1)
    assert to_canonical_meme(p2) == c1


def test_wave_s3d_reject_redefine_filestat() -> None:
    src = """
record FileStat:
    size: Int
"""
    with pytest.raises(StaticVerificationError):
        _parse_and_verify(src)


def test_wave_s3d_type_errors() -> None:
    bad_cases = [
        'define x: Optional<FileStat> as file stat 42',
        'define x: Optional<String> as realpath of 42',
        'define x: Bool as 42 is within "/tmp"',
        'define x: Bool as "/tmp" is within 42',
        'define x: String as monotonic ms',
    ]
    for src in bad_cases:
        with pytest.raises(StaticVerificationError):
            _parse_and_verify(src)


def test_wave_s3d_schema_builds() -> None:
    schema = ProgramIR.model_json_schema()
    defs = schema.get("$defs", {})
    for name in ("FileStatExpr", "RealpathExpr", "PathWithinExpr", "MonotonicMsExpr"):
        assert name in defs, f"Missing {name} in schema $defs"


def test_wave_s3d_ts_emits_expected_helpers() -> None:
    src = '''
define s: Optional<FileStat> as file stat "a"
define r: Optional<String> as realpath of "a"
define w: Bool as "a" is within "b"
define t: Int as monotonic ms
print "ok"
'''
    ts_code = generate_ts(_parse_and_verify(src))
    for sym in ("_meme_file_stat", "_meme_realpath", "_meme_path_within", "_meme_monotonic_ms", "lstatSync", "realpathSync", "hrtime.bigint", "mtimeNs >= 0n", "ctimeNs >= 0n"):
        assert sym in ts_code, f"Missing {sym} in generated TS"


def test_wave_s3d_symlink_dotdot_and_nonexistent_intermediate_parity(tmp_path: Path) -> None:
    root = tmp_path / "fx" / "root"
    outside = tmp_path / "fx" / "outside"
    deep = outside / "deep"
    root.mkdir(parents=True, exist_ok=True)
    deep.mkdir(parents=True, exist_ok=True)

    (root / "ok.txt").write_text("inside", encoding="utf-8")
    outside_ok = outside / "ok.txt"
    outside_ok.write_text("outside", encoding="utf-8")
    os.symlink(str(deep), str(root / "sub"))

    sym_dotdot = f"{root}/sub/../ok.txt"
    nonexist_dotdot = f"{root}/no_such_dir/../ok.txt"
    src = f'''
define rp_sym: Optional<String> as realpath of "{sym_dotdot}"
define rp_out: Optional<String> as realpath of "{outside_ok}"
assert rp_sym is not nothing
assert rp_out is not nothing
define sym_eq: Bool as (value of rp_sym) == (value of rp_out)
define sym_in: Bool as "{sym_dotdot}" is within "{root}"
define ne_rp: Optional<String> as realpath of "{nonexist_dotdot}"
define ne_in: Bool as "{nonexist_dotdot}" is within "{root}"
print sym_eq, sym_in, ne_rp is nothing, ne_in
'''
    expected = "true false true false\n"
    for target in _TARGETS:
        res = _compile_and_run(target, src, tmp_path / f"sd_{target}", root)
        assert res.returncode == 0, f"{target} failed:\n{res.stdout}\n{res.stderr}"
        assert res.stdout == expected, f"{target} mismatch: {res.stdout!r} != {expected!r}"


@pytest.mark.parametrize(
    "case_name,src,expected",
    [
        ("within_only", 'print "." is within "/" == true\n', "true\n"),
        ("stat_only", 'print (file stat ".") is not nothing\n', "true\n"),
        ("realpath_only", 'print (realpath of ".") is not nothing\n', "true\n"),
        ("monotonic_only", "print (monotonic ms) >= 0\n", "true\n"),
        ("opt_filestat_nothing", "define x: Optional<FileStat> as nothing\nprint x is nothing\n", "true\n"),
    ],
)
def test_wave_s3d_single_feature_compile_parity(
    case_name: str, src: str, expected: str, tmp_path: Path
) -> None:
    prog = _parse_and_verify(src)
    assert generate_ts(prog)
    for target in _TARGETS:
        res = _compile_and_run(target, src, tmp_path / f"{case_name}_{target}", tmp_path)
        assert res.returncode == 0, f"{target}/{case_name} failed:\n{res.stderr}"
        assert res.stdout == expected, f"{target}/{case_name} mismatch: {res.stdout!r} != {expected!r}"


def test_wave_s3d_contextual_milliseconds_and_gbnf() -> None:
    from memelang.llm.base import SYSTEM_PROMPT
    from memelang.llm.llama_cpp import MEMELANG_GBNF

    src = """
define stat: Int as 2
define realpath: Int as 3
define within: Int as 5
define monotonic: Int as 7
define ms: Int as 11
define milliseconds: Int as 13
print stat + realpath + within + monotonic + ms + milliseconds
"""
    _parse_and_verify(src)
    assert "FileStat" in SYSTEM_PROMPT
    for tok in ("file-stat-expr", "realpath-expr", "path-within-expr", "monotonic-ms-expr"):
        assert tok in MEMELANG_GBNF, f"missing {tok} in MEMELANG_GBNF"

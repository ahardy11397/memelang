"""Full 6-target byte-parity test suite for Wave S1 (subprocess & process control).

Cross-compares all 6 Memelang backends:
  python, c, cpp, rust, go, ts
in isolated per-target directories, asserting exact byte-for-byte identical
stdout, stderr, and returncode across every target.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from memelang.analyzer.verifier import verify_program, verify_synthesis
from memelang.codegen import TargetLang, generate_code
from memelang.ir.schema import (
    ArgAtExpr,
    BinaryOpExpr,
    ChangeDirStmt,
    IfStmt,
    ListLiteralExpr,
    LiteralExpr,
    OptionalIsNothingExpr,
    PrintStmt,
    ProgramIR,
    ReadLineOptExpr,
    RunCommandExpr,
    RunInteractiveExpr,
    SetEnvVarStmt,
    TryChangeDirExpr,
    VarDeclStmt,
    VarRefExpr,
)
from memelang.llm.heuristic import HeuristicProvider
from memelang.runner.executor import (
    _TARGET_RECIPES,
    ExecutionResult,
    _format_cmd,
    _tsc_bin,
    execute_ir,
)

ALL_TARGETS: tuple[TargetLang, ...] = ("python", "c", "cpp", "rust", "go", "ts")

# Cache Python reference ExecutionResult per (ir_json, stdin_text, quiet_prompts, argv)
# so non-Python targets do not re-execute Python 5 redundant times per case.
_PY_REF_CACHE: dict[tuple[str, str | None, bool, tuple[str, ...] | None], ExecutionResult] = {}
_SHOWCASE_PY_CACHE: dict[str, tuple[int, str, bytes]] = {}
_DISPATCH_PY_CACHE: dict[tuple[str, str], tuple[int, bytes, bytes]] = {}


def _require_target(target: TargetLang) -> None:
    if target == "c" and shutil.which("gcc") is None:
        pytest.skip("gcc not installed")
    if target == "cpp" and shutil.which("g++") is None:
        pytest.skip("g++ not installed")
    if target == "rust" and shutil.which("rustc") is None:
        pytest.skip("rustc not installed")
    if target == "go" and shutil.which("go") is None:
        pytest.skip("go not installed")
    if target == "ts":
        if shutil.which("node") is None:
            pytest.skip("node not installed")
        tsc_bin = shutil.which("tsc") or str(Path.home() / ".local" / "bin" / "tsc")
        if not Path(tsc_bin).exists():
            pytest.skip("tsc not installed")


def _synthesize_verified(source: str) -> ProgramIR:
    outcome = verify_synthesis(HeuristicProvider().synthesize(source))
    assert outcome.program is not None, f"Verification failed: {outcome}"
    return outcome.program


def _run_in_isolated_dir(
    ir: ProgramIR,
    target: TargetLang,
    base_dir: Path,
    *,
    label: str = "run",
    stdin_text: str | None = "",
    timeout_sec: float = 60.0,
    quiet_prompts: bool = False,
    source_dir: Path | None = None,
    argv: list[str] | None = None,
) -> tuple[ExecutionResult, Path]:
    target_dir = base_dir / f"{target}_{label}"
    target_dir.mkdir(parents=True, exist_ok=True)
    res = execute_ir(
        ir,
        target,
        timeout_sec=timeout_sec,
        stdin_text=stdin_text,
        source_dir=source_dir,
        quiet_prompts=quiet_prompts,
        argv=argv,
        cwd=target_dir,
    )
    return res, target_dir


def _assert_matches_python_bytes(
    ir: ProgramIR,
    target: TargetLang,
    tmp_path: Path,
    *,
    label: str = "case",
    stdin_text: str | None = "",
    timeout_sec: float = 60.0,
    quiet_prompts: bool = False,
    argv: tuple[str, ...] | None = None,
) -> ExecutionResult:
    _require_target(target)
    cache_key = (ir.model_dump_json(), stdin_text, quiet_prompts, argv)
    argv_list = list(argv) if argv is not None else None
    res, _ = _run_in_isolated_dir(
        ir,
        target,
        tmp_path,
        label=label,
        stdin_text=stdin_text,
        timeout_sec=timeout_sec,
        quiet_prompts=quiet_prompts,
        argv=argv_list,
    )
    if target == "python":
        _PY_REF_CACHE[cache_key] = res
        return res

    py_res = _PY_REF_CACHE.get(cache_key)
    if py_res is None:
        py_res, _ = _run_in_isolated_dir(
            ir,
            "python",
            tmp_path,
            label=f"ref_{label}",
            stdin_text=stdin_text,
            timeout_sec=timeout_sec,
            quiet_prompts=quiet_prompts,
            argv=argv_list,
        )
        _PY_REF_CACHE[cache_key] = py_res

    assert res.returncode == py_res.returncode, (
        f"{target} rc={res.returncode} != python rc={py_res.returncode}\n"
        f"stderr={res.stderr!r}"
    )
    assert res.stdout.encode("utf-8") == py_res.stdout.encode("utf-8"), (
        f"{target} stdout mismatch vs python:\n"
        f"target={res.stdout!r}\npython={py_res.stdout!r}"
    )
    assert res.stderr.encode("utf-8") == py_res.stderr.encode("utf-8"), (
        f"{target} stderr mismatch vs python:\n"
        f"target={res.stderr!r}\npython={py_res.stderr!r}"
    )
    return res


def _compile_target_run_cmd(ir: ProgramIR, target: TargetLang, build_dir: Path) -> list[str]:
    build_dir.mkdir(parents=True, exist_ok=True)
    code = generate_code(ir, target)
    recipe = _TARGET_RECIPES[target]
    src_path = build_dir / recipe.source_name
    src_path.write_text(code, encoding="utf-8")
    subs = {
        "src": src_path,
        "bin": build_dir / (recipe.bin_name or recipe.run_name),
        "run": build_dir / recipe.run_name,
        "tmp": build_dir,
        "tsc": _tsc_bin(),
    }
    if recipe.compile_cmd is not None:
        comp = subprocess.run(
            _format_cmd(recipe.compile_cmd, subs),
            capture_output=True,
            text=True,
            timeout=60.0,
        )
        assert comp.returncode == 0, f"{target} compile failed:\n{comp.stderr}\n{comp.stdout}"
    return _format_cmd(recipe.run_cmd, subs)


def _setup_workdir_tree(root: Path) -> tuple[Path, Path, Path, Path, Path]:
    work = root / "work"
    sub = work / "sub"
    real_target = root / "real_target"
    src_dir = root / "src_only_dir"
    src_only_sub = src_dir / "only_in_src"
    work.mkdir(parents=True, exist_ok=True)
    sub.mkdir(exist_ok=True)
    real_target.mkdir(exist_ok=True)
    src_dir.mkdir(exist_ok=True)
    src_only_sub.mkdir(exist_ok=True)
    link_sub = work / "link_sub"
    if not link_sub.exists() and not link_sub.is_symlink():
        os.symlink(real_target, link_sub)
    non_exec = work / "not_executable.txt"
    non_exec.write_text("hello", encoding="utf-8")
    os.chmod(non_exec, 0o644)
    return work, sub, real_target, src_dir, non_exec


@pytest.mark.parametrize("target", ALL_TARGETS)
def test_wave_s1_combined_showcase_parity(
    target: TargetLang, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _require_target(target)
    monkeypatch.setenv("MEME_S1_PARITY_VAR", "before_val")

    py_exe = json.dumps(sys.executable)
    child_ok = json.dumps(
        "import sys; "
        "sys.stdout.buffer.write(b'out1\\r\\nout2\\n'); "
        "sys.stderr.buffer.write(b'err1\\n'); "
        "sys.exit(0)"
    )
    child_fail = json.dumps(
        "import sys; "
        "sys.stdout.buffer.write(b'part'); "
        "sys.stderr.buffer.write(b'fail_err\\r\\n'); "
        "sys.exit(7)"
    )
    pad_stmts = "\n".join(
        f'set environment variable "MEME_S1_PAD_{i}" to "pad_{i}"'
        for i in range(30)
    )

    def _build_showcase(root: Path) -> tuple[ProgramIR, Path, Path, Path, Path, Path, str]:
        work, sub, real_target, src_dir, non_exec = _setup_workdir_tree(root)
        pwn_marker = work / "pwned.txt"
        meta_payload = f"; echo PWNED $(id) && touch {pwn_marker} | cat `id`"
        src = (
            f'define r_ok_opt as run command [{py_exe}, "-c", {child_ok}]\n'
            f'define r_fail_opt as run command [{py_exe}, "-c", {child_fail}]\n'
            f'define r_meta_opt as run command ["printf", "%s", {json.dumps(meta_payload)}]\n'
            'define r_sig_opt as run command ["sh", "-c", "kill -TERM $$"]\n'
            'define r_missing as run command ["/nonexistent/bin_wave_s1_xyz"]\n'
            "define empty_args as empty List<String>\n"
            "define r_empty as run command empty_args\n"
            'define r_empty0 as run command [""]\n'
            f'define r_noexec as run command [{json.dumps(str(non_exec))}]\n'
            'define i_true as run interactive ["true"]\n'
            'define i_false as run interactive ["false"]\n'
            'define i_missing as run interactive ["/nonexistent/bin_wave_s1_xyz"]\n'
            "define i_empty as run interactive empty_args\n"
            'define i_empty0 as run interactive [""]\n'
            'define i_sig as run interactive ["sh", "-c", "kill -TERM $$"]\n'
            "define d0 as current directory\n"
            'define ok_bad as try change directory "/nonexistent/dir_s1_xyz"\n'
            'define ok_blank as try change directory "   "\n'
            'define ok_src as try change directory "only_in_src"\n'
            "define d_still as current directory\n"
            'change directory "  sub  "\n'
            "define d1 as current directory\n"
            'define ok_link as try change directory "../link_sub"\n'
            "define d2 as current directory\n"
            'define env_before as environment variable "MEME_S1_PARITY_VAR" or else "missing"\n'
            'define env_before_opt as environment variable "MEME_S1_PARITY_VAR"\n'
            'set environment variable "MEME_S1_PARITY_VAR" to "after_val"\n'
            f"{pad_stmts}\n"
            'define env_after as environment variable "MEME_S1_PARITY_VAR" or else "missing"\n'
            'define env_child as run command ["sh", "-c", "printf \'%s\' \\"$MEME_S1_PARITY_VAR\\""]\n'
            'define fb as ProcessResult(exit_code=-1, stdout="", stderr="")\n'
            "define r_ok as r_ok_opt or else fb\n"
            "define r_fail as r_fail_opt or else fb\n"
            "define r_meta as r_meta_opt or else fb\n"
            "define r_sig as r_sig_opt or else fb\n"
            "define r_env as env_child or else fb\n"
            "print r_ok.exit_code, sha256 of r_ok.stdout, sha256 of r_ok.stderr\n"
            'print r_fail.exit_code, "[" + r_fail.stdout + "]", sha256 of r_fail.stderr\n'
            "print r_meta.exit_code, r_meta.stdout, r_meta.stderr\n"
            "print r_sig.exit_code\n"
            "print r_missing is nothing, r_empty is nothing, r_empty0 is nothing, r_noexec is nothing\n"
            "print i_true or else -1, i_false or else -1, i_missing is nothing, i_empty is nothing, i_empty0 is nothing, i_sig or else -1\n"
            "print ok_bad, ok_blank, ok_src, d_still == d0, ok_link\n"
            "print d0\n"
            "print d1\n"
            "print d2\n"
            "print env_before, env_before_opt is not nothing, value of env_before_opt, env_after, r_env.stdout\n"
        )
        return _synthesize_verified(src), work, sub, real_target, src_dir, pwn_marker, meta_payload

    t_root = tmp_path / target
    t_ir, t_work, t_sub, t_real, t_src_dir, t_marker, t_payload = _build_showcase(t_root)
    res = execute_ir(t_ir, target, cwd=t_work, source_dir=t_src_dir, stdin_text="")
    assert res.returncode == 0, res.stderr
    assert res.stderr == ""
    assert not t_marker.exists()

    expected_lines = [
        f"0 {hashlib.sha256(b'out1\r\nout2\n').hexdigest()} {hashlib.sha256(b'err1\n').hexdigest()}",
        f"7 [part] {hashlib.sha256(b'fail_err\r\n').hexdigest()}",
        f"0 {t_payload} ",
        "143",
        "true true true true",
        "0 1 true true true 143",
        "false false false true true",
        str(t_work.resolve()),
        str(t_sub.resolve()),
        str(t_real.resolve()),
        "before_val true before_val after_val after_val",
    ]
    assert res.stdout.splitlines() == expected_lines

    norm_t = res.stdout.replace(str(t_root.resolve()), "<ROOT>").replace(str(t_root), "<ROOT>")
    if target == "python":
        _SHOWCASE_PY_CACHE["showcase"] = (res.returncode, norm_t, res.stderr.encode("utf-8"))
        return

    cached_py = _SHOWCASE_PY_CACHE.get("showcase")
    if cached_py is None:
        py_root = tmp_path / "ref_python"
        py_ir, py_work, _, _, py_src_dir, _, _ = _build_showcase(py_root)
        py_res = execute_ir(py_ir, "python", cwd=py_work, source_dir=py_src_dir, stdin_text="")
        norm_py = py_res.stdout.replace(str(py_root.resolve()), "<ROOT>").replace(str(py_root), "<ROOT>")
        cached_py = (py_res.returncode, norm_py, py_res.stderr.encode("utf-8"))
        _SHOWCASE_PY_CACHE["showcase"] = cached_py

    py_rc, norm_py, py_err = cached_py
    assert res.returncode == py_rc
    assert res.stderr.encode("utf-8") == py_err
    assert norm_t.encode("utf-8") == norm_py.encode("utf-8")


@pytest.mark.parametrize("target", ALL_TARGETS)
def test_wave_s1_pipe_deadlock_over_128kb_interleaved(
    target: TargetLang, tmp_path: Path
) -> None:
    expected_out = b"".join(f"{i:04d}".encode("ascii") + b"O" * 4092 for i in range(50))
    expected_err = b"".join(f"{i:04d}".encode("ascii") + b"E" * 4092 for i in range(50))
    assert len(expected_out) == 204_800
    assert len(expected_err) == 204_800
    out_sha = hashlib.sha256(expected_out).hexdigest()
    err_sha = hashlib.sha256(expected_err).hexdigest()

    py_exe = json.dumps(sys.executable)
    child_code = json.dumps(
        "import sys\n"
        "for i in range(50):\n"
        "    pfx = f'{i:04d}'.encode()\n"
        "    sys.stdout.buffer.write(pfx + b'O' * 4092)\n"
        "    sys.stdout.buffer.flush()\n"
        "    sys.stderr.buffer.write(pfx + b'E' * 4092)\n"
        "    sys.stderr.buffer.flush()\n"
    )
    src = (
        f'define r_opt as run command [{py_exe}, "-c", {child_code}]\n'
        "if r_opt is nothing:\n"
        '    print "FAILED_SPAWN"\n'
        "else:\n"
        "    define r: ProcessResult as value of r_opt\n"
        "    print r.exit_code\n"
        "    print length of string r.stdout\n"
        "    print length of string r.stderr\n"
        "    print sha256 of r.stdout\n"
        "    print sha256 of r.stderr\n"
    )
    ir = _synthesize_verified(src)
    res = _assert_matches_python_bytes(ir, target, tmp_path, label="pipe", timeout_sec=15.0)
    assert res.returncode == 0, res.stderr
    assert res.stdout.splitlines() == ["0", "204800", "204800", out_sha, err_sha]


@pytest.mark.parametrize("target", ALL_TARGETS)
def test_wave_s1_read_line_opt_interleaved_run_interactive_and_lazy_fallback(
    target: TargetLang, tmp_path: Path
) -> None:
    _require_target(target)

    # 1. read line 1 -> run interactive ["cat"] reads rest -> EOF -> lazy fallback
    src_cat = (
        "function fallback() -> String:\n"
        '    print "FALLBACK_CALLED"\n'
        '    return "lazy_fb"\n'
        'print "before"\n'
        "define l1 as read line or else nothing\n"
        'define rc as run interactive ["cat"]\n'
        "define l_eof as read line or else nothing\n"
        "define l_fb as read line or else fallback()\n"
        'print "l1=" + (l1 or else "NONE")\n'
        "print rc or else -1\n"
        "print l_eof is nothing\n"
        "print l_fb\n"
    )
    ir_cat = _synthesize_verified(src_cat)
    res_cat = _assert_matches_python_bytes(
        ir_cat,
        target,
        tmp_path,
        label="cat_inter",
        stdin_text="line1\nline2\n\n",
    )
    assert res_cat.returncode == 0, res_cat.stderr
    assert res_cat.stdout == (
        "before\n"
        "line2\n"
        "\n"
        "FALLBACK_CALLED\n"
        "l1=line1\n"
        "0\n"
        "true\n"
        "lazy_fb\n"
    )

    # 2. Standalone stdout flush + stdin passthrough into run interactive ["cat"]
    src_passthrough = (
        'print "before"\n'
        'define rc as run interactive ["cat"]\n'
        'print "after", rc or else -1\n'
    )
    ir_passthrough = _synthesize_verified(src_passthrough)
    res_pass = _assert_matches_python_bytes(
        ir_passthrough,
        target,
        tmp_path,
        label="passthrough",
        stdin_text="child_line\n",
    )
    assert res_pass.returncode == 0, res_pass.stderr
    assert res_pass.stdout == "before\nchild_line\nafter 0\n"

    # 3. Single-line fd-0 child (no over-reading) leaving blank line 3 + EOF + lazy fallback
    py_exe = json.dumps(sys.executable)
    one_line_child = json.dumps(
        "import os\n"
        "buf = bytearray()\n"
        "while True:\n"
        "    c = os.read(0, 1)\n"
        "    if not c:\n"
        "        break\n"
        "    buf.extend(c)\n"
        "    if c == b'\\n':\n"
        "        break\n"
        "os.write(1, b'CHILD:' + bytes(buf))\n"
    )
    src_split = (
        "function fallback() -> String:\n"
        '    print "FALLBACK_CALLED"\n'
        '    return "lazy_fb"\n'
        "define l1 as read line or else nothing\n"
        f'define rc as run interactive [{py_exe}, "-c", {one_line_child}]\n'
        "define l3 as read line or else nothing\n"
        "define l4 as read line or else nothing\n"
        "define l5 as read line or else fallback()\n"
        'print "l1=" + (l1 or else "NONE")\n'
        "print rc or else -1\n"
        'print l3 is not nothing, "[" + (l3 or else "ERR") + "]"\n'
        "print l4 is nothing\n"
        "print l5\n"
    )
    ir_split = _synthesize_verified(src_split)
    res_split = _assert_matches_python_bytes(
        ir_split,
        target,
        tmp_path,
        label="split_inter",
        stdin_text="line1\nline2\n\n",
    )
    assert res_split.returncode == 0, res_split.stderr
    assert res_split.stdout == (
        "CHILD:line2\n"
        "FALLBACK_CALLED\n"
        "l1=line1\n"
        "0\n"
        "true []\n"
        "true\n"
        "lazy_fb\n"
    )

    # 4. Mixed read String (ReadInputExpr) + read line or else + run interactive + long >8KB stdin
    src_mixed = (
        'define a: String as read String with prompt ""\n'
        'define b: String as read line or else "EOF"\n'
        'define rc as run interactive ["sh", "-c", "IFS= read -r v && printf \'child:%s\\\\n\' \\"$v\\""]\n'
        'define d: String as read line or else "EOF"\n'
        "print a, b, rc, d\n"
    )
    ir_mixed = _synthesize_verified(src_mixed)
    res_mixed = _assert_matches_python_bytes(
        ir_mixed,
        target,
        tmp_path,
        label="mixed_unbuf",
        stdin_text="alpha\nbeta\ngamma\ndelta\n",
    )
    assert res_mixed.returncode == 0, res_mixed.stderr
    assert res_mixed.stdout.splitlines() == ["child:gamma", "alpha beta 0 delta"]

    src_mixed_long = (
        'define first: String as read String with prompt ""\n'
        'define second: String as read line or else "EOF"\n'
        'define eof_val: String as read line or else "EOF"\n'
        "print length of string first, length of string second, eof_val\n"
    )
    ir_mixed_long = _synthesize_verified(src_mixed_long)
    res_mixed_long = _assert_matches_python_bytes(
        ir_mixed_long,
        target,
        tmp_path,
        label="mixed_long",
        stdin_text=("x" * 6000) + "\n" + ("y" * 5000) + "\n",
    )
    assert res_mixed_long.returncode == 0, res_mixed_long.stderr
    assert res_mixed_long.stdout.splitlines() == ["6000 5000 EOF"]

    # 5. Lazy fallback NOT evaluated when lines (including blank line) are present,
    #    plus CRLF stripping, bare CR preservation, no-trailing-newline EOF, and >8192-byte line.
    src_edges = (
        "function fallback() -> String:\n"
        '    print "SHOULD_NOT_RUN"\n'
        '    return "unused"\n'
        "define a as read line or else fallback()\n"
        "define b as read line or else fallback()\n"
        "define crlf as read line or else nothing\n"
        "define c as read line or else nothing\n"
        "define d as read line or else nothing\n"
        "define eof_after_nonl as read line or else nothing\n"
        'print "[" + a + "]", "[" + b + "]"\n'
        'print sha256 of (crlf or else "")\n'
        'print sha256 of (c or else "")\n'
        "print d is not nothing, length of string (d or else \"\"), eof_after_nonl is nothing\n"
    )
    ir_edges = _synthesize_verified(src_edges)
    long_line = "X" * 9000
    res_edges = _assert_matches_python_bytes(
        ir_edges,
        target,
        tmp_path,
        label="line_edges",
        stdin_text=f"first\n\nhello\r\nab\rcd\n{long_line}",
    )
    assert res_edges.returncode == 0, res_edges.stderr
    assert res_edges.stdout.splitlines() == [
        "[first] []",
        hashlib.sha256(b"hello").hexdigest(),
        hashlib.sha256(b"ab\rcd").hexdigest(),
        "true 9000 true",
    ]

    # 6. MEME_QUIET_PROMPTS suppresses prompt on ReadLineOptExpr
    prompt_ir = verify_program(
        ProgramIR(
            statements=[
                VarDeclStmt(
                    name="ln",
                    var_type="String",
                    value=ReadLineOptExpr(
                        prompt="Enter: ",
                        default_val=LiteralExpr(value="dflt", data_type="String"),
                    ),
                ),
                PrintStmt(expressions=[LiteralExpr(value="done", data_type="String")]),
            ]
        )
    )
    loud = _assert_matches_python_bytes(
        prompt_ir, target, tmp_path, label="prompt_loud", stdin_text="", quiet_prompts=False
    )
    quiet = _assert_matches_python_bytes(
        prompt_ir, target, tmp_path, label="prompt_quiet", stdin_text="", quiet_prompts=True
    )
    assert loud.stdout == "Enter: done\n"
    assert quiet.stdout == "done\n"

    # 7. User variable shadowing safety (_o, _meme_o_1, stdin, stdout, stderr, etc.)
    src_shadow = (
        'define _o as "user_o"\n'
        'define _meme_o_1 as "user_meme_o_1"\n'
        'define sys as "user_sys"\n'
        'define any as "user_any"\n'
        'define stdin as "user_stdin"\n'
        'define stdout as "user_stdout"\n'
        'define stderr as "user_stderr"\n'
        'define r as run command ["printf", "ok"]\n'
        'define ln as read line or else _o + ":" + _meme_o_1\n'
        "print sys, any, stdin, stdout, stderr, ln\n"
        "if r is not nothing:\n"
        "    print (value of r).stdout\n"
    )
    ir_shadow = _synthesize_verified(src_shadow)
    res_shadow = _assert_matches_python_bytes(
        ir_shadow, target, tmp_path, label="shadow", stdin_text=""
    )
    assert res_shadow.returncode == 0, res_shadow.stderr
    assert res_shadow.stdout.splitlines() == [
        "user_sys user_any user_stdin user_stdout user_stderr user_o:user_meme_o_1",
        "ok",
    ]


@pytest.mark.parametrize("target", ALL_TARGETS)
def test_wave_s1_standalone_process_result_without_run_command(
    target: TargetLang, tmp_path: Path
) -> None:
    src = (
        "record Job:\n"
        "    label: String\n"
        "    result: ProcessResult\n"
        "    opt_res: Optional<ProcessResult>\n"
        'define r as ProcessResult(exit_code=0, stdout="ok", stderr="")\n'
        'define r2 as ProcessResult(exit_code=0, stdout="ok", stderr="")\n'
        'define r3 as ProcessResult(exit_code=2, stdout="no", stderr="err")\n'
        "define list rs as [r, r3]\n"
        'define j as Job(label="solo", result=r, opt_res=optional r3)\n'
        'write r3 as json to file "pr.json"\n'
        'define pr_back_opt as read json record ProcessResult from file "pr.json" or else nothing\n'
        "define pr_back: ProcessResult as value of pr_back_opt or else r\n"
        'write rs as json to file "prs.json"\n'
        'define prs_back_opt as read json records ProcessResult from file "prs.json" or else nothing\n'
        "define empty_prs as empty List<ProcessResult>\n"
        "define prs_back: List<ProcessResult> as value of prs_back_opt or else empty_prs\n"
        "print r.exit_code, r.stdout, length of rs, r == r2, r == r3\n"
        "print r\n"
        "print j.label, j.result.stdout\n"
        "if j.opt_res is not nothing:\n"
        "    print (value of j.opt_res).exit_code, (value of j.opt_res).stderr\n"
        "print pr_back == r3, pr_back\n"
        "print length of prs_back, prs_back == rs\n"
    )
    ir = _synthesize_verified(src)
    res = _assert_matches_python_bytes(ir, target, tmp_path, label="standalone_pr")
    assert res.returncode == 0, res.stderr
    assert res.stdout.splitlines() == [
        "0 ok 2 true false",
        "ProcessResult(exit_code=0, stdout=ok, stderr=)",
        "solo ok",
        "2 err",
        "true ProcessResult(exit_code=2, stdout=no, stderr=err)",
        "2 true",
    ]


@pytest.mark.parametrize("target", ALL_TARGETS)
def test_wave_s1_failure_exit_code_1_parity(
    target: TargetLang, tmp_path: Path
) -> None:
    _require_target(target)

    # 1. Batched source-level fatal probes via `argument 1` dispatch in one compiled binary per target
    src_dir = tmp_path / "src_only_dir"
    (src_dir / "only_in_src").mkdir(parents=True, exist_ok=True)
    fatal_dispatcher_src = (
        "define mode: String as argument 1\n"
        'if mode == "cd_missing":\n'
        '    change directory "/nonexistent/dir_s1"\n'
        'if mode == "cd_blank":\n'
        '    change directory "   "\n'
        'if mode == "cd_src":\n'
        '    change directory "only_in_src"\n'
        'if mode == "env_eq":\n'
        '    set environment variable "BAD=KEY" to "val"\n'
        'if mode == "env_empty":\n'
        '    set environment variable "" to "val"\n'
    )
    fatal_ir = _synthesize_verified(fatal_dispatcher_src)
    t_dir = tmp_path / f"{target}_fatal_work"
    t_dir.mkdir(parents=True, exist_ok=True)
    run_cmd = _compile_target_run_cmd(fatal_ir, target, tmp_path / f"{target}_fatal_build")
    run_env = {**os.environ, "MEME_SOURCE_DIR": str(src_dir.resolve())}

    fatal_cases = [
        ("cd_missing", "Error changing directory: /nonexistent/dir_s1\n"),
        ("cd_blank", "Error changing directory:    \n"),
        ("cd_src", "Error changing directory: only_in_src\n"),
        ("env_eq", "Error setting environment variable: BAD=KEY\n"),
        ("env_empty", "Error setting environment variable: \n"),
    ]

    if target != "python" and any(("fatal", c) not in _DISPATCH_PY_CACHE for c, _ in fatal_cases):
        py_cmd = _compile_target_run_cmd(fatal_ir, "python", tmp_path / "ref_py_fatal_build")
        py_dir = tmp_path / "ref_py_fatal_work"
        py_dir.mkdir(parents=True, exist_ok=True)
        for case, _ in fatal_cases:
            py_proc = subprocess.run(
                [*py_cmd, case], cwd=py_dir, env=run_env, input="", capture_output=True, timeout=15.0
            )
            _DISPATCH_PY_CACHE[("fatal", case)] = (py_proc.returncode, py_proc.stdout, py_proc.stderr)

    for case, expected_out in fatal_cases:
        proc = subprocess.run(
            [*run_cmd, case], cwd=t_dir, env=run_env, input="", capture_output=True, timeout=15.0
        )
        assert proc.returncode == 1
        assert proc.stdout == expected_out.encode("utf-8")
        assert proc.stderr == b""
        if target == "python":
            _DISPATCH_PY_CACHE[("fatal", case)] = (proc.returncode, proc.stdout, proc.stderr)
        else:
            py_rc, py_out, py_err = _DISPATCH_PY_CACHE[("fatal", case)]
            assert proc.returncode == py_rc
            assert proc.stdout == py_out
            assert proc.stderr == py_err

    # 2. Direct IR interior NUL safety batched in one binary across targets supporting NUL in String literals
    if target != "c":
        def _eq_arg(val: str) -> BinaryOpExpr:
            return BinaryOpExpr(
                left=ArgAtExpr(index=LiteralExpr(value=1, data_type="Int")),
                op="==",
                right=LiteralExpr(value=val, data_type="String"),
            )

        nul_ir = verify_program(
            ProgramIR(
                statements=[
                    IfStmt(
                        condition=_eq_arg("cd_nul"),
                        then_body=[ChangeDirStmt(path=LiteralExpr(value="/tmp\x00bad", data_type="String"))],
                    ),
                    IfStmt(
                        condition=_eq_arg("env_nul_key"),
                        then_body=[
                            SetEnvVarStmt(
                                var_name=LiteralExpr(value="BAD\x00KEY", data_type="String"),
                                value=LiteralExpr(value="val", data_type="String"),
                            )
                        ],
                    ),
                    IfStmt(
                        condition=_eq_arg("env_nul_val"),
                        then_body=[
                            SetEnvVarStmt(
                                var_name=LiteralExpr(value="GOOD_KEY", data_type="String"),
                                value=LiteralExpr(value="bad\x00val", data_type="String"),
                            )
                        ],
                    ),
                    IfStmt(
                        condition=_eq_arg("cmd_nul"),
                        then_body=[
                            VarDeclStmt(
                                name="r_nul",
                                var_type="Optional<ProcessResult>",
                                value=RunCommandExpr(
                                    argv=ListLiteralExpr(
                                        elements=[
                                            LiteralExpr(value="echo", data_type="String"),
                                            LiteralExpr(value="a\x00b", data_type="String"),
                                        ],
                                        element_type="String",
                                    )
                                ),
                            ),
                            VarDeclStmt(
                                name="i_nul",
                                var_type="Optional<Int>",
                                value=RunInteractiveExpr(
                                    argv=ListLiteralExpr(
                                        elements=[
                                            LiteralExpr(value="echo", data_type="String"),
                                            LiteralExpr(value="a\x00b", data_type="String"),
                                        ],
                                        element_type="String",
                                    )
                                ),
                            ),
                            VarDeclStmt(
                                name="cd_nul",
                                var_type="Bool",
                                value=TryChangeDirExpr(
                                    path=LiteralExpr(value="/tmp\x00bad", data_type="String")
                                ),
                            ),
                            PrintStmt(
                                expressions=[
                                    OptionalIsNothingExpr(target=VarRefExpr(name="r_nul")),
                                    OptionalIsNothingExpr(target=VarRefExpr(name="i_nul")),
                                    VarRefExpr(name="cd_nul"),
                                ]
                            ),
                        ],
                    ),
                ]
            )
        )
        nul_cmd = _compile_target_run_cmd(nul_ir, target, tmp_path / f"{target}_nul_build")
        nul_cases = [
            ("cd_nul", 1, b"Error changing directory:"),
            ("env_nul_key", 1, b"Error setting environment variable:"),
            ("env_nul_val", 1, b"Error setting environment variable:"),
            ("cmd_nul", 0, b"true true false\n"),
        ]

        if target != "python" and any(("nul", c) not in _DISPATCH_PY_CACHE for c, _, _ in nul_cases):
            py_nul_cmd = _compile_target_run_cmd(nul_ir, "python", tmp_path / "ref_py_nul_build")
            for case, _, _ in nul_cases:
                py_proc = subprocess.run(
                    [*py_nul_cmd, case], cwd=t_dir, input="", capture_output=True, timeout=15.0
                )
                _DISPATCH_PY_CACHE[("nul", case)] = (py_proc.returncode, py_proc.stdout, py_proc.stderr)

        for case, exp_rc, exp_prefix in nul_cases:
            proc = subprocess.run(
                [*nul_cmd, case], cwd=t_dir, input="", capture_output=True, timeout=15.0
            )
            assert proc.returncode == exp_rc
            assert proc.stdout.startswith(exp_prefix)
            assert proc.stderr == b""
            if target == "python":
                _DISPATCH_PY_CACHE[("nul", case)] = (proc.returncode, proc.stdout, proc.stderr)
            else:
                py_rc, py_out, py_err = _DISPATCH_PY_CACHE[("nul", case)]
                assert proc.returncode == py_rc
                assert proc.stdout == py_out
                assert proc.stderr == py_err


@pytest.mark.parametrize("target", ALL_TARGETS)
def test_wave_s1_non_wave_program_still_compiles_cleanly(
    target: TargetLang, tmp_path: Path
) -> None:
    """Ensure conditional Wave S1 imports/helpers do not break plain programs (e.g. Go unused imports)."""
    src = 'define x as 1 + 2\nprint "plain", x\n'
    ir = _synthesize_verified(src)
    res = _assert_matches_python_bytes(ir, target, tmp_path, label="plain")
    assert res.returncode == 0, res.stderr
    assert res.stdout == "plain 3\n"


@pytest.mark.parametrize("target", ALL_TARGETS)
def test_wave_s1_single_construct_isolation_parity(
    target: TargetLang, tmp_path: Path
) -> None:
    """Each Wave S1 construct in isolation compiles cleanly (no unused Go imports) and matches Python."""
    _require_target(target)
    isolated_programs = [
        ("only_run_cmd", 'define r as run command ["printf", "ok"]\nprint r is not nothing\n', ""),
        ("only_run_int", 'define rc as run interactive ["true"]\nprint rc or else -1\n', ""),
        ("only_try_cd", 'define ok as try change directory "."\nprint ok\n', ""),
        ("only_cd", 'change directory "."\nprint "ok"\n', ""),
        ("only_setenv", 'set environment variable "MEME_ISO_VAR" to "1"\nprint "ok"\n', ""),
        ("only_read_opt", "define l as read line or else nothing\nprint l is nothing\n", ""),
        ("only_read_fb", 'define l as read line or else "fb"\nprint l\n', ""),
    ]
    for label, src, stdin_txt in isolated_programs:
        ir = _synthesize_verified(src)
        res = _assert_matches_python_bytes(
            ir, target, tmp_path, label=label, stdin_text=stdin_txt
        )
        assert res.returncode == 0, f"{label} on {target} failed: {res.stderr}"

    # Standalone current directory verified per isolated target dir
    cur_ir = _synthesize_verified("define d as current directory\nprint length of string d > 0\n")
    cur_res = _assert_matches_python_bytes(cur_ir, target, tmp_path, label="only_cwd")
    assert cur_res.returncode == 0, cur_res.stderr
    assert cur_res.stdout == "true\n"

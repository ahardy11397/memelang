"""Tests for Wave S1 deterministic heuristic parsing, canonical emission, LLM prompt, and GBNF."""

from __future__ import annotations

import json
import re

import pytest

from memelang.analyzer.verifier import verify_synthesis
from memelang.ir.canonical import to_canonical_meme
from memelang.ir.schema import (
    AssignStmt,
    BinaryOpExpr,
    ChangeDirStmt,
    CurrentDirExpr,
    EnvVarExpr,
    IfStmt,
    ListLiteralExpr,
    LiteralExpr,
    MapGetExpr,
    MapSetStmt,
    OptionalIsNothingExpr,
    OptionalNoneExpr,
    OptionalUnwrapExpr,
    OptionalUnwrapOrDefaultExpr,
    ProgramIR,
    ReadInputExpr,
    ReadLineOptExpr,
    RecordFieldExpr,
    RecordLiteralExpr,
    RunCommandExpr,
    RunInteractiveExpr,
    SetEnvVarStmt,
    StringSliceExpr,
    SynthesisResult,
    TryChangeDirExpr,
    VarDeclStmt,
    VarRefExpr,
    WhileStmt,
)
from memelang.llm.base import LLMProviderError, ParseError, SYSTEM_PROMPT
from memelang.llm.heuristic import HeuristicProvider
from memelang.llm.llama_cpp import MEMELANG_FUNC_GBNF, MEMELANG_GBNF, build_llama_grammar


def _parse_program(src: str) -> ProgramIR:
    syn = HeuristicProvider().synthesize(src)
    outcome = verify_synthesis(syn)
    assert outcome.is_unambiguous and outcome.program is not None
    return outcome.program


def test_parse_run_command_and_run_interactive():
    src = (
        'define list args as ["printf", "hi"]\n'
        'define r1 as run command ["printf", "hi"]\n'
        "define r2 as run command args\n"
        'define i1 as run interactive ["sh", "-c", "true"]\n'
        "define i2 as run interactive args\n"
    )
    prog = _parse_program(src)
    assert isinstance(prog.statements[1], VarDeclStmt)
    assert prog.statements[1].var_type == "Optional<ProcessResult>"
    assert isinstance(prog.statements[1].value, RunCommandExpr)
    assert isinstance(prog.statements[1].value.argv, ListLiteralExpr)

    assert isinstance(prog.statements[2], VarDeclStmt)
    assert isinstance(prog.statements[2].value, RunCommandExpr)
    assert prog.statements[2].value.argv == VarRefExpr(name="args")

    assert isinstance(prog.statements[3], VarDeclStmt)
    assert prog.statements[3].var_type == "Optional<Int>"
    assert isinstance(prog.statements[3].value, RunInteractiveExpr)

    assert isinstance(prog.statements[4], VarDeclStmt)
    assert isinstance(prog.statements[4].value, RunInteractiveExpr)
    assert prog.statements[4].value.argv == VarRefExpr(name="args")


def test_precedence_and_boundary_disambiguation():
    src = (
        'define a as "hi"\n'
        'define b as "!"\n'
        'define base as "/tmp"\n'
        'define res as run command ["echo", a + b] or else ProcessResult(exit_code=1, stdout="", stderr="")\n'
        'define rc as run interactive ["sh", "-c", "true"] or else -1\n'
        'if try change directory base + "/sub":\n'
        "    print res.stdout, rc\n"
    )
    prog = _parse_program(src)

    res_decl = prog.statements[3]
    assert isinstance(res_decl, VarDeclStmt)
    assert res_decl.var_type == "ProcessResult"
    assert isinstance(res_decl.value, OptionalUnwrapOrDefaultExpr)
    assert isinstance(res_decl.value.target, RunCommandExpr)
    assert isinstance(res_decl.value.target.argv, ListLiteralExpr)
    assert res_decl.value.target.argv.elements[1] == BinaryOpExpr(
        op="+", left=VarRefExpr(name="a"), right=VarRefExpr(name="b")
    )
    assert isinstance(res_decl.value.default_val, RecordLiteralExpr)
    assert res_decl.value.default_val.record_name == "ProcessResult"

    rc_decl = prog.statements[4]
    assert isinstance(rc_decl, VarDeclStmt)
    assert rc_decl.var_type == "Int"
    assert isinstance(rc_decl.value, OptionalUnwrapOrDefaultExpr)
    assert isinstance(rc_decl.value.target, RunInteractiveExpr)
    assert rc_decl.value.default_val == LiteralExpr(value=-1, data_type="Int")

    if_stmt = prog.statements[5]
    assert isinstance(if_stmt, IfStmt)
    assert isinstance(if_stmt.condition, TryChangeDirExpr)
    assert if_stmt.condition.path == BinaryOpExpr(
        op="+", left=VarRefExpr(name="base"), right=LiteralExpr(value="/sub", data_type="String")
    )


def test_prefix_ops_stop_before_comparisons_and_logical_ops():
    src = (
        'define base as "/tmp"\n'
        "define ok as true\n"
        'if try change directory base + "/sub" and ok:\n'
        "    print 1\n"
        'if try change directory "/tmp" == false:\n'
        "    print 2\n"
        'if run command ["echo", base + "/sub"] is nothing:\n'
        "    print 3\n"
        'if run interactive ["true"] or else -1 == 0:\n'
        "    print 4\n"
    )
    prog = _parse_program(src)

    s_and = prog.statements[2]
    assert isinstance(s_and, IfStmt)
    assert isinstance(s_and.condition, BinaryOpExpr)
    assert s_and.condition.op == "and"
    assert isinstance(s_and.condition.left, TryChangeDirExpr)
    assert s_and.condition.left.path == BinaryOpExpr(
        op="+", left=VarRefExpr(name="base"), right=LiteralExpr(value="/sub", data_type="String")
    )
    assert s_and.condition.right == VarRefExpr(name="ok")

    s_eq = prog.statements[3]
    assert isinstance(s_eq, IfStmt)
    assert isinstance(s_eq.condition, BinaryOpExpr)
    assert s_eq.condition.op == "=="
    assert isinstance(s_eq.condition.left, TryChangeDirExpr)
    assert s_eq.condition.right == LiteralExpr(value=False, data_type="Bool")

    s_cmd = prog.statements[4]
    assert isinstance(s_cmd, IfStmt)
    assert isinstance(s_cmd.condition, OptionalIsNothingExpr)
    assert isinstance(s_cmd.condition.target, RunCommandExpr)
    assert isinstance(s_cmd.condition.target.argv, ListLiteralExpr)
    assert s_cmd.condition.target.argv.elements[1] == BinaryOpExpr(
        op="+", left=VarRefExpr(name="base"), right=LiteralExpr(value="/sub", data_type="String")
    )

    s_int = prog.statements[5]
    assert isinstance(s_int, IfStmt)
    assert isinstance(s_int.condition, BinaryOpExpr)
    assert s_int.condition.op == "=="
    assert isinstance(s_int.condition.left, OptionalUnwrapOrDefaultExpr)
    assert isinstance(s_int.condition.left.target, RunInteractiveExpr)
    assert s_int.condition.left.default_val == LiteralExpr(value=-1, data_type="Int")
    assert s_int.condition.right == LiteralExpr(value=0, data_type="Int")

    # Also confirm direct unparenthesized binary expression on run command operand stays inside argv
    syn_raw = HeuristicProvider().synthesize(
        'define list a as ["echo"]\ndefine list b as ["hi"]\nif run command a + b is nothing:\n    print 1'
    )
    raw_if = syn_raw.items[2]
    assert isinstance(raw_if, IfStmt)
    assert isinstance(raw_if.condition, OptionalIsNothingExpr)
    assert isinstance(raw_if.condition.target, RunCommandExpr)
    assert raw_if.condition.target.argv == BinaryOpExpr(
        op="+", left=VarRefExpr(name="a"), right=VarRefExpr(name="b")
    )


def test_parse_current_dir_change_dir_and_try_change_dir_contexts():
    src = (
        "define cwd as current directory\n"
        'define dir as "/tmp"\n'
        'change directory "/tmp"\n'
        'change directory dir + "/sub"\n'
        'define ok as try change directory "/tmp"\n'
        'if try change directory "/tmp":\n'
        "    print cwd\n"
        'while try change directory "/tmp":\n'
        "    break\n"
    )
    prog = _parse_program(src)
    assert isinstance(prog.statements[0], VarDeclStmt)
    assert prog.statements[0].var_type == "String"
    assert isinstance(prog.statements[0].value, CurrentDirExpr)

    assert isinstance(prog.statements[2], ChangeDirStmt)
    assert prog.statements[2].path == LiteralExpr(value="/tmp", data_type="String")

    assert isinstance(prog.statements[3], ChangeDirStmt)
    assert prog.statements[3].path == BinaryOpExpr(
        op="+", left=VarRefExpr(name="dir"), right=LiteralExpr(value="/sub", data_type="String")
    )

    assert isinstance(prog.statements[4], VarDeclStmt)
    assert prog.statements[4].var_type == "Bool"
    assert isinstance(prog.statements[4].value, TryChangeDirExpr)

    assert isinstance(prog.statements[5], IfStmt)
    assert isinstance(prog.statements[5].condition, TryChangeDirExpr)

    assert isinstance(prog.statements[6], WhileStmt)
    assert isinstance(prog.statements[6].condition, TryChangeDirExpr)


def test_parse_set_env_var_and_no_collision_with_generic_set():
    src = (
        'define env as "initial"\n'
        'define user_map: Map<String, String> as {"to": "old"}\n'
        'define key_src as "MY_KEY"\n'
        'set environment variable "FOO" to "bar"\n'
        'set environment var "FOO" to "bar"\n'
        'set environment variable "A to B" to "C to D"\n'
        'set environment variable user_map["to"] to "v1"\n'
        'set environment variable slice key_src from 0 to 2 to "v2"\n'
        'set env to "x"\n'
        'set user_map["to"] to "to_val"\n'
    )
    prog = _parse_program(src)

    s_var = prog.statements[3]
    assert isinstance(s_var, SetEnvVarStmt)
    assert s_var.var_name == LiteralExpr(value="FOO", data_type="String")
    assert s_var.value == LiteralExpr(value="bar", data_type="String")

    s_short = prog.statements[4]
    assert isinstance(s_short, SetEnvVarStmt)
    assert s_short.var_name == LiteralExpr(value="FOO", data_type="String")
    assert s_short.value == LiteralExpr(value="bar", data_type="String")

    s_quoted_to = prog.statements[5]
    assert isinstance(s_quoted_to, SetEnvVarStmt)
    assert s_quoted_to.var_name == LiteralExpr(value="A to B", data_type="String")
    assert s_quoted_to.value == LiteralExpr(value="C to D", data_type="String")

    s_bracket_to = prog.statements[6]
    assert isinstance(s_bracket_to, SetEnvVarStmt)
    assert isinstance(s_bracket_to.var_name, MapGetExpr)
    assert s_bracket_to.value == LiteralExpr(value="v1", data_type="String")

    s_slice_to = prog.statements[7]
    assert isinstance(s_slice_to, SetEnvVarStmt)
    assert isinstance(s_slice_to.var_name, StringSliceExpr)
    assert s_slice_to.value == LiteralExpr(value="v2", data_type="String")

    s_assign = prog.statements[8]
    assert isinstance(s_assign, AssignStmt)
    assert s_assign.name == "env"
    assert s_assign.value == LiteralExpr(value="x", data_type="String")

    s_map_set = prog.statements[9]
    assert isinstance(s_map_set, MapSetStmt)
    assert s_map_set.target == "user_map"
    assert s_map_set.key == LiteralExpr(value="to", data_type="String")
    assert s_map_set.value == LiteralExpr(value="to_val", data_type="String")


def test_parse_set_env_var_dot_slice_regression():
    src = (
        "record EnvCfg:\n"
        "    slice: String\n"
        "    to: String\n"
        'define cfg: EnvCfg as EnvCfg(slice="MY_KEY", to="OTHER_KEY")\n'
        'set environment variable cfg.slice to "val"\n'
        'set environment variable cfg . slice to "val_ws"\n'
        'set environment variable slice cfg.slice from 0 to 2 to "val_slice"\n'
        'set environment variable cfg.to to "val_to"\n'
    )
    prog = _parse_program(src)

    s_dot = prog.statements[2]
    assert isinstance(s_dot, SetEnvVarStmt)
    assert s_dot.var_name == RecordFieldExpr(
        target=VarRefExpr(name="cfg"), field_name="slice"
    )
    assert s_dot.value == LiteralExpr(value="val", data_type="String")

    s_ws = prog.statements[3]
    assert isinstance(s_ws, SetEnvVarStmt)
    assert s_ws.var_name == RecordFieldExpr(
        target=VarRefExpr(name="cfg"), field_name="slice"
    )
    assert s_ws.value == LiteralExpr(value="val_ws", data_type="String")

    s_sliced = prog.statements[4]
    assert isinstance(s_sliced, SetEnvVarStmt)
    assert s_sliced.var_name == StringSliceExpr(
        target=RecordFieldExpr(target=VarRefExpr(name="cfg"), field_name="slice"),
        start=LiteralExpr(value=0, data_type="Int"),
        end=LiteralExpr(value=2, data_type="Int"),
    )
    assert s_sliced.value == LiteralExpr(value="val_slice", data_type="String")

    s_dot_to = prog.statements[5]
    assert isinstance(s_dot_to, SetEnvVarStmt)
    assert s_dot_to.var_name == RecordFieldExpr(
        target=VarRefExpr(name="cfg"), field_name="to"
    )
    assert s_dot_to.value == LiteralExpr(value="val_to", data_type="String")


def test_parse_read_line_opt_and_plain_read_line_regression():
    src = (
        "define l_opt as read line or else nothing\n"
        'define l_fb as read line or else "fallback"\n'
        'define l_chain as read line or else environment variable "X" or else "d"\n'
        "define l_plain as read line\n"
        "define s_plain as read String\n"
        'if read line or else nothing is nothing:\n'
        '    print "eof"\n'
        'if read line or else "x" == "x":\n'
        '    print "matched"\n'
    )
    prog = _parse_program(src)

    d_opt = prog.statements[0]
    assert isinstance(d_opt, VarDeclStmt)
    assert d_opt.var_type == "Optional<String>"
    assert d_opt.value == ReadLineOptExpr(prompt="", default_val=OptionalNoneExpr())

    d_fb = prog.statements[1]
    assert isinstance(d_fb, VarDeclStmt)
    assert d_fb.var_type == "String"
    assert d_fb.value == ReadLineOptExpr(
        prompt="", default_val=LiteralExpr(value="fallback", data_type="String")
    )

    d_chain = prog.statements[2]
    assert isinstance(d_chain, VarDeclStmt)
    assert d_chain.var_type == "String"
    assert d_chain.value == ReadLineOptExpr(
        prompt="",
        default_val=EnvVarExpr(
            var_name=LiteralExpr(value="X", data_type="String"),
            default_val=LiteralExpr(value="d", data_type="String"),
        ),
    )

    d_plain = prog.statements[3]
    assert isinstance(d_plain, VarDeclStmt)
    assert d_plain.var_type == "String"
    assert d_plain.value == ReadInputExpr(prompt="", target_type="String")

    d_str = prog.statements[4]
    assert isinstance(d_str, VarDeclStmt)
    assert d_str.var_type == "String"
    assert d_str.value == ReadInputExpr(prompt="", target_type="String")

    if_eof = prog.statements[5]
    assert isinstance(if_eof, IfStmt)
    assert isinstance(if_eof.condition, OptionalIsNothingExpr)
    assert if_eof.condition.target == ReadLineOptExpr(prompt="", default_val=OptionalNoneExpr())

    if_eq = prog.statements[6]
    assert isinstance(if_eq, IfStmt)
    assert isinstance(if_eq.condition, BinaryOpExpr)
    assert if_eq.condition.op == "=="
    assert if_eq.condition.left == ReadLineOptExpr(
        prompt="", default_val=LiteralExpr(value="x", data_type="String")
    )


def test_builtin_process_result_record_in_heuristic_parser():
    src = (
        'define pr: ProcessResult as ProcessResult(exit_code=0, stdout="ok", stderr="")\n'
        'define list prs as [pr]\n'
        'define res_opt as run command ["echo", "hi"]\n'
        'define list cmd_opts as [run command ["true"]]\n'
        "if res_opt is not nothing:\n"
        "    print (value of res_opt).stdout, pr.exit_code, length of prs, length of cmd_opts\n"
    )
    prog = _parse_program(src)
    assert isinstance(prog.statements[0], VarDeclStmt)
    assert prog.statements[0].var_type == "ProcessResult"
    assert isinstance(prog.statements[1], VarDeclStmt)
    assert prog.statements[1].var_type == "List<ProcessResult>"
    assert isinstance(prog.statements[3], VarDeclStmt)
    assert prog.statements[3].var_type == "List<Optional<ProcessResult>>"
    assert isinstance(prog.statements[4], IfStmt)
    print_stmt = prog.statements[4].then_body[0]
    assert isinstance(print_stmt.expressions[0], RecordFieldExpr)
    assert isinstance(print_stmt.expressions[0].target, OptionalUnwrapExpr)


def test_keyword_variable_shadowing_and_malformed_set_env_var():
    src = (
        'define current as "c"\n'
        "define run as 1\n"
        "define try as true\n"
        "if try:\n"
        "    print current, run\n"
    )
    prog = _parse_program(src)
    assert isinstance(prog.statements[3], IfStmt)
    assert prog.statements[3].condition == VarRefExpr(name="try")

    with pytest.raises(ParseError, match="Expected 'to'"):
        HeuristicProvider().synthesize('set environment variable "FOO"')

    with pytest.raises(ParseError, match="Expected 'to'"):
        HeuristicProvider().synthesize('set environment variable "FOO" to')

    with pytest.raises(ParseError, match="Expected 'to'"):
        HeuristicProvider().synthesize('set environment variable to "bar"')


@pytest.mark.parametrize(
    "src",
    [
        'define r as run command ["printf", "hi"]',
        'define list args as ["printf", "hi"]\ndefine r as run command args',
        (
            'define a as "x"\n'
            'define b as "y"\n'
            'define res as run command ["echo", a + b] or else ProcessResult(exit_code=1, stdout="", stderr="")'
        ),
        'define rc as run interactive ["sh", "-c", "true"] or else -1',
        'define cwd as current directory',
        'define dir as "/tmp"\nchange directory "/tmp"\nchange directory dir + "/sub"',
        'define base as "/tmp"\nif try change directory base + "/sub":\n    print "ok"',
        'define ok as try change directory "/tmp"',
        'while try change directory "/tmp":\n    break',
        'set environment variable "FOO" to "bar"',
        'set environment var "FOO" to "bar"',
        'define l_opt as read line or else nothing',
        'define l_fb as read line or else "fallback"',
        'define l_chain as read line or else environment variable "X" or else "d"',
        'define l_concat as (read line or else "a") + "b"',
        'define n as (run interactive ["true"] or else -1) + 5',
        "define l_plain as read line",
    ],
)
def test_canonical_roundtrip_all_wave_s1_constructs(src: str):
    prog1 = _parse_program(src)
    canonical = to_canonical_meme(prog1)

    if "set environment var " in src:
        assert 'set environment variable "FOO" to "bar"' in canonical
        assert "set environment var " not in canonical

    prog2 = _parse_program(canonical)
    assert prog2 == prog1
    assert to_canonical_meme(prog2) == canonical


def test_read_line_opt_default_none_canonical_roundtrip():
    prog = ProgramIR(
        statements=[
            VarDeclStmt(
                name="line",
                var_type="Optional<String>",
                value=ReadLineOptExpr(prompt="", default_val=None),
                source_line=1,
            )
        ]
    )
    canonical = to_canonical_meme(prog)
    assert canonical == "define line: Optional<String> as read line or else nothing"
    reparsed = _parse_program(canonical)
    assert reparsed.statements[0].value == ReadLineOptExpr(
        prompt="", default_val=OptionalNoneExpr()
    )


def test_gbnf_grammar_and_prompt_include_all_wave_s1_constructs():
    discriminators = (
        "run_command",
        "run_interactive",
        "current_dir",
        "try_change_dir",
        "read_line_opt",
        "change_dir",
        "set_env_var",
    )
    for tok in discriminators:
        assert f'\\"{tok}\\"' in MEMELANG_GBNF, f"Missing {tok} in MEMELANG_GBNF"
        assert f'\\"{tok}\\"' in MEMELANG_FUNC_GBNF, f"Missing {tok} in MEMELANG_FUNC_GBNF"
        assert tok in SYSTEM_PROMPT, f"Missing {tok} in SYSTEM_PROMPT"

    assert "ProcessResult" in SYSTEM_PROMPT
    for phrase in (
        "run command",
        "run interactive",
        "current directory",
        "try change directory",
        "read line or else",
        "change directory",
        "set environment variable",
    ):
        assert phrase in SYSTEM_PROMPT, f"Missing phrase {phrase!r} in SYSTEM_PROMPT"

    # Verify structural integrity of GBNF rule definitions and non-terminal references
    rule_defs: dict[str, str] = {}
    for line in MEMELANG_GBNF.splitlines():
        if "::=" in line:
            lhs, rhs = line.split("::=", 1)
            rule_defs[lhs.strip()] = rhs.strip()

    expected_rules = {
        "run-command-expr",
        "run-interactive-expr",
        "current-dir-expr",
        "try-change-dir-expr",
        "read-line-opt-expr",
        "change-dir-stmt",
        "set-env-var-stmt",
    }
    assert expected_rules.issubset(rule_defs.keys())
    for expr_rule in (
        "run-command-expr",
        "run-interactive-expr",
        "current-dir-expr",
        "try-change-dir-expr",
        "read-line-opt-expr",
    ):
        assert expr_rule in rule_defs["ir-expr"]
    assert "try-change-dir-expr" in rule_defs["bool-expr"]
    assert "change-dir-stmt" in rule_defs["body-stmt"]
    assert "set-env-var-stmt" in rule_defs["body-stmt"]

    # Check that all hyphenated non-terminals referenced outside quotes/charclasses are defined
    for lhs, rhs in rule_defs.items():
        cleaned = re.sub(r'"(?:\\.|[^"\\])*"', " ", rhs)
        cleaned = re.sub(r"\[[^\]]*\]", " ", cleaned)
        for ref in re.findall(r"\b[a-z]+(?:-[a-z0-9]+)+\b", cleaned):
            assert ref in rule_defs, f"Undefined GBNF non-terminal {ref!r} referenced in {lhs}"

    # Verify SynthesisResult JSON payloads for all 7 discriminators
    payload = {
        "items": [
            {
                "op": "var_decl",
                "name": "r",
                "var_type": "Optional<ProcessResult>",
                "value": {
                    "expr_type": "run_command",
                    "argv": {
                        "expr_type": "list_literal",
                        "elements": [{"expr_type": "literal", "value": "true", "data_type": "String"}],
                        "element_type": "String",
                    },
                },
            },
            {
                "op": "var_decl",
                "name": "rc",
                "var_type": "Optional<Int>",
                "value": {
                    "expr_type": "run_interactive",
                    "argv": {
                        "expr_type": "list_literal",
                        "elements": [{"expr_type": "literal", "value": "true", "data_type": "String"}],
                        "element_type": "String",
                    },
                },
            },
            {
                "op": "var_decl",
                "name": "cwd",
                "var_type": "String",
                "value": {"expr_type": "current_dir"},
            },
            {
                "op": "var_decl",
                "name": "ok",
                "var_type": "Bool",
                "value": {
                    "expr_type": "try_change_dir",
                    "path": {"expr_type": "literal", "value": "/tmp", "data_type": "String"},
                },
            },
            {
                "op": "var_decl",
                "name": "ln",
                "var_type": "Optional<String>",
                "value": {
                    "expr_type": "read_line_opt",
                    "prompt": "",
                    "default_val": {"expr_type": "optional_none"},
                },
            },
            {
                "op": "change_dir",
                "path": {"expr_type": "literal", "value": "/tmp", "data_type": "String"},
            },
            {
                "op": "set_env_var",
                "var_name": {"expr_type": "literal", "value": "FOO", "data_type": "String"},
                "value": {"expr_type": "literal", "value": "bar", "data_type": "String"},
            },
        ]
    }
    parsed = SynthesisResult.model_validate_json(json.dumps(payload))
    assert len(parsed.items) == 7

    # Also compile LlamaGrammar directly if llama_cpp native shared libraries can load
    try:
        assert build_llama_grammar(func_only=False) is not None
        assert build_llama_grammar(func_only=True) is not None
    except (LLMProviderError, RuntimeError) as exc:
        if "llama-cpp-python" not in str(exc) and "shared library" not in str(exc):
            raise


def test_batch1_heuristic_top_level_to_splitting() -> None:
    from memelang.ir.schema import (
        AppendFileStmt,
        AssignStmt,
        CopyFileStmt,
        ListSetIndexStmt,
        MapSetStmt,
        MoveFileStmt,
        RecordSetFieldStmt,
        RenameFileStmt,
    )

    src = (
        "record Entry:\n"
        "    to: String\n"
        'define rec as Entry(to="init")\n'
        "define m as empty Map<String, String>\n"
        "define xs as [10, 20]\n"
        "define idx as [0]\n"
        'define file_var as ["a"]\n'
        'define s as "abcdef"\n'
        'define x as ""\n'
        'set x to "alpha to beta"\n'
        "set rec.to to slice s from 1 to 4\n"
        'set m["k] to v"] to "val to store"\n'
        "set xs[idx[0]] to 42\n"
        'append "line to file x" to file "a to file b.txt"\n'
        'add "more to file" to file "out to.txt"\n'
        'append "z" to file_var\n'
        'copy file "src to 1.txt" to "dst to 2.txt"\n'
        'move file "src to 1.txt" to "dst to 2.txt"\n'
        'rename file "old to 1.txt" to "new to 2.txt"\n'
    )
    ir = _parse_program(src)
    tail = ir.statements[-10:]
    assert isinstance(tail[0], AssignStmt)
    assert tail[0].name == "x"
    assert tail[0].value.value == "alpha to beta"  # type: ignore[attr-defined]

    assert isinstance(tail[1], RecordSetFieldStmt)
    assert tail[1].target == "rec"
    assert tail[1].field_name == "to"

    assert isinstance(tail[2], MapSetStmt)
    assert tail[2].key.value == "k] to v"  # type: ignore[attr-defined]
    assert tail[2].value.value == "val to store"  # type: ignore[attr-defined]

    assert isinstance(tail[3], ListSetIndexStmt)
    assert tail[3].target == "xs"
    assert tail[3].value.value == 42  # type: ignore[attr-defined]

    assert isinstance(tail[4], AppendFileStmt)
    assert tail[4].content.value == "line to file x"  # type: ignore[attr-defined]
    assert tail[4].filepath.value == "a to file b.txt"  # type: ignore[attr-defined]

    assert isinstance(tail[5], AppendFileStmt)
    assert tail[5].content.value == "more to file"  # type: ignore[attr-defined]
    assert tail[5].filepath.value == "out to.txt"  # type: ignore[attr-defined]

    assert not isinstance(tail[6], AppendFileStmt)

    assert isinstance(tail[7], CopyFileStmt)
    assert tail[7].src.value == "src to 1.txt"  # type: ignore[attr-defined]
    assert tail[7].dst.value == "dst to 2.txt"  # type: ignore[attr-defined]

    assert isinstance(tail[8], MoveFileStmt)
    assert tail[8].src.value == "src to 1.txt"  # type: ignore[attr-defined]
    assert tail[8].dst.value == "dst to 2.txt"  # type: ignore[attr-defined]

    assert isinstance(tail[9], RenameFileStmt)
    assert tail[9].path.value == "old to 1.txt"  # type: ignore[attr-defined]
    assert tail[9].new_name.value == "new to 2.txt"  # type: ignore[attr-defined]


def test_batch1_gbnf_read_line_opt_prompt_constrained() -> None:
    for grammar in (MEMELANG_GBNF, MEMELANG_FUNC_GBNF):
        rule_line = next(
            line for line in grammar.splitlines() if line.startswith("read-line-opt-expr ::=")
        )
        assert "prompt" in rule_line
        assert "string" not in rule_line
        assert "default_val" in rule_line


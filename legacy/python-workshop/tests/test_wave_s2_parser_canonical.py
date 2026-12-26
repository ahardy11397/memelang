"""Tests for Wave S2 deterministic heuristic parsing, canonical emission, LLM prompt, and GBNF."""

from __future__ import annotations

import json
import re

import pytest

from memelang.analyzer.verifier import StaticVerificationError, verify_synthesis
from memelang.ir.canonical import to_canonical_meme
from memelang.ir.schema import (
    AssignStmt,
    BinaryOpExpr,
    CallExpr,
    EnterRawModeStmt,
    ExitRawModeStmt,
    ExitStmt,
    IfStmt,
    IsDigitExpr,
    IsLetterExpr,
    IsLowerExpr,
    IsTerminalExpr,
    IsUpperExpr,
    LiteralExpr,
    OptionalIsNothingExpr,
    OptionalNoneExpr,
    OptionalUnwrapExpr,
    OptionalUnwrapOrDefaultExpr,
    PrintRawStmt,
    PrintStmt,
    ProgramIR,
    ReadFileStringExpr,
    ReadInputExpr,
    ReadKeyExpr,
    ReadLineOptExpr,
    RecordFieldExpr,
    RecordLiteralExpr,
    SleepMsStmt,
    SynthesisResult,
    TerminalSizeExpr,
    VarDeclStmt,
    VarRefExpr,
)
from memelang.llm.base import LLMProviderError, ParseError, SYSTEM_PROMPT
from memelang.llm.heuristic import HeuristicProvider
from memelang.llm.llama_cpp import MEMELANG_FUNC_GBNF, MEMELANG_GBNF, build_llama_grammar


def _parse_program(src: str) -> ProgramIR:
    syn = HeuristicProvider().synthesize(src)
    outcome = verify_synthesis(syn)
    assert outcome.is_unambiguous and outcome.program is not None, (
        f"Unexpected verification failure: {outcome}"
    )
    return outcome.program


def test_parse_all_wave_s2_constructs():
    src = (
        "enter raw mode\n"
        "define tty as is terminal\n"
        "define sz as terminal size\n"
        "define k1 as read key\n"
        "define k2 as read key within 50 milliseconds\n"
        'print without newline "hi", tty\n'
        "sleep 25 milliseconds\n"
        "exit raw mode\n"
    )
    prog = _parse_program(src)
    assert len(prog.statements) == 8

    assert isinstance(prog.statements[0], EnterRawModeStmt)

    d_tty = prog.statements[1]
    assert isinstance(d_tty, VarDeclStmt)
    assert d_tty.var_type == "Bool"
    assert isinstance(d_tty.value, IsTerminalExpr)

    d_sz = prog.statements[2]
    assert isinstance(d_sz, VarDeclStmt)
    assert d_sz.var_type == "Optional<TerminalSize>"
    assert isinstance(d_sz.value, TerminalSizeExpr)

    d_k1 = prog.statements[3]
    assert isinstance(d_k1, VarDeclStmt)
    assert d_k1.var_type == "Optional<String>"
    assert d_k1.value == ReadKeyExpr(timeout_ms=None)

    d_k2 = prog.statements[4]
    assert isinstance(d_k2, VarDeclStmt)
    assert d_k2.var_type == "Optional<String>"
    assert d_k2.value == ReadKeyExpr(timeout_ms=LiteralExpr(value=50, data_type="Int"))

    s_pr = prog.statements[5]
    assert isinstance(s_pr, PrintRawStmt)
    assert s_pr.expressions == [
        LiteralExpr(value="hi", data_type="String"),
        VarRefExpr(name="tty"),
    ]

    s_sl = prog.statements[6]
    assert isinstance(s_sl, SleepMsStmt)
    assert s_sl.duration_ms == LiteralExpr(value=25, data_type="Int")

    assert isinstance(prog.statements[7], ExitRawModeStmt)


def test_case_insensitivity_and_builtin_terminal_size():
    src = (
        "ENTER RAW MODE\n"
        "define sz: TerminalSize as TerminalSize(rows=24, cols=80)\n"
        "define ok: Bool as IS TERMINAL\n"
        "define maybe_sz: Optional<TerminalSize> as TERMINAL SIZE\n"
        "define k: Optional<String> as READ KEY WITHIN 100 MILLISECONDS\n"
        'PRINT WITHOUT NEWLINE "a", sz.rows\n'
        "SLEEP 10 MILLISECONDS\n"
        "EXIT RAW MODE\n"
    )
    prog = _parse_program(src)
    assert isinstance(prog.statements[0], EnterRawModeStmt)
    assert isinstance(prog.statements[1], VarDeclStmt)
    assert prog.statements[1].value == RecordLiteralExpr(
        record_name="TerminalSize",
        fields=[
            {"name": "rows", "value": LiteralExpr(value=24, data_type="Int")},
            {"name": "cols", "value": LiteralExpr(value=80, data_type="Int")},
        ],
    )
    assert isinstance(prog.statements[2].value, IsTerminalExpr)
    assert isinstance(prog.statements[3].value, TerminalSizeExpr)
    assert prog.statements[4].value == ReadKeyExpr(
        timeout_ms=LiteralExpr(value=100, data_type="Int")
    )
    assert isinstance(prog.statements[5], PrintRawStmt)
    assert isinstance(prog.statements[5].expressions[1], RecordFieldExpr)
    assert isinstance(prog.statements[6], SleepMsStmt)
    assert isinstance(prog.statements[7], ExitRawModeStmt)


def test_disambiguation_and_precedence():
    src = (
        "define dt: Int as 20\n"
        'define k: String as read key within dt + 10 milliseconds or else ""\n'
        "define ko: Optional<String> as read key or else nothing\n"
        "if is terminal and true:\n"
        '    print without newline "a", dt + 1\n'
        "if read key within dt + 5 milliseconds is nothing:\n"
        '    print "none"\n'
        "define sz: Optional<TerminalSize> as terminal size\n"
        "if sz is not nothing:\n"
        "    print (value of sz).cols\n"
        "exit with code 3\n"
    )
    prog = _parse_program(src)

    d_k = prog.statements[1]
    assert isinstance(d_k, VarDeclStmt)
    assert d_k.var_type == "String"
    assert d_k.value == OptionalUnwrapOrDefaultExpr(
        target=ReadKeyExpr(
            timeout_ms=BinaryOpExpr(
                op="+",
                left=VarRefExpr(name="dt"),
                right=LiteralExpr(value=10, data_type="Int"),
            )
        ),
        default_val=LiteralExpr(value="", data_type="String"),
    )

    d_ko = prog.statements[2]
    assert isinstance(d_ko, VarDeclStmt)
    assert d_ko.var_type == "Optional<String>"
    assert d_ko.value == ReadKeyExpr(timeout_ms=None)

    if_tty = prog.statements[3]
    assert isinstance(if_tty, IfStmt)
    assert if_tty.condition == BinaryOpExpr(
        op="and",
        left=IsTerminalExpr(),
        right=LiteralExpr(value=True, data_type="Bool"),
    )
    pr_raw = if_tty.then_body[0]
    assert isinstance(pr_raw, PrintRawStmt)
    assert pr_raw.expressions == [
        LiteralExpr(value="a", data_type="String"),
        BinaryOpExpr(
            op="+",
            left=VarRefExpr(name="dt"),
            right=LiteralExpr(value=1, data_type="Int"),
        ),
    ]

    if_rk = prog.statements[4]
    assert isinstance(if_rk, IfStmt)
    assert if_rk.condition == OptionalIsNothingExpr(
        target=ReadKeyExpr(
            timeout_ms=BinaryOpExpr(
                op="+",
                left=VarRefExpr(name="dt"),
                right=LiteralExpr(value=5, data_type="Int"),
            )
        ),
        negated=False,
    )

    if_sz = prog.statements[6]
    assert isinstance(if_sz, IfStmt)
    assert isinstance(if_sz.then_body[0], PrintStmt)
    assert isinstance(if_sz.then_body[0].expressions[0], RecordFieldExpr)
    assert isinstance(if_sz.then_body[0].expressions[0].target, OptionalUnwrapExpr)

    ex = prog.statements[7]
    assert isinstance(ex, ExitStmt)
    assert ex.code == LiteralExpr(value=3, data_type="Int")


def test_bare_print_without_newline_and_malformed_forms_fail():
    with pytest.raises(ParseError):
        HeuristicProvider().synthesize("print without newline")

    with pytest.raises(ParseError):
        HeuristicProvider().synthesize("print without newline   ")

    with pytest.raises(ParseError):
        HeuristicProvider().synthesize("sleep milliseconds")

    with pytest.raises(ParseError):
        HeuristicProvider().synthesize("define k: Optional<String> as read key within milliseconds")

    with pytest.raises(ParseError):
        HeuristicProvider().synthesize("define k: Optional<String> as read key within 10")


def test_identifiers_not_reserved_for_raw_enter_sleep_terminal_size():
    src = (
        "function enter(x: Int) -> Int:\n"
        "    return x + 1\n"
        "define raw: String as \"ok\"\n"
        "define sleep: Int as 2\n"
        "define terminal: Bool as false\n"
        "define size: Int as 80\n"
        "set sleep to enter(sleep) + size\n"
        "print raw, sleep, terminal, size\n"
        "define e2: Int as enter(1)\n"
        "print e2\n"
    )
    prog = _parse_program(src)
    assert isinstance(prog.statements[1], VarDeclStmt)
    assert prog.statements[1].name == "raw"
    assert isinstance(prog.statements[2], VarDeclStmt)
    assert prog.statements[2].name == "sleep"
    assert isinstance(prog.statements[3], VarDeclStmt)
    assert prog.statements[3].name == "terminal"
    assert isinstance(prog.statements[4], VarDeclStmt)
    assert prog.statements[4].name == "size"
    assert isinstance(prog.statements[5], AssignStmt)
    assert prog.statements[5].name == "sleep"
    assert isinstance(prog.statements[7], VarDeclStmt)
    assert isinstance(prog.statements[7].value, CallExpr)
    assert prog.statements[7].value.func_name == "enter"

    # Also verify a variable literally named `enter` works in define/set/print
    src2 = (
        "define enter: Int as 1\n"
        "set enter to enter + 1\n"
        "print enter\n"
    )
    prog2 = _parse_program(src2)
    assert isinstance(prog2.statements[0], VarDeclStmt)
    assert prog2.statements[0].name == "enter"
    assert isinstance(prog2.statements[1], AssignStmt)
    assert prog2.statements[1].name == "enter"


def test_existing_is_and_read_forms_unchanged():
    src = (
        'define d: Bool as is digit "5"\n'
        'define u: Bool as is upper "A"\n'
        'define lo: Bool as is lower "a"\n'
        'define le: Bool as is letter "z"\n'
        "define rl: String as read line\n"
        "define rlo: Optional<String> as read line or else nothing\n"
        'define rs: String as read string from file "x"\n'
    )
    prog = _parse_program(src)
    assert prog.statements[0].value == IsDigitExpr(
        target=LiteralExpr(value="5", data_type="String")
    )
    assert prog.statements[1].value == IsUpperExpr(
        target=LiteralExpr(value="A", data_type="String")
    )
    assert prog.statements[2].value == IsLowerExpr(
        target=LiteralExpr(value="a", data_type="String")
    )
    assert prog.statements[3].value == IsLetterExpr(
        target=LiteralExpr(value="z", data_type="String")
    )
    assert prog.statements[4].value == ReadInputExpr(prompt="", target_type="String")
    assert prog.statements[5].value == ReadLineOptExpr(
        prompt="", default_val=OptionalNoneExpr()
    )
    assert prog.statements[6].value == ReadFileStringExpr(
        filepath=LiteralExpr(value="x", data_type="String"), default_val=None
    )


def test_read_key_within_scans_milliseconds_at_depth_zero():
    src = (
        "function helper(milliseconds: Int) -> Int:\n"
        "    return milliseconds\n"
        "define k: Optional<String> as read key within helper(15) milliseconds\n"
    )
    prog = _parse_program(src)
    d_k = prog.statements[1]
    assert isinstance(d_k, VarDeclStmt)
    assert d_k.value == ReadKeyExpr(
        timeout_ms=CallExpr(
            func_name="helper",
            args=[LiteralExpr(value=15, data_type="Int")],
        )
    )


@pytest.mark.parametrize(
    "src",
    [
        "enter raw mode",
        "exit raw mode",
        "define tty: Bool as is terminal",
        "define sz: Optional<TerminalSize> as terminal size",
        "define k: Optional<String> as read key",
        "define k: Optional<String> as read key within 50 milliseconds",
        'define dt: Int as 20\ndefine k: String as value of read key within dt + 10 milliseconds or else ""',
        'define dt: Int as 20\ndefine k: Optional<String> as read key within dt + 10 milliseconds',
        'define x: Int as 1\nprint without newline "a", x + 1',
        "define ms: Int as 5\nsleep ms * 2 milliseconds",
        "sleep 0 milliseconds",
        "if is terminal and true:\n    print without newline \"ok\"\n",
    ],
)
def test_canonical_roundtrip_all_wave_s2_constructs(src: str):
    prog1 = _parse_program(src)
    canonical = to_canonical_meme(prog1)
    prog2 = _parse_program(canonical)
    assert prog2 == prog1
    assert to_canonical_meme(prog2) == canonical


def test_read_key_within_or_else_canonical_roundtrip():
    src = 'define dt: Int as 20\ndefine k: String as read key within dt + 10 milliseconds or else ""'
    prog1 = _parse_program(src)
    canonical = to_canonical_meme(prog1)
    prog2 = _parse_program(canonical)
    assert prog2 == prog1
    assert to_canonical_meme(prog2) == canonical


@pytest.mark.parametrize(
    "src",
    [
        "define k: Optional<String> as read key or else nothing",
        "define k: Optional<String> as (read key) or else nothing",
        "define k: Optional<String> as read key within 50 milliseconds or else nothing",
    ],
)
def test_read_key_or_else_nothing_canonical_roundtrip(src: str):
    prog1 = _parse_program(src)
    canonical = to_canonical_meme(prog1)
    prog2 = _parse_program(canonical)
    assert prog2 == prog1
    assert to_canonical_meme(prog2) == canonical


@pytest.mark.parametrize(
    "src",
    [
        "define k: String as value of read key or else nothing",
        'define k: String as read key or else nothing or else ""',
    ],
)
def test_read_key_bad_or_else_nothing_rejected_by_verifier(src: str):
    syn = HeuristicProvider().synthesize(src)
    with pytest.raises(StaticVerificationError):
        verify_synthesis(syn)


def test_gbnf_grammar_and_prompt_include_all_wave_s2_constructs():
    discriminators = (
        "enter_raw_mode",
        "exit_raw_mode",
        "is_terminal",
        "terminal_size",
        "read_key",
        "print_raw",
        "sleep_ms",
    )
    for tok in discriminators:
        assert f'\\"{tok}\\"' in MEMELANG_GBNF, f"Missing {tok} in MEMELANG_GBNF"
        assert f'\\"{tok}\\"' in MEMELANG_FUNC_GBNF, f"Missing {tok} in MEMELANG_FUNC_GBNF"
        assert tok in SYSTEM_PROMPT, f"Missing {tok} in SYSTEM_PROMPT"

    assert "TerminalSize" in SYSTEM_PROMPT
    for phrase in (
        "enter raw mode",
        "exit raw mode",
        "is terminal",
        "terminal size",
        "read key",
        "print without newline",
        "milliseconds",
    ):
        assert phrase in SYSTEM_PROMPT, f"Missing phrase {phrase!r} in SYSTEM_PROMPT"

    rule_defs: dict[str, str] = {}
    for line in MEMELANG_GBNF.splitlines():
        if "::=" in line:
            lhs, rhs = line.split("::=", 1)
            rule_defs[lhs.strip()] = rhs.strip()

    expected_rules = {
        "is-terminal-expr",
        "terminal-size-expr",
        "read-key-expr",
        "enter-raw-mode-stmt",
        "exit-raw-mode-stmt",
        "print-raw-stmt",
        "sleep-ms-stmt",
    }
    assert expected_rules.issubset(rule_defs.keys())
    for expr_rule in ("is-terminal-expr", "terminal-size-expr", "read-key-expr"):
        assert expr_rule in rule_defs["ir-expr"]
    assert "is-terminal-expr" in rule_defs["bool-expr"]
    for stmt_rule in (
        "enter-raw-mode-stmt",
        "exit-raw-mode-stmt",
        "print-raw-stmt",
        "sleep-ms-stmt",
    ):
        assert stmt_rule in rule_defs["body-stmt"]

    for lhs, rhs in rule_defs.items():
        cleaned = re.sub(r'"(?:\\.|[^"\\])*"', " ", rhs)
        cleaned = re.sub(r"\[[^\]]*\]", " ", cleaned)
        for ref in re.findall(r"\b[a-z]+(?:-[a-z0-9]+)+\b", cleaned):
            assert ref in rule_defs, f"Undefined GBNF non-terminal {ref!r} referenced in {lhs}"

    payload = {
        "items": [
            {"op": "enter_raw_mode"},
            {
                "op": "var_decl",
                "name": "tty",
                "var_type": "Bool",
                "value": {"expr_type": "is_terminal"},
            },
            {
                "op": "var_decl",
                "name": "sz",
                "var_type": "Optional<TerminalSize>",
                "value": {"expr_type": "terminal_size"},
            },
            {
                "op": "var_decl",
                "name": "k1",
                "var_type": "Optional<String>",
                "value": {"expr_type": "read_key"},
            },
            {
                "op": "var_decl",
                "name": "k2",
                "var_type": "Optional<String>",
                "value": {
                    "expr_type": "read_key",
                    "timeout_ms": {"expr_type": "literal", "value": 50, "data_type": "Int"},
                },
            },
            {
                "op": "print_raw",
                "expressions": [{"expr_type": "literal", "value": "hi", "data_type": "String"}],
            },
            {
                "op": "sleep_ms",
                "duration_ms": {"expr_type": "literal", "value": 10, "data_type": "Int"},
            },
            {"op": "exit_raw_mode"},
        ]
    }
    parsed = SynthesisResult.model_validate_json(json.dumps(payload))
    assert len(parsed.items) == 8

    try:
        assert build_llama_grammar(func_only=False) is not None
        assert build_llama_grammar(func_only=True) is not None
    except (LLMProviderError, RuntimeError) as exc:
        if "llama-cpp-python" not in str(exc) and "shared library" not in str(exc):
            raise

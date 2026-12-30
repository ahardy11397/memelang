"""Zero-dependency deterministic heuristic frontend for Structured & Hybrid English."""

from __future__ import annotations

import ast
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, cast

from memelang.ir.canonical import to_canonical_meme
from memelang.ir.walk import iter_child_exprs
from memelang.ir.schema import (
    AmbiguityCandidate,
    AmbiguityDiagnostic,
    AppendFileStmt,
    ArgAtExpr,
    ArgCountExpr,
    AssertStmt,
    AssignStmt,
    BUILTIN_RECORDS,
    Base64DecodeExpr,
    Base64EncodeExpr,
    BinaryOpExpr,
    BinaryOperator,
    BreakStmt,
    BytesFromListExpr,
    BytesFromFloatBufferExpr,
    BytesFromStringExpr,
    BytesLengthExpr,
    BytesOfSizeExpr,
    BytesSliceExpr,
    BytesToHexExpr,
    CallExpr,
    CallStmt,
    ChangeDirStmt,
    CharacterOfExpr,
    ClampCollectionStmt,
    CompoundAssignStmt,
    ContinueStmt,
    CopyFileStmt,
    CreateDirectoryStmt,
    CurrentDirExpr,
    CurrentEpochExpr,
    DeleteFileStmt,
    EmptyBytesExpr,
    EmptyFloatBufferExpr,
    EmptySetExpr,
    EnvVarExpr,
    EnterRawModeStmt,
    ExitRawModeStmt,
    ExitStmt,
    FailStmt,
    FileExistsExpr,
    FileStatExpr,
    FillFloatBufferStmt,
    FilterCollectionStmt,
    FloatBufferDotExpr,
    FloatBufferFromBytesExpr,
    FloatBufferFromListExpr,
    FloatBufferLengthExpr,
    FloatBufferOfSizeExpr,
    FloatBufferSliceExpr,
    FloatBufferSumExpr,
    FloatOfExpr,
    ForEachStmt,
    FormatIntExpr,
    FormatFloatExpr,
    ForRangeStmt,
    FuncDefStmt,
    FuncParam,
    IRExpr,
    IRStatement,
    IfStmt,
    ImportStmt,
    IntOfExpr,
    IsDigitExpr,
    IsLetterExpr,
    IsUpperExpr,
    IsLowerExpr,
    IsTerminalExpr,
    ListAppendStmt,
    ListFilesExpr,
    ListFromFloatBufferExpr,
    ListIndexExpr,
    ListInsertStmt,
    ListLengthExpr,
    ListLiteralExpr,
    ListRemoveStmt,
    ListSetIndexStmt,
    LiteralExpr,
    MATH_FUNC_NAMES,
    MapEntry,
    MapGetExpr,
    MapHasKeyExpr,
    MapLiteralExpr,
    MapSetStmt,
    MathConstExpr,
    MathFuncExpr,
    MathFuncName,
    MemeType,
    MonotonicMsExpr,
    MoveFileStmt,
    NumberOfExpr,
    OptionalIsNothingExpr,
    OptionalNoneExpr,
    OptionalUnwrapExpr,
    OptionalUnwrapOrDefaultExpr,
    OptionalWrapExpr,
    ParseIntExpr,
    ParseIntOrDefaultExpr,
    PathWithinExpr,
    PrintErrorStmt,
    PrintRawStmt,
    PrintStmt,
    ProgramIR,
    RandomFloatExpr,
    RandomIntExpr,
    RandomListExpr,
    RandomUuidExpr,
    SecureRandomHexExpr,
    SecureRandomIntExpr,
    SeedRandomStmt,
    ReadFileStringExpr,
    ReadFileLinesExpr,
    ReadFileBytesExpr,
    ReadFileBytesChunkExpr,
    ReadInputExpr,
    ReadJsonListExpr,
    ReadJsonRecordExpr,
    ReadJsonRecordsExpr,
    ReadKeyExpr,
    ReadLineOptExpr,
    RealpathExpr,
    RenameFileStmt,
    RecordDefStmt,
    RecordFieldDef,
    RecordFieldExpr,
    RecordFieldInit,
    RecordLiteralExpr,
    RecordSetFieldStmt,
    ReturnStmt,
    RunCommandExpr,
    RunInteractiveExpr,
    SetAddStmt,
    SetContainsExpr,
    SetEnvVarStmt,
    SetLengthExpr,
    SetLiteralExpr,
    SetRemoveStmt,
    Sha256Expr,
    Sha256FileExpr,
    SleepMsStmt,
    SortCollectionStmt,
    SortDirection,
    StrContainsExpr,
    StrEndsWithExpr,
    StrStartsWithExpr,
    StringCharAtExpr,
    StringFromBytesExpr,
    StringIndexOfExpr,
    StringJoinExpr,
    StringLengthExpr,
    StringLowerExpr,
    StringReplaceExpr,
    StringSliceExpr,
    StringSplitExpr,
    StringTrimExpr,
    StringUpperExpr,
    SwitchCase,
    SwitchStmt,
    SynthesisItem,
    SynthesisResult,
    TerminalSizeExpr,
    TestBlockStmt,
    TryChangeDirExpr,
    UnaryOpExpr,
    VarDeclStmt,
    VarRefExpr,
    WhileStmt,
    WriteFileBytesStmt,
    WriteFileStmt,
    WriteJsonStmt,
)
from memelang.llm.base import LLMProviderError, ParseError, has_executable_content

# In heuristic frontend, all parse/syntax failures are ParseErrors (subclass of LLMProviderError)
LLMProviderError = ParseError

_VALID_TYPES: set[str] = {
    "Int",
    "Float",
    "Bool",
    "String",
    "Bytes",
    "FloatBuffer",
    "List<Int>",
    "List<Float>",
    "List<Bool>",
    "List<String>",
    "List<List<Int>>",
    "List<List<Float>>",
    "List<List<Bool>>",
    "List<List<String>>",
    "Void",
}


def _is_valid_type(t: str, records: dict[str, dict[str, MemeType]] | None = None) -> bool:
    t = t.strip().replace(" ", "")
    if t in _VALID_TYPES:
        return True
    if records and t in records:
        return True
    if t.startswith("List<") and t.endswith(">"):
        return _is_valid_type(t[5:-1], records)
    if t.startswith("Optional<") and t.endswith(">"):
        return _is_valid_type(t[9:-1], records)
    if t.startswith("Set<") and t.endswith(">"):
        return _is_valid_type(t[4:-1], records)
    if t.startswith("Map<") and t.endswith(">"):
        inner = t[4:-1]
        depth = 0
        comma = -1
        for i, ch in enumerate(inner):
            if ch == "<":
                depth += 1
            elif ch == ">":
                depth -= 1
            elif ch == "," and depth == 0:
                comma = i
                break
        if comma != -1:
            return _is_valid_type(inner[:comma], records) and _is_valid_type(
                inner[comma + 1 :], records
            )
    return False


def _normalize_type(t: str) -> str:
    t = t.strip()
    if t.startswith("List<") and t.endswith(">"):
        return f"List<{_normalize_type(t[5:-1])}>"
    if t.startswith("Optional<") and t.endswith(">"):
        return f"Optional<{_normalize_type(t[9:-1])}>"
    if t.startswith("Set<") and t.endswith(">"):
        return f"Set<{_normalize_type(t[4:-1])}>"
    if t.startswith("Map<") and t.endswith(">"):
        inner = t[4:-1]
        depth = 0
        comma = -1
        for i, ch in enumerate(inner):
            if ch == "<":
                depth += 1
            elif ch == ">":
                depth -= 1
            elif ch == "," and depth == 0:
                comma = i
                break
        if comma != -1:
            k = _normalize_type(inner[:comma])
            v = _normalize_type(inner[comma + 1 :])
            return f"Map<{k}, {v}>"
    return t.replace(" ", "")


@dataclass
class _SourceLine:
    lineno: int
    indent: int
    text: str


# --- Expression Tokenizer & Recursive-Descent Parser ---

_TOKEN_RE = re.compile(
    r"""
    \s*(?:
        (?P<STRING>"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*')
      | (?P<FLOAT>\d+\.\d+)
      | (?P<INT>\d+)
      | (?P<OP>==|!=|<=|>=|//|[+\-*/%<>(),\[\]\{\}\.:=])
      | (?P<IDENT>[A-Za-z_][A-Za-z0-9_]*)
    )
    """,
    re.VERBOSE,
)


@dataclass
class _Tok:
    kind: str
    val: str


def _strip_inline_comment(text: str) -> str:
    """Strips trailing `# ...` comments outside single- or double-quoted string literals."""
    in_str: str | None = None
    escape = False
    for idx, ch in enumerate(text):
        if in_str is not None:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == in_str:
                in_str = None
            continue
        if ch in ('"', "'"):
            in_str = ch
        elif ch == "#":
            return text[:idx].rstrip()
    return text


def _tokenize_expr(text: str) -> list[_Tok]:
    pos = 0
    tokens: list[_Tok] = []
    while pos < len(text):
        if text[pos].isspace():
            pos += 1
            continue
        if text[pos] == "#":
            break
        m = _TOKEN_RE.match(text, pos)
        if not m or m.group(0).strip() == "":
            raise LLMProviderError(f"Cannot parse expression near: {text[pos:]!r}")
        pos = m.end()
        if m.lastgroup == "STRING":
            raw = m.group("STRING")
            try:
                val = ast.literal_eval(raw)
                if not isinstance(val, str):
                    raise ValueError("Not a string literal")
            except (SyntaxError, ValueError) as exc:
                raise LLMProviderError(f"Invalid string literal {raw!r}: {exc}") from exc
            tokens.append(_Tok("STRING", val))
        elif m.lastgroup == "FLOAT":
            tokens.append(_Tok("FLOAT", m.group("FLOAT")))
        elif m.lastgroup == "INT":
            tokens.append(_Tok("INT", m.group("INT")))
        elif m.lastgroup == "OP":
            tokens.append(_Tok("OP", m.group("OP")))
        elif m.lastgroup == "IDENT":
            tokens.append(_Tok("IDENT", m.group("IDENT")))
    return tokens


class _ExprParser:
    def __init__(
        self,
        tokens: list[_Tok],
        symbols: dict[str, MemeType] | None = None,
        func_returns: dict[str, MemeType] | None = None,
        records: dict[str, dict[str, MemeType]] | None = None,
    ) -> None:
        self.tokens = tokens
        self.pos = 0
        self.symbols = symbols or {}
        self.func_returns = func_returns
        self.records = records

    def peek(self) -> _Tok | None:
        return self.tokens[self.pos] if self.pos < len(self.tokens) else None

    def consume(self, kind: str | None = None, val: str | None = None) -> _Tok:
        tok = self.peek()
        if tok is None:
            raise LLMProviderError("Unexpected end of expression")
        if kind and tok.kind != kind:
            raise LLMProviderError(f"Expected {kind}, got {tok.val!r}")
        if val and tok.val != val:
            raise LLMProviderError(f"Expected {val!r}, got {tok.val!r}")
        self.pos += 1
        return tok

    def parse(self) -> IRExpr:
        expr = self.parse_or()
        rem = self.peek()
        if rem is not None:
            raise LLMProviderError(f"Unexpected trailing token in expression: {rem.val!r}")
        return expr

    def _is_unshadowed_keyword(self, tok: _Tok) -> bool:
        return (
            tok.val not in self.symbols
            and not (self.func_returns and tok.val in self.func_returns)
            and not (self.records and tok.val in self.records)
        )

    def _parse_optional_read_prompt(self) -> str:
        if (
            (p1 := self.peek())
            and p1.kind == "IDENT"
            and p1.val.lower() == "with"
            and self.pos + 2 < len(self.tokens)
            and self.tokens[self.pos + 1].kind == "IDENT"
            and self.tokens[self.pos + 1].val.lower() == "prompt"
            and self.tokens[self.pos + 2].kind == "STRING"
        ):
            self.consume("IDENT")
            self.consume("IDENT")
            return self.consume("STRING").val
        return ""

    def _peek_or_else(self) -> bool:
        t = self.peek()
        return (
            t is not None
            and t.kind == "IDENT"
            and t.val.lower() == "or"
            and self.pos + 1 < len(self.tokens)
            and self.tokens[self.pos + 1].kind == "IDENT"
            and self.tokens[self.pos + 1].val.lower() == "else"
        )

    def parse_or(self) -> IRExpr:
        left = self.parse_and()
        while (
            (t := self.peek())
            and t.kind == "IDENT"
            and t.val == "or"
            and not self._peek_or_else()
        ):
            self.consume()
            right = self.parse_and()
            left = BinaryOpExpr(op="or", left=left, right=right)
        return left

    def parse_and(self) -> IRExpr:
        left = self.parse_not()
        while (t := self.peek()) and t.kind == "IDENT" and t.val == "and":
            self.consume()
            right = self.parse_not()
            left = BinaryOpExpr(op="and", left=left, right=right)
        return left

    def parse_not(self) -> IRExpr:
        t = self.peek()
        if t and t.kind == "IDENT" and t.val == "not":
            self.consume()
            return UnaryOpExpr(op="not", operand=self.parse_not())
        return self.parse_comparison()

    def parse_comparison(self) -> IRExpr:
        left = self.parse_or_else()
        t = self.peek()
        if (
            t
            and t.kind == "IDENT"
            and t.val.lower() == "is"
            and self.pos + 1 < len(self.tokens)
        ):
            if (
                self.tokens[self.pos + 1].kind == "IDENT"
                and self.tokens[self.pos + 1].val.lower() == "nothing"
            ):
                self.consume("IDENT")
                self.consume("IDENT")
                return OptionalIsNothingExpr(target=left, negated=False)
            if (
                self.tokens[self.pos + 1].kind == "IDENT"
                and self.tokens[self.pos + 1].val.lower() == "not"
                and self.pos + 2 < len(self.tokens)
                and self.tokens[self.pos + 2].kind == "IDENT"
                and self.tokens[self.pos + 2].val.lower() == "nothing"
            ):
                self.consume("IDENT")
                self.consume("IDENT")
                self.consume("IDENT")
                return OptionalIsNothingExpr(target=left, negated=True)
            if (
                self.tokens[self.pos + 1].kind == "IDENT"
                and self.tokens[self.pos + 1].val.lower() == "within"
            ):
                self.consume("IDENT")
                self.consume("IDENT")
                right = self.parse_or_else()
                left = PathWithinExpr(filepath=left, root=right)
                t = self.peek()
            elif (
                self.tokens[self.pos + 1].kind == "IDENT"
                and self.tokens[self.pos + 1].val.lower() == "equal"
                and self.pos + 2 < len(self.tokens)
                and self.tokens[self.pos + 2].kind == "IDENT"
                and self.tokens[self.pos + 2].val.lower() == "to"
            ):
                self.consume("IDENT")
                self.consume("IDENT")
                self.consume("IDENT")
                right = self.parse_or_else()
                return BinaryOpExpr(op="==", left=left, right=right)
            elif (
                self.tokens[self.pos + 1].kind == "IDENT"
                and self.tokens[self.pos + 1].val.lower() == "not"
            ):
                self.consume("IDENT")
                self.consume("IDENT")
                right = self.parse_or_else()
                return BinaryOpExpr(op="!=", left=left, right=right)
            else:
                self.consume("IDENT")
                right = self.parse_or_else()
                return BinaryOpExpr(op="==", left=left, right=right)
        if t and t.kind == "IDENT" and t.val == "has":
            self.consume("IDENT", "has")
            if (nxt := self.peek()) and nxt.kind == "IDENT" and nxt.val == "key":
                self.consume("IDENT", "key")
            key_expr = self.parse_or_else()
            left = MapHasKeyExpr(target=left, key=key_expr)
            t = self.peek()
        elif t and t.kind == "IDENT" and t.val.lower() == "contains":
            self.consume("IDENT")
            sub_expr = self.parse_or_else()
            if isinstance(left, VarRefExpr) and self.symbols.get(left.name, "").startswith("Set<"):
                left = SetContainsExpr(target=left, value=sub_expr)
            elif _guess_expr_type(left, self.symbols, self.func_returns, self.records).startswith("Set<"):
                left = SetContainsExpr(target=left, value=sub_expr)
            else:
                left = StrContainsExpr(target=left, substring=sub_expr)
            t = self.peek()
        elif t and t.kind == "IDENT" and t.val.lower() == "starts_with":
            self.consume("IDENT")
            pref_expr = self.parse_or_else()
            left = StrStartsWithExpr(target=left, prefix=pref_expr)
            t = self.peek()
        elif (
            t
            and t.kind == "IDENT"
            and t.val.lower() == "starts"
            and self.pos + 1 < len(self.tokens)
            and self.tokens[self.pos + 1].kind == "IDENT"
            and self.tokens[self.pos + 1].val.lower() == "with"
        ):
            self.consume("IDENT")
            self.consume("IDENT")
            pref_expr = self.parse_or_else()
            left = StrStartsWithExpr(target=left, prefix=pref_expr)
            t = self.peek()
        elif t and t.kind == "IDENT" and t.val.lower() == "ends_with":
            self.consume("IDENT")
            suf_expr = self.parse_or_else()
            left = StrEndsWithExpr(target=left, suffix=suf_expr)
            t = self.peek()
        elif (
            t
            and t.kind == "IDENT"
            and t.val.lower() == "ends"
            and self.pos + 1 < len(self.tokens)
            and self.tokens[self.pos + 1].kind == "IDENT"
            and self.tokens[self.pos + 1].val.lower() == "with"
        ):
            self.consume("IDENT")
            self.consume("IDENT")
            suf_expr = self.parse_or_else()
            left = StrEndsWithExpr(target=left, suffix=suf_expr)
            t = self.peek()
        if t and t.kind == "OP" and t.val in ("==", "!=", "<", "<=", ">", ">="):
            op = cast(BinaryOperator, self.consume().val)
            right = self.parse_or_else()
            return BinaryOpExpr(op=op, left=left, right=right)
        return left

    def parse_or_else(self) -> IRExpr:
        left = self.parse_add()
        if self._peek_or_else():
            self.consume("IDENT")
            self.consume("IDENT")
            right = self.parse_or_else()
            if isinstance(left, ReadKeyExpr) and isinstance(right, OptionalNoneExpr):
                return left
            return OptionalUnwrapOrDefaultExpr(target=left, default_val=right)
        return left

    def _parse_prefix_arg(self) -> IRExpr:
        """Parse a prefix-expression operand, stopping before `or else`, comparisons, and logical ops."""
        return self.parse_add()

    def parse_add(self) -> IRExpr:
        left = self.parse_mul()
        while (t := self.peek()) and t.kind == "OP" and t.val in ("+", "-"):
            op = cast(BinaryOperator, self.consume().val)
            right = self.parse_mul()
            left = BinaryOpExpr(op=op, left=left, right=right)
        return left

    def parse_mul(self) -> IRExpr:
        left = self.parse_unary()
        while (t := self.peek()) and t.kind == "OP" and t.val in ("*", "/", "//", "%"):
            op = cast(BinaryOperator, self.consume().val)
            right = self.parse_unary()
            left = BinaryOpExpr(op=op, left=left, right=right)
        return left

    def parse_unary(self) -> IRExpr:
        t = self.peek()
        if t and t.kind == "OP" and t.val == "-":
            self.consume()
            operand = self.parse_unary()
            if isinstance(operand, LiteralExpr) and operand.data_type in ("Int", "Float"):
                return LiteralExpr(value=-operand.value, data_type=operand.data_type)  # type: ignore[operator]
            return UnaryOpExpr(op="-", operand=operand)
        return self.parse_postfix()

    def parse_postfix(self) -> IRExpr:
        node = self.parse_primary()
        while (t := self.peek()):
            if t.kind == "OP" and t.val == "[":
                self.consume("OP", "[")
                idx = self.parse_or()
                self.consume("OP", "]")
                if (nxt := self.peek()) and nxt.kind == "IDENT" and nxt.val == "default":
                    self.consume("IDENT", "default")
                    def_val = self.parse_unary()
                    node = MapGetExpr(target=node, key=idx, default_val=def_val)
                else:
                    tgt_t = _guess_expr_type(
                        node, self.symbols, self.func_returns, self.records
                    )
                    if tgt_t.startswith("Map<"):
                        node = MapGetExpr(target=node, key=idx, default_val=None)
                    else:
                        node = ListIndexExpr(target=node, index=idx)
            elif t.kind == "OP" and t.val == ".":
                self.consume("OP", ".")
                f_tok = self.consume("IDENT")
                node = RecordFieldExpr(target=node, field_name=f_tok.val)
            elif (
                t.kind == "IDENT"
                and t.val.lower() in ("char", "character")
                and self.pos + 1 < len(self.tokens)
                and self.tokens[self.pos + 1].kind == "IDENT"
                and self.tokens[self.pos + 1].val.lower() == "at"
            ):
                self.consume("IDENT")
                self.consume("IDENT")
                idx_e = self.parse_unary()
                node = StringCharAtExpr(target=node, index=idx_e)
            elif t.kind == "IDENT" and t.val.lower() == "indexof":
                self.consume("IDENT")
                sub_e = self.parse_unary()
                node = StringIndexOfExpr(target=node, substring=sub_e)
            elif (
                t.kind == "IDENT"
                and t.val.lower() == "index"
                and self.pos + 1 < len(self.tokens)
                and self.tokens[self.pos + 1].kind == "IDENT"
                and self.tokens[self.pos + 1].val.lower() == "of"
            ):
                self.consume("IDENT")
                self.consume("IDENT")
                sub_e = self.parse_unary()
                node = StringIndexOfExpr(target=node, substring=sub_e)
            else:
                break
        return node

    def parse_type(self) -> str:
        ident_tok = self.consume("IDENT")
        base = ident_tok.val
        if base.lower() == "list":
            base = "List"
        elif base.lower() == "map":
            base = "Map"
        elif base.lower() == "set":
            base = "Set"
        elif base.lower() == "optional":
            base = "Optional"
        elif base.lower() == "int":
            base = "Int"
        elif base.lower() == "float":
            base = "Float"
        elif base.lower() == "string":
            base = "String"
        elif base.lower() == "bool":
            base = "Bool"

        if (nxt := self.peek()) and nxt.kind == "OP" and nxt.val == "<":
            self.consume("OP", "<")
            args = [self.parse_type()]
            while (nxt := self.peek()) and nxt.kind == "OP" and nxt.val == ",":
                self.consume("OP", ",")
                args.append(self.parse_type())
            self.consume("OP", ">")
            return f"{base}<{', '.join(args)}>"
        return base

    def parse_primary(self) -> IRExpr:
        t = self.peek()
        if t is None:
            raise LLMProviderError("Unexpected end of expression")

        if t.kind == "INT":
            self.consume()
            return LiteralExpr(value=int(t.val), data_type="Int")
        if t.kind == "FLOAT":
            self.consume()
            return LiteralExpr(value=float(t.val), data_type="Float")
        if t.kind == "STRING":
            self.consume()
            return LiteralExpr(value=t.val, data_type="String")

        if t.kind == "OP" and t.val == "(":
            self.consume("OP", "(")
            inner = self.parse_or()
            self.consume("OP", ")")
            return inner

        if t.kind == "OP" and t.val == "[":
            self.consume("OP", "[")
            elems: list[IRExpr] = []
            if not ((nxt := self.peek()) and nxt.kind == "OP" and nxt.val == "]"):
                elems.append(self.parse_or())
                while (nxt := self.peek()) and nxt.kind == "OP" and nxt.val == ",":
                    self.consume("OP", ",")
                    elems.append(self.parse_or())
            self.consume("OP", "]")
            if not elems:
                raise LLMProviderError(
                    "Cannot infer element type of untyped empty list literal `[]`; use `empty List<Type>`"
                )
            guessed = _guess_expr_type(
                elems[0], self.symbols, self.func_returns, self.records
            )
            if not _is_valid_type(guessed, self.records):
                raise LLMProviderError(
                    f"Cannot infer valid list element type, got {guessed!r}"
                )
            return ListLiteralExpr(elements=elems, element_type=guessed)

        if t.kind == "OP" and t.val == "{":
            self.consume("OP", "{")
            if (nxt := self.peek()) and nxt.kind == "OP" and nxt.val == "}":
                self.consume("OP", "}")
                raise LLMProviderError(
                    "Cannot infer type of empty literal `{}`; use `empty Map<K, V>` or `empty Set<T>`"
                )
            first = self.parse_or()
            if (nxt := self.peek()) and nxt.kind == "OP" and nxt.val == ":":
                self.consume("OP", ":")
                v = self.parse_or()
                entries: list[MapEntry] = [MapEntry(key=first, value=v)]
                while (nxt := self.peek()) and nxt.kind == "OP" and nxt.val == ",":
                    self.consume("OP", ",")
                    if (nxt := self.peek()) and nxt.kind == "OP" and nxt.val == "}":
                        break
                    k = self.parse_or()
                    self.consume("OP", ":")
                    v = self.parse_or()
                    entries.append(MapEntry(key=k, value=v))
                self.consume("OP", "}")
                k_guessed = _guess_expr_type(
                    entries[0].key, self.symbols, self.func_returns, self.records
                )
                v_guessed = _guess_expr_type(
                    entries[0].value, self.symbols, self.func_returns, self.records
                )
                if not _is_valid_type(k_guessed, self.records) or not _is_valid_type(
                    v_guessed, self.records
                ):
                    raise LLMProviderError(
                        f"Cannot infer valid map literal types, got Map<{k_guessed}, {v_guessed}>"
                    )
                return MapLiteralExpr(key_type=k_guessed, value_type=v_guessed, entries=entries)
            elems: list[IRExpr] = [first]
            while (nxt := self.peek()) and nxt.kind == "OP" and nxt.val == ",":
                self.consume("OP", ",")
                if (nxt := self.peek()) and nxt.kind == "OP" and nxt.val == "}":
                    break
                el = self.parse_or()
                if (nxt := self.peek()) and nxt.kind == "OP" and nxt.val == ":":
                    raise LLMProviderError(
                        "Cannot mix map entries and set elements in `{...}` literal"
                    )
                elems.append(el)
            self.consume("OP", "}")
            guessed = _guess_expr_type(
                elems[0], self.symbols, self.func_returns, self.records
            )
            if not _is_valid_type(guessed, self.records):
                raise LLMProviderError(
                    f"Cannot infer valid set element type, got {guessed!r}"
                )
            return SetLiteralExpr(elements=elems, element_type=guessed)

        if t.kind == "IDENT":
            if (
                t.val.lower() == "empty"
                and self.pos + 1 < len(self.tokens)
                and self.tokens[self.pos + 1].kind == "IDENT"
            ):
                nxt1 = self.tokens[self.pos + 1]
                # Check for `empty Bytes`
                if nxt1.val == "Bytes" and (
                    self.pos + 2 >= len(self.tokens)
                    or not (self.tokens[self.pos + 2].kind == "OP" and self.tokens[self.pos + 2].val == "<")
                ):
                    self.consume("IDENT", "empty")
                    self.consume("IDENT")
                    return EmptyBytesExpr()

                # Check for `empty FloatBuffer`
                if nxt1.val == "FloatBuffer" and (
                    self.pos + 2 >= len(self.tokens)
                    or not (self.tokens[self.pos + 2].kind == "OP" and self.tokens[self.pos + 2].val == "<")
                ):
                    self.consume("IDENT", "empty")
                    self.consume("IDENT")
                    return EmptyFloatBufferExpr()

                # Check for `empty set of <Type>`
                if (
                    nxt1.val.lower() == "set"
                    and self.pos + 2 < len(self.tokens)
                    and self.tokens[self.pos + 2].kind == "IDENT"
                    and self.tokens[self.pos + 2].val.lower() == "of"
                ):
                    self.consume("IDENT", "empty")
                    self.consume("IDENT")  # "set"
                    self.consume("IDENT")  # "of"
                    el_t = _normalize_type(self.parse_type())
                    if not _is_valid_type(el_t, self.records):
                        raise LLMProviderError(f"Unknown set element type {el_t!r}")
                    return EmptySetExpr(element_type=cast(MemeType, el_t))

                # Check for `empty List<T>`, `empty Map<K, V>`, `empty Set<T>`
                if (
                    nxt1.val.lower() in ("list", "map", "set")
                    and self.pos + 2 < len(self.tokens)
                    and self.tokens[self.pos + 2].kind == "OP"
                    and self.tokens[self.pos + 2].val == "<"
                ):
                    self.consume("IDENT", "empty")
                    t_str = self.parse_type()
                    if t_str.startswith("List<") and t_str.endswith(">"):
                        el_t = _normalize_type(t_str[5:-1])
                        if not _is_valid_type(el_t, self.records):
                            raise LLMProviderError(f"Unknown list element type {el_t!r}")
                        return ListLiteralExpr(elements=[], element_type=cast(MemeType, el_t))
                    elif t_str.startswith("Map<") and t_str.endswith(">"):
                        norm_m = _normalize_type(t_str)
                        mt = _map_types_of(norm_m)
                        if mt is None or not _is_valid_type(mt[0], self.records) or not _is_valid_type(mt[1], self.records):
                            raise LLMProviderError(f"Invalid map type {t_str!r}")
                        return MapLiteralExpr(key_type=mt[0], value_type=mt[1], entries=[])
                    elif t_str.startswith("Set<") and t_str.endswith(">"):
                        el_t = _normalize_type(t_str[4:-1])
                        if not _is_valid_type(el_t, self.records):
                            raise LLMProviderError(f"Unknown set element type {el_t!r}")
                        return EmptySetExpr(element_type=cast(MemeType, el_t))
                    else:
                        raise LLMProviderError(f"Unexpected empty collection type: {t_str!r}")

            if t.val == "nothing" and t.val not in self.symbols:
                self.consume()
                return OptionalNoneExpr()
            if (
                t.val == "optional"
                and t.val not in self.symbols
                and not (self.func_returns and t.val in self.func_returns)
                and self.pos + 1 < len(self.tokens)
            ):
                self.consume("IDENT", "optional")
                val_e = self.parse_unary()
                return OptionalWrapExpr(value=val_e)
            if (
                t.val == "value"
                and self.pos + 1 < len(self.tokens)
                and self.tokens[self.pos + 1].kind == "IDENT"
                and self.tokens[self.pos + 1].val.lower() == "of"
            ):
                self.consume("IDENT", "value")
                self.consume("IDENT")
                tgt_e = self.parse_unary()
                if self._peek_or_else():
                    self.consume("IDENT")
                    self.consume("IDENT")
                    dflt_e = self.parse_or_else()
                    return OptionalUnwrapOrDefaultExpr(target=tgt_e, default_val=dflt_e)
                return OptionalUnwrapExpr(target=tgt_e)
            if (
                t.val.lower() == "integer"
                and t.val not in self.symbols
                and self.pos + 2 < len(self.tokens)
                and self.tokens[self.pos + 1].kind == "IDENT"
                and self.tokens[self.pos + 1].val.lower() == "value"
                and self.tokens[self.pos + 2].kind == "IDENT"
                and self.tokens[self.pos + 2].val.lower() == "of"
            ):
                self.consume("IDENT")
                self.consume("IDENT")
                self.consume("IDENT")
                tgt_e = self.parse_unary()
                if (
                    (nxt := self.peek())
                    and nxt.kind == "IDENT"
                    and nxt.val.lower() == "or"
                    and self.pos + 1 < len(self.tokens)
                    and self.tokens[self.pos + 1].kind == "IDENT"
                    and self.tokens[self.pos + 1].val.lower() == "else"
                ):
                    self.consume("IDENT")
                    self.consume("IDENT")
                    dflt_e = self.parse_add()
                    return ParseIntOrDefaultExpr(target=tgt_e, default_val=dflt_e)
                return ParseIntExpr(target=tgt_e)

            if (
                t.val.lower() == "integer"
                and t.val not in self.symbols
                and self.pos + 1 < len(self.tokens)
                and self.tokens[self.pos + 1].kind == "IDENT"
                and self.tokens[self.pos + 1].val.lower() == "of"
            ):
                self.consume("IDENT")
                self.consume("IDENT")
                tgt_e = self.parse_unary()
                if (
                    (nxt := self.peek())
                    and nxt.kind == "IDENT"
                    and nxt.val.lower() == "or"
                    and self.pos + 1 < len(self.tokens)
                    and self.tokens[self.pos + 1].kind == "IDENT"
                    and self.tokens[self.pos + 1].val.lower() == "else"
                ):
                    self.consume("IDENT")
                    self.consume("IDENT")
                    dflt_e = self.parse_add()
                    return ParseIntOrDefaultExpr(target=tgt_e, default_val=dflt_e)
                return ParseIntExpr(target=tgt_e)

            if (
                t.val.lower() == "is"
                and t.val not in self.symbols
                and self.pos + 1 < len(self.tokens)
                and self.tokens[self.pos + 1].kind == "IDENT"
                and self.tokens[self.pos + 1].val.lower() == "terminal"
            ):
                self.consume("IDENT")
                self.consume("IDENT")
                return IsTerminalExpr()

            if (
                self._is_unshadowed_keyword(t)
                and t.val.lower() == "terminal"
                and self.pos + 1 < len(self.tokens)
                and self.tokens[self.pos + 1].kind == "IDENT"
                and self.tokens[self.pos + 1].val.lower() == "size"
            ):
                self.consume("IDENT")
                self.consume("IDENT")
                return TerminalSizeExpr()

            if (
                t.val.lower() == "monotonic"
                and self.pos + 1 < len(self.tokens)
                and self.tokens[self.pos + 1].kind == "IDENT"
                and self.tokens[self.pos + 1].val.lower() in ("ms", "milliseconds")
            ):
                self.consume("IDENT")
                self.consume("IDENT")
                return MonotonicMsExpr()

            if (
                t.val.lower() == "realpath"
                and self.pos + 1 < len(self.tokens)
                and self.tokens[self.pos + 1].kind == "IDENT"
                and self.tokens[self.pos + 1].val.lower() == "of"
            ):
                self.consume("IDENT")
                self.consume("IDENT")
                return RealpathExpr(filepath=self.parse_unary())

            if (
                self._is_unshadowed_keyword(t)
                and t.val.lower() == "math"
                and self.pos + 1 < len(self.tokens)
                and self.tokens[self.pos + 1].kind == "IDENT"
                and self.tokens[self.pos + 1].val.lower() == "pi"
            ):
                self.consume("IDENT")
                self.consume("IDENT")
                return MathConstExpr(name="pi")

            if (
                t.val.lower() == "secure"
                and self.pos + 2 < len(self.tokens)
                and self.tokens[self.pos + 1].kind == "IDENT"
                and self.tokens[self.pos + 1].val.lower() == "random"
                and self.tokens[self.pos + 2].kind == "IDENT"
                and self.tokens[self.pos + 2].val.lower() == "hex"
            ):
                self.consume("IDENT")
                self.consume("IDENT")
                self.consume("IDENT")
                n_bytes = self.parse_unary()
                return SecureRandomHexExpr(num_bytes=n_bytes)

            if (
                t.val.lower() == "secure"
                and self.pos + 3 < len(self.tokens)
                and self.tokens[self.pos + 1].kind == "IDENT"
                and self.tokens[self.pos + 1].val.lower() == "random"
                and self.tokens[self.pos + 2].kind == "IDENT"
                and self.tokens[self.pos + 2].val.lower() in ("integer", "number")
                and self.tokens[self.pos + 3].kind == "IDENT"
                and self.tokens[self.pos + 3].val.lower() == "between"
            ):
                self.consume("IDENT")
                self.consume("IDENT")
                self.consume("IDENT")
                self.consume("IDENT")
                lo_e = self.parse_add()
                and_tok = self.consume("IDENT")
                if and_tok.val.lower() != "and":
                    raise LLMProviderError(
                        f"Expected 'and' in 'secure random integer between' expression, got {and_tok.val!r}"
                    )
                hi_e = self.parse_add()
                return SecureRandomIntExpr(min_val=lo_e, max_val=hi_e)

            if (
                t.val.lower() == "random"
                and self.pos + 1 < len(self.tokens)
                and self.tokens[self.pos + 1].kind == "IDENT"
                and self.tokens[self.pos + 1].val.lower() == "uuid"
            ):
                self.consume("IDENT")
                self.consume("IDENT")
                return RandomUuidExpr()

            if (
                t.val.lower() == "random"
                and self.pos + 1 < len(self.tokens)
                and self.tokens[self.pos + 1].kind == "IDENT"
                and self.tokens[self.pos + 1].val.lower() == "float"
            ):
                self.consume("IDENT")
                self.consume("IDENT")
                if (
                    (nxt := self.peek())
                    and nxt.kind == "IDENT"
                    and nxt.val.lower() == "between"
                ):
                    self.consume("IDENT")
                    lo_e = self.parse_add()
                    and_tok = self.consume("IDENT")
                    if and_tok.val.lower() != "and":
                        raise LLMProviderError(
                            f"Expected 'and' in 'random float between' expression, got {and_tok.val!r}"
                        )
                    hi_e = self.parse_add()
                    return RandomFloatExpr(min_val=lo_e, max_val=hi_e)
                return RandomFloatExpr()

            if (
                t.val.lower() == "random"
                and self.pos + 2 < len(self.tokens)
                and self.tokens[self.pos + 1].kind == "IDENT"
                and self.tokens[self.pos + 1].val.lower() in ("integer", "number")
                and self.tokens[self.pos + 2].kind == "IDENT"
                and self.tokens[self.pos + 2].val.lower() == "between"
            ):
                self.consume("IDENT")
                self.consume("IDENT")
                self.consume("IDENT")
                lo_e = self.parse_add()
                and_tok = self.consume("IDENT")
                if and_tok.val.lower() != "and":
                    raise LLMProviderError(
                        f"Expected 'and' in 'random integer between' expression, got {and_tok.val!r}"
                    )
                hi_e = self.parse_add()
                return RandomIntExpr(min_val=lo_e, max_val=hi_e)

            if (
                t.val.lower() == "is"
                and t.val not in self.symbols
                and self.pos + 1 < len(self.tokens)
                and self.tokens[self.pos + 1].kind == "IDENT"
                and self.tokens[self.pos + 1].val.lower() == "digit"
            ):
                self.consume("IDENT")
                self.consume("IDENT")
                tgt_e = self.parse_unary()
                return IsDigitExpr(target=tgt_e)

            if (
                t.val.lower() == "is"
                and t.val not in self.symbols
                and self.pos + 1 < len(self.tokens)
                and self.tokens[self.pos + 1].kind == "IDENT"
                and self.tokens[self.pos + 1].val.lower() == "letter"
            ):
                self.consume("IDENT")
                self.consume("IDENT")
                tgt_e = self.parse_unary()
                return IsLetterExpr(target=tgt_e)

            if (
                t.val.lower() == "is"
                and t.val not in self.symbols
                and self.pos + 1 < len(self.tokens)
                and self.tokens[self.pos + 1].kind == "IDENT"
                and self.tokens[self.pos + 1].val.lower() == "upper"
            ):
                self.consume("IDENT")
                self.consume("IDENT")
                tgt_e = self.parse_unary()
                return IsUpperExpr(target=tgt_e)

            if (
                t.val.lower() == "is"
                and t.val not in self.symbols
                and self.pos + 1 < len(self.tokens)
                and self.tokens[self.pos + 1].kind == "IDENT"
                and self.tokens[self.pos + 1].val.lower() == "lower"
            ):
                self.consume("IDENT")
                self.consume("IDENT")
                tgt_e = self.parse_unary()
                return IsLowerExpr(target=tgt_e)

            if (
                t.val.lower() == "float"
                and self.pos + 3 < len(self.tokens)
                and self.tokens[self.pos + 1].kind == "IDENT"
                and self.tokens[self.pos + 1].val.lower() == "buffer"
                and self.tokens[self.pos + 2].kind == "IDENT"
                and self.tokens[self.pos + 3].kind == "IDENT"
            ):
                p2 = self.tokens[self.pos + 2].val.lower()
                p3 = self.tokens[self.pos + 3].val.lower()
                if p2 == "of" and p3 == "size":
                    self.consume("IDENT")
                    self.consume("IDENT")
                    self.consume("IDENT")
                    self.consume("IDENT")
                    return FloatBufferOfSizeExpr(size=self.parse_unary())
                if p2 == "from" and p3 == "list":
                    self.consume("IDENT")
                    self.consume("IDENT")
                    self.consume("IDENT")
                    self.consume("IDENT")
                    return FloatBufferFromListExpr(target=self.parse_unary())
                if p2 == "from" and p3 == "bytes":
                    self.consume("IDENT")
                    self.consume("IDENT")
                    self.consume("IDENT")
                    self.consume("IDENT")
                    return FloatBufferFromBytesExpr(target=self.parse_unary())

            if (
                t.val.lower() == "list"
                and self.pos + 3 < len(self.tokens)
                and self.tokens[self.pos + 1].kind == "IDENT"
                and self.tokens[self.pos + 1].val.lower() == "from"
                and self.tokens[self.pos + 2].kind == "IDENT"
                and self.tokens[self.pos + 2].val.lower() == "float"
                and self.tokens[self.pos + 3].kind == "IDENT"
                and self.tokens[self.pos + 3].val.lower() == "buffer"
            ):
                self.consume("IDENT")
                self.consume("IDENT")
                self.consume("IDENT")
                self.consume("IDENT")
                return ListFromFloatBufferExpr(target=self.parse_unary())

            if (
                t.val.lower() == "dot"
                and self.pos + 2 < len(self.tokens)
                and self.tokens[self.pos + 1].kind == "IDENT"
                and self.tokens[self.pos + 1].val.lower() == "product"
                and self.tokens[self.pos + 2].kind == "IDENT"
                and self.tokens[self.pos + 2].val.lower() == "of"
            ):
                self.consume("IDENT")
                self.consume("IDENT")
                self.consume("IDENT")
                left_e = self.parse_add()
                and_tok = self.consume("IDENT")
                if and_tok.val.lower() != "and":
                    raise LLMProviderError(f"Expected 'and' in dot product expression, got {and_tok.val!r}")
                right_e = self.parse_add()
                return FloatBufferDotExpr(left=left_e, right=right_e)

            if (
                t.val.lower() == "sum"
                and self.pos + 3 < len(self.tokens)
                and self.tokens[self.pos + 1].kind == "IDENT"
                and self.tokens[self.pos + 1].val.lower() == "of"
                and self.tokens[self.pos + 2].kind == "IDENT"
                and self.tokens[self.pos + 2].val.lower() == "float"
                and self.tokens[self.pos + 3].kind == "IDENT"
                and self.tokens[self.pos + 3].val.lower() == "buffer"
            ):
                self.consume("IDENT")
                self.consume("IDENT")
                self.consume("IDENT")
                self.consume("IDENT")
                return FloatBufferSumExpr(target=self.parse_unary())

            if (
                t.val.lower() == "float"
                and t.val not in self.symbols
                and self.pos + 1 < len(self.tokens)
                and self.tokens[self.pos + 1].kind == "IDENT"
                and self.tokens[self.pos + 1].val.lower() in ("of", "from")
            ):
                self.consume("IDENT")
                self.consume("IDENT")
                tgt_e = self.parse_unary()
                return FloatOfExpr(target=tgt_e)

            if (
                self._is_unshadowed_keyword(t)
                and t.val.lower() == "int"
                and self.pos + 1 < len(self.tokens)
                and self.tokens[self.pos + 1].kind == "IDENT"
                and self.tokens[self.pos + 1].val.lower() in ("of", "from")
            ):
                self.consume("IDENT")
                self.consume("IDENT")
                tgt_e = self.parse_unary()
                return IntOfExpr(target=tgt_e)

            if (
                t.val.lower() == "number"
                and t.val not in self.symbols
                and self.pos + 1 < len(self.tokens)
                and self.tokens[self.pos + 1].kind == "IDENT"
                and self.tokens[self.pos + 1].val.lower() in ("of", "from")
            ):
                self.consume("IDENT")
                self.consume("IDENT")
                tgt_e = self.parse_unary()
                return NumberOfExpr(target=tgt_e)

            if (
                t.val.lower() in ("character", "char")
                and t.val not in self.symbols
                and self.pos + 1 < len(self.tokens)
                and self.tokens[self.pos + 1].kind == "IDENT"
                and self.tokens[self.pos + 1].val.lower() in ("of", "from")
            ):
                self.consume("IDENT")
                self.consume("IDENT")
                tgt_e = self.parse_unary()
                return CharacterOfExpr(target=tgt_e)

            if (
                t.val.lower() == "sha256"
                and t.val not in self.symbols
                and self.pos + 1 < len(self.tokens)
                and self.tokens[self.pos + 1].kind == "IDENT"
                and self.tokens[self.pos + 1].val.lower() in ("of", "from")
            ):
                self.consume("IDENT")
                self.consume("IDENT")
                if (
                    (nxt_f := self.peek())
                    and nxt_f.kind == "IDENT"
                    and nxt_f.val.lower() == "file"
                    and self.pos + 1 < len(self.tokens)
                    and not (
                        self.tokens[self.pos + 1].kind == "OP"
                        and self.tokens[self.pos + 1].val in (",", ")", "]", "==", "!=", "+", "-", "*", "/", "//", "%", "<", "<=", ">", ">=")
                    )
                    and not (
                        self.tokens[self.pos + 1].kind == "IDENT"
                        and self.tokens[self.pos + 1].val in ("and", "or", "is", "has", "contains")
                    )
                ):
                    self.consume("IDENT")
                    fp_e = self.parse_unary()
                    return Sha256FileExpr(filepath=fp_e)
                tgt_e = self.parse_unary()
                return Sha256Expr(target=tgt_e)

            if (
                t.val.lower() == "bytes"
                and self.pos + 3 < len(self.tokens)
                and self.tokens[self.pos + 1].kind == "IDENT"
                and self.tokens[self.pos + 1].val.lower() == "from"
                and self.tokens[self.pos + 2].kind == "IDENT"
                and self.tokens[self.pos + 2].val.lower() == "float"
                and self.tokens[self.pos + 3].kind == "IDENT"
                and self.tokens[self.pos + 3].val.lower() == "buffer"
            ):
                self.consume("IDENT")
                self.consume("IDENT")
                self.consume("IDENT")
                self.consume("IDENT")
                return BytesFromFloatBufferExpr(target=self.parse_unary())

            if (
                t.val.lower() == "bytes"
                and t.val not in self.symbols
                and not (self.func_returns and t.val in self.func_returns)
                and self.pos + 2 < len(self.tokens)
                and self.tokens[self.pos + 1].kind == "IDENT"
                and self.tokens[self.pos + 1].val.lower() == "of"
                and self.tokens[self.pos + 2].kind == "IDENT"
                and self.tokens[self.pos + 2].val.lower() == "size"
            ):
                self.consume("IDENT")
                self.consume("IDENT")
                self.consume("IDENT")
                return BytesOfSizeExpr(size=self.parse_unary())

            if (
                t.val.lower() == "bytes"
                and t.val not in self.symbols
                and not (self.func_returns and t.val in self.func_returns)
                and self.pos + 2 < len(self.tokens)
                and self.tokens[self.pos + 1].kind == "IDENT"
                and self.tokens[self.pos + 1].val.lower() == "from"
                and self.tokens[self.pos + 2].kind == "IDENT"
                and self.tokens[self.pos + 2].val.lower() in ("string", "list")
            ):
                self.consume("IDENT")
                self.consume("IDENT")
                src_kind = self.consume("IDENT").val.lower()
                tgt_e = self.parse_unary()
                if src_kind == "string":
                    return BytesFromStringExpr(target=tgt_e)
                return BytesFromListExpr(target=tgt_e)

            if (
                t.val.lower() == "string"
                and t.val not in self.symbols
                and not (self.func_returns and t.val in self.func_returns)
                and self.pos + 2 < len(self.tokens)
                and self.tokens[self.pos + 1].kind == "IDENT"
                and self.tokens[self.pos + 1].val.lower() == "from"
                and self.tokens[self.pos + 2].kind == "IDENT"
                and self.tokens[self.pos + 2].val.lower() == "bytes"
            ):
                self.consume("IDENT")
                self.consume("IDENT")
                self.consume("IDENT")
                return StringFromBytesExpr(target=self.parse_unary())

            if (
                t.val.lower() == "hex"
                and t.val not in self.symbols
                and not (self.func_returns and t.val in self.func_returns)
                and self.pos + 2 < len(self.tokens)
                and self.tokens[self.pos + 1].kind == "IDENT"
                and self.tokens[self.pos + 1].val.lower() == "of"
                and self.tokens[self.pos + 2].kind == "IDENT"
                and self.tokens[self.pos + 2].val.lower() == "bytes"
            ):
                self.consume("IDENT")
                self.consume("IDENT")
                self.consume("IDENT")
                return BytesToHexExpr(target=self.parse_unary())

            if (
                t.val.lower() == "base64"
                and t.val not in self.symbols
                and not (self.func_returns and t.val in self.func_returns)
                and self.pos + 1 < len(self.tokens)
                and self.tokens[self.pos + 1].kind == "IDENT"
                and self.tokens[self.pos + 1].val.lower() in ("encode", "decode")
            ):
                self.consume("IDENT")
                op_kw = self.consume("IDENT").val.lower()
                tgt_e = self.parse_unary()
                if op_kw == "encode":
                    return Base64EncodeExpr(target=tgt_e)
                return Base64DecodeExpr(target=tgt_e)

            if (
                t.val.lower() == "read"
                and t.val not in self.symbols
                and not (self.func_returns and t.val in self.func_returns)
                and self.pos + 3 < len(self.tokens)
                and self.tokens[self.pos + 1].kind == "IDENT"
                and self.tokens[self.pos + 1].val.lower() == "bytes"
                and self.tokens[self.pos + 2].kind == "IDENT"
                and self.tokens[self.pos + 2].val.lower() == "from"
                and self.tokens[self.pos + 3].kind == "IDENT"
                and self.tokens[self.pos + 3].val.lower() == "file"
            ):
                self.consume("IDENT")
                self.consume("IDENT")
                self.consume("IDENT")
                self.consume("IDENT")
                return ReadFileBytesExpr(filepath=self.parse_unary())

            if (
                t.val.lower() == "read"
                and t.val not in self.symbols
                and not (self.func_returns and t.val in self.func_returns)
                and self.pos + 1 < len(self.tokens)
                and not (
                    self.tokens[self.pos + 1].kind == "IDENT"
                    and self.tokens[self.pos + 1].val.lower() in ("string", "lines", "json", "line", "key", "int", "float", "bool", "bytes")
                )
            ):
                saved_pos = self.pos
                try:
                    self.consume("IDENT")
                    cnt_e = self.parse_add()
                    if (
                        self.pos + 2 < len(self.tokens)
                        and self.tokens[self.pos].kind == "IDENT"
                        and self.tokens[self.pos].val.lower() == "bytes"
                        and self.tokens[self.pos + 1].kind == "IDENT"
                        and self.tokens[self.pos + 1].val.lower() == "from"
                        and self.tokens[self.pos + 2].kind == "IDENT"
                        and self.tokens[self.pos + 2].val.lower() == "file"
                    ):
                        self.consume("IDENT")
                        self.consume("IDENT")
                        self.consume("IDENT")
                        fp_e = self.parse_add()
                        at_tok = self.consume("IDENT")
                        if at_tok.val.lower() != "at":
                            raise LLMProviderError(f"Expected 'at' in read bytes chunk expression, got {at_tok.val!r}")
                        off_e = self.parse_unary()
                        return ReadFileBytesChunkExpr(count=cnt_e, filepath=fp_e, offset=off_e)
                except LLMProviderError:
                    pass
                self.pos = saved_pos

            if (
                t.val.lower() in ("text", "string")
                and t.val not in self.symbols
                and self.pos + 1 < len(self.tokens)
                and self.tokens[self.pos + 1].kind == "IDENT"
                and self.tokens[self.pos + 1].val.lower() in ("of", "from")
            ):
                self.consume("IDENT")
                self.consume("IDENT")
                tgt_e = self.parse_unary()
                return FormatIntExpr(target=tgt_e)

            if (
                t.val.lower() == "format"
                and t.val not in self.symbols
                and not (self.func_returns and t.val in self.func_returns)
            ):
                self.consume("IDENT")
                tgt_e = self.parse_add()
                with_tok = self.consume("IDENT")
                if with_tok.val.lower() != "with":
                    raise LLMProviderError(f"Expected 'with' in format expression, got {with_tok.val!r}")
                dec_e = self.parse_add()
                dec_tok = self.consume("IDENT")
                if dec_tok.val.lower() not in ("decimals", "decimal"):
                    raise LLMProviderError(f"Expected 'decimals' in format expression, got {dec_tok.val!r}")
                return FormatFloatExpr(target=tgt_e, decimals=dec_e)

            if (
                t.val.lower() == "current"
                and t.val not in self.symbols
                and self.pos + 2 < len(self.tokens)
                and self.tokens[self.pos + 1].kind == "IDENT"
                and self.tokens[self.pos + 1].val.lower() == "epoch"
                and self.tokens[self.pos + 2].kind == "IDENT"
                and self.tokens[self.pos + 2].val.lower() in ("seconds", "second")
            ):
                self.consume("IDENT")
                self.consume("IDENT")
                self.consume("IDENT")
                return CurrentEpochExpr()

            if (
                t.val.lower() == "environment"
                and t.val not in self.symbols
                and self.pos + 1 < len(self.tokens)
                and self.tokens[self.pos + 1].kind == "IDENT"
                and self.tokens[self.pos + 1].val.lower() in ("variable", "var")
            ):
                self.consume("IDENT")
                self.consume("IDENT")
                v_expr = self.parse_postfix()
                dflt = None
                if self._peek_or_else():
                    self.consume("IDENT")
                    self.consume("IDENT")
                    dflt = self.parse_or_else()
                return EnvVarExpr(var_name=v_expr, default_val=dflt)

            if t.val in ("true", "True"):
                self.consume()
                return LiteralExpr(value=True, data_type="Bool")
            if t.val in ("false", "False"):
                self.consume()
                return LiteralExpr(value=False, data_type="Bool")
            if t.val == "length":
                self.consume()
                if (nxt := self.peek()) and nxt.kind == "IDENT" and nxt.val == "of":
                    self.consume()
                is_set = False
                if (
                    (nxt := self.peek())
                    and nxt.kind == "IDENT"
                    and nxt.val == "set"
                    and self.pos + 1 < len(self.tokens)
                    and self.tokens[self.pos + 1].kind in ("IDENT", "STRING", "OP")
                    and self.tokens[self.pos + 1].val not in (
                        "+", "-", "*", "/", "//", "%", "==", "!=", "<", "<=", ">", ">=", ",", ")", "]"
                    )
                ):
                    self.consume()
                    is_set = True
                elif (
                    (nxt := self.peek())
                    and nxt.kind == "IDENT"
                    and nxt.val.lower() == "float"
                    and self.pos + 2 < len(self.tokens)
                    and self.tokens[self.pos + 1].kind == "IDENT"
                    and self.tokens[self.pos + 1].val.lower() == "buffer"
                    and self.tokens[self.pos + 2].kind in ("IDENT", "STRING", "OP")
                    and self.tokens[self.pos + 2].val.lower() not in (
                        "from", "of", "+", "-", "*", "/", "//", "%", "==", "!=", "<", "<=", ">", ">=", ",", ")", "]"
                    )
                ):
                    self.consume()
                    self.consume()
                    target = self.parse_unary()
                    return FloatBufferLengthExpr(target=target)
                elif (
                    (nxt := self.peek())
                    and nxt.kind == "IDENT"
                    and nxt.val.lower() == "bytes"
                    and self.pos + 1 < len(self.tokens)
                    and self.tokens[self.pos + 1].kind in ("IDENT", "STRING", "OP")
                    and self.tokens[self.pos + 1].val.lower() not in (
                        "from", "of", "and", "or", "is", "contains", "starts", "ends", "within",
                        "+", "-", "*", "/", "//", "%", "==", "!=", "<", "<=", ">", ">=", ",", ")", "]"
                    )
                ):
                    self.consume()
                    target = self.parse_unary()
                    return BytesLengthExpr(target=target)
                elif (
                    (nxt := self.peek())
                    and nxt.kind == "IDENT"
                    and nxt.val == "string"
                    and self.pos + 1 < len(self.tokens)
                    and self.tokens[self.pos + 1].kind in ("IDENT", "STRING", "OP")
                    and self.tokens[self.pos + 1].val not in (
                        "+", "-", "*", "/", "//", "%", "==", "!=", "<", "<=", ">", ">=", ",", ")", "]"
                    )
                ):
                    self.consume()
                    target = self.parse_unary()
                    return StringLengthExpr(target=target)
                target = self.parse_unary()
                if is_set:
                    return SetLengthExpr(target=target)
                guessed_t = self.symbols.get(target.name, "") if isinstance(target, VarRefExpr) else ""
                if not guessed_t:
                    try:
                        guessed_t = _guess_expr_type(target, self.symbols, self.func_returns, self.records)
                    except LLMProviderError:
                        guessed_t = ""
                if guessed_t.startswith("Set<"):
                    return SetLengthExpr(target=target)
                if guessed_t == "Bytes":
                    return BytesLengthExpr(target=target)
                if guessed_t == "FloatBuffer":
                    return FloatBufferLengthExpr(target=target)
                if guessed_t == "String":
                    return StringLengthExpr(target=target)
                return ListLengthExpr(target=target)

            if (
                t.val.lower() in ("upper", "uppercase", "lower", "lowercase", "trim")
                and t.val not in self.symbols
                and not (self.func_returns and t.val in self.func_returns)
                and not (self.records and t.val in self.records)
                and self.pos + 1 < len(self.tokens)
            ):
                verb = self.consume("IDENT").val.lower()
                if (nxt := self.peek()) and nxt.kind == "IDENT" and nxt.val.lower() == "of":
                    self.consume("IDENT")
                target = self.parse_unary()
                if verb in ("upper", "uppercase"):
                    return StringUpperExpr(target=target)
                if verb in ("lower", "lowercase"):
                    return StringLowerExpr(target=target)
                return StringTrimExpr(target=target)

            if (
                t.val.lower() == "replace"
                and t.val not in self.symbols
                and not (self.func_returns and t.val in self.func_returns)
                and self.pos + 1 < len(self.tokens)
            ):
                self.consume("IDENT")
                old_e = self.parse_add()
                sep_tok = self.consume("IDENT")
                if sep_tok.val.lower() == "with":
                    new_e = self.parse_add()
                    in_tok = self.consume("IDENT")
                    if in_tok.val.lower() != "in":
                        raise LLMProviderError(f"Expected 'in' in replace expression, got {in_tok.val!r}")
                    tgt_e = self.parse_unary()
                    return StringReplaceExpr(target=tgt_e, old=old_e, new=new_e)
                if sep_tok.val.lower() == "in":
                    tgt_e = self.parse_add()
                    with_tok = self.consume("IDENT")
                    if with_tok.val.lower() != "with":
                        raise LLMProviderError(f"Expected 'with' in replace expression, got {with_tok.val!r}")
                    new_e = self.parse_unary()
                    return StringReplaceExpr(target=tgt_e, old=old_e, new=new_e)
                raise LLMProviderError(f"Expected 'with' or 'in' in replace expression, got {sep_tok.val!r}")

            if (
                t.val.lower() == "split"
                and t.val not in self.symbols
                and not (self.func_returns and t.val in self.func_returns)
                and self.pos + 1 < len(self.tokens)
                and not (self.tokens[self.pos + 1].kind == "OP" and self.tokens[self.pos + 1].val == "(")
            ):
                self.consume("IDENT")
                tgt_e = self.parse_unary()
                by_tok = self.consume("IDENT")
                if by_tok.val.lower() not in ("by", "on", "with"):
                    raise LLMProviderError(f"Expected 'by', 'on', or 'with' in split expression, got {by_tok.val!r}")
                sep_e = self.parse_unary()
                return StringSplitExpr(target=tgt_e, separator=sep_e)

            if (
                t.val.lower() == "join"
                and t.val not in self.symbols
                and not (self.func_returns and t.val in self.func_returns)
                and self.pos + 1 < len(self.tokens)
                and not (self.tokens[self.pos + 1].kind == "OP" and self.tokens[self.pos + 1].val == "(")
            ):
                self.consume("IDENT")
                items_e = self.parse_unary()
                with_tok = self.consume("IDENT")
                if with_tok.val.lower() not in ("with", "by"):
                    raise LLMProviderError(f"Expected 'with' or 'by' in join expression, got {with_tok.val!r}")
                sep_e = self.parse_unary()
                return StringJoinExpr(items=items_e, separator=sep_e)

            if (
                t.val.lower() == "indexof"
                and t.val not in self.symbols
                and not (self.func_returns and t.val in self.func_returns)
                and self.pos + 1 < len(self.tokens)
                and not (self.tokens[self.pos + 1].kind == "OP" and self.tokens[self.pos + 1].val == "(")
            ) or (
                t.val.lower() == "index"
                and self.pos + 1 < len(self.tokens)
                and self.tokens[self.pos + 1].kind == "IDENT"
                and self.tokens[self.pos + 1].val.lower() == "of"
            ):
                if t.val.lower() == "index":
                    self.consume("IDENT")
                    self.consume("IDENT")
                else:
                    self.consume("IDENT")
                sub_e = self.parse_add()
                in_tok = self.consume("IDENT")
                if in_tok.val.lower() != "in":
                    raise LLMProviderError(f"Expected 'in' in index of expression, got {in_tok.val!r}")
                tgt_e = self.parse_unary()
                return StringIndexOfExpr(target=tgt_e, substring=sub_e)

            if (
                t.val.lower() in ("char", "character")
                and self.pos + 1 < len(self.tokens)
                and self.tokens[self.pos + 1].kind == "IDENT"
                and self.tokens[self.pos + 1].val.lower() == "at"
            ):
                self.consume("IDENT")
                self.consume("IDENT")
                idx_e = self.parse_add()
                of_tok = self.consume("IDENT")
                if of_tok.val.lower() not in ("of", "in"):
                    raise LLMProviderError(f"Expected 'of' or 'in' in char at expression, got {of_tok.val!r}")
                tgt_e = self.parse_unary()
                return StringCharAtExpr(target=tgt_e, index=idx_e)

            if (
                t.val.lower() == "slice"
                and t.val not in self.symbols
                and not (self.func_returns and t.val in self.func_returns)
                and self.pos + 1 < len(self.tokens)
                and not (self.tokens[self.pos + 1].kind == "OP" and self.tokens[self.pos + 1].val == "(")
            ):
                self.consume("IDENT")
                explicit_bytes = False
                explicit_fbuf = False
                if (
                    (nxt_fb := self.peek())
                    and nxt_fb.kind == "IDENT"
                    and nxt_fb.val.lower() == "float"
                    and self.pos + 2 < len(self.tokens)
                    and self.tokens[self.pos + 1].kind == "IDENT"
                    and self.tokens[self.pos + 1].val.lower() == "buffer"
                    and not (
                        self.tokens[self.pos + 2].kind == "IDENT"
                        and self.tokens[self.pos + 2].val.lower() in ("from", "of")
                    )
                ):
                    self.consume("IDENT")
                    self.consume("IDENT")
                    explicit_fbuf = True
                elif (
                    (nxt_b := self.peek())
                    and nxt_b.kind == "IDENT"
                    and nxt_b.val.lower() == "bytes"
                    and self.pos + 1 < len(self.tokens)
                    and not (
                        self.tokens[self.pos + 1].kind == "IDENT"
                        and self.tokens[self.pos + 1].val.lower() in ("from", "of")
                    )
                ):
                    self.consume("IDENT")
                    explicit_bytes = True
                tgt_e = self.parse_add()
                from_tok = self.consume("IDENT")
                if from_tok.val.lower() != "from":
                    raise LLMProviderError(f"Expected 'from' in slice expression, got {from_tok.val!r}")
                start_e = self.parse_add()
                to_tok = self.consume("IDENT")
                if to_tok.val.lower() != "to":
                    raise LLMProviderError(f"Expected 'to' in slice expression, got {to_tok.val!r}")
                end_e = self.parse_add()
                if explicit_fbuf:
                    return FloatBufferSliceExpr(target=tgt_e, start=start_e, end=end_e)
                if explicit_bytes:
                    return BytesSliceExpr(target=tgt_e, start=start_e, end=end_e)
                try:
                    guessed_t = _guess_expr_type(tgt_e, self.symbols, self.func_returns, self.records)
                    if guessed_t == "Bytes":
                        return BytesSliceExpr(target=tgt_e, start=start_e, end=end_e)
                    if guessed_t == "FloatBuffer":
                        return FloatBufferSliceExpr(target=tgt_e, start=start_e, end=end_e)
                except LLMProviderError:
                    pass
                return StringSliceExpr(target=tgt_e, start=start_e, end=end_e)

            if (
                t.val == "file"
                and self.pos + 1 < len(self.tokens)
                and self.tokens[self.pos + 1].kind == "IDENT"
                and self.tokens[self.pos + 1].val == "exists"
            ):
                self.consume("IDENT", "file")
                self.consume("IDENT", "exists")
                fp = self.parse_postfix()
                return FileExistsExpr(filepath=fp)

            if (
                t.val.lower() == "file"
                and self.pos + 1 < len(self.tokens)
                and self.tokens[self.pos + 1].kind == "IDENT"
                and self.tokens[self.pos + 1].val.lower() == "stat"
            ):
                self.consume("IDENT")
                self.consume("IDENT")
                return FileStatExpr(filepath=self.parse_unary())

            if (
                self._is_unshadowed_keyword(t)
                and t.val.lower() == "read"
                and self.pos + 1 < len(self.tokens)
                and self.tokens[self.pos + 1].kind == "IDENT"
                and self.tokens[self.pos + 1].val.lower() == "key"
            ):
                self.consume("IDENT")
                self.consume("IDENT")
                if (
                    (nxt := self.peek())
                    and nxt.kind == "IDENT"
                    and nxt.val.lower() == "within"
                ):
                    self.consume("IDENT")
                    start_idx = self.pos
                    depth = 0
                    end_idx = -1
                    for scan in range(start_idx, len(self.tokens)):
                        tok = self.tokens[scan]
                        if tok.kind == "OP" and tok.val in ("(", "[", "{"):
                            depth += 1
                        elif tok.kind == "OP" and tok.val in (")", "]", "}"):
                            if depth == 0:
                                break
                            depth -= 1
                        elif (
                            depth == 0
                            and tok.kind == "IDENT"
                            and tok.val.lower() == "milliseconds"
                        ):
                            end_idx = scan
                            break
                    if end_idx == -1:
                        raise LLMProviderError(
                            "Expected 'milliseconds' in 'read key within ... milliseconds' expression"
                        )
                    if end_idx == start_idx:
                        raise LLMProviderError(
                            "Expected timeout expression between 'within' and 'milliseconds' in 'read key within'"
                        )
                    timeout_tokens = self.tokens[start_idx:end_idx]
                    timeout_expr = _ExprParser(
                        timeout_tokens, self.symbols, self.func_returns, self.records
                    ).parse()
                    self.pos = end_idx + 1
                    return ReadKeyExpr(timeout_ms=timeout_expr)
                return ReadKeyExpr(timeout_ms=None)

            if (
                t.val == "read"
                and self.pos + 2 < len(self.tokens)
                and self.tokens[self.pos + 1].kind == "IDENT"
                and self.tokens[self.pos + 1].val.lower() == "json"
                and self.tokens[self.pos + 2].kind == "IDENT"
                and self.tokens[self.pos + 2].val.lower() == "file"
            ):
                self.consume("IDENT")
                self.consume("IDENT")
                self.consume("IDENT")
                fp = self.parse_postfix()
                self.consume("IDENT", "as")
                self.consume("IDENT", "List")
                self.consume("OP", "<")
                el_tok = self.consume("IDENT")
                self.consume("OP", ">")
                if el_tok.val not in ("Int", "Float", "String", "Bool"):
                    raise LLMProviderError(
                        f"Unsupported JSON list element type {el_tok.val!r}; expected Int, Float, String, or Bool"
                    )
                dflt = None
                if self._peek_or_else():
                    self.consume("IDENT")
                    self.consume("IDENT")
                    dflt = self.parse_add()
                return ReadJsonListExpr(
                    filepath=fp,
                    element_type=cast(Literal["Int", "Float", "String", "Bool"], el_tok.val),
                    explicit_type=True,
                    default_val=dflt,
                )

            if (
                t.val.lower() == "read"
                and self.pos + 2 < len(self.tokens)
                and self.tokens[self.pos + 1].kind == "IDENT"
                and self.tokens[self.pos + 1].val.lower() == "json"
                and self.tokens[self.pos + 2].kind == "IDENT"
                and self.tokens[self.pos + 2].val.lower() in ("record", "records")
            ):
                self.consume("IDENT")
                self.consume("IDENT")
                rec_kind_tok = self.consume("IDENT")
                is_records = (rec_kind_tok.val.lower() == "records")
                rec_name = self.consume("IDENT").val
                from_tok = self.consume("IDENT")
                if from_tok.val.lower() != "from":
                    raise LLMProviderError(f"Expected 'from' after record name, got {from_tok.val!r}")
                file_tok = self.consume("IDENT")
                if file_tok.val.lower() != "file":
                    raise LLMProviderError(f"Expected 'file' after 'from', got {file_tok.val!r}")
                fp = self.parse_postfix()
                dflt = None
                if self._peek_or_else():
                    self.consume("IDENT")
                    self.consume("IDENT")
                    dflt = self.parse_add()
                if is_records:
                    return ReadJsonRecordsExpr(record_name=rec_name, filepath=fp, default_val=dflt)
                else:
                    return ReadJsonRecordExpr(record_name=rec_name, filepath=fp, default_val=dflt)

            if (
                t.val == "read"
                and self.pos + 3 < len(self.tokens)
                and self.tokens[self.pos + 1].kind == "IDENT"
                and self.tokens[self.pos + 1].val == "string"
                and self.tokens[self.pos + 2].kind == "IDENT"
                and self.tokens[self.pos + 2].val == "from"
                and self.tokens[self.pos + 3].kind == "IDENT"
                and self.tokens[self.pos + 3].val == "file"
            ):
                self.consume("IDENT", "read")
                self.consume("IDENT", "string")
                self.consume("IDENT", "from")
                self.consume("IDENT", "file")
                fp = self.parse_postfix()
                dflt = None
                if self._peek_or_else():
                    self.consume("IDENT")
                    self.consume("IDENT")
                    dflt = self.parse_add()
                return ReadFileStringExpr(filepath=fp, default_val=dflt)

            if (
                t.val == "read"
                and self.pos + 3 < len(self.tokens)
                and self.tokens[self.pos + 1].kind == "IDENT"
                and self.tokens[self.pos + 1].val == "lines"
                and self.tokens[self.pos + 2].kind == "IDENT"
                and self.tokens[self.pos + 2].val == "from"
                and self.tokens[self.pos + 3].kind == "IDENT"
                and self.tokens[self.pos + 3].val == "file"
            ):
                self.consume("IDENT", "read")
                self.consume("IDENT", "lines")
                self.consume("IDENT", "from")
                self.consume("IDENT", "file")
                fp = self.parse_postfix()
                dflt = None
                if self._peek_or_else():
                    self.consume("IDENT")
                    self.consume("IDENT")
                    dflt = self.parse_add()
                return ReadFileLinesExpr(filepath=fp, default_val=dflt)

            if (
                self._is_unshadowed_keyword(t)
                and t.val.lower() == "read"
                and self.pos + 1 < len(self.tokens)
                and self.tokens[self.pos + 1].kind == "IDENT"
            ):
                nxt_tok = self.tokens[self.pos + 1]
                if nxt_tok.val.lower() == "line":
                    self.consume("IDENT")
                    self.consume("IDENT")
                    if self._peek_or_else():
                        self.consume("IDENT")
                        self.consume("IDENT")
                        return ReadLineOptExpr(prompt="", default_val=self.parse_or_else())
                    return ReadInputExpr(
                        prompt=self._parse_optional_read_prompt(),
                        target_type="String",
                    )
                if nxt_tok.val in ("Int", "Float", "Bool", "String"):
                    self.consume("IDENT")
                    t_type = cast(
                        Literal["Int", "Float", "Bool", "String"],
                        self.consume("IDENT").val,
                    )
                    return ReadInputExpr(
                        prompt=self._parse_optional_read_prompt(),
                        target_type=t_type,
                    )

            if (
                self._is_unshadowed_keyword(t)
                and t.val.lower() == "run"
                and self.pos + 1 < len(self.tokens)
                and self.tokens[self.pos + 1].kind == "IDENT"
                and self.tokens[self.pos + 1].val.lower() in ("command", "interactive")
            ):
                self.consume("IDENT")
                mode = self.consume("IDENT").val.lower()
                argv_expr = self._parse_prefix_arg()
                if mode == "command":
                    return RunCommandExpr(argv=argv_expr)
                return RunInteractiveExpr(argv=argv_expr)

            if (
                self._is_unshadowed_keyword(t)
                and t.val.lower() == "current"
                and self.pos + 1 < len(self.tokens)
                and self.tokens[self.pos + 1].kind == "IDENT"
                and self.tokens[self.pos + 1].val.lower() == "directory"
            ):
                self.consume("IDENT")
                self.consume("IDENT")
                return CurrentDirExpr()

            if (
                self._is_unshadowed_keyword(t)
                and t.val.lower() == "try"
                and self.pos + 2 < len(self.tokens)
                and self.tokens[self.pos + 1].kind == "IDENT"
                and self.tokens[self.pos + 1].val.lower() == "change"
                and self.tokens[self.pos + 2].kind == "IDENT"
                and self.tokens[self.pos + 2].val.lower() == "directory"
            ):
                self.consume("IDENT")
                self.consume("IDENT")
                self.consume("IDENT")
                path_expr = self._parse_prefix_arg()
                return TryChangeDirExpr(path=path_expr)

            if (
                t.val == "list"
                and self.pos + 2 < len(self.tokens)
                and self.tokens[self.pos + 1].kind == "IDENT"
                and self.tokens[self.pos + 1].val == "files"
                and self.tokens[self.pos + 2].kind == "IDENT"
                and self.tokens[self.pos + 2].val == "in"
            ):
                self.consume("IDENT", "list")
                self.consume("IDENT", "files")
                self.consume("IDENT", "in")
                p = self.parse_postfix()
                return ListFilesExpr(path=p)

            if (
                t.val == "argument"
                and self.pos + 1 < len(self.tokens)
            ):
                if (
                    self.tokens[self.pos + 1].kind == "IDENT"
                    and self.tokens[self.pos + 1].val == "count"
                ):
                    self.consume("IDENT", "argument")
                    self.consume("IDENT", "count")
                    return ArgCountExpr()
                self.consume("IDENT", "argument")
                idx_expr = self.parse_unary()
                return ArgAtExpr(index=idx_expr)

            ident = self.consume("IDENT").val
            if (nxt := self.peek()) and nxt.kind == "OP" and nxt.val == "(":
                self.consume("OP", "(")
                # Check for named field arguments: ident(foo=..., bar=...)
                is_record_ctor = False
                if (
                    (p0 := self.peek())
                    and p0.kind == "IDENT"
                    and self.pos + 1 < len(self.tokens)
                    and self.tokens[self.pos + 1].kind == "OP"
                    and self.tokens[self.pos + 1].val == "="
                ):
                    is_record_ctor = True
                if is_record_ctor:
                    fields: list[RecordFieldInit] = []
                    while not ((c := self.peek()) and c.kind == "OP" and c.val == ")"):
                        f_name = self.consume("IDENT").val
                        self.consume("OP", "=")
                        f_val = self.parse_or()
                        fields.append(RecordFieldInit(name=f_name, value=f_val))
                        if (c := self.peek()) and c.kind == "OP" and c.val == ",":
                            self.consume("OP", ",")
                    self.consume("OP", ")")
                    return RecordLiteralExpr(record_name=ident, fields=fields)

                args: list[IRExpr] = []
                if not ((c := self.peek()) and c.kind == "OP" and c.val == ")"):
                    args.append(self.parse_or())
                    while (c := self.peek()) and c.kind == "OP" and c.val == ",":
                        self.consume("OP", ",")
                        args.append(self.parse_or())
                self.consume("OP", ")")
                if ident in MATH_FUNC_NAMES:
                    return MathFuncExpr(func=cast(MathFuncName, ident), args=args)
                return CallExpr(func_name=ident, args=args)

            return VarRefExpr(name=ident)

        raise LLMProviderError(f"Unexpected token in expression: {t.val!r}")


def _parse_expr(
    raw: str,
    symbols: dict[str, MemeType] | None = None,
    func_returns: dict[str, MemeType] | None = None,
    records: dict[str, dict[str, MemeType]] | None = None,
) -> IRExpr:
    s = _strip_inline_comment(raw).strip()

    # Special English phrase expressions
    m_empty = re.fullmatch(
        r"empty\s+List<(.+)>", s
    )
    if m_empty:
        el_t = _normalize_type(m_empty.group(1))
        if not _is_valid_type(el_t, records):
            raise LLMProviderError(f"Unknown list element type {el_t!r} in {s!r}")
        return ListLiteralExpr(elements=[], element_type=cast(MemeType, el_t))

    m_empty_map = re.fullmatch(
        r"empty\s+(Map<.+>)", s
    )
    if m_empty_map:
        mt = _map_types_of(_normalize_type(m_empty_map.group(1)))
        if mt is None or not _is_valid_type(mt[0], records) or not _is_valid_type(mt[1], records):
            raise LLMProviderError(f"Invalid map type in {s!r}")
        return MapLiteralExpr(
            key_type=mt[0],
            value_type=mt[1],
            entries=[],
        )

    m_empty_set = re.fullmatch(
        r"empty\s+(?:set\s+of\s+(.+)|Set<(.+)>)", s, flags=re.IGNORECASE
    )
    if m_empty_set:
        raw_el = m_empty_set.group(1) or m_empty_set.group(2)
        el_t = _normalize_type(raw_el)
        if not _is_valid_type(el_t, records):
            raise LLMProviderError(f"Unknown set element type {el_t!r} in {s!r}")
        return EmptySetExpr(element_type=cast(MemeType, el_t))

    if re.fullmatch(r"current\s+epoch\s+seconds?", s, flags=re.IGNORECASE):
        return CurrentEpochExpr()

    m_env = re.fullmatch(
        r"environment\s+variable\s+(.+?)(?:\s+or\s+else\s+(.+))?",
        s,
        flags=re.IGNORECASE,
    )
    if m_env:
        v_str = m_env.group(1)
        dflt_str = m_env.group(2)
        v_expr = _parse_expr(v_str, symbols, func_returns, records)
        dflt_expr = _parse_expr(dflt_str, symbols, func_returns, records) if dflt_str else None
        return EnvVarExpr(var_name=v_expr, default_val=dflt_expr)

    m_read_json_record = re.fullmatch(
        r"read\s+json\s+(record|records)\s+([A-Za-z_]\w*)\s+from\s+file\s+(.+?)(?:\s+or\s+else\s+(.+))?",
        s,
        flags=re.IGNORECASE,
    )
    if m_read_json_record:
        is_records = m_read_json_record.group(1).lower() == "records"
        rec_name = m_read_json_record.group(2)
        fp_str = m_read_json_record.group(3)
        dflt_str = m_read_json_record.group(4)
        fp_expr = _parse_expr(fp_str, symbols, func_returns, records)
        dflt_expr = _parse_expr(dflt_str, symbols, func_returns, records) if dflt_str else None
        if is_records:
            return ReadJsonRecordsExpr(record_name=rec_name, filepath=fp_expr, default_val=dflt_expr)
        else:
            return ReadJsonRecordExpr(record_name=rec_name, filepath=fp_expr, default_val=dflt_expr)

    m_read_json_typed = re.fullmatch(
        r"read\s+json\s+file\s+(.+?)\s+as\s+List\s*<\s*([A-Za-z_]\w*)\s*>(?:\s+or\s+else\s+(.+))?",
        s,
        flags=re.IGNORECASE,
    )
    if m_read_json_typed:
        raw_el = m_read_json_typed.group(2)
        if raw_el not in ("Int", "Float", "String", "Bool"):
            raise LLMProviderError(
                f"Unsupported JSON list element type {raw_el!r}; expected Int, Float, String, or Bool"
            )
        fp_expr = _parse_expr(m_read_json_typed.group(1), symbols, func_returns, records)
        dflt_str = m_read_json_typed.group(3)
        dflt_expr = _parse_expr(dflt_str, symbols, func_returns, records) if dflt_str else None
        return ReadJsonListExpr(
            filepath=fp_expr,
            element_type=cast(Literal["Int", "Float", "String", "Bool"], raw_el),
            explicit_type=True,
            default_val=dflt_expr,
        )

    m_read_json = re.fullmatch(
        r"read\s+JSON\s+number\s+list\s+from\s+(.+?)(?:\s+or\s+else\s+(.+))?",
        s,
        flags=re.IGNORECASE,
    )
    if m_read_json:
        fp_expr = _parse_expr(m_read_json.group(1), symbols, func_returns, records)
        dflt_str = m_read_json.group(2)
        dflt_expr = _parse_expr(dflt_str, symbols, func_returns, records) if dflt_str else None
        return ReadJsonListExpr(
            filepath=fp_expr,
            element_type="Float",
            explicit_type=False,
            default_val=dflt_expr,
        )

    m_read_file_str = re.fullmatch(
        r"read\s+string\s+from\s+file\s+(.+?)(?:\s+or\s+else\s+(.+))?",
        s,
        flags=re.IGNORECASE,
    )
    if m_read_file_str:
        fp_expr = _parse_expr(m_read_file_str.group(1), symbols, func_returns, records)
        dflt_str = m_read_file_str.group(2)
        dflt_expr = _parse_expr(dflt_str, symbols, func_returns, records) if dflt_str else None
        return ReadFileStringExpr(
            filepath=fp_expr,
            default_val=dflt_expr,
        )

    m_read_file_lines = re.fullmatch(
        r"read\s+lines\s+from\s+file\s+(.+?)(?:\s+or\s+else\s+(.+))?",
        s,
        flags=re.IGNORECASE,
    )
    if m_read_file_lines:
        fp_expr = _parse_expr(m_read_file_lines.group(1), symbols, func_returns, records)
        dflt_str = m_read_file_lines.group(2)
        dflt_expr = _parse_expr(dflt_str, symbols, func_returns, records) if dflt_str else None
        return ReadFileLinesExpr(
            filepath=fp_expr,
            default_val=dflt_expr,
        )

    m_list_files = re.fullmatch(
        r"list\s+files\s+in\s+(.+)",
        s,
        flags=re.IGNORECASE,
    )
    if m_list_files:
        return ListFilesExpr(
            path=_parse_expr(m_list_files.group(1), symbols, func_returns, records)
        )

    m_file_exists = re.fullmatch(
        r"file\s+exists\s+(.+)",
        s,
        flags=re.IGNORECASE,
    )
    if m_file_exists:
        cand = m_file_exists.group(1)
        if not re.search(r"\b(?:and|or)\b", cand):
            return FileExistsExpr(
                filepath=_parse_expr(cand, symbols, func_returns, records)
            )

    m_rand_list = re.fullmatch(
        r"(.+?)\s+random\s+(?:integers?|numbers?)(?:\s+between\s+(.+?)\s+and\s+(.+))?",
        s,
        flags=re.IGNORECASE,
    )
    if (
        m_rand_list
        and not re.search(r"\bsecure$", m_rand_list.group(1).strip(), flags=re.IGNORECASE)
        and m_rand_list.group(1).count("(") == m_rand_list.group(1).count(")")
        and m_rand_list.group(1).count("[") == m_rand_list.group(1).count("]")
        and not (m_rand_list.group(3) and (")" in m_rand_list.group(3) and m_rand_list.group(3).count(")") > m_rand_list.group(3).count("(")))
    ):
        count_e = _parse_expr(m_rand_list.group(1), symbols, func_returns, records)
        if m_rand_list.group(2) and m_rand_list.group(3):
            lo_e = _parse_expr(m_rand_list.group(2), symbols, func_returns, records)
            hi_e = _parse_expr(m_rand_list.group(3), symbols, func_returns, records)
            return RandomListExpr(count=count_e, min_val=lo_e, max_val=hi_e, implicit_bounds=False)
        return RandomListExpr(
            count=count_e,
            min_val=LiteralExpr(value=1, data_type="Int"),
            max_val=LiteralExpr(value=100, data_type="Int"),
            implicit_bounds=True,
        )

    m_dot_rand = re.fullmatch(r"(\d+)\s*\.\s*random\s+(?:integers?|numbers?)", s, flags=re.IGNORECASE)
    if m_dot_rand:
        return RandomListExpr(
            count=LiteralExpr(value=int(m_dot_rand.group(1)), data_type="Int"),
            min_val=LiteralExpr(value=1, data_type="Int"),
            max_val=LiteralExpr(value=100, data_type="Int"),
            implicit_bounds=True,
        )

    m_rand_int = re.fullmatch(
        r"a\s+random\s+(?:integer|number)\s+between\s+(.+?)\s+and\s+(.+)",
        s,
        flags=re.IGNORECASE,
    )
    if m_rand_int and not re.search(r"==|!=|<=|>=|<|>", m_rand_int.group(2)):
        return RandomIntExpr(
            min_val=_parse_expr(m_rand_int.group(1), symbols, func_returns, records),
            max_val=_parse_expr(m_rand_int.group(2), symbols, func_returns, records),
        )

    m_read = re.fullmatch(
        r'read\s+(Int|Float|Bool|String)(?:\s+with\s+prompt\s+("(?:\\.|[^"\\])*"))?',
        s,
    )
    if m_read:
        t_type = cast(Literal["Int", "Float", "Bool", "String"], m_read.group(1))
        prompt = json.loads(m_read.group(2)) if m_read.group(2) else ""
        return ReadInputExpr(prompt=prompt, target_type=t_type)

    tokens = _tokenize_expr(s)
    return _ExprParser(tokens, symbols, func_returns, records).parse()


def _split_top_level_commas(text: str) -> list[str]:
    parts: list[str] = []
    cur: list[str] = []
    depth = 0
    in_str: str | None = None
    escape = False
    for ch in text:
        if in_str:
            cur.append(ch)
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == in_str:
                in_str = None
            continue
        if ch in ('"', "'"):
            in_str = ch
            cur.append(ch)
        elif ch in "([{<":
            depth += 1
            cur.append(ch)
        elif ch in ")]}>":
            depth = max(0, depth - 1)
            cur.append(ch)
        elif ch == "," and depth == 0:
            parts.append("".join(cur).strip())
            cur = []
        else:
            cur.append(ch)
    if cur:
        parts.append("".join(cur).strip())
    return [p for p in parts if p]


def _split_unquoted_colon(text: str) -> tuple[str, str | None]:
    cur: list[str] = []
    depth = 0
    in_str: str | None = None
    escape = False
    for idx, ch in enumerate(text):
        if in_str:
            cur.append(ch)
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == in_str:
                in_str = None
            continue
        if ch in ('"', "'"):
            in_str = ch
            cur.append(ch)
        elif ch in "([{":
            depth += 1
            cur.append(ch)
        elif ch in ")]}":
            depth = max(0, depth - 1)
            cur.append(ch)
        elif ch == ":" and depth == 0:
            before = "".join(cur).strip()
            after = text[idx + 1 :].strip()
            return before, (after if after else None)
        else:
            cur.append(ch)
    return "".join(cur).strip(), None


def _split_top_level_to(text: str) -> tuple[str, str] | None:
    """Split `<lhs> to <rhs>` at depth 0 outside strings and `slice ... from ... to ...`."""
    depth = 0
    in_str: str | None = None
    escape = False
    slice_skip = 0
    idx = 0
    n = len(text)
    while idx < n:
        ch = text[idx]
        if in_str is not None:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == in_str:
                in_str = None
            idx += 1
            continue
        if ch in ('"', "'"):
            in_str = ch
            idx += 1
            continue
        if ch in "([{":
            depth += 1
            idx += 1
            continue
        if ch in ")]}":
            depth = max(0, depth - 1)
            idx += 1
            continue
        if (
            depth == 0
            and (ch.isalpha() or ch == "_")
            and (idx == 0 or not (text[idx - 1].isalnum() or text[idx - 1] == "_"))
        ):
            end = idx + 1
            while end < n and (text[end].isalnum() or text[end] == "_"):
                end += 1
            word = text[idx:end].lower()
            is_dot_member = text[:idx].rstrip().endswith(".")
            if word == "slice" and not is_dot_member:
                slice_skip += 1
            elif word == "to" and not is_dot_member:
                if slice_skip > 0:
                    slice_skip -= 1
                else:
                    lhs = text[:idx].strip()
                    rhs = text[end:].strip()
                    return (lhs, rhs) if (lhs and rhs) else None
            idx = end
            continue
        idx += 1
    return None


def _parse_set_indexed_lhs(lhs: str) -> tuple[str, str, str | None] | None:
    """Parse `<ident>[<idx1>]` or `<ident>[<idx1>][<idx2>]` with balanced brackets."""
    m_head = re.match(r"([A-Za-z_]\w*)\s*\[", lhs)
    if not m_head:
        return None
    tgt = m_head.group(1)
    pos = m_head.end() - 1

    def _scan_bracket(start: int) -> tuple[str, int] | None:
        if start >= len(lhs) or lhs[start] != "[":
            return None
        depth = 0
        in_str: str | None = None
        escape = False
        for i in range(start, len(lhs)):
            ch = lhs[i]
            if in_str is not None:
                if escape:
                    escape = False
                elif ch == "\\":
                    escape = True
                elif ch == in_str:
                    in_str = None
                continue
            if ch in ('"', "'"):
                in_str = ch
            elif ch in "([{":
                depth += 1
            elif ch in ")]}":
                depth -= 1
                if depth == 0:
                    if ch != "]":
                        return None
                    inner = lhs[start + 1 : i].strip()
                    return (inner, i + 1) if inner else None
        return None

    first = _scan_bracket(pos)
    if first is None:
        return None
    idx1, next_pos = first
    rest = lhs[next_pos:].strip()
    if not rest:
        return tgt, idx1, None
    if not rest.startswith("["):
        return None
    second = _scan_bracket(lhs.find("[", next_pos))
    if second is None:
        return None
    idx2, end_pos = second
    if lhs[end_pos:].strip():
        return None
    return tgt, idx1, idx2


def _map_types_of(map_type: str) -> tuple[str, str] | None:
    if map_type.startswith("Map<") and map_type.endswith(">"):
        inner = map_type[4:-1]
        depth = 0
        comma = -1
        for i, ch in enumerate(inner):
            if ch == "<":
                depth += 1
            elif ch == ">":
                depth -= 1
            elif ch == "," and depth == 0:
                comma = i
                break
        if comma != -1:
            return inner[:comma].strip(), inner[comma + 1 :].strip()
    return None


def _set_type_of(set_type: str) -> str | None:
    if set_type.startswith("Set<") and set_type.endswith(">"):
        return set_type[4:-1].strip()
    return None


# ---------------------------------------------------------------------------
# Type-Inference Failure Policy (Phase 0 Task 2)
# ---------------------------------------------------------------------------
# Consistent policy across the heuristic parser: whenever an expression's type,
# collection element type, or parameter type cannot be inferred deterministically,
# raise a hard parse error (`LLMProviderError`) rather than silently defaulting
# to `Int`, `List<Int>`, `String`, or `Map<String, String>`. This guarantees that
# untyped empty literals (`[]`, `{}`), untyped function parameters, undeclared
# symbols, or invalid index/field accesses fail fast at parse time instead of
# producing bogus IR types that surface later as cryptic verifier errors.
def _guess_expr_type(
    expr: IRExpr,
    symbols: dict[str, MemeType],
    func_returns: dict[str, MemeType] | None = None,
    records: dict[str, dict[str, MemeType]] | None = None,
) -> MemeType:
    if isinstance(expr, LiteralExpr):
        return expr.data_type
    if isinstance(expr, ListLiteralExpr):
        return cast(MemeType, f"List<{expr.element_type}>")
    if isinstance(expr, RandomListExpr):
        return "List<Int>"
    if isinstance(expr, ReadJsonListExpr):
        el_t = f"List<{expr.element_type}>"
        if expr.default_val is not None and not isinstance(expr.default_val, OptionalNoneExpr):
            return cast(MemeType, el_t)
        if expr.default_val is not None:
            return cast(MemeType, f"Optional<{el_t}>")
        return cast(MemeType, el_t)
    if isinstance(expr, ReadFileLinesExpr):
        if expr.default_val is not None and not isinstance(expr.default_val, OptionalNoneExpr):
            return "List<String>"
        if expr.default_val is not None:
            return "Optional<List<String>>"
        return "List<String>"
    if isinstance(expr, ReadFileStringExpr):
        if expr.default_val is not None and not isinstance(expr.default_val, OptionalNoneExpr):
            return "String"
        if expr.default_val is not None:
            return "Optional<String>"
        return "String"
    if isinstance(expr, ReadJsonRecordExpr):
        if expr.default_val is not None and not isinstance(expr.default_val, OptionalNoneExpr):
            return expr.record_name
        return f"Optional<{expr.record_name}>"
    if isinstance(expr, ReadJsonRecordsExpr):
        if expr.default_val is not None and not isinstance(expr.default_val, OptionalNoneExpr):
            return f"List<{expr.record_name}>"
        return f"Optional<List<{expr.record_name}>>"
    if isinstance(expr, FloatOfExpr):
        return "Float"
    if isinstance(expr, IntOfExpr):
        return "Int"
    if isinstance(expr, MathConstExpr):
        return "Float"
    if isinstance(expr, MathFuncExpr):
        if expr.func in ("floor", "ceil", "round"):
            return "Int"
        if expr.func in ("abs", "min", "max", "clamp") and expr.args:
            return _infer_expr_type(expr.args[0], symbols, func_returns, records)
        return "Float"
    if isinstance(expr, CurrentEpochExpr):
        return "Int"
    if isinstance(expr, EnvVarExpr):
        if expr.default_val is not None and not isinstance(expr.default_val, OptionalNoneExpr):
            return "String"
        return "Optional<String>"
    if isinstance(expr, RunCommandExpr):
        return "Optional<ProcessResult>"
    if isinstance(expr, RunInteractiveExpr):
        return "Optional<Int>"
    if isinstance(expr, CurrentDirExpr):
        return "String"
    if isinstance(expr, TryChangeDirExpr):
        return "Bool"
    if isinstance(expr, ReadLineOptExpr):
        if expr.default_val is not None and not isinstance(expr.default_val, OptionalNoneExpr):
            return "String"
        return "Optional<String>"
    if isinstance(expr, TerminalSizeExpr):
        return "Optional<TerminalSize>"
    if isinstance(expr, FileStatExpr):
        return "Optional<FileStat>"
    if isinstance(expr, RealpathExpr):
        return "Optional<String>"
    if isinstance(expr, PathWithinExpr):
        return "Bool"
    if isinstance(expr, MonotonicMsExpr):
        return "Int"
    if isinstance(expr, ReadKeyExpr):
        return "Optional<String>"
    if isinstance(expr, RandomFloatExpr):
        return "Float"
    if isinstance(expr, (SecureRandomHexExpr, RandomUuidExpr)):
        return "String"
    if isinstance(expr, SecureRandomIntExpr):
        return "Int"
    if isinstance(expr, (EmptyBytesExpr, BytesOfSizeExpr, BytesFromStringExpr, BytesFromListExpr, BytesSliceExpr, BytesFromFloatBufferExpr)):
        return "Bytes"
    if isinstance(expr, (BytesToHexExpr, Base64EncodeExpr)):
        return "String"
    if isinstance(expr, (BytesLengthExpr, FloatBufferLengthExpr)):
        return "Int"
    if isinstance(expr, (StringFromBytesExpr, Sha256FileExpr)):
        return "Optional<String>"
    if isinstance(expr, (ReadFileBytesExpr, ReadFileBytesChunkExpr, Base64DecodeExpr)):
        return "Optional<Bytes>"
    if isinstance(expr, (EmptyFloatBufferExpr, FloatBufferOfSizeExpr, FloatBufferFromListExpr, FloatBufferSliceExpr)):
        return "FloatBuffer"
    if isinstance(expr, FloatBufferFromBytesExpr):
        return "Optional<FloatBuffer>"
    if isinstance(expr, ListFromFloatBufferExpr):
        return "List<Float>"
    if isinstance(expr, (FloatBufferDotExpr, FloatBufferSumExpr)):
        return "Float"
    if isinstance(expr, (StringSplitExpr, ListFilesExpr)):
        return "List<String>"
    if isinstance(expr, (StrEndsWithExpr, StrStartsWithExpr, StrContainsExpr, FileExistsExpr, IsDigitExpr, IsLetterExpr, IsUpperExpr, IsLowerExpr, IsTerminalExpr)):
        return "Bool"
    if isinstance(
        expr,
        (
            StringSliceExpr,
            StringReplaceExpr,
            StringUpperExpr,
            StringLowerExpr,
            StringTrimExpr,
            StringJoinExpr,
            StringCharAtExpr,
            ArgAtExpr,
            FormatIntExpr,
            FormatFloatExpr,
            CharacterOfExpr,
            Sha256Expr,
        ),
    ):
        return "String"
    if isinstance(
        expr,
        (RandomIntExpr, ListLengthExpr, StringLengthExpr, StringIndexOfExpr, ArgCountExpr, ParseIntExpr, ParseIntOrDefaultExpr, SetLengthExpr, NumberOfExpr),
    ):
        return "Int"
    if isinstance(expr, ReadInputExpr):
        return expr.target_type
    if isinstance(expr, RecordLiteralExpr):
        return expr.record_name
    if isinstance(expr, RecordFieldExpr):
        tgt_t = _guess_expr_type(expr.target, symbols, func_returns, records)
        if records and tgt_t in records and expr.field_name in records[tgt_t]:
            return records[tgt_t][expr.field_name]
        raise LLMProviderError(
            f"Cannot infer type of field {expr.field_name!r} on expression of type {tgt_t!r}"
        )
    if isinstance(expr, MapLiteralExpr):
        return cast(MemeType, f"Map<{expr.key_type}, {expr.value_type}>")
    if isinstance(expr, MapGetExpr):
        tgt_t = _guess_expr_type(expr.target, symbols, func_returns, records)
        mt = _map_types_of(tgt_t)
        if mt is not None:
            return mt[1]
        if expr.default_val is not None:
            return _guess_expr_type(expr.default_val, symbols, func_returns, records)
        raise LLMProviderError(
            f"Cannot infer map value type from non-map target of type {tgt_t!r}"
        )
    if isinstance(expr, MapHasKeyExpr):
        return "Bool"
    if isinstance(expr, EmptySetExpr):
        return cast(MemeType, f"Set<{expr.element_type}>")
    if isinstance(expr, SetLiteralExpr):
        return cast(MemeType, f"Set<{expr.element_type}>")
    if isinstance(expr, SetContainsExpr):
        return "Bool"
    if isinstance(expr, OptionalNoneExpr):
        return "Optional<Void>"
    if isinstance(expr, OptionalWrapExpr):
        inner_t = _guess_expr_type(expr.value, symbols, func_returns, records)
        return cast(MemeType, f"Optional<{inner_t}>")
    if isinstance(expr, OptionalIsNothingExpr):
        return "Bool"
    if isinstance(expr, (OptionalUnwrapExpr, OptionalUnwrapOrDefaultExpr)):
        tgt_t = _guess_expr_type(expr.target, symbols, func_returns, records)
        if tgt_t.startswith("Optional<") and tgt_t.endswith(">"):
            return cast(MemeType, tgt_t[9:-1])
        if isinstance(expr, OptionalUnwrapOrDefaultExpr):
            return _guess_expr_type(expr.default_val, symbols, func_returns, records)
        raise LLMProviderError(f"Cannot unwrap non-optional expression of type {tgt_t!r}")
    if isinstance(expr, VarRefExpr):
        if expr.name in symbols:
            return symbols[expr.name]
        raise LLMProviderError(
            f"Cannot infer type of undeclared variable {expr.name!r}"
        )
    if isinstance(expr, ListIndexExpr):
        col_t = _guess_expr_type(expr.target, symbols, func_returns, records)
        if col_t.startswith("List<"):
            return cast(MemeType, col_t[5:-1])
        mt = _map_types_of(col_t)
        if mt is not None:
            return mt[1]
        if col_t == "Bytes":
            return "Int"
        if col_t == "FloatBuffer":
            return "Float"
        raise LLMProviderError(
            f"Cannot infer element type when indexing into non-collection type {col_t!r}"
        )
    if isinstance(expr, CallExpr):
        if func_returns and expr.func_name in func_returns:
            return func_returns[expr.func_name]
        raise LLMProviderError(
            f"Cannot infer return type of undeclared function {expr.func_name!r}"
        )
    if isinstance(expr, BinaryOpExpr):
        if expr.op in ("==", "!=", "<", "<=", ">", ">=", "and", "or"):
            return "Bool"
        return _guess_expr_type(expr.left, symbols, func_returns, records)
    if isinstance(expr, UnaryOpExpr):
        return "Bool" if expr.op == "not" else _guess_expr_type(expr.operand, symbols, func_returns, records)
    raise LLMProviderError(f"Cannot infer type of expression {expr!r}")


def _refine_list_literal_types(
    expr: IRExpr,
    symbols: dict[str, MemeType],
    func_returns: dict[str, MemeType],
    records: dict[str, dict[str, MemeType]] | None = None,
) -> IRExpr:
    if isinstance(expr, ListLiteralExpr) and expr.elements:
        refined_elems = [
            _refine_list_literal_types(e, symbols, func_returns, records) for e in expr.elements
        ]
        first_t = _guess_expr_type(refined_elems[0], symbols, func_returns, records)
        if _is_valid_type(first_t, records):
            return ListLiteralExpr(
                elements=refined_elems,
                element_type=cast(MemeType, first_t),
            )
    return expr


class HeuristicProvider:
    """Deterministic local parser for Structured & Hybrid English `.meme` programs."""

    name: str = "heuristic"

    def __init__(self, retriever: object = None) -> None:
        self.retriever = retriever

    def synthesize(
        self, source_text: str, source_path: object = None
    ) -> SynthesisResult:
        if not has_executable_content(source_text):
            return SynthesisResult(items=[])

        self._source_path = Path(source_path) if source_path else None
        if self._source_path:
            self._source_dir = (
                self._source_path.parent
                if (self._source_path.is_file() or self._source_path.suffix == ".meme")
                else self._source_path
            )
        else:
            self._source_dir = Path.cwd()

        lines: list[_SourceLine] = []
        for idx, raw in enumerate(source_text.splitlines(), start=1):
            expanded = raw.expandtabs(4)
            stripped = _strip_inline_comment(expanded).strip()
            if not stripped or stripped.startswith("#"):
                continue
            indent = len(expanded) - len(expanded.lstrip(" "))
            lines.append(_SourceLine(lineno=idx, indent=indent, text=stripped))

        symbols: dict[str, MemeType] = {}
        self._func_returns: dict[str, MemeType] = {}
        self._records: dict[str, dict[str, MemeType]] = {
            name: {fn: ft for fn, ft in fields}
            for name, fields in BUILTIN_RECORDS.items()
        }

        # Pre-scan top-level records and function signatures to support forward references / mutual recursion
        base_ind = lines[0].indent
        for idx, line_obj in enumerate(lines):
            if line_obj.indent != base_ind:
                continue
            l_text = line_obj.text
            m_fn_scan = re.fullmatch(
                r"function\s+([A-Za-z_]\w*)\s*\((.*?)\)(?:\s*->\s*([A-Za-z0-9_<>,\s]+))?\s*:?",
                l_text,
            )
            if m_fn_scan:
                fn_name = m_fn_scan.group(1)
                ret_str = _normalize_type((m_fn_scan.group(3) or "Void").strip())
                self._func_returns[fn_name] = cast(MemeType, ret_str)
            m_rec_scan = re.fullmatch(r"record\s+([A-Za-z_]\w*)\s*:?", l_text, flags=re.IGNORECASE)
            if m_rec_scan:
                rec_name = m_rec_scan.group(1)
                fields: dict[str, MemeType] = {}
                j = idx + 1
                while j < len(lines) and lines[j].indent > base_ind:
                    fl = lines[j].text
                    if ":" in fl:
                        fn, _, ft = fl.partition(":")
                        fields[fn.strip()] = cast(MemeType, _normalize_type(ft.strip()))
                    j += 1
                if rec_name not in BUILTIN_RECORDS:
                    self._records[rec_name] = fields

        items, _ = self._parse_block(lines, 0, lines[0].indent, symbols, top_level=True)

        # Post-process top-level AmbiguityDiagnostic candidates with replaces_whole_program=True
        # so any concrete statements following the ambiguous statement are preserved!
        for idx, item in enumerate(items):
            if isinstance(item, AmbiguityDiagnostic):
                trailing = [
                    cast(IRStatement, x)
                    for x in items[idx + 1 :]
                    if not isinstance(x, AmbiguityDiagnostic)
                ]
                if trailing:
                    for cand in item.candidates:
                        if cand.replaces_whole_program:
                            cand.replacement_ir = list(cand.replacement_ir) + trailing
                            cand.canonical_meme = to_canonical_meme(
                                ProgramIR(statements=cand.replacement_ir)
                            )

        return SynthesisResult(items=items)

    def _parse_block(
        self,
        lines: list[_SourceLine],
        start_idx: int,
        base_indent: int,
        symbols: dict[str, MemeType],
        top_level: bool = False,
    ) -> tuple[list[SynthesisItem], int]:
        items: list[SynthesisItem] = []
        i = start_idx

        while i < len(lines):
            line = lines[i]
            if line.indent < base_indent:
                break
            if line.indent > base_indent:
                raise LLMProviderError(
                    f"Unexpected indentation at line {line.lineno}: {line.text!r}"
                )

            text = line.text
            stmt_num = len(items) + 1

            # 1. `for each [index <i> item] <var> in <col_expr>[:]` (check both inline and indented ambiguous sort!)
            m_foreach = re.fullmatch(
                r"for\s+each\s+(?:index\s+([A-Za-z_]\w*)\s+item\s+([A-Za-z_]\w*)|([A-Za-z_]\w*)\s*,\s*([A-Za-z_]\w*)|([A-Za-z_]\w*))\s+in\s+(.+)",
                text,
                flags=re.IGNORECASE,
            )
            if m_foreach:
                if m_foreach.group(1) and m_foreach.group(2):
                    index_var: str | None = m_foreach.group(1)
                    item_var = m_foreach.group(2)
                elif m_foreach.group(3) and m_foreach.group(4):
                    index_var = m_foreach.group(3)
                    item_var = m_foreach.group(4)
                else:
                    index_var = None
                    item_var = m_foreach.group(5)
                rest = m_foreach.group(6).strip()
                col_expr_str, inline_body_txt = _split_unquoted_colon(rest)

                # Check if single-child body is an ambiguous `sort [from A to B]`
                child_lines: list[_SourceLine] = []
                next_i = i + 1
                if inline_body_txt:
                    child_lines = [_SourceLine(line.lineno, base_indent + 4, inline_body_txt)]
                elif next_i < len(lines) and lines[next_i].indent > base_indent:
                    sub_indent = lines[next_i].indent
                    j = next_i
                    while j < len(lines) and lines[j].indent >= sub_indent:
                        child_lines.append(lines[j])
                        j += 1

                col_e = _parse_expr(col_expr_str, symbols, self._func_returns, self._records)
                col_name = col_e.name if isinstance(col_e, VarRefExpr) else col_expr_str

                if top_level and len(child_lines) == 1 and index_var is None and isinstance(col_e, VarRefExpr):
                    m_amb_sort = re.fullmatch(
                        r"sort(?:\s+" + re.escape(col_name) + r")?(?:\s+from\s+(.+?)\s+to\s+(.+))?",
                        child_lines[0].text,
                        flags=re.IGNORECASE,
                    )
                    if m_amb_sort:
                        lo_e = (
                            _parse_expr(m_amb_sort.group(1))
                            if m_amb_sort.group(1)
                            else LiteralExpr(value=1, data_type="Int")
                        )
                        hi_e = (
                            _parse_expr(m_amb_sort.group(2))
                            if m_amb_sort.group(2)
                            else LiteralExpr(value=10, data_type="Int")
                        )
                        source_snippet = (
                            f"{line.text}\n    {child_lines[0].text}"
                            if not inline_body_txt
                            else line.text
                        )
                        diag = self._build_sort_loop_ambiguity(
                            stmt_num,
                            line.lineno,
                            source_snippet,
                            col_name,
                            lo_e,
                            hi_e,
                            [x for x in items if not isinstance(x, AmbiguityDiagnostic)],
                        )
                        items.append(diag)
                        i = next_i if inline_body_txt else (next_i + len(child_lines))
                        continue

                col_t = _guess_expr_type(col_e, symbols, self._func_returns, self._records)
                map_t = _map_types_of(col_t)
                set_t = _set_type_of(col_t)
                if col_t.startswith("List<"):
                    el_t = cast(MemeType, col_t[5:-1])
                elif map_t is not None:
                    el_t = map_t[0]
                elif set_t is not None:
                    el_t = cast(MemeType, set_t)
                else:
                    raise LLMProviderError(
                        f"Cannot iterate over non-collection {col_expr_str!r} of type {col_t!r} at line {line.lineno}"
                    )
                loop_syms = dict(symbols)
                if index_var is not None:
                    loop_syms[index_var] = "Int"
                loop_syms[item_var] = el_t
                if inline_body_txt:
                    sub_items, _ = self._parse_block(child_lines, 0, base_indent + 4, loop_syms)
                    i = next_i
                else:
                    if next_i >= len(lines) or lines[next_i].indent <= base_indent:
                        raise LLMProviderError(f"Expected indented block after line {line.lineno}")
                    sub_items, i = self._parse_block(
                        lines, next_i, lines[next_i].indent, loop_syms
                    )
                items.append(
                    ForEachStmt(
                        item_var=item_var,
                        index_var=index_var,
                        collection=col_name,
                        collection_expr=col_e,
                        body=[cast(IRStatement, s) for s in sub_items],
                        source_line=line.lineno,
                    )
                )
                continue

            # 2. `for <var> from <start> to <end>[:]`
            m_for_range = re.fullmatch(
                r"for\s+([A-Za-z_]\w*)\s+from\s+(.+?)\s+to\s+(.+?)\s*:?",
                text,
                flags=re.IGNORECASE,
            )
            if m_for_range:
                loop_var = m_for_range.group(1)
                start_e = _parse_expr(
                    m_for_range.group(2), symbols, self._func_returns, self._records
                )
                end_e = _parse_expr(
                    m_for_range.group(3), symbols, self._func_returns, self._records
                )
                if i + 1 >= len(lines) or lines[i + 1].indent <= base_indent:
                    raise LLMProviderError(f"Expected indented block after line {line.lineno}")
                loop_syms = dict(symbols)
                loop_syms[loop_var] = "Int"
                sub_items, i = self._parse_block(lines, i + 1, lines[i + 1].indent, loop_syms)
                items.append(
                    ForRangeStmt(
                        loop_var=loop_var,
                        start=start_e,
                        end=end_e,
                        body=[cast(IRStatement, s) for s in sub_items],
                        source_line=line.lineno,
                    )
                )
                continue

            # 3. `while <cond>[:]`
            m_while = re.fullmatch(r"while\s+(.+?)\s*:?", text, flags=re.IGNORECASE)
            if m_while:
                cond_e = _parse_expr(
                    m_while.group(1), symbols, self._func_returns, self._records
                )
                if i + 1 >= len(lines) or lines[i + 1].indent <= base_indent:
                    raise LLMProviderError(f"Expected indented block after line {line.lineno}")
                sub_items, i = self._parse_block(
                    lines, i + 1, lines[i + 1].indent, dict(symbols)
                )
                items.append(
                    WhileStmt(
                        condition=cond_e,
                        body=[cast(IRStatement, s) for s in sub_items],
                        source_line=line.lineno,
                    )
                )
                continue

            # 4. `if <cond>[:]` (with optional `else if` / `elif` / `else[:]`)
            m_if = re.fullmatch(r"if\s+(.+?)\s*:?", text, flags=re.IGNORECASE)
            if m_if:
                if_stmt, i = self._parse_if_chain(lines, i, base_indent, symbols, m_if.group(1))
                items.append(if_stmt)
                continue

            # 4b. `match <target>[:]`
            m_match = re.fullmatch(r"match\s+(.+?)\s*:?", text, flags=re.IGNORECASE)
            if m_match:
                match_stmt, i = self._parse_match(lines, i, base_indent, symbols, m_match.group(1))
                items.append(match_stmt)
                continue

            # 5. `record <name>[:]`
            m_rec = re.fullmatch(r"record\s+([A-Za-z_]\w*)\s*:?", text, flags=re.IGNORECASE)
            if m_rec:
                rec_name = m_rec.group(1)
                if rec_name not in BUILTIN_RECORDS:
                    self._records[rec_name] = {}
                if i + 1 >= len(lines) or lines[i + 1].indent <= base_indent:
                    raise LLMProviderError(f"Expected indented block after line {line.lineno}")
                rec_indent = lines[i + 1].indent
                curr = i + 1
                rec_fields: list[RecordFieldDef] = []
                while curr < len(lines) and lines[curr].indent >= rec_indent:
                    fl_txt = lines[curr].text.strip()
                    if fl_txt and not fl_txt.startswith("#") and fl_txt != "pass":
                        fn_p, _, ft_p = fl_txt.partition(":")
                        fn_p = fn_p.strip()
                        ft_p = _normalize_type(ft_p)
                        if not fn_p or not ft_p or not _is_valid_type(ft_p, self._records):
                            raise LLMProviderError(
                                f"Invalid field declaration in record {rec_name}: {lines[curr].text!r}"
                            )
                        rec_fields.append(RecordFieldDef(name=fn_p, field_type=ft_p))
                    curr += 1
                i = curr
                if rec_name not in BUILTIN_RECORDS:
                    self._records[rec_name] = {f.name: f.field_type for f in rec_fields}
                items.append(
                    RecordDefStmt(name=rec_name, fields=rec_fields, source_line=line.lineno)
                )
                continue

            # 6. `function <name>(<params>) [-> <RetType>][:]`
            m_fn = re.fullmatch(
                r"function\s+([A-Za-z_]\w*)\s*\((.*?)\)(?:\s*->\s*([A-Za-z0-9_<>,\s]+))?\s*:?",
                text,
            )
            if m_fn:
                fn_name = m_fn.group(1)
                raw_params = m_fn.group(2).strip()
                ret_str = _normalize_type((m_fn.group(3) or "Void").strip())
                if not _is_valid_type(ret_str, self._records):
                    raise LLMProviderError(f"Unknown return type {ret_str!r} at line {line.lineno}")
                ret_mt = cast(MemeType, ret_str)
                self._func_returns[fn_name] = ret_mt
                params: list[FuncParam] = []
                fn_syms: dict[str, MemeType] = {}
                if raw_params:
                    for p_chunk in _split_top_level_commas(raw_params):
                        p_name, sep, p_type_raw = p_chunk.partition(":")
                        p_name = p_name.strip()
                        if not sep or not p_type_raw.strip():
                            raise LLMProviderError(
                                f"Parameter {p_name!r} in function {fn_name!r} at line {line.lineno} "
                                "requires an explicit `: <Type>` annotation."
                            )
                        p_type = _normalize_type(p_type_raw.strip())
                        if not _is_valid_type(p_type, self._records):
                            raise LLMProviderError(
                                f"Unknown parameter type {p_type!r} at line {line.lineno}"
                            )
                        mt = cast(MemeType, p_type)
                        params.append(FuncParam(name=p_name, param_type=mt))
                        fn_syms[p_name] = mt
                if i + 1 >= len(lines) or lines[i + 1].indent <= base_indent:
                    raise LLMProviderError(f"Expected indented block after line {line.lineno}")
                body_items, i = self._parse_block(lines, i + 1, lines[i + 1].indent, fn_syms)
                items.append(
                    FuncDefStmt(
                        name=fn_name,
                        params=params,
                        return_type=ret_mt,
                        body=[cast(IRStatement, s) for s in body_items],
                        source_line=line.lineno,
                    )
                )
                continue

            # 7. `test <name>[:]`
            m_test = re.fullmatch(r"test\s+(.+?)\s*:?", text, flags=re.IGNORECASE)
            if m_test:
                test_name = m_test.group(1).strip()
                if not re.fullmatch(r"[a-z_][a-z0-9_]*", test_name):
                    raise LLMProviderError(
                        f"Invalid test block name {test_name!r}; must match [a-z_][a-z0-9_]* at line {line.lineno}"
                    )
                if i + 1 >= len(lines) or lines[i + 1].indent <= base_indent:
                    raise LLMProviderError(f"Expected indented block after line {line.lineno}")
                body_items, i = self._parse_block(lines, i + 1, lines[i + 1].indent, dict(symbols))
                items.append(
                    TestBlockStmt(
                        name=test_name,
                        body=[cast(IRStatement, s) for s in body_items],
                        source_line=line.lineno,
                    )
                )
                continue

            # Single-line statements
            items.append(self._parse_single_stmt(line, symbols))
            i += 1

        return items, i

    def _parse_if_chain(
        self,
        lines: list[_SourceLine],
        if_idx: int,
        base_indent: int,
        symbols: dict[str, MemeType],
        cond_str: str,
    ) -> tuple[IfStmt, int]:
        line = lines[if_idx]
        cond_e = _parse_expr(cond_str, symbols, self._func_returns, self._records)
        if if_idx + 1 >= len(lines) or lines[if_idx + 1].indent <= base_indent:
            raise LLMProviderError(f"Expected indented block after line {line.lineno}")
        then_items, i = self._parse_block(
            lines, if_idx + 1, lines[if_idx + 1].indent, dict(symbols)
        )
        else_stmts: list[IRStatement] = []
        if i < len(lines) and lines[i].indent == base_indent:
            m_elif = re.fullmatch(
                r"(?:else\s+if|elif)\s+(.+?)\s*:?", lines[i].text, flags=re.IGNORECASE
            )
            if m_elif:
                nested_if, i = self._parse_if_chain(
                    lines, i, base_indent, symbols, m_elif.group(1)
                )
                else_stmts = [nested_if]
            elif re.fullmatch(r"else\s*:?", lines[i].text, flags=re.IGNORECASE):
                if i + 1 >= len(lines) or lines[i + 1].indent <= base_indent:
                    raise LLMProviderError(
                        f"Expected indented block after `else` at line {lines[i].lineno}"
                    )
                else_items, i = self._parse_block(
                    lines, i + 1, lines[i + 1].indent, dict(symbols)
                )
                else_stmts = [cast(IRStatement, s) for s in else_items]
        return (
            IfStmt(
                condition=cond_e,
                then_body=[cast(IRStatement, s) for s in then_items],
                else_body=else_stmts,
                source_line=line.lineno,
            ),
            i,
        )

    def _parse_match(
        self,
        lines: list[_SourceLine],
        match_idx: int,
        base_indent: int,
        symbols: dict[str, MemeType],
        target_str: str,
    ) -> tuple[SwitchStmt, int]:
        line = lines[match_idx]
        target_e = _parse_expr(target_str, symbols, self._func_returns, self._records)
        i = match_idx + 1
        if i >= len(lines) or lines[i].indent <= base_indent:
            raise LLMProviderError(f"Expected indented block after `match` at line {line.lineno}")
        case_indent = lines[i].indent
        cases: list[SwitchCase] = []
        default_body: list[IRStatement] = []

        while i < len(lines) and lines[i].indent == case_indent:
            cur_line = lines[i]
            m_when = re.fullmatch(r"when\s+(.+?)\s*:?", cur_line.text, flags=re.IGNORECASE)
            m_other = re.fullmatch(r"otherwise\s*:?", cur_line.text, flags=re.IGNORECASE)
            if m_when:
                val_e = _parse_expr(m_when.group(1), symbols, self._func_returns, self._records)
                if i + 1 >= len(lines) or lines[i + 1].indent <= case_indent:
                    raise LLMProviderError(f"Expected indented block after `when` at line {cur_line.lineno}")
                body_items, i = self._parse_block(
                    lines, i + 1, lines[i + 1].indent, dict(symbols)
                )
                cases.append(
                    SwitchCase(
                        value=val_e,
                        body=[cast(IRStatement, s) for s in body_items],
                    )
                )
            elif m_other:
                if i + 1 >= len(lines) or lines[i + 1].indent <= case_indent:
                    raise LLMProviderError(f"Expected indented block after `otherwise` at line {cur_line.lineno}")
                default_items, i = self._parse_block(
                    lines, i + 1, lines[i + 1].indent, dict(symbols)
                )
                default_body = [cast(IRStatement, s) for s in default_items]
                break
            else:
                break

        return (
            SwitchStmt(
                target=target_e,
                cases=cases,
                default_body=default_body,
                source_line=line.lineno,
            ),
            i,
        )

    def _parse_single_stmt(
        self, line: _SourceLine, symbols: dict[str, MemeType]
    ) -> IRStatement:
        text = line.text
        fn_rets = getattr(self, "_func_returns", {})
        recs = getattr(self, "_records", None)

        def _pe(e_str: str) -> IRExpr:
            return _parse_expr(e_str, symbols, fn_rets, recs)

        # `define list <name> as <expr>`
        m_def_list = re.fullmatch(
            r"define\s+list\s+([A-Za-z_]\w*)(?:\s*:\s*([A-Za-z0-9_<>,\s]+))?\s+as\s+(.+)",
            text,
            flags=re.IGNORECASE,
        )
        if m_def_list:
            name = m_def_list.group(1)
            val = _refine_list_literal_types(
                _pe(m_def_list.group(3)), symbols, fn_rets, recs
            )
            explicit_t = m_def_list.group(2)
            if explicit_t:
                cleaned_t = _normalize_type(explicit_t)
                if not _is_valid_type(cleaned_t, recs) or not cleaned_t.startswith("List<"):
                    raise LLMProviderError(
                        f"Invalid list type {explicit_t!r} at line {line.lineno}"
                    )
                v_type = cast(MemeType, cleaned_t)
            else:
                v_type = _guess_expr_type(val, symbols, fn_rets, recs)
            if not v_type.startswith("List<"):
                raise LLMProviderError(
                    f"Cannot infer list type for {name!r} from expression of type {v_type!r} at line {line.lineno}"
                )
            symbols[name] = v_type
            return VarDeclStmt(name=name, var_type=v_type, value=val, source_line=line.lineno)

        # `define <name>[: <Type>] as <expr>`
        m_def = re.fullmatch(
            r"define\s+([A-Za-z_]\w*)(?:\s*:\s*([A-Za-z0-9_<>,\s]+))?\s+as\s+(.+)",
            text,
        )
        if m_def:
            name = m_def.group(1)
            explicit_t = m_def.group(2)
            val = _refine_list_literal_types(
                _pe(m_def.group(3)), symbols, fn_rets, recs
            )
            if explicit_t:
                cleaned_t = _normalize_type(explicit_t)
                if not _is_valid_type(cleaned_t, recs):
                    raise LLMProviderError(f"Unknown type {explicit_t!r} at line {line.lineno}")
                v_type = cast(MemeType, cleaned_t)
            else:
                v_type = _guess_expr_type(val, symbols, fn_rets, recs)
            symbols[name] = v_type
            return VarDeclStmt(name=name, var_type=v_type, value=val, source_line=line.lineno)

        # `set environment variable <name> to <value>` (must precede generic `set <target> to <expr>`)
        m_set_env = re.fullmatch(
            r"set\s+environment\s+(?:variable|var)\s+(.+)",
            text,
            flags=re.IGNORECASE,
        )
        if m_set_env:
            split_res = _split_top_level_to(m_set_env.group(1))
            if split_res is None:
                raise LLMProviderError(
                    f"Expected 'to' in set environment variable statement at line {line.lineno}"
                )
            var_s, val_s = split_res
            return SetEnvVarStmt(
                var_name=_pe(var_s),
                value=_pe(val_s),
                source_line=line.lineno,
            )

        # `set <target>.<field> to <expr>`, `set <target>[<index>] to <expr>`, `set <name> to <expr>`
        m_set_any = re.fullmatch(r"set\s+(.+)", text, flags=re.IGNORECASE)
        if m_set_any:
            split_res = _split_top_level_to(m_set_any.group(1))
            if split_res is not None:
                lhs, rhs = split_res
                m_lhs_field = re.fullmatch(r"([A-Za-z_]\w*)\.([A-Za-z_]\w*)", lhs)
                if m_lhs_field:
                    return RecordSetFieldStmt(
                        target=m_lhs_field.group(1),
                        field_name=m_lhs_field.group(2),
                        value=_pe(rhs),
                        source_line=line.lineno,
                    )
                idx_parts = _parse_set_indexed_lhs(lhs)
                if idx_parts is not None:
                    tgt, idx_s, nested_s = idx_parts
                    idx_e = _pe(idx_s)
                    nested_e = _pe(nested_s) if nested_s is not None else None
                    val_e = _pe(rhs)
                    tgt_t = symbols.get(tgt, "")
                    if tgt_t.startswith("Map<") and nested_e is None:
                        return MapSetStmt(
                            target=tgt,
                            key=idx_e,
                            value=val_e,
                            source_line=line.lineno,
                        )
                    return ListSetIndexStmt(
                        target=tgt,
                        index=idx_e,
                        nested_index=nested_e,
                        value=val_e,
                        source_line=line.lineno,
                    )
                if re.fullmatch(r"[A-Za-z_]\w*", lhs):
                    return AssignStmt(
                        name=lhs,
                        value=_pe(rhs),
                        source_line=line.lineno,
                    )

        # `sort <target> [ascending|descending]`
        m_sort = re.fullmatch(
            r"sort\s+([A-Za-z_]\w*)(?:\s+(ascending|descending))?",
            text,
            flags=re.IGNORECASE,
        )
        if m_sort:
            direction = cast(SortDirection, (m_sort.group(2) or "ascending").lower())
            return SortCollectionStmt(
                target=m_sort.group(1), direction=direction, source_line=line.lineno
            )

        # `clamp <target> between <min> and <max>`
        m_clamp = re.fullmatch(
            r"clamp\s+([A-Za-z_]\w*)\s+between\s+(.+?)\s+and\s+(.+)",
            text,
            flags=re.IGNORECASE,
        )
        if m_clamp:
            return ClampCollectionStmt(
                target=m_clamp.group(1),
                min_val=_pe(m_clamp.group(2)),
                max_val=_pe(m_clamp.group(3)),
                source_line=line.lineno,
            )

        # `filter <target> where <predicate>`
        m_filter = re.fullmatch(
            r"filter\s+([A-Za-z_]\w*)\s+where\s+(.+)",
            text,
            flags=re.IGNORECASE,
        )
        if m_filter:
            target = m_filter.group(1)
            filter_syms = dict(symbols)
            if target in symbols and symbols[target].startswith("List<"):
                el_t = cast(MemeType, symbols[target][5:-1])
                for tok in _tokenize_expr(m_filter.group(2)):
                    if tok.kind == "IDENT" and tok.val not in filter_syms:
                        filter_syms[tok.val] = el_t
            pred = _parse_expr(m_filter.group(2), filter_syms, fn_rets, recs)
            item_var = self._find_free_var(pred, symbols) or "item"
            return FilterCollectionStmt(
                target=target, item_var=item_var, predicate=pred, source_line=line.lineno
            )

        # `write bytes <data> to file <path>` (quote/bracket-aware split)
        m_write_bytes_prefix = re.match(r"write\s+bytes\s+(.+)", text, flags=re.IGNORECASE)
        if m_write_bytes_prefix:
            wb_body = m_write_bytes_prefix.group(1)
            in_q = False
            esc = False
            depth_wb = 0
            split_idx = -1
            end_idx = -1
            i_wb = 0
            n_wb = len(wb_body)
            while i_wb < n_wb:
                ch_wb = wb_body[i_wb]
                if in_q:
                    if esc:
                        esc = False
                    elif ch_wb == "\\":
                        esc = True
                    elif ch_wb == '"':
                        in_q = False
                    i_wb += 1
                    continue
                if ch_wb == '"':
                    in_q = True
                elif ch_wb in "([{":
                    depth_wb += 1
                elif ch_wb in ")]}":
                    if depth_wb > 0:
                        depth_wb -= 1
                elif depth_wb == 0 and ch_wb.isspace():
                    m_sep = re.match(r"\s+to\s+file\s+", wb_body[i_wb:], flags=re.IGNORECASE)
                    if m_sep:
                        split_idx = i_wb
                        end_idx = i_wb + m_sep.end()
                        break
                i_wb += 1
            if split_idx != -1:
                data_s = wb_body[:split_idx].strip()
                path_s = wb_body[end_idx:].strip()
                if data_s and path_s:
                    return WriteFileBytesStmt(
                        data=_pe(data_s),
                        filepath=_pe(path_s),
                        source_line=line.lineno,
                    )

        # `fill float buffer <name> with <value>`
        m_fill_fb = re.fullmatch(
            r"fill\s+float\s+buffer\s+([A-Za-z_][A-Za-z0-9_]*)\s+with\s+(.+)",
            text,
            flags=re.IGNORECASE,
        )
        if m_fill_fb:
            return FillFloatBufferStmt(
                target=m_fill_fb.group(1),
                value=_pe(m_fill_fb.group(2)),
                source_line=line.lineno,
            )

        # `write <target> as json to file <path>`
        m_write_json = re.fullmatch(
            r"write\s+(.+?)\s+as\s+json\s+to\s+file\s+(.+)", text, flags=re.IGNORECASE
        )
        if m_write_json:
            return WriteJsonStmt(
                target=_pe(m_write_json.group(1)),
                filepath=_pe(m_write_json.group(2)),
                source_line=line.lineno,
            )

        # `write file <path> with <content>`
        m_write_file = re.fullmatch(
            r"write\s+file\s+(.+?)\s+with\s+(.+)", text, flags=re.IGNORECASE
        )
        if m_write_file:
            return WriteFileStmt(
                filepath=_pe(m_write_file.group(1)),
                content=_pe(m_write_file.group(2)),
                source_line=line.lineno,
            )

        # `append|add <content> to file <path>`
        m_append_file_cand = re.fullmatch(
            r"(?:append|add)\s+(.+)", text, flags=re.IGNORECASE
        )
        if m_append_file_cand:
            split_res = _split_top_level_to(m_append_file_cand.group(1))
            if split_res is not None:
                content_s, rhs_s = split_res
                m_file_rhs = re.fullmatch(r"file\s+(.+)", rhs_s, flags=re.IGNORECASE)
                if m_file_rhs:
                    return AppendFileStmt(
                        filepath=_pe(m_file_rhs.group(1)),
                        content=_pe(content_s),
                        source_line=line.lineno,
                    )

        # `copy file <src> to <dst>`, `move file <src> to <dst>`, `rename file <path> to <new-name>`
        m_file_to_op = re.fullmatch(
            r"(copy|move|rename)\s+file\s+(.+)", text, flags=re.IGNORECASE
        )
        if m_file_to_op:
            split_res = _split_top_level_to(m_file_to_op.group(2))
            if split_res is not None:
                lhs_s, rhs_s = split_res
                verb = m_file_to_op.group(1).lower()
                if verb == "copy":
                    return CopyFileStmt(
                        src=_pe(lhs_s),
                        dst=_pe(rhs_s),
                        source_line=line.lineno,
                    )
                if verb == "move":
                    return MoveFileStmt(
                        src=_pe(lhs_s),
                        dst=_pe(rhs_s),
                        source_line=line.lineno,
                    )
                return RenameFileStmt(
                    path=_pe(lhs_s),
                    new_name=_pe(rhs_s),
                    source_line=line.lineno,
                )

        # `delete file <path>`
        m_delete_file = re.fullmatch(
            r"delete\s+file\s+(.+)", text, flags=re.IGNORECASE
        )
        if m_delete_file:
            return DeleteFileStmt(
                path=_pe(m_delete_file.group(1)),
                source_line=line.lineno,
            )

        # `create directory <path>`
        m_create_dir = re.fullmatch(
            r"create\s+directory\s+(.+)", text, flags=re.IGNORECASE
        )
        if m_create_dir:
            return CreateDirectoryStmt(
                path=_pe(m_create_dir.group(1)),
                source_line=line.lineno,
            )

        # `change directory <path>`
        m_change_dir = re.fullmatch(
            r"change\s+directory\s+(.+)", text, flags=re.IGNORECASE
        )
        if m_change_dir:
            return ChangeDirStmt(
                path=_pe(m_change_dir.group(1)),
                source_line=line.lineno,
            )

        # `append <expr> to <target>`
        m_append = re.fullmatch(
            r"append\s+(.+?)\s+to\s+([A-Za-z_]\w*)", text, flags=re.IGNORECASE
        )
        if m_append:
            return ListAppendStmt(
                target=m_append.group(2),
                value=_pe(m_append.group(1)),
                source_line=line.lineno,
            )

        # `add <expr> to <target>` (set add if target is Set<...>, list append if target is List<...>, else compound +=)
        m_add = re.fullmatch(
            r"add\s+(.+?)\s+to\s+(?:set\s+)?([A-Za-z_]\w*)", text, flags=re.IGNORECASE
        )
        if m_add:
            target = m_add.group(2)
            val = _pe(m_add.group(1))
            is_explicit_set = bool(re.search(r"\bto\s+set\b", text, flags=re.IGNORECASE))
            if is_explicit_set or symbols.get(target, "").startswith("Set<"):
                return SetAddStmt(
                    target=target,
                    value=val,
                    source_line=line.lineno,
                )
            if symbols.get(target, "").startswith("List<"):
                return ListAppendStmt(
                    target=target,
                    value=val,
                    source_line=line.lineno,
                )
            return CompoundAssignStmt(
                target=target,
                operator="+",
                value=val,
                source_line=line.lineno,
            )

        # `subtract <expr> from <target>`
        m_sub = re.fullmatch(
            r"subtract\s+(.+?)\s+from\s+([A-Za-z_]\w*)", text, flags=re.IGNORECASE
        )
        if m_sub:
            return CompoundAssignStmt(
                target=m_sub.group(2),
                operator="-",
                value=_pe(m_sub.group(1)),
                source_line=line.lineno,
            )

        # `multiply <target> by <expr>`
        m_mul = re.fullmatch(
            r"multiply\s+([A-Za-z_]\w*)\s+by\s+(.+)", text, flags=re.IGNORECASE
        )
        if m_mul:
            return CompoundAssignStmt(
                target=m_mul.group(1),
                operator="*",
                value=_pe(m_mul.group(2)),
                source_line=line.lineno,
            )

        # `divide <target> by <expr>`
        m_div = re.fullmatch(
            r"divide\s+([A-Za-z_]\w*)\s+by\s+(.+)", text, flags=re.IGNORECASE
        )
        if m_div:
            return CompoundAssignStmt(
                target=m_div.group(1),
                operator="/",
                value=_pe(m_div.group(2)),
                source_line=line.lineno,
            )

        # `insert <expr> into <target> at <index>`
        m_insert = re.fullmatch(
            r"insert\s+(.+?)\s+into\s+([A-Za-z_]\w*)\s+at\s+(.+)",
            text,
            flags=re.IGNORECASE,
        )
        if m_insert:
            return ListInsertStmt(
                target=m_insert.group(2),
                index=_pe(m_insert.group(3)),
                value=_pe(m_insert.group(1)),
                source_line=line.lineno,
            )

        # `remove last item from <target>`
        m_remove_last = re.fullmatch(
            r"remove\s+last\s+(?:item|element)\s+from\s+([A-Za-z_]\w*)",
            text,
            flags=re.IGNORECASE,
        )
        if m_remove_last:
            return ListRemoveStmt(
                target=m_remove_last.group(1),
                index=None,
                source_line=line.lineno,
            )

        # `remove item <index> from <target>` or `remove item at <index> from <target>`
        m_remove = re.fullmatch(
            r"remove\s+(?:item|element)(?:\s+at)?\s+(.+?)\s+from\s+([A-Za-z_]\w*)",
            text,
            flags=re.IGNORECASE,
        )
        if m_remove:
            return ListRemoveStmt(
                target=m_remove.group(2),
                index=_pe(m_remove.group(1)),
                source_line=line.lineno,
            )

        # `remove <expr> from set <target>` or `remove <expr> from <target>`
        m_remove_set = re.fullmatch(
            r"remove\s+(.+?)\s+from\s+(?:set\s+)?([A-Za-z_]\w*)",
            text,
            flags=re.IGNORECASE,
        )
        if m_remove_set:
            target = m_remove_set.group(2)
            is_explicit_set = bool(re.search(r"\bfrom\s+set\b", text, flags=re.IGNORECASE))
            if is_explicit_set or symbols.get(target, "").startswith("Set<"):
                return SetRemoveStmt(
                    target=target,
                    value=_pe(m_remove_set.group(1)),
                    source_line=line.lineno,
                )

        # `fail with <expr>`
        m_fail = re.fullmatch(r"fail\s+with\s+(.+)", text, flags=re.IGNORECASE)
        if m_fail:
            return FailStmt(
                message=_pe(m_fail.group(1)),
                source_line=line.lineno,
            )

        # `enter raw mode`
        if re.fullmatch(r"enter\s+raw\s+mode", text, flags=re.IGNORECASE):
            return EnterRawModeStmt(source_line=line.lineno)

        # `exit raw mode` (must precede `exit with code <expr>`)
        if re.fullmatch(r"exit\s+raw\s+mode", text, flags=re.IGNORECASE):
            return ExitRawModeStmt(source_line=line.lineno)

        # `sleep <expr> milliseconds`
        m_sleep = re.fullmatch(
            r"sleep\s+(\S.*?)\s+milliseconds", text, flags=re.IGNORECASE
        )
        if m_sleep:
            return SleepMsStmt(
                duration_ms=_pe(m_sleep.group(1)), source_line=line.lineno
            )

        # `seed random with <expr>`
        m_seed_rand = re.fullmatch(
            r"seed\s+random\s+with\s+(.+)", text, flags=re.IGNORECASE
        )
        if m_seed_rand:
            return SeedRandomStmt(
                seed=_pe(m_seed_rand.group(1)), source_line=line.lineno
            )

        # `exit with code <expr>`
        m_exit = re.fullmatch(r"exit\s+with\s+code\s+(.+)", text, flags=re.IGNORECASE)
        if m_exit:
            return ExitStmt(
                code=_pe(m_exit.group(1)),
                source_line=line.lineno,
            )

        # `assert <expr>`
        m_assert = re.fullmatch(r"assert\s+(.+)", text, flags=re.IGNORECASE)
        if m_assert:
            cond_str = m_assert.group(1).strip()
            return AssertStmt(
                condition=_pe(cond_str),
                source_line=line.lineno,
                source_text=cond_str,
            )

        # `print without newline <expr1>, <expr2>, ...` (must precede `print <expr>`)
        if re.fullmatch(r"print\s+without\s+newline", text, flags=re.IGNORECASE):
            raise LLMProviderError(
                f"Expected at least one expression after 'print without newline' at line {line.lineno}"
            )
        m_print_raw = re.fullmatch(
            r"print\s+without\s+newline\s+(.+)", text, flags=re.IGNORECASE
        )
        if m_print_raw:
            chunks = _split_top_level_commas(m_print_raw.group(1))
            if not chunks:
                raise LLMProviderError(
                    f"Expected at least one expression after 'print without newline' at line {line.lineno}"
                )
            return PrintRawStmt(
                expressions=[_pe(c) for c in chunks], source_line=line.lineno
            )

        # `print error <expr1>, <expr2>, ...`
        m_print_err = re.fullmatch(r"print\s+error\s+(.+)", text, flags=re.IGNORECASE)
        if m_print_err:
            chunks = _split_top_level_commas(m_print_err.group(1))
            return PrintErrorStmt(
                expressions=[_pe(c) for c in chunks], source_line=line.lineno
            )

        # `print <expr1>, <expr2>, ...`
        m_print = re.fullmatch(r"print\s+(.+)", text, flags=re.IGNORECASE)
        if m_print:
            chunks = _split_top_level_commas(m_print.group(1))
            return PrintStmt(
                expressions=[_pe(c) for c in chunks], source_line=line.lineno
            )

        # `break` / `continue`
        if re.fullmatch(r"break(?:\s+loop)?", text, flags=re.IGNORECASE):
            return BreakStmt(source_line=line.lineno)
        if re.fullmatch(r"continue(?:\s+loop)?", text, flags=re.IGNORECASE):
            return ContinueStmt(source_line=line.lineno)

        # `return [<expr>]`
        if re.fullmatch(r"return", text, flags=re.IGNORECASE):
            return ReturnStmt(value=None, source_line=line.lineno)
        m_ret = re.fullmatch(r"return\s+(.+)", text, flags=re.IGNORECASE)
        if m_ret:
            return ReturnStmt(value=_pe(m_ret.group(1)), source_line=line.lineno)

        # `call <func>(<args>)`
        m_call = re.fullmatch(
            r"call\s+([A-Za-z_]\w*)(?:\s*\(\s*(.*?)\s*\))?",
            text,
            flags=re.IGNORECASE,
        )
        if m_call:
            fn_name = m_call.group(1)
            raw_args = m_call.group(2)
            args = [_pe(a) for a in _split_top_level_commas(raw_args)] if raw_args else []
            return CallStmt(func_name=fn_name, args=args, source_line=line.lineno)

        # `use <module>`
        m_use = re.fullmatch(r"use\s+((?:\.\./)*(?:[A-Za-z0-9_][A-Za-z0-9_-]*/)*[A-Za-z_]\w*)", text, flags=re.IGNORECASE)
        if m_use:
            mod_name = m_use.group(1)
            self._load_module_symbols(mod_name)
            return ImportStmt(module=mod_name, source_line=line.lineno)
        m_use_invalid = re.fullmatch(r"use\s+(.+)", text, flags=re.IGNORECASE)
        if m_use_invalid:
            raw_mod = m_use_invalid.group(1).strip()
            raise LLMProviderError(
                f"Invalid module name {raw_mod!r} at line {line.lineno}: module name must be a bare identifier or parent-relative path like '../foo'"
            )

        # Freeform `<name> = <expr>`
        m_eq = re.fullmatch(r"([A-Za-z_]\w*)\s*=\s*(.+)", text)
        if m_eq:
            name = m_eq.group(1)
            val = _refine_list_literal_types(
                _pe(m_eq.group(2)), symbols, fn_rets, recs
            )
            if name in symbols:
                return AssignStmt(name=name, value=val, source_line=line.lineno)
            v_type = _guess_expr_type(val, symbols, fn_rets, recs)
            symbols[name] = v_type
            return VarDeclStmt(name=name, var_type=v_type, value=val, source_line=line.lineno)

        raise LLMProviderError(
            f"Heuristic frontend could not parse line {line.lineno}: {text!r}. "
            "Configure a local LLM (`--provider ollama`) or use Canonical Structured English."
        )

    def _load_module_symbols(self, mod_name: str) -> None:
        if not re.fullmatch(r"(?:\.\./)*(?:[A-Za-z0-9_][A-Za-z0-9_-]*/)*[A-Za-z_]\w*", mod_name):
            return
        source_dir = getattr(self, "_source_dir", Path.cwd())
        rel_mod = f"{mod_name}.meme"
        cur = source_dir
        for part in Path(rel_mod).parts:
            cur = cur / part
            if cur.is_symlink():
                return
        mod_file = source_dir / rel_mod
        if not mod_file.is_file():
            return
        try:
            content = mod_file.read_text(encoding="utf-8")
        except OSError:
            return
        lines = [_strip_inline_comment(l).strip() for l in content.splitlines()]
        i = 0
        while i < len(lines):
            l = lines[i]
            if not l:
                i += 1
                continue
            m_fn = re.fullmatch(
                r"function\s+([A-Za-z_]\w*)\s*\((.*?)\)(?:\s*->\s*([A-Za-z0-9_<>,\s]+))?\s*:?",
                l,
            )
            if m_fn:
                fn_name = m_fn.group(1)
                ret_str = _normalize_type((m_fn.group(3) or "Void").strip())
                self._func_returns[fn_name] = cast(MemeType, ret_str)
                i += 1
                continue
            m_rec = re.fullmatch(r"record\s+([A-Za-z_]\w*)\s*:?", l, flags=re.IGNORECASE)
            if m_rec:
                rec_name = m_rec.group(1)
                fields: dict[str, MemeType] = {}
                i += 1
                while i < len(lines) and lines[i] and not lines[i].startswith(("function ", "record ", "use ", "define ", "print ")):
                    fl = lines[i]
                    if ":" in fl:
                        fn, _, ft = fl.partition(":")
                        fields[fn.strip()] = cast(MemeType, _normalize_type(ft.strip()))
                    i += 1
                if rec_name not in BUILTIN_RECORDS:
                    self._records[rec_name] = fields
                continue
            i += 1

    @staticmethod
    def _find_free_var(expr: IRExpr, symbols: dict[str, MemeType]) -> str | None:
        if isinstance(expr, VarRefExpr) and expr.name not in symbols:
            return expr.name
        for child in iter_child_exprs(expr):
            found = HeuristicProvider._find_free_var(child, symbols)
            if found:
                return found
        return None

    @staticmethod
    def _build_sort_loop_ambiguity(
        stmt_id: int,
        lineno: int,
        source_text: str,
        target: str,
        lo_e: IRExpr,
        hi_e: IRExpr,
        preceding_stmts: list[IRStatement],
    ) -> AmbiguityDiagnostic:
        opt1_ir: list[IRStatement] = [SortCollectionStmt(target=target, direction="ascending")]
        opt2_ir: list[IRStatement] = [
            ClampCollectionStmt(target=target, min_val=lo_e, max_val=hi_e),
            SortCollectionStmt(target=target, direction="ascending"),
        ]
        candidates: list[AmbiguityCandidate] = [
            AmbiguityCandidate(
                option=1,
                description=f"Mutate `{target}` by sorting all elements in ascending order",
                canonical_meme=to_canonical_meme(ProgramIR(statements=opt1_ir)),
                replacement_ir=opt1_ir,
                replaces_whole_program=False,
            ),
            AmbiguityCandidate(
                option=2,
                description=f"Clamp each item in `{target}` between bounds and sort ascending",
                canonical_meme=to_canonical_meme(ProgramIR(statements=opt2_ir)),
                replacement_ir=opt2_ir,
                replaces_whole_program=False,
            ),
        ]

        rebuilt_whole: list[IRStatement] = []
        found_rand = False
        for prev in preceding_stmts:
            if (
                isinstance(prev, VarDeclStmt)
                and prev.name == target
                and isinstance(prev.value, RandomListExpr)
            ):
                found_rand = True
                rebuilt_whole.append(
                    VarDeclStmt(
                        name=prev.name,
                        var_type=prev.var_type,
                        value=RandomListExpr(
                            count=prev.value.count,
                            min_val=lo_e,
                            max_val=hi_e,
                            implicit_bounds=False,
                        ),
                        source_line=prev.source_line,
                    )
                )
            else:
                rebuilt_whole.append(prev)

        if found_rand:
            rebuilt_whole.append(SortCollectionStmt(target=target, direction="ascending"))
            candidates.append(
                AmbiguityCandidate(
                    option=3,
                    description=f"Generate random integers restricted to the specified range for `{target}` and sort ascending",
                    canonical_meme=to_canonical_meme(ProgramIR(statements=rebuilt_whole)),
                    replacement_ir=rebuilt_whole,
                    replaces_whole_program=True,
                )
            )

        return AmbiguityDiagnostic(
            statement_id=stmt_id,
            source_line=lineno,
            source_text=source_text,
            reason=(
                f"Combining an element-wise loop (`for each ... in {target}`) with a range-qualified "
                "`sort` has multiple conflicting semantic interpretations."
            ),
            candidates=candidates,
        )

"""Shared code-generation plumbing common to all target backends.

Holds the language-neutral pieces that were previously copy-pasted (and
gradually drifted) across the six backends: the MemeType expression type
inference (`infer_type`), `Map<...>` / `Set<...>` type decomposition, and
C-family string-literal escaping. Per-backend specifics (identifier
keyword tables, TS-specific typing defaults) stay in the backend modules.
"""

from __future__ import annotations

import re

from memelang.ir.schema import (
    ArgAtExpr,
    ArgCountExpr,
    BUILTIN_RECORDS,
    Base64DecodeExpr,
    Base64EncodeExpr,
    BinaryOpExpr,
    BytesFromListExpr,
    BytesFromFloatBufferExpr,
    BytesFromStringExpr,
    BytesLengthExpr,
    BytesOfSizeExpr,
    BytesSliceExpr,
    BytesToHexExpr,
    CallExpr,
    CharacterOfExpr,
    CurrentDirExpr,
    CurrentEpochExpr,
    EmptyBytesExpr,
    EmptyFloatBufferExpr,
    EmptySetExpr,
    EnvVarExpr,
    FileExistsExpr,
    FileStatExpr,
    FloatOfExpr,
    FloatBufferDotExpr,
    FloatBufferFromBytesExpr,
    FloatBufferFromListExpr,
    FloatBufferLengthExpr,
    FloatBufferOfSizeExpr,
    FloatBufferSliceExpr,
    FloatBufferSumExpr,
    FormatFloatExpr,
    FormatIntExpr,
    FuncDefStmt,
    IRExpr,
    IRStatement,
    IntOfExpr,
    IsDigitExpr,
    IsLetterExpr,
    IsLowerExpr,
    IsTerminalExpr,
    IsUpperExpr,
    ListFilesExpr,
    ListFromFloatBufferExpr,
    ListIndexExpr,
    ListLengthExpr,
    ListLiteralExpr,
    LiteralExpr,
    MapGetExpr,
    MapHasKeyExpr,
    MapLiteralExpr,
    MathConstExpr,
    MathFuncExpr,
    MemeType,
    MonotonicMsExpr,
    NumberOfExpr,
    OptionalIsNothingExpr,
    OptionalNoneExpr,
    OptionalUnwrapExpr,
    OptionalUnwrapOrDefaultExpr,
    OptionalWrapExpr,
    ParseIntExpr,
    ParseIntOrDefaultExpr,
    PathWithinExpr,
    ProgramIR,
    RandomFloatExpr,
    RandomIntExpr,
    RandomListExpr,
    RandomUuidExpr,
    SecureRandomHexExpr,
    SecureRandomIntExpr,
    ReadFileBytesChunkExpr,
    ReadFileBytesExpr,
    ReadFileLinesExpr,
    ReadFileStringExpr,
    ReadInputExpr,
    ReadJsonListExpr,
    ReadJsonRecordExpr,
    ReadJsonRecordsExpr,
    ReadKeyExpr,
    ReadLineOptExpr,
    RealpathExpr,
    RecordDefStmt,
    RecordFieldExpr,
    RecordLiteralExpr,
    RunCommandExpr,
    RunInteractiveExpr,
    SetContainsExpr,
    SetLengthExpr,
    SetLiteralExpr,
    Sha256Expr,
    Sha256FileExpr,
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
    TerminalSizeExpr,
    TryChangeDirExpr,
    UnaryOpExpr,
    VarDeclStmt,
    VarRefExpr,
    builtin_record_stmt,
)
from memelang.ir.walk import iter_child_exprs, iter_stmt_bodies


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


# Historical alias: c_gen and ts_gen named this helper `_set_types_of`.
_set_types_of = _set_type_of


_CODEGEN_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

# Canonical Wave S2 key-decoder constants shared across all six backends.
READ_KEY_ESC_TIMEOUT_MS = 25
READ_KEY_CSI_MAX_LEN = 16

CSI_KEY_TABLE: tuple[tuple[str, str], ...] = (
    ("[A", "up"), ("[B", "down"), ("[C", "right"), ("[D", "left"),
    ("[H", "home"), ("[1~", "home"), ("[7~", "home"),
    ("[F", "end"), ("[4~", "end"), ("[8~", "end"),
    ("[2~", "insert"), ("[3~", "delete"),
    ("[5~", "page_up"), ("[6~", "page_down"),
    ("[Z", "shift+tab"),
    ("[11~", "f1"), ("[12~", "f2"), ("[13~", "f3"), ("[14~", "f4"),
    ("[15~", "f5"), ("[17~", "f6"), ("[18~", "f7"), ("[19~", "f8"),
    ("[20~", "f9"), ("[21~", "f10"), ("[23~", "f11"), ("[24~", "f12"),
)

SS3_KEY_TABLE: tuple[tuple[str, str], ...] = (
    ("A", "up"), ("B", "down"), ("C", "right"), ("D", "left"),
    ("H", "home"), ("F", "end"),
    ("P", "f1"), ("Q", "f2"), ("R", "f3"), ("S", "f4"),
)


def validate_ident(name: str) -> str:
    """Reject unvalidated IR identifiers before emitting target code."""
    if not _CODEGEN_IDENT_RE.fullmatch(name):
        raise ValueError(f"Invalid Memelang identifier {name!r}")
    return name


def escape_str(val: str, ctrl_mode: str) -> str:
    """Escape ``val`` as a double-quoted string literal for C-family targets.

    ``ctrl_mode`` selects how control characters (< 0x20) are emitted:

    - ``"c"``: splice the literal (``"\\x01""...``), keeping it a single
      logical string in C
    - ``"cpp"``: splice with explicit spacing (``"\\x01" "..."``)
    - ``"go"`` / ``"rust"``: raw ``\\xNN`` escape inside the literal
    - any other value: leave the character as-is
    """
    out: list[str] = ['"']
    prev_q = False
    for ch in val:
        if ch == "\\":
            out.append("\\\\")
            prev_q = False
        elif ch == '"':
            out.append('\\"')
            prev_q = False
        elif ch == "\n":
            out.append("\\n")
            prev_q = False
        elif ch == "\r":
            out.append("\\r")
            prev_q = False
        elif ch == "\t":
            out.append("\\t")
            prev_q = False
        elif ord(ch) < 32:
            if ctrl_mode == "c":
                out.append(f'\\x{ord(ch):02x}""')
            elif ctrl_mode == "cpp":
                out.append(f'\\x{ord(ch):02x}" "')
            elif ctrl_mode in ("go", "rust"):
                out.append(f"\\x{ord(ch):02x}")
            else:
                out.append(ch)
            prev_q = False
        elif ch == "?" and ctrl_mode in ("c", "cpp"):
            out.append("\\?" if prev_q else "?")
            prev_q = True
        else:
            out.append(ch)
            prev_q = False
    out.append('"')
    return "".join(out)


def _get_transitive_json_records(initial: set[str], records: dict[str, dict[str, MemeType]]) -> set[str]:
    result = set(initial)
    queue = list(initial)
    while queue:
        rec = queue.pop()
        for ftype in records.get(rec, {}).values():
            base = ftype[9:-1] if ftype.startswith("Optional<") and ftype.endswith(">") else ftype
            if base in records:
                if base not in result:
                    result.add(base)
                    queue.append(base)
            elif base.startswith("List<") and base.endswith(">"):
                el = base[5:-1]
                el_base = el[9:-1] if el.startswith("Optional<") and el.endswith(">") else el
                if el_base in records and el_base not in result:
                    result.add(el_base)
                    queue.append(el_base)
            elif base.startswith("Set<") and base.endswith(">"):
                el = base[4:-1]
                if el in records and el not in result:
                    result.add(el)
                    queue.append(el)
            elif base.startswith("Map<") and base.endswith(">"):
                mt = _map_types_of(base)
                if mt:
                    _, v_t = mt
                    v_base = v_t[9:-1] if v_t.startswith("Optional<") and v_t.endswith(">") else v_t
                    if v_base in records and v_base not in result:
                        result.add(v_base)
                        queue.append(v_base)
    return result


def _collect_builtin_names_from_type(meme_type: str, used: set[str]) -> None:
    meme_type = meme_type.strip()
    if meme_type in BUILTIN_RECORDS:
        used.add(meme_type)
        return
    if meme_type.startswith("Optional<") and meme_type.endswith(">"):
        _collect_builtin_names_from_type(meme_type[9:-1], used)
        return
    if meme_type.startswith("List<") and meme_type.endswith(">"):
        _collect_builtin_names_from_type(meme_type[5:-1], used)
        return
    set_t = _set_type_of(meme_type)
    if set_t is not None:
        _collect_builtin_names_from_type(set_t, used)
        return
    map_t = _map_types_of(meme_type)
    if map_t is not None:
        _collect_builtin_names_from_type(map_t[0], used)
        _collect_builtin_names_from_type(map_t[1], used)


def _scan_expr_builtin_records(expr: IRExpr, used: set[str]) -> None:
    if isinstance(expr, RunCommandExpr):
        used.add("ProcessResult")
    elif isinstance(expr, TerminalSizeExpr):
        used.add("TerminalSize")
    elif isinstance(expr, FileStatExpr):
        used.add("FileStat")
    elif isinstance(expr, ListLiteralExpr):
        _collect_builtin_names_from_type(expr.element_type, used)
    elif isinstance(expr, MapLiteralExpr):
        _collect_builtin_names_from_type(expr.key_type, used)
        _collect_builtin_names_from_type(expr.value_type, used)
    elif isinstance(expr, (EmptySetExpr, SetLiteralExpr)):
        _collect_builtin_names_from_type(expr.element_type, used)
    elif isinstance(expr, (RecordLiteralExpr, ReadJsonRecordExpr, ReadJsonRecordsExpr)):
        _collect_builtin_names_from_type(expr.record_name, used)
    elif isinstance(expr, ReadJsonListExpr):
        _collect_builtin_names_from_type(expr.element_type, used)
    for child in iter_child_exprs(expr):
        _scan_expr_builtin_records(child, used)


def _scan_stmts_builtin_records(stmts: list[IRStatement], used: set[str]) -> None:
    for stmt in stmts:
        if isinstance(stmt, VarDeclStmt):
            _collect_builtin_names_from_type(stmt.var_type, used)
        elif isinstance(stmt, FuncDefStmt):
            _collect_builtin_names_from_type(stmt.return_type, used)
            for param in stmt.params:
                _collect_builtin_names_from_type(param.param_type, used)
        elif isinstance(stmt, RecordDefStmt):
            for f in stmt.fields:
                _collect_builtin_names_from_type(f.field_type, used)
        for expr in iter_child_exprs(stmt):
            _scan_expr_builtin_records(expr, used)
        for body in iter_stmt_bodies(stmt):
            _scan_stmts_builtin_records(body, used)


def used_builtin_records(ir: ProgramIR) -> list[RecordDefStmt]:
    """Return canonical RecordDefStmts for built-in records referenced by `ir`."""
    used: set[str] = set()
    _scan_stmts_builtin_records([*ir.imported_definitions, *ir.statements], used)
    return [builtin_record_stmt(name) for name in BUILTIN_RECORDS if name in used]


class BaseGen:
    """Common base class for target code generators.

    Backends declare their own ``func_returns`` / ``records`` state and
    inherit the language-neutral expression type inference below.
    """

    func_returns: dict[str, MemeType]
    records: dict[str, dict[str, MemeType]]

    # Per-backend fallback defaults used by ``infer_type``. Backends whose
    # language defaults differ (e.g. TypeScript infers ``String`` for unknown
    # variables and ``Void`` for unknown calls) override these.
    unknown_type: MemeType = "Int"
    call_default_type: MemeType = "Int"

    def infer_type(self, expr: IRExpr, scope: dict[str, MemeType]) -> MemeType:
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
                return self.infer_type(expr.args[0], scope)
            return "Float"
        if isinstance(expr, NumberOfExpr):
            return "Int"
        if isinstance(expr, CharacterOfExpr):
            return "String"
        if isinstance(expr, LiteralExpr):
            return expr.data_type
        if isinstance(expr, ListLiteralExpr):
            return f"List<{expr.element_type}>"
        if isinstance(expr, VarRefExpr):
            return scope.get(expr.name, self.unknown_type)
        if isinstance(expr, RandomListExpr):
            return "List<Int>"
        if isinstance(expr, ReadJsonListExpr):
            if expr.default_val is not None and not isinstance(expr.default_val, OptionalNoneExpr):
                return f"List<{expr.element_type}>"
            if expr.default_val is not None:
                return f"Optional<List<{expr.element_type}>>"
            return f"List<{expr.element_type}>"
        if isinstance(expr, ReadFileStringExpr):
            if expr.default_val is not None and not isinstance(expr.default_val, OptionalNoneExpr):
                return "String"
            if expr.default_val is not None:
                return "Optional<String>"
            return "String"
        if isinstance(expr, ReadFileLinesExpr):
            if expr.default_val is not None and not isinstance(expr.default_val, OptionalNoneExpr):
                return "List<String>"
            if expr.default_val is not None:
                return "Optional<List<String>>"
            return "List<String>"
        if isinstance(expr, ReadJsonRecordExpr):
            if expr.default_val is not None and not isinstance(expr.default_val, OptionalNoneExpr):
                return expr.record_name
            return f"Optional<{expr.record_name}>"
        if isinstance(expr, ReadJsonRecordsExpr):
            if expr.default_val is not None and not isinstance(expr.default_val, OptionalNoneExpr):
                return f"List<{expr.record_name}>"
            return f"Optional<List<{expr.record_name}>>"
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
        if isinstance(expr, IsTerminalExpr):
            return "Bool"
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
        if isinstance(expr, StringSplitExpr):
            return "List<String>"
        if isinstance(expr, ListFilesExpr):
            return "List<String>"
        if isinstance(expr, (StrEndsWithExpr, StrStartsWithExpr, StrContainsExpr, FileExistsExpr, IsDigitExpr, IsLetterExpr, IsUpperExpr, IsLowerExpr)):
            return "Bool"
        if isinstance(
            expr,
            (RandomIntExpr, ListLengthExpr, StringLengthExpr, StringIndexOfExpr, ArgCountExpr, ParseIntExpr, ParseIntOrDefaultExpr),
        ):
            return "Int"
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
                Sha256Expr,
            ),
        ):
            return "String"
        if isinstance(expr, ListIndexExpr):
            col_t = self.infer_type(expr.target, scope)
            if col_t == "Bytes":
                return "Int"
            if col_t == "FloatBuffer":
                return "Float"
            if col_t.startswith("List<"):
                return col_t[5:-1]
            map_t = _map_types_of(col_t)
            if map_t is not None:
                return map_t[1]
            return "Int"
        if isinstance(expr, CallExpr):
            return self.func_returns.get(expr.func_name, self.call_default_type)
        if isinstance(expr, ReadInputExpr):
            return expr.target_type
        if isinstance(expr, RecordLiteralExpr):
            return expr.record_name
        if isinstance(expr, RecordFieldExpr):
            target_t = self.infer_type(expr.target, scope)
            if target_t in self.records:
                return self.records[target_t].get(expr.field_name, "String")
            if target_t in BUILTIN_RECORDS:
                return dict(BUILTIN_RECORDS[target_t]).get(expr.field_name, "String")
            return "String"
        if isinstance(expr, MapLiteralExpr):
            return f"Map<{expr.key_type}, {expr.value_type}>"
        if isinstance(expr, MapGetExpr):
            target_t = self.infer_type(expr.target, scope)
            mt = _map_types_of(target_t)
            return mt[1] if mt else "String"
        if isinstance(expr, (MapHasKeyExpr, SetContainsExpr)):
            return "Bool"
        if isinstance(expr, (EmptySetExpr, SetLiteralExpr)):
            return f"Set<{expr.element_type}>"
        if isinstance(expr, SetLengthExpr):
            return "Int"
        if isinstance(expr, OptionalNoneExpr):
            return "Optional<Void>"
        if isinstance(expr, OptionalWrapExpr):
            return f"Optional<{self.infer_type(expr.value, scope)}>"
        if isinstance(expr, OptionalIsNothingExpr):
            return "Bool"
        if isinstance(expr, (OptionalUnwrapExpr, OptionalUnwrapOrDefaultExpr)):
            tgt_t = self.infer_type(expr.target, scope)
            if tgt_t.startswith("Optional<") and tgt_t.endswith(">"):
                return tgt_t[9:-1]
            if isinstance(expr, OptionalUnwrapOrDefaultExpr):
                return self.infer_type(expr.default_val, scope)
            return "Int"
        if isinstance(expr, UnaryOpExpr):
            return "Bool" if expr.op == "not" else self.infer_type(expr.operand, scope)
        if isinstance(expr, BinaryOpExpr):
            if expr.op in ("==", "!=", "<", "<=", ">", ">=", "and", "or"):
                return "Bool"
            if expr.op == "//":
                return "Int"
            return self.infer_type(expr.left, scope)
        return self.unknown_type

"""Deterministic TypeScript (`tsc` -> Node.js) code generator for Memelang ProgramIR.

Emits clean, standard TypeScript code covering the full Memelang surface:
- Records -> interfaces + object literals with `_meme_type` tags and deep equality
- Lists -> standard JS Array<T>
- Maps -> standard JS Map<K, V> with sorted-key iteration snapshots
- Optional<T> -> (T | null) with lazy `_meme_unwrap_or_else`
- Numbers -> JS number (safe integer range up to 2^53; integral floats format as ints)
- File I/O -> node:fs via minimal ambient declarations (no @types/node required)
- argv -> process.argv.slice(1) matching argc/argv conventions
- Strings -> JS strings (ASCII byte parity across all test fixtures)
"""

from __future__ import annotations

import json
import math

from memelang.codegen.base import (
    BaseGen,
    CSI_KEY_TABLE,
    READ_KEY_CSI_MAX_LEN,
    READ_KEY_ESC_TIMEOUT_MS,
    SS3_KEY_TABLE,
    _get_transitive_json_records,
    _set_types_of,
    used_builtin_records,
    validate_ident,
)
from memelang.ir.canonical import format_expr
from memelang.ir.schema import (
    AppendFileStmt,
    ArgAtExpr,
    ArgCountExpr,
    AssertStmt,
    AssignStmt,
    Base64DecodeExpr,
    Base64EncodeExpr,
    BinaryOpExpr,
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
    EnterRawModeStmt,
    EnvVarExpr,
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
    ForEachStmt,
    FormatIntExpr,
    FormatFloatExpr,
    FloatOfExpr,
    IntOfExpr,
    MathConstExpr,
    MathFuncExpr,
    ForRangeStmt,
    FuncDefStmt,
    FuncParam,
    IRExpr,
    IRStatement,
    IfStmt,
    ImportStmt,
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
    NumberOfExpr,
    MapGetExpr,
    MapHasKeyExpr,
    MapLiteralExpr,
    EmptySetExpr,
    SetAddStmt,
    SetContainsExpr,
    SetLengthExpr,
    SetLiteralExpr,
    SetRemoveStmt,
    MapSetStmt,
    MemeType,
    MoveFileStmt,
    MonotonicMsExpr,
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
    RecordFieldExpr,
    RecordLiteralExpr,
    RecordSetFieldStmt,
    ReturnStmt,
    RunCommandExpr,
    RunInteractiveExpr,
    SetEnvVarStmt,
    Sha256Expr,
    Sha256FileExpr,
    SleepMsStmt,
    SortCollectionStmt,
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

_TS_KEYWORDS = {
    "abstract", "any", "as", "asserts", "async", "await", "boolean", "break",
    "case", "catch", "class", "const", "continue", "debugger", "declare",
    "default", "delete", "do", "else", "enum", "export", "extends", "false",
    "finally", "for", "from", "function", "get", "if", "implements", "import",
    "in", "infer", "instanceof", "interface", "is", "keyof", "let", "module",
    "namespace", "never", "new", "null", "number", "object", "of", "package",
    "private", "protected", "public", "readonly", "require", "return", "set",
    "static", "string", "super", "switch", "symbol", "this", "throw", "true",
    "try", "type", "typeof", "undefined", "unique", "unknown", "var", "void",
    "while", "with", "yield", "Math", "Number", "console", "process",
}


def _ts_ident(name: str) -> str:
    clean = validate_ident(name)
    if clean in _TS_KEYWORDS or clean.startswith("_meme_") or (clean and clean[0].isdigit()):
        return f"_{clean}"
    return clean


def _split_map_types(map_type_str: str) -> tuple[str, str]:
    assert map_type_str.startswith("Map<") and map_type_str.endswith(">")
    inner = map_type_str[4:-1]
    depth = 0
    split_idx = -1
    for i, ch in enumerate(inner):
        if ch == "<":
            depth += 1
        elif ch == ">":
            depth -= 1
        elif ch == "," and depth == 0:
            split_idx = i
            break
    if split_idx == -1:
        return "String", "String"
    return inner[:split_idx].strip(), inner[split_idx + 1:].strip()


def _map_types_of(type_str: str) -> tuple[str, str] | None:
    if type_str.startswith("Map<") and type_str.endswith(">"):
        return _split_map_types(type_str)
    return None


def _ts_set_cmp_expr(el_t: str) -> str:
    if el_t == "String":
        return '(a: string, b: string) => (a < b ? -1 : a > b ? 1 : 0)'
    if el_t in ("Int", "Float"):
        return '(a: number, b: number) => (a < b ? -1 : a > b ? 1 : 0)'
    if el_t == "Bool":
        return '(a: boolean, b: boolean) => (Number(a) - Number(b))'
    return f"_meme_set_cmp_{_ts_ident(el_t)}"


def _ts_type(t: str) -> str:
    if t == "Int" or t == "Float":
        return "number"
    if t == "String":
        return "string"
    if t == "Bytes":
        return "Uint8Array"
    if t == "FloatBuffer":
        return "Float64Array"
    if t == "Bool":
        return "boolean"
    if t == "Void":
        return "void"
    if t.startswith("List<") and t.endswith(">"):
        inner = t[5:-1]
        return f"{_ts_type(inner)}[]"
    if t.startswith("Map<") and t.endswith(">"):
        k, v = _split_map_types(t)
        return f"Map<{_ts_type(k)}, {_ts_type(v)}>"
    if t.startswith("Set<") and t.endswith(">"):
        return f"Array<{_ts_type(t[4:-1].strip())}>"
    if t.startswith("Optional<") and t.endswith(">"):
        inner = t[9:-1]
        return f"({_ts_type(inner)} | null)"
    return _ts_ident(t)


class _TSGen(BaseGen):
    def __init__(self) -> None:
        self.records: dict[str, dict[str, str]] = {}
        self.uses_set = False
        self.set_cmp_records: set[str] = set()
        self.func_returns: dict[str, str] = {}
        self.func_params: dict[str, list[FuncParam]] = {}
        self.current_func_return: str | None = None
        self.uses_json_records = False
        self.uses_json_write = False
        self.json_records_read: set[str] = set()
        self.json_record_lists_read: set[str] = set()
        self.json_records_write: set[str] = set()
        self._match_counter = 0
        self.uses_run_command = False
        self.uses_run_interactive = False
        self.uses_current_dir = False
        self.uses_change_dir = False
        self.uses_set_env_var = False
        self.uses_read_line_opt = False
        self.uses_raw_mode = False
        self.uses_terminal_size = False
        self.uses_file_stat = False
        self.uses_realpath = False
        self.uses_path_within = False
        self.uses_monotonic_ms = False
        self.uses_read_key = False
        self.uses_sleep_ms = False
        self.uses_math_helpers = False
        self.uses_csprng = False
        self.uses_bytes = False
        self.uses_base64 = False
        self.uses_sha256_file = False
        self.uses_file_bytes = False
        self.uses_fbuf = False

    # TypeScript-specific type-inference fallbacks and refined binary-op
    # inference live here; everything else is inherited from BaseGen.
    unknown_type: MemeType = "String"
    call_default_type: MemeType = "Void"

    def infer_type(self, expr: IRExpr, scope: dict[str, MemeType]) -> str:
        if isinstance(expr, BinaryOpExpr):
            if expr.op in ("==", "!=", "<", "<=", ">", ">=", "and", "or"):
                return "Bool"
            lt = self.infer_type(expr.left, scope)
            rt = self.infer_type(expr.right, scope)
            if lt == "String" or rt == "String":
                return "String"
            if lt == "Float" or rt == "Float":
                return "Float"
            return "Int"
        return super().infer_type(expr, scope)

    def _copy_bytes_expr(
        self, expr: IRExpr, scope: dict[str, MemeType], expected_type: str | None = None
    ) -> str:
        code = self.gen_expr(expr, scope, expected_type)
        if (expected_type == "Bytes" or self.infer_type(expr, scope) == "Bytes") and not isinstance(
            expr, (EmptyBytesExpr, BytesOfSizeExpr, BytesFromStringExpr, BytesFromListExpr, BytesSliceExpr, BytesFromFloatBufferExpr)
        ):
            return f"new Uint8Array({code})"
        if (expected_type == "FloatBuffer" or self.infer_type(expr, scope) == "FloatBuffer") and not isinstance(
            expr, (EmptyFloatBufferExpr, FloatBufferOfSizeExpr, FloatBufferFromListExpr, FloatBufferSliceExpr)
        ):
            return f"new Float64Array({code})"
        return code

    def gen_expr(self, expr: IRExpr, scope: dict[str, MemeType], expected_type: str | None = None) -> str:
        if isinstance(expr, LiteralExpr):
            if expr.data_type == "Bool":
                return "true" if expr.value else "false"
            if expr.data_type == "Int":
                return str(int(expr.value))
            if expr.data_type == "Float":
                f_val = float(expr.value)
                if math.isnan(f_val):
                    return "NaN"
                if math.isinf(f_val):
                    return "-Infinity" if f_val < 0 else "Infinity"
                return str(f_val)
            if expr.data_type == "String":
                return json.dumps(str(expr.value))
            return json.dumps(str(expr.value))

        if isinstance(expr, VarRefExpr):
            return _ts_ident(expr.name)

        if isinstance(expr, BinaryOpExpr):
            left_t = self.infer_type(expr.left, scope)
            right_t = self.infer_type(expr.right, scope)
            left = self.gen_expr(expr.left, scope)
            right = self.gen_expr(expr.right, scope)

            if expr.op == "+":
                if left_t == "String" or right_t == "String":
                    return f"({left} + {right})"
                return f"({left} + {right})"
            if expr.op == "-":
                return f"({left} - {right})"
            if expr.op == "*":
                return f"({left} * {right})"
            if expr.op == "//":
                return f"(Math.trunc({left} / {right}) || 0)"
            if expr.op == "/":
                if left_t == "Int" and right_t == "Int":
                    return f"(Math.trunc({left} / {right}) || 0)"
                return f"({left} / {right})"
            if expr.op == "%":
                return f"({left} % {right})"
            if expr.op == "==":
                return f"_meme_eq({left}, {right})"
            if expr.op == "!=":
                return f"(!_meme_eq({left}, {right}))"
            if expr.op == "<":
                return f"({left} < {right})"
            if expr.op == "<=":
                return f"({left} <= {right})"
            if expr.op == ">":
                return f"({left} > {right})"
            if expr.op == ">=":
                return f"({left} >= {right})"
            if expr.op == "and":
                return f"({left} && {right})"
            if expr.op == "or":
                return f"({left} || {right})"
            return f"({left} {expr.op} {right})"

        if isinstance(expr, UnaryOpExpr):
            op = self.gen_expr(expr.operand, scope)
            if expr.op == "not":
                return f"(!{op})"
            if expr.op == "-":
                return f"(-{op})"
            return f"({expr.op}{op})"

        if isinstance(expr, CallExpr):
            args = ", ".join(self._copy_bytes_expr(a, scope) for a in expr.args)
            return f"{_ts_ident(expr.func_name)}({args})"

        if isinstance(expr, ListLiteralExpr):
            elems = ", ".join(self._copy_bytes_expr(e, scope, expr.element_type) for e in expr.elements)
            return f"[{elems}]"

        if isinstance(expr, ListIndexExpr):
            tgt_t = self.infer_type(expr.target, scope)
            idx = self.gen_expr(expr.index, scope)
            tgt = self.gen_expr(expr.target, scope)
            if tgt_t == "Bytes":
                self.uses_bytes = True
                return f"_meme_bytes_get({tgt}, {idx})"
            if tgt_t == "FloatBuffer":
                self.uses_fbuf = True
                return f"_meme_fbuf_get({tgt}, {idx})"
            if tgt_t.startswith("Map<"):
                return f"_meme_map_get({tgt}, {idx})"
            return f"_meme_list_get({tgt}, {idx})"

        if isinstance(expr, ListLengthExpr):
            tgt_t = self.infer_type(expr.target, scope)
            tgt = self.gen_expr(expr.target, scope)
            if tgt_t.startswith("Map<"):
                return f"{tgt}.size"
            return f"{tgt}.length"

        if isinstance(expr, MapLiteralExpr):
            entries = ", ".join(
                f"[{self.gen_expr(e.key, scope, expr.key_type)}, {self._copy_bytes_expr(e.value, scope, expr.value_type)}]"
                for e in expr.entries
            )
            return f"new Map([{entries}])"

        if isinstance(expr, MapGetExpr):
            tgt = self.gen_expr(expr.target, scope)
            k = self.gen_expr(expr.key, scope)
            if expr.default_val is not None:
                dflt = self.gen_expr(expr.default_val, scope)
                return f"_meme_map_get({tgt}, {k}, {dflt})"
            return f"_meme_map_get({tgt}, {k})"

        if isinstance(expr, MapHasKeyExpr):
            return f"{self.gen_expr(expr.target, scope)}.has({self.gen_expr(expr.key, scope)})"

        if isinstance(expr, RecordLiteralExpr):
            validate_ident(expr.record_name)
            field_init: list[str] = [f"_meme_type: {json.dumps(expr.record_name)}"]
            r_schema = self.records.get(expr.record_name, {})
            for f in expr.fields:
                f_type = r_schema.get(f.name)
                field_init.append(f"{_ts_ident(f.name)}: {self._copy_bytes_expr(f.value, scope, f_type)}")
            return f"({{ {', '.join(field_init)} }})"

        if isinstance(expr, RecordFieldExpr):
            return f"({self.gen_expr(expr.target, scope)}).{_ts_ident(expr.field_name)}"

        if isinstance(expr, OptionalNoneExpr):
            return "null"

        if isinstance(expr, OptionalWrapExpr):
            return self._copy_bytes_expr(expr.value, scope)

        if isinstance(expr, OptionalIsNothingExpr):
            tgt = self.gen_expr(expr.target, scope)
            if expr.negated:
                return f"({tgt} !== null)"
            return f"({tgt} === null)"

        if isinstance(expr, OptionalUnwrapExpr):
            return f"_meme_unwrap({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, OptionalUnwrapOrDefaultExpr):
            tgt = self.gen_expr(expr.target, scope)
            dflt = self.gen_expr(expr.default_val, scope)
            return f"_meme_unwrap_or_else({tgt}, () => {dflt})"

        if isinstance(expr, StrContainsExpr):
            return f"({self.gen_expr(expr.target, scope)}).includes({self.gen_expr(expr.substring, scope)})"

        if isinstance(expr, StrStartsWithExpr):
            return f"({self.gen_expr(expr.target, scope)}).startsWith({self.gen_expr(expr.prefix, scope)})"

        if isinstance(expr, StrEndsWithExpr):
            return f"({self.gen_expr(expr.target, scope)}).endsWith({self.gen_expr(expr.suffix, scope)})"

        if isinstance(expr, StringReplaceExpr):
            return f"_meme_str_replace({self.gen_expr(expr.target, scope)}, {self.gen_expr(expr.old, scope)}, {self.gen_expr(expr.new, scope)})"

        if isinstance(expr, StringUpperExpr):
            return f"({self.gen_expr(expr.target, scope)}).toUpperCase()"

        if isinstance(expr, StringLowerExpr):
            return f"({self.gen_expr(expr.target, scope)}).toLowerCase()"

        if isinstance(expr, StringTrimExpr):
            return f"({self.gen_expr(expr.target, scope)}).trim()"

        if isinstance(expr, StringSplitExpr):
            return f"_meme_str_split({self.gen_expr(expr.target, scope)}, {self.gen_expr(expr.separator, scope)})"

        if isinstance(expr, StringJoinExpr):
            return f"({self.gen_expr(expr.items, scope)}).join({self.gen_expr(expr.separator, scope)})"

        if isinstance(expr, StringIndexOfExpr):
            return f"_meme_str_index_of({self.gen_expr(expr.target, scope)}, {self.gen_expr(expr.substring, scope)})"

        if isinstance(expr, StringCharAtExpr):
            return f"_meme_char_at({self.gen_expr(expr.target, scope)}, {self.gen_expr(expr.index, scope)})"

        if isinstance(expr, StringLengthExpr):
            return f"({self.gen_expr(expr.target, scope)}).length"

        if isinstance(expr, StringSliceExpr):
            return f"_meme_str_slice({self.gen_expr(expr.target, scope)}, {self.gen_expr(expr.start, scope)}, {self.gen_expr(expr.end, scope)})"

        if isinstance(expr, ParseIntExpr):
            return f"_meme_parse_int({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, ParseIntOrDefaultExpr):
            tgt = self.gen_expr(expr.target, scope)
            dflt = self.gen_expr(expr.default_val, scope)
            return f"_meme_parse_int_or_else({tgt}, () => {dflt})"

        if isinstance(expr, IsDigitExpr):
            return f"_meme_is_digit({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, IsLetterExpr):
            return f"_meme_is_letter({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, IsUpperExpr):
            return f"_meme_is_upper({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, IsLowerExpr):
            return f"_meme_is_lower({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, FormatIntExpr):
            return f"String({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, FormatFloatExpr):
            tgt = self.gen_expr(expr.target, scope)
            dec = self.gen_expr(expr.decimals, scope)
            return f"_meme_format_float({tgt}, {dec})"

        if isinstance(expr, FloatOfExpr):
            return f"Number({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, IntOfExpr):
            self.uses_math_helpers = True
            return f"_meme_int_of({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, MathConstExpr):
            return "Math.PI"

        if isinstance(expr, MathFuncExpr):
            fn = expr.func
            arg_codes = [self.gen_expr(a, scope) for a in expr.args]
            if fn == "abs":
                at = self.infer_type(expr.args[0], scope)
                if at == "Int":
                    self.uses_math_helpers = True
                    return f"_meme_abs_int({arg_codes[0]})"
                return f"Math.abs({arg_codes[0]})"
            if fn == "min":
                return f"Math.min({arg_codes[0]}, {arg_codes[1]})"
            if fn == "max":
                return f"Math.max({arg_codes[0]}, {arg_codes[1]})"
            if fn == "clamp":
                self.uses_math_helpers = True
                return f"_meme_clamp({arg_codes[0]}, {arg_codes[1]}, {arg_codes[2]})"
            if fn in ("floor", "ceil", "round", "sqrt", "log", "exp"):
                self.uses_math_helpers = True
                return f"_meme_{fn}({arg_codes[0]})"
            if fn == "pow":
                self.uses_math_helpers = True
                return f"_meme_pow({arg_codes[0]}, {arg_codes[1]})"
            if fn == "hypot":
                self.uses_math_helpers = True
                return f"_meme_hypot({arg_codes[0]}, {arg_codes[1]})"
            if fn in ("tanh", "sin", "cos"):
                return f"Math.{fn}({arg_codes[0]})"
            if fn == "atan2":
                return f"Math.atan2({arg_codes[0]}, {arg_codes[1]})"
            raise ValueError(f"Unsupported math function: {fn}")

        if isinstance(expr, NumberOfExpr):
            return f"_meme_number_of({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, CharacterOfExpr):
            return f"_meme_character_of({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, Sha256Expr):
            if self.infer_type(expr.target, scope) == "Bytes":
                self.uses_bytes = True
                return f"_meme_sha256_bytes({self.gen_expr(expr.target, scope)})"
            return f"_meme_sha256({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, CurrentEpochExpr):
            return "Math.floor(Date.now() / 1000)"

        if isinstance(expr, EnvVarExpr):
            v = self.gen_expr(expr.var_name, scope)
            if expr.default_val is not None and not isinstance(expr.default_val, OptionalNoneExpr):
                d = self.gen_expr(expr.default_val, scope)
                return f"((process.env[{v}] ?? {d}))"
            return f"((process.env[{v}] ?? null))"

        if isinstance(expr, FileExistsExpr):
            return f"_meme_file_exists({self.gen_expr(expr.filepath, scope)})"

        if isinstance(expr, ReadFileStringExpr):
            if expr.default_val is not None:
                p = self.gen_expr(expr.filepath, scope)
                call = f"_meme_read_file_string_opt({p})"
                if not isinstance(expr.default_val, OptionalNoneExpr):
                    d = self.gen_expr(expr.default_val, scope)
                    return f"((_r => _r !== null ? _r : {d})({call}))"
                return call
            return f"_meme_read_file_string({self.gen_expr(expr.filepath, scope)})"

        if isinstance(expr, ReadFileLinesExpr):
            if expr.default_val is not None:
                p = self.gen_expr(expr.filepath, scope)
                call = f"_meme_read_file_lines_opt({p})"
                if not isinstance(expr.default_val, OptionalNoneExpr):
                    d = self.gen_expr(expr.default_val, scope)
                    return f"((_r => _r !== null ? _r : {d})({call}))"
                return call
            return f"_meme_read_file_lines({self.gen_expr(expr.filepath, scope)})"

        if isinstance(expr, ListFilesExpr):
            return f"_meme_list_files({self.gen_expr(expr.path, scope)})"

        if isinstance(expr, ReadJsonListExpr):
            if expr.element_type not in ("Int", "Float", "String", "Bool"):
                raise ValueError(f"Unsupported ReadJsonList element type: {expr.element_type!r}")
            if expr.default_val is not None:
                p = self.gen_expr(expr.filepath, scope)
                call = f"_meme_read_json_list_{expr.element_type.lower()}_opt({p})"
                if not isinstance(expr.default_val, OptionalNoneExpr):
                    d = self.gen_expr(expr.default_val, scope)
                    return f"((_r => _r !== null ? _r : {d})({call}))"
                return call
            return f"_meme_read_json_list_{expr.element_type.lower()}({self.gen_expr(expr.filepath, scope)})"

        if isinstance(expr, ReadJsonRecordExpr):
            r_ident = _ts_ident(expr.record_name)
            self.uses_json_records = True
            self.json_records_read.add(expr.record_name)
            p = self.gen_expr(expr.filepath, scope)
            call = f"_meme_read_json_record_{r_ident}({p})"
            if expr.default_val is not None and not isinstance(expr.default_val, OptionalNoneExpr):
                d = self.gen_expr(expr.default_val, scope)
                return f"((_r => _r !== null ? _r : {d})({call}))"
            return call

        if isinstance(expr, ReadJsonRecordsExpr):
            r_ident = _ts_ident(expr.record_name)
            self.uses_json_records = True
            self.json_record_lists_read.add(expr.record_name)
            p = self.gen_expr(expr.filepath, scope)
            call = f"_meme_read_json_records_{r_ident}({p})"
            if expr.default_val is not None and not isinstance(expr.default_val, OptionalNoneExpr):
                d = self.gen_expr(expr.default_val, scope)
                return f"((_r => _r !== null ? _r : {d})({call}))"
            return call

        if isinstance(expr, ArgCountExpr):
            return "_meme_argv.length"

        if isinstance(expr, ArgAtExpr):
            return f"_meme_arg_at({self.gen_expr(expr.index, scope)})"

        if isinstance(expr, RandomIntExpr):
            return f"_meme_rand_int({self.gen_expr(expr.min_val, scope)}, {self.gen_expr(expr.max_val, scope)})"

        if isinstance(expr, RandomListExpr):
            c = self.gen_expr(expr.count, scope)
            lo = self.gen_expr(expr.min_val, scope)
            hi = self.gen_expr(expr.max_val, scope)
            return f"_meme_rand_list({c}, {lo}, {hi})"

        if isinstance(expr, ReadInputExpr):
            raw = f"_meme_read_line({json.dumps(expr.prompt)})"
            if expr.target_type == "Int":
                return f"_meme_parse_int({raw})"
            if expr.target_type == "Float":
                return f"_meme_parse_float({raw})"
            if expr.target_type == "Bool":
                return f"_meme_parse_bool({raw})"
            return raw

        if isinstance(expr, EmptySetExpr):
            return f"new Array<{_ts_type(expr.element_type)}>()"

        if isinstance(expr, SetLiteralExpr):
            self.uses_set = True
            el_t = expr.element_type
            if el_t not in ("String", "Int", "Float", "Bool"):
                self.set_cmp_records.add(el_t)
            if not expr.elements:
                return f"new Array<{_ts_type(el_t)}>()"
            elems = ", ".join(self.gen_expr(e, scope, el_t) for e in expr.elements)
            return f"_meme_set_from([{elems}], {_ts_set_cmp_expr(el_t)})"

        if isinstance(expr, SetContainsExpr):
            tgt = self.gen_expr(expr.target, scope)
            v = self.gen_expr(expr.value, scope)
            tgt_t = self.infer_type(expr.target, scope)
            el_t = _set_types_of(tgt_t) if _set_types_of(tgt_t) else "String"
            self.uses_set = True
            if el_t not in ("String", "Int", "Float", "Bool"):
                self.set_cmp_records.add(el_t)
            return f"_meme_set_contains({tgt}, {v}, {_ts_set_cmp_expr(el_t)})"

        if isinstance(expr, SetLengthExpr):
            return f"({self.gen_expr(expr.target, scope)}).length"

        if isinstance(expr, RunCommandExpr):
            self.uses_run_command = True
            return f"_meme_run_command({self.gen_expr(expr.argv, scope)})"

        if isinstance(expr, RunInteractiveExpr):
            self.uses_run_interactive = True
            return f"_meme_run_interactive({self.gen_expr(expr.argv, scope)})"

        if isinstance(expr, CurrentDirExpr):
            self.uses_current_dir = True
            return "_meme_current_dir()"

        if isinstance(expr, TryChangeDirExpr):
            self.uses_change_dir = True
            return f"_meme_try_change_dir({self.gen_expr(expr.path, scope)})"

        if isinstance(expr, ReadLineOptExpr):
            self.uses_read_line_opt = True
            call = f"_meme_read_line_opt({json.dumps(expr.prompt)})"
            if expr.default_val is not None and not isinstance(expr.default_val, OptionalNoneExpr):
                d = self.gen_expr(expr.default_val, scope)
                return f"_meme_unwrap_or_else({call}, () => {d})"
            return call

        if isinstance(expr, IsTerminalExpr):
            return "Boolean(process.stdin.isTTY && process.stdout.isTTY)"

        if isinstance(expr, TerminalSizeExpr):
            self.uses_terminal_size = True
            return "_meme_terminal_size()"

        if isinstance(expr, FileStatExpr):
            self.uses_file_stat = True
            return f"_meme_file_stat({self.gen_expr(expr.filepath, scope)})"

        if isinstance(expr, RealpathExpr):
            self.uses_realpath = True
            return f"_meme_realpath({self.gen_expr(expr.filepath, scope)})"

        if isinstance(expr, PathWithinExpr):
            self.uses_realpath = True
            self.uses_path_within = True
            return f"_meme_path_within({self.gen_expr(expr.filepath, scope)}, {self.gen_expr(expr.root, scope)})"

        if isinstance(expr, MonotonicMsExpr):
            self.uses_monotonic_ms = True
            return "_meme_monotonic_ms()"

        if isinstance(expr, RandomFloatExpr):
            if expr.min_val is not None and expr.max_val is not None:
                return f"_meme_rand_float_range({self.gen_expr(expr.min_val, scope)}, {self.gen_expr(expr.max_val, scope)})"
            return "_meme_rand_float()"

        if isinstance(expr, SecureRandomHexExpr):
            self.uses_csprng = True
            return f"_meme_secure_random_hex({self.gen_expr(expr.num_bytes, scope)})"

        if isinstance(expr, SecureRandomIntExpr):
            self.uses_csprng = True
            return f"_meme_secure_random_int({self.gen_expr(expr.min_val, scope)}, {self.gen_expr(expr.max_val, scope)})"

        if isinstance(expr, RandomUuidExpr):
            self.uses_csprng = True
            return "_meme_random_uuid()"

        if isinstance(expr, EmptyBytesExpr):
            self.uses_bytes = True
            return "new Uint8Array(0)"

        if isinstance(expr, BytesOfSizeExpr):
            self.uses_bytes = True
            return f"_meme_bytes_of_size({self.gen_expr(expr.size, scope)})"

        if isinstance(expr, BytesFromStringExpr):
            self.uses_bytes = True
            return f"new Uint8Array(Buffer.from({self.gen_expr(expr.target, scope)}, \"utf-8\"))"

        if isinstance(expr, BytesFromListExpr):
            self.uses_bytes = True
            return f"_meme_bytes_from_list({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, StringFromBytesExpr):
            self.uses_bytes = True
            return f"_meme_string_from_bytes({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, BytesToHexExpr):
            self.uses_bytes = True
            return f"Buffer.from({self.gen_expr(expr.target, scope)}).toString(\"hex\")"

        if isinstance(expr, BytesLengthExpr):
            self.uses_bytes = True
            return f"({self.gen_expr(expr.target, scope)}).length"

        if isinstance(expr, BytesSliceExpr):
            self.uses_bytes = True
            return (
                f"_meme_bytes_slice({self.gen_expr(expr.target, scope)}, "
                f"{self.gen_expr(expr.start, scope)}, {self.gen_expr(expr.end, scope)})"
            )

        if isinstance(expr, Sha256FileExpr):
            self.uses_sha256_file = True
            return f"_meme_sha256_file({self.gen_expr(expr.filepath, scope)})"

        if isinstance(expr, ReadFileBytesExpr):
            self.uses_bytes = True
            self.uses_file_bytes = True
            return f"_meme_read_file_bytes({self.gen_expr(expr.filepath, scope)})"

        if isinstance(expr, ReadFileBytesChunkExpr):
            self.uses_bytes = True
            self.uses_file_bytes = True
            return (
                f"_meme_read_file_bytes_chunk({self.gen_expr(expr.count, scope)}, "
                f"{self.gen_expr(expr.filepath, scope)}, {self.gen_expr(expr.offset, scope)})"
            )

        if isinstance(expr, Base64EncodeExpr):
            self.uses_bytes = True
            self.uses_base64 = True
            return f"Buffer.from({self.gen_expr(expr.target, scope)}).toString(\"base64\")"

        if isinstance(expr, Base64DecodeExpr):
            self.uses_bytes = True
            self.uses_base64 = True
            return f"_meme_base64_decode({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, EmptyFloatBufferExpr):
            self.uses_fbuf = True
            return "new Float64Array(0)"

        if isinstance(expr, FloatBufferOfSizeExpr):
            self.uses_fbuf = True
            return f"_meme_fbuf_of_size({self.gen_expr(expr.size, scope)})"

        if isinstance(expr, FloatBufferFromListExpr):
            self.uses_fbuf = True
            return f"new Float64Array({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, ListFromFloatBufferExpr):
            self.uses_fbuf = True
            return f"Array.from({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, BytesFromFloatBufferExpr):
            self.uses_fbuf = True
            self.uses_bytes = True
            return f"_meme_bytes_from_fbuf({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, FloatBufferFromBytesExpr):
            self.uses_fbuf = True
            self.uses_bytes = True
            return f"_meme_fbuf_from_bytes({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, FloatBufferLengthExpr):
            self.uses_fbuf = True
            return f"({self.gen_expr(expr.target, scope)}).length"

        if isinstance(expr, FloatBufferSliceExpr):
            self.uses_fbuf = True
            return f"_meme_fbuf_slice({self.gen_expr(expr.target, scope)}, {self.gen_expr(expr.start, scope)}, {self.gen_expr(expr.end, scope)})"

        if isinstance(expr, FloatBufferDotExpr):
            self.uses_fbuf = True
            return f"_meme_fbuf_dot({self.gen_expr(expr.left, scope)}, {self.gen_expr(expr.right, scope)})"

        if isinstance(expr, FloatBufferSumExpr):
            self.uses_fbuf = True
            return f"_meme_fbuf_sum({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, ReadKeyExpr):
            self.uses_read_key = True
            if expr.timeout_ms is None:
                return "_meme_read_key(null)"
            return f"_meme_read_key({self.gen_expr(expr.timeout_ms, scope)})"

        raise TypeError(f"Unsupported IRExpr: {type(expr)!r}")

    def gen_stmt(self, stmt: IRStatement, scope: dict[str, MemeType], indent: int = 1) -> list[str]:
        pad = "    " * indent

        if isinstance(stmt, VarDeclStmt):
            name = _ts_ident(stmt.name)
            scope[stmt.name] = stmt.var_type
            t = _ts_type(stmt.var_type)
            val = self.gen_expr(stmt.value, scope, stmt.var_type)
            if isinstance(stmt.value, VarRefExpr) and stmt.var_type.startswith("List<"):
                val = f"{val}.slice()"
            elif stmt.var_type == "Bytes" and not isinstance(stmt.value, (EmptyBytesExpr, BytesOfSizeExpr, BytesFromStringExpr, BytesFromListExpr, BytesSliceExpr, BytesFromFloatBufferExpr)):
                val = f"new Uint8Array({val})"
            elif stmt.var_type == "FloatBuffer" and not isinstance(stmt.value, (EmptyFloatBufferExpr, FloatBufferOfSizeExpr, FloatBufferFromListExpr, FloatBufferSliceExpr)):
                val = f"new Float64Array({val})"
            return [f"{pad}let {name}: {t} = {val};"]

        if isinstance(stmt, AssignStmt):
            name = _ts_ident(stmt.name)
            tgt_t = scope.get(stmt.name, "")
            val = self.gen_expr(stmt.value, scope, tgt_t)
            if isinstance(stmt.value, VarRefExpr) and tgt_t.startswith("List<"):
                val = f"{val}.slice()"
            elif tgt_t == "Bytes" and not isinstance(stmt.value, (EmptyBytesExpr, BytesOfSizeExpr, BytesFromStringExpr, BytesFromListExpr, BytesSliceExpr, BytesFromFloatBufferExpr)):
                val = f"new Uint8Array({val})"
            elif tgt_t == "FloatBuffer" and not isinstance(stmt.value, (EmptyFloatBufferExpr, FloatBufferOfSizeExpr, FloatBufferFromListExpr, FloatBufferSliceExpr)):
                val = f"new Float64Array({val})"
            return [f"{pad}{name} = {val};"]

        if isinstance(stmt, CompoundAssignStmt):
            tgt = _ts_ident(stmt.target)
            tgt_t = scope.get(stmt.target, "Int")
            val = self.gen_expr(stmt.value, scope, tgt_t)
            op = stmt.operator
            if op == "/":
                if tgt_t == "Int":
                    return [f"{pad}{tgt} = Math.trunc({tgt} / {val});"]
                return [f"{pad}{tgt} /= {val};"]
            elif op == "%":
                return [f"{pad}{tgt} %= {val};"]
            else:
                return [f"{pad}{tgt} {op}= {val};"]

        if isinstance(stmt, PrintStmt):
            if not stmt.expressions:
                return [f'{pad}console.log("");']
            args = ", ".join(f"_meme_fmt({self.gen_expr(e, scope)})" for e in stmt.expressions)
            return [f"{pad}console.log([{args}].join(\" \"));"]

        if isinstance(stmt, PrintRawStmt):
            if len(stmt.expressions) == 1:
                return [f"{pad}process.stdout.write(_meme_fmt({self.gen_expr(stmt.expressions[0], scope)}));"]
            args = ", ".join(f"_meme_fmt({self.gen_expr(e, scope)})" for e in stmt.expressions)
            return [f'{pad}process.stdout.write([{args}].join(" "));']

        if isinstance(stmt, EnterRawModeStmt):
            self.uses_raw_mode = True
            return [f"{pad}_meme_enter_raw_mode();"]

        if isinstance(stmt, ExitRawModeStmt):
            self.uses_raw_mode = True
            return [f"{pad}_meme_exit_raw_mode();"]

        if isinstance(stmt, SleepMsStmt):
            self.uses_sleep_ms = True
            return [f"{pad}_meme_sleep_ms({self.gen_expr(stmt.duration_ms, scope)});"]

        if isinstance(stmt, SeedRandomStmt):
            return [f"{pad}_meme_seed_random({self.gen_expr(stmt.seed, scope)});"]

        if isinstance(stmt, PrintErrorStmt):
            if not stmt.expressions:
                return [f'{pad}process.stderr.write("\\n");']
            args = ", ".join(f"_meme_fmt({self.gen_expr(e, scope)})" for e in stmt.expressions)
            return [f'{pad}process.stderr.write([{args}].join(" ") + "\\n");']

        if isinstance(stmt, IfStmt):
            cond = self.gen_expr(stmt.condition, scope)
            lines = [f"{pad}if ({cond}) {{"]
            then_scope = dict(scope)
            for ch in stmt.then_body:
                lines.extend(self.gen_stmt(ch, then_scope, indent + 1))
            if stmt.else_body:
                lines.append(f"{pad}}} else {{")
                else_scope = dict(scope)
                for ch in stmt.else_body:
                    lines.extend(self.gen_stmt(ch, else_scope, indent + 1))
            lines.append(f"{pad}}}")
            return lines

        if isinstance(stmt, WhileStmt):
            cond = self.gen_expr(stmt.condition, scope)
            lines = [f"{pad}while ({cond}) {{"]
            b_scope = dict(scope)
            for ch in stmt.body:
                lines.extend(self.gen_stmt(ch, b_scope, indent + 1))
            lines.append(f"{pad}}}")
            return lines

        if isinstance(stmt, ForRangeStmt):
            lv = _ts_ident(stmt.loop_var)
            start = self.gen_expr(stmt.start, scope)
            end = self.gen_expr(stmt.end, scope)
            lines = [
                f"{pad}{{",
                f"{pad}    const _start = {start};",
                f"{pad}    const _end = {end};",
                f"{pad}    for (let {lv} = _start; {lv} <= _end; {lv}++) {{",
            ]
            b_scope = dict(scope)
            b_scope[stmt.loop_var] = "Int"
            for ch in stmt.body:
                lines.extend(self.gen_stmt(ch, b_scope, indent + 2))
            lines.append(f"{pad}    }}")
            lines.append(f"{pad}}}")
            return lines

        if isinstance(stmt, ForEachStmt):
            col_expr = (
                stmt.collection_expr
                if stmt.collection_expr is not None
                else VarRefExpr(name=stmt.collection)
            )
            col_t = self.infer_type(col_expr, scope)
            map_t = _map_types_of(col_t)
            set_t = _set_types_of(col_t)
            col_ident = (
                _ts_ident(stmt.collection)
                if isinstance(col_expr, VarRefExpr)
                else f"({self.gen_expr(col_expr, scope)})"
            )
            b_scope = dict(scope)

            if map_t is not None:
                b_scope[stmt.item_var] = map_t[0]
                iter_expr = f"_meme_map_sorted_keys({col_ident})"
            elif set_t is not None:
                self.uses_set = True
                if set_t not in ("String", "Int", "Float", "Bool"):
                    self.set_cmp_records.add(set_t)
                b_scope[stmt.item_var] = set_t
                iter_expr = f"{col_ident}.slice()"
            else:
                b_scope[stmt.item_var] = col_t[5:-1] if col_t.startswith("List<") else "Int"
                iter_expr = f"{col_ident}.slice()"

            item_v = _ts_ident(stmt.item_var)
            elem_t = b_scope[stmt.item_var]
            if stmt.index_var is not None:
                idx_v = _ts_ident(stmt.index_var)
                b_scope[stmt.index_var] = "Int"
                if map_t is None and set_t is None and elem_t == "FloatBuffer":
                    item_decl = f"let {item_v} = new Float64Array(_iter[{idx_v}]);"
                elif map_t is None and set_t is None and elem_t == "Bytes":
                    item_decl = f"let {item_v} = new Uint8Array(_iter[{idx_v}]);"
                else:
                    item_decl = f"const {item_v} = _iter[{idx_v}];"
                lines = [
                    f"{pad}{{",
                    f"{pad}    const _iter = {iter_expr};",
                    f"{pad}    for (let {idx_v} = 0; {idx_v} < _iter.length; {idx_v}++) {{",
                    f"{pad}        {item_decl}",
                ]
                for ch in stmt.body:
                    lines.extend(self.gen_stmt(ch, b_scope, indent + 2))
                lines.append(f"{pad}    }}")
                lines.append(f"{pad}}}")
                return lines
            else:
                if map_t is None and set_t is None and elem_t == "FloatBuffer":
                    lines = [
                        f"{pad}for (const _meme_it of {iter_expr}) {{",
                        f"{pad}    let {item_v} = new Float64Array(_meme_it);",
                    ]
                elif map_t is None and set_t is None and elem_t == "Bytes":
                    lines = [
                        f"{pad}for (const _meme_it of {iter_expr}) {{",
                        f"{pad}    let {item_v} = new Uint8Array(_meme_it);",
                    ]
                else:
                    lines = [f"{pad}for (const {item_v} of {iter_expr}) {{"]
                for ch in stmt.body:
                    lines.extend(self.gen_stmt(ch, b_scope, indent + 1))
                lines.append(f"{pad}}}")
                return lines

        if isinstance(stmt, SwitchStmt):
            self._match_counter += 1
            m_var = f"_meme_m{self._match_counter}"
            tgt = self.gen_expr(stmt.target, scope)
            lines = [
                f"{pad}{{",
                f"{pad}    const {m_var} = {tgt};",
            ]
            for i, case in enumerate(stmt.cases):
                kw = "if" if i == 0 else "} else if"
                case_val = self.gen_expr(case.value, scope)
                lines.append(f"{pad}    {kw} (_meme_eq({m_var}, {case_val})) {{")
                case_scope = dict(scope)
                for ch in case.body:
                    lines.extend(self.gen_stmt(ch, case_scope, indent + 2))
            if stmt.default_body:
                kw = "} else" if stmt.cases else "if (true)"
                lines.append(f"{pad}    {kw} {{")
                def_scope = dict(scope)
                for ch in stmt.default_body:
                    lines.extend(self.gen_stmt(ch, def_scope, indent + 2))
            if stmt.cases or stmt.default_body:
                lines.append(f"{pad}    }}")
            lines.append(f"{pad}}}")
            return lines

        if isinstance(stmt, ReturnStmt):
            if stmt.value is not None:
                val = self.gen_expr(stmt.value, scope, self.current_func_return)
                return [f"{pad}return {val};"]
            return [f"{pad}return;"]

        if isinstance(stmt, BreakStmt):
            return [f"{pad}break;"]

        if isinstance(stmt, ContinueStmt):
            return [f"{pad}continue;"]

        if isinstance(stmt, ExitStmt):
            code = self.gen_expr(stmt.code, scope)
            return [f"{pad}process.exit(({code}) & 0xFF);"]

        if isinstance(stmt, AssertStmt):
            cond = self.gen_expr(stmt.condition, scope)
            line = stmt.source_line if stmt.source_line is not None else 1
            src_text = stmt.source_text if getattr(stmt, "source_text", None) else format_expr(stmt.condition)
            escaped_src = json.dumps(src_text)
            return [
                f"{pad}if (!({cond})) {{",
                f"{pad}    process.stderr.write(\"ASSERT FAILED line \" + {line} + \": \" + {escaped_src} + \"\\n\");",
                f"{pad}    process.exit(1);",
                f"{pad}}}",
            ]

        if isinstance(stmt, FailStmt):
            msg = self.gen_expr(stmt.message, scope)
            return [
                f"{pad}console.log(_meme_fmt({msg}));",
                f"{pad}process.exit(1);",
            ]

        if isinstance(stmt, ListAppendStmt):
            tgt = _ts_ident(stmt.target)
            tgt_t = scope.get(stmt.target, "List<Int>")
            el_t = tgt_t[5:-1] if tgt_t.startswith("List<") else "Int"
            val = self._copy_bytes_expr(stmt.value, scope, el_t)
            return [f"{pad}{tgt}.push({val});"]

        if isinstance(stmt, ListInsertStmt):
            tgt = _ts_ident(stmt.target)
            tgt_t = scope.get(stmt.target, "List<Int>")
            el_t = tgt_t[5:-1] if tgt_t.startswith("List<") else "Int"
            idx = self.gen_expr(stmt.index, scope)
            val = self._copy_bytes_expr(stmt.value, scope, el_t)
            return [f"{pad}_meme_list_insert({tgt}, {idx}, {val});"]

        if isinstance(stmt, ListSetIndexStmt):
            tgt = _ts_ident(stmt.target)
            col_t = scope.get(stmt.target, "List<Int>")
            idx = self.gen_expr(stmt.index, scope)
            if col_t == "Bytes":
                self.uses_bytes = True
                val = self.gen_expr(stmt.value, scope, "Int")
                return [f"{pad}_meme_bytes_set({tgt}, {idx}, {val});"]
            if col_t == "FloatBuffer":
                self.uses_fbuf = True
                val = self.gen_expr(stmt.value, scope, "Float")
                return [f"{pad}_meme_fbuf_set({tgt}, {idx}, {val});"]
            if col_t.startswith("Map<"):
                v_t = col_t.split(",", 1)[1].strip()[:-1] if "," in col_t else None
                val = self._copy_bytes_expr(stmt.value, scope, v_t)
                return [f"{pad}{tgt}.set({idx}, {val});"]
            el_t = col_t[5:-1] if col_t.startswith("List<") else "Int"
            val = self._copy_bytes_expr(stmt.value, scope, el_t)
            if stmt.nested_index is not None:
                nidx = self.gen_expr(stmt.nested_index, scope)
                return [f"{pad}_meme_list_set({tgt}[{idx}], {nidx}, {val});"]
            return [f"{pad}_meme_list_set({tgt}, {idx}, {val});"]

        if isinstance(stmt, ListRemoveStmt):
            tgt = _ts_ident(stmt.target)
            if stmt.index is not None:
                idx = self.gen_expr(stmt.index, scope)
                return [f"{pad}_meme_list_remove({tgt}, {idx});"]
            return [f"{pad}_meme_list_remove_last({tgt});"]

        if isinstance(stmt, FilterCollectionStmt):
            tgt = _ts_ident(stmt.target)
            iv = _ts_ident(stmt.item_var)
            sub = dict(scope)
            col_t = scope.get(stmt.target, "List<Int>")
            sub[stmt.item_var] = col_t[5:-1] if col_t.startswith("List<") else "Int"
            pred = self.gen_expr(stmt.predicate, sub)
            return [f"{pad}{tgt} = {tgt}.filter(({iv}) => {pred});"]

        if isinstance(stmt, ClampCollectionStmt):
            tgt = _ts_ident(stmt.target)
            lo = self.gen_expr(stmt.min_val, scope)
            hi = self.gen_expr(stmt.max_val, scope)
            return [f"{pad}{tgt} = {tgt}.map((_x) => Math.min(Math.max(_x, {lo}), {hi}));"]

        if isinstance(stmt, SortCollectionStmt):
            tgt = _ts_ident(stmt.target)
            desc = "true" if stmt.direction == "descending" else "false"
            return [f"{pad}_meme_sort({tgt}, {desc});"]

        if isinstance(stmt, MapSetStmt):
            tgt = _ts_ident(stmt.target)
            tgt_t = scope.get(stmt.target, "Map<String, String>")
            map_t = _map_types_of(tgt_t)
            k_t = map_t[0] if map_t else "String"
            v_t = map_t[1] if map_t else "String"
            key = self.gen_expr(stmt.key, scope, k_t)
            val = self._copy_bytes_expr(stmt.value, scope, v_t)
            return [f"{pad}{tgt}.set({key}, {val});"]

        if isinstance(stmt, SetAddStmt):
            self.uses_set = True
            tgt = _ts_ident(stmt.target)
            tgt_t = scope.get(stmt.target, "Set<String>")
            el_t = _set_types_of(tgt_t) if _set_types_of(tgt_t) else "String"
            if el_t not in ("String", "Int", "Float", "Bool"):
                self.set_cmp_records.add(el_t)
            val = self.gen_expr(stmt.value, scope, el_t)
            return [f"{pad}{tgt} = _meme_set_add({tgt}, {val}, {_ts_set_cmp_expr(el_t)});"]

        if isinstance(stmt, SetRemoveStmt):
            self.uses_set = True
            tgt = _ts_ident(stmt.target)
            tgt_t = scope.get(stmt.target, "Set<String>")
            el_t = _set_types_of(tgt_t) if _set_types_of(tgt_t) else "String"
            if el_t not in ("String", "Int", "Float", "Bool"):
                self.set_cmp_records.add(el_t)
            val = self.gen_expr(stmt.value, scope, el_t)
            return [f"{pad}{tgt} = _meme_set_remove({tgt}, {val}, {_ts_set_cmp_expr(el_t)});"]

        if isinstance(stmt, RecordSetFieldStmt):
            tgt = _ts_ident(stmt.target)
            r_type = scope.get(stmt.target, "")
            f_type = self.records.get(r_type, {}).get(stmt.field_name)
            val = self._copy_bytes_expr(stmt.value, scope, f_type)
            return [f"{pad}{tgt}.{_ts_ident(stmt.field_name)} = {val};"]

        if isinstance(stmt, WriteFileStmt):
            p = self.gen_expr(stmt.filepath, scope)
            c = self.gen_expr(stmt.content, scope)
            return [f"{pad}_meme_write_file({p}, {c});"]

        if isinstance(stmt, WriteFileBytesStmt):
            p = self.gen_expr(stmt.filepath, scope)
            d = self.gen_expr(stmt.data, scope)
            self.uses_bytes = True
            self.uses_file_bytes = True
            return [f"{pad}_meme_write_file_bytes({p}, {d});"]

        if isinstance(stmt, FillFloatBufferStmt):
            self.uses_fbuf = True
            return [f"{pad}_meme_fbuf_fill({_ts_ident(stmt.target)}, {self.gen_expr(stmt.value, scope)});"]

        if isinstance(stmt, WriteJsonStmt):
            self.uses_file_io = True
            self.uses_json_write = True
            tgt_t = self.infer_type(stmt.target, scope)
            fp = self.gen_expr(stmt.filepath, scope)
            tgt = self.gen_expr(stmt.target, scope)
            if tgt_t in self.records:
                self.json_records_write.add(tgt_t)
                return [f"{pad}_meme_write_file({fp}, _meme_serialize_json_record_{_ts_ident(tgt_t)}({tgt}));"]
            elif tgt_t.startswith("List<") and tgt_t.endswith(">"):
                r_name = tgt_t[5:-1]
                self.json_records_write.add(r_name)
                return [f"{pad}_meme_write_file({fp}, _meme_serialize_json_records_{_ts_ident(r_name)}({tgt}));"]
            else:
                raise ValueError(f"Unsupported WriteJson target type: {tgt_t!r}")

        if isinstance(stmt, AppendFileStmt):
            p = self.gen_expr(stmt.filepath, scope)
            c = self.gen_expr(stmt.content, scope)
            return [f"{pad}_meme_append_file({p}, {c});"]

        if isinstance(stmt, CopyFileStmt):
            s = self.gen_expr(stmt.src, scope)
            d = self.gen_expr(stmt.dst, scope)
            return [f"{pad}_meme_copy_file({s}, {d});"]

        if isinstance(stmt, MoveFileStmt):
            s = self.gen_expr(stmt.src, scope)
            d = self.gen_expr(stmt.dst, scope)
            return [f"{pad}_meme_move_file({s}, {d});"]

        if isinstance(stmt, RenameFileStmt):
            p = self.gen_expr(stmt.path, scope)
            nn = self.gen_expr(stmt.new_name, scope)
            return [f"{pad}_meme_rename_file({p}, {nn});"]

        if isinstance(stmt, DeleteFileStmt):
            p = self.gen_expr(stmt.path, scope)
            return [f"{pad}_meme_delete_file({p});"]

        if isinstance(stmt, CreateDirectoryStmt):
            p = self.gen_expr(stmt.path, scope)
            return [f"{pad}_meme_create_directory({p});"]

        if isinstance(stmt, ChangeDirStmt):
            self.uses_change_dir = True
            p = self.gen_expr(stmt.path, scope)
            return [f"{pad}_meme_change_dir({p});"]

        if isinstance(stmt, SetEnvVarStmt):
            self.uses_set_env_var = True
            n = self.gen_expr(stmt.var_name, scope)
            v = self.gen_expr(stmt.value, scope)
            return [f"{pad}_meme_set_env_var({n}, {v});"]

        if isinstance(stmt, (RecordDefStmt, FuncDefStmt, ImportStmt, TestBlockStmt)):
            return []

        if isinstance(stmt, CallStmt):
            args = ", ".join(self._copy_bytes_expr(a, scope) for a in stmt.args)
            return [f"{pad}{_ts_ident(stmt.func_name)}({args});"]

        raise TypeError(f"Unsupported IRStatement: {type(stmt)!r}")

    def gen_func(self, fn: FuncDefStmt) -> list[str]:
        fn_name = _ts_ident(fn.name)
        self.current_func_return = fn.return_type
        params_str = ", ".join(f"{_ts_ident(p.name)}: {_ts_type(p.param_type)}" for p in fn.params)
        ret_t = _ts_type(fn.return_type)

        fn_scope: dict[str, MemeType] = {}
        for p in fn.params:
            fn_scope[p.name] = p.param_type

        lines = [f"function {fn_name}({params_str}): {ret_t} {{"]
        for p in fn.params:
            p_id = _ts_ident(p.name)
            if p.param_type.startswith("List<") or p.param_type.startswith("Set<"):
                lines.append(f"    {p_id} = {p_id}.slice();")
            elif p.param_type.startswith("Map<"):
                lines.append(f"    {p_id} = new Map({p_id});")
            elif p.param_type == "Bytes":
                lines.append(f"    {p_id} = new Uint8Array({p_id});")
            elif p.param_type == "FloatBuffer":
                lines.append(f"    {p_id} = new Float64Array({p_id});")
        for ch in fn.body:
            lines.extend(self.gen_stmt(ch, fn_scope, indent=1))
        if fn.return_type != "Void" and not (fn.body and isinstance(fn.body[-1], ReturnStmt)):
            lines.append("    return undefined as any;")
        lines.append("}")
        self.current_func_return = None
        return lines


def _ts_json_decode_val(val_var: str, ftype: str, indent: str) -> tuple[str, list[str]]:
    if ftype == "Int":
        return val_var, [
            f"{indent}if (typeof {val_var} !== \"number\" || !Number.isInteger({val_var})) return null;",
        ]
    if ftype == "Float":
        return val_var, [
            f"{indent}if (typeof {val_var} !== \"number\" || Number.isNaN({val_var})) return null;",
        ]
    if ftype == "String":
        return val_var, [
            f"{indent}if (typeof {val_var} !== \"string\") return null;",
        ]
    if ftype == "Bool":
        return val_var, [
            f"{indent}if (typeof {val_var} !== \"boolean\") return null;",
        ]
    if ftype.startswith("Optional<") and ftype.endswith(">"):
        inner = ftype[9:-1]
        temp_opt = f"_opt_{abs(hash(ftype + val_var)) % 1000000}"
        inner_expr, inner_code = _ts_json_decode_val(val_var, inner, indent + "    ")
        code = [
            f"{indent}let {temp_opt}: {_ts_type(inner)} | null = null;",
            f"{indent}if ({val_var} !== null) {{",
            *inner_code,
            f"{indent}    {temp_opt} = {inner_expr};",
            f"{indent}}}",
        ]
        return temp_opt, code
    if ftype.startswith("List<") and ftype.endswith(">"):
        el_t = ftype[5:-1]
        temp_list = f"_l_{abs(hash(ftype + val_var)) % 1000000}"
        temp_it = f"_it_{abs(hash(ftype + val_var)) % 1000000}"
        el_expr, el_code = _ts_json_decode_val(temp_it, el_t, indent + "    ")
        code = [
            f"{indent}if (!Array.isArray({val_var})) return null;",
            f"{indent}const {temp_list}: {_ts_type(el_t)}[] = [];",
            f"{indent}for (const {temp_it} of {val_var}) {{",
            *el_code,
            f"{indent}    {temp_list}.push({el_expr});",
            f"{indent}}}",
        ]
        return temp_list, code
    if ftype.startswith("Set<") and ftype.endswith(">"):
        el_t = ftype[4:-1]
        temp_set = f"_s_{abs(hash(ftype + val_var)) % 1000000}"
        temp_it = f"_it_{abs(hash(ftype + val_var)) % 1000000}"
        el_expr, el_code = _ts_json_decode_val(temp_it, el_t, indent + "    ")
        code = [
            f"{indent}if (!Array.isArray({val_var})) return null;",
            f"{indent}let {temp_set}: {_ts_type(el_t)}[] = [];",
            f"{indent}for (const {temp_it} of {val_var}) {{",
            *el_code,
            f"{indent}    {temp_set} = _meme_set_add({temp_set}, {el_expr}, {_ts_set_cmp_expr(el_t)});",
            f"{indent}}}",
        ]
        return temp_set, code
    if ftype.startswith("Map<") and ftype.endswith(">"):
        mt = _map_types_of(ftype)
        assert mt is not None
        k_t, v_t = mt
        temp_map = f"_m_{abs(hash(ftype + val_var)) % 1000000}"
        temp_k = f"_k_{abs(hash(ftype + val_var)) % 1000000}"
        temp_v = f"_v_{abs(hash(ftype + val_var)) % 1000000}"
        v_expr, v_code = _ts_json_decode_val(temp_v, v_t, indent + "    ")
        code = [
            f"{indent}if (typeof {val_var} !== \"object\" || {val_var} === null || Array.isArray({val_var})) return null;",
            f"{indent}const {temp_map} = new Map<{_ts_type(k_t)}, {_ts_type(v_t)}>();",
            f"{indent}for (const {temp_k} of Object.keys({val_var})) {{",
        ]
        if k_t == "Int":
            temp_pk = f"_pk_{abs(hash(ftype + val_var)) % 1000000}"
            code.extend([
                f"{indent}    const {temp_pk} = parseInt({temp_k}, 10);",
                f"{indent}    if (isNaN({temp_pk}) || {temp_pk}.toString() !== {temp_k}) return null;",
            ])
            key_access = temp_pk
        else:
            key_access = temp_k
        code.extend([
            f"{indent}    const {temp_v} = ({val_var} as any)[{temp_k}];",
            *v_code,
            f"{indent}    {temp_map}.set({key_access}, {v_expr});",
            f"{indent}}}",
        ])
        return temp_map, code
    r_ident = _ts_ident(ftype)
    temp_rec = f"_rec_{abs(hash(ftype + val_var)) % 1000000}"
    code = [
        f"{indent}const {temp_rec} = _meme_parse_record_{r_ident}({val_var});",
        f"{indent}if ({temp_rec} === null) return null;",
    ]
    return temp_rec, code


def _ts_json_serialize_val(val_expr: str, ftype: str) -> str:
    if ftype == "Int":
        return f"{val_expr}.toString()"
    if ftype == "Float":
        return f"_meme_format_json_float({val_expr})"
    if ftype == "String":
        return f"_meme_escape_json_str({val_expr})"
    if ftype == "Bool":
        return f"({val_expr} ? 'true' : 'false')"
    if ftype.startswith("Optional<") and ftype.endswith(">"):
        inner = ftype[9:-1]
        inner_code = _ts_json_serialize_val(val_expr, inner)
        return f"({val_expr} === null ? 'null' : {inner_code})"
    if ftype.startswith("List<") and ftype.endswith(">"):
        el_t = ftype[5:-1]
        el_code = _ts_json_serialize_val("_x", el_t)
        return f"'[' + {val_expr}.map((_x: any) => {el_code}).join(',') + ']'"
    if ftype.startswith("Set<") and ftype.endswith(">"):
        el_t = ftype[4:-1]
        el_code = _ts_json_serialize_val("_x", el_t)
        return f"'[' + {val_expr}.map((_x: any) => {el_code}).join(',') + ']'"
    if ftype.startswith("Map<") and ftype.endswith(">"):
        mt = _map_types_of(ftype)
        assert mt is not None
        k_t, v_t = mt
        v_code = _ts_json_serialize_val(f"{val_expr}.get(_k)!", v_t)
        return (
            f"((() => {{"
            f" const _keys = Array.from({val_expr}.keys()).sort({_ts_set_cmp_expr(k_t)});"
            f" return '{{' + _keys.map((_k: any) => _meme_escape_json_str(_k.toString()) + ':' + {v_code}).join(',') + '}}';"
            f" }})())"
        )
    r_ident = _ts_ident(ftype)
    return f"_meme_serialize_json_record_{r_ident}({val_expr})"


def _emit_ts_json_record_reader(r_name: str, fields: dict[str, str]) -> list[str]:
    r_ident = _ts_ident(r_name)
    lines = [
        f"function _meme_parse_record_{r_ident}(_d: any): {r_ident} | null {{",
        "    if (typeof _d !== \"object\" || _d === null || Array.isArray(_d)) return null;",
        f"    const _res: any = {{ _meme_type: {json.dumps(r_name)} }};",
    ]
    for fname, ftype in fields.items():
        fn_json = json.dumps(fname)
        f_ident = _ts_ident(fname)
        fn_ts_key = json.dumps(f_ident)
        lines.append(f"    if (!({fn_json} in _d)) {{")
        if ftype.startswith("Optional<"):
            lines.append(f"        _res[{fn_ts_key}] = null;")
        else:
            lines.append("        return null;")
        lines.append("    } else {")
        lines.append(f"        const _v_{f_ident} = _d[{fn_json}];")
        dec_expr, dec_code = _ts_json_decode_val(f"_v_{f_ident}", ftype, "        ")
        lines.extend(dec_code)
        lines.append(f"        _res[{fn_ts_key}] = {dec_expr};")
        lines.append("    }")

    lines.append(f"    return _res as {r_ident};")
    lines.append("}")
    lines.append("")
    lines.extend([
        f"function _meme_read_json_record_{r_ident}(path: string): {r_ident} | null {{",
        "    try {",
        "        const raw = _fs.readFileSync(_meme_resolve_path(path), \"utf-8\");",
        "        const d = JSON.parse(raw);",
        f"        return _meme_parse_record_{r_ident}(d);",
        "    } catch (_) {",
        "        return null;",
        "    }",
        "}",
        "",
        f"function _meme_read_json_records_{r_ident}(path: string): {r_ident}[] | null {{",
        "    try {",
        "        const raw = _fs.readFileSync(_meme_resolve_path(path), \"utf-8\");",
        "        const d = JSON.parse(raw);",
        "        if (!Array.isArray(d)) return null;",
        f"        const out: {r_ident}[] = [];",
        "        for (const item of d) {",
        f"            const rec = _meme_parse_record_{r_ident}(item);",
        "            if (rec === null) return null;",
        "            out.push(rec);",
        "        }",
        "        return out;",
        "    } catch (_) {",
        "        return null;",
        "    }",
        "}",
        "",
    ])
    return lines


def _emit_ts_json_record_writer(r_name: str, fields: dict[str, str]) -> list[str]:
    r_ident = _ts_ident(r_name)
    lines = [
        f"function _meme_serialize_json_record_{r_ident}(rec: {r_ident}): string {{",
        "    const parts: string[] = [];",
    ]
    for fname, ftype in fields.items():
        k_str = json.dumps(fname) + ":"
        f_ident = _ts_ident(fname)
        val_code = _ts_json_serialize_val(f"rec.{f_ident}", ftype)
        lines.append(f"    parts.push({json.dumps(k_str)} + {val_code});")
    lines.extend([
        "    return '{' + parts.join(',') + '}';",
        "}",
        "",
        f"function _meme_serialize_json_records_{r_ident}(recs: {r_ident}[]): string {{",
        f"    return '[' + recs.map(_meme_serialize_json_record_{r_ident}).join(',') + ']';",
        "}",
        "",
    ])
    return lines


def generate_ts(ir: ProgramIR) -> str:
    gen = _TSGen()
    records: list[RecordDefStmt] = []
    funcs: list[FuncDefStmt] = []
    test_blocks: list[TestBlockStmt] = []
    main_stmts: list[IRStatement] = []

    all_stmts = [*used_builtin_records(ir), *ir.imported_definitions, *ir.statements]
    for stmt in all_stmts:
        if isinstance(stmt, RecordDefStmt):
            gen.records[stmt.name] = {f.name: f.field_type for f in stmt.fields}
            records.append(stmt)
        elif isinstance(stmt, FuncDefStmt):
            gen.func_returns[stmt.name] = stmt.return_type
            gen.func_params[stmt.name] = stmt.params
            funcs.append(stmt)
        elif isinstance(stmt, ImportStmt):
            continue
        elif isinstance(stmt, TestBlockStmt):
            test_blocks.append(stmt)
        else:
            main_stmts.append(stmt)

    preamble = [
        "// Generated by Memelang TypeScript Backend",
        "// Ambient declarations for Node builtins (no @types/node required)",
        "declare const process: {",
        "    argv: string[];",
        "    pid: number;",
        "    exit(code?: number): never;",
        "    exitCode?: number;",
        "    env: Record<string, string | undefined>;",
        "    stdout: { write(str: string, cb?: () => void): boolean; isTTY?: boolean; rows?: number; columns?: number; writableLength?: number };",
        "    stdin: { isTTY?: boolean; rows?: number; columns?: number; setRawMode?(mode: boolean): any };",
        "    stderr: { write(str: string): boolean };",
        "    cwd(): string;",
        "    chdir(directory: string): void;",
        "    on(event: string, listener: (...args: any[]) => void): any;",
        "    removeListener(event: string, listener: (...args: any[]) => void): any;",
        "    hrtime: { bigint(): bigint };",
        "};",
        "declare const Buffer: any;",
        "declare function require(name: string): any;",
        "const _fs = require(\"node:fs\");",
        "const _path = require(\"node:path\");",
        "const _crypto = require(\"node:crypto\");",
        "",
        "function _meme_sha256(s: string): string {",
        "    return _crypto.createHash(\"sha256\").update(Buffer.from(s, \"utf-8\")).digest(\"hex\");",
        "}",
        "",
        "const _meme_argv: string[] = process.argv.slice(1);",
        "function _meme_arg_at(idx: number): string {",
        "    if (idx < 0 || idx >= _meme_argv.length) {",
        "        console.log(`Error: argument index ${idx} out of range`);",
        "        process.exit(1);",
        "    }",
        "    return _meme_argv[idx];",
        "}",
        "",
        "const _meme_record_formatters: Record<string, (r: any) => string> = {};",
        "",
        "function _meme_fmt(val: any): string {",
        "    if (val === null || val === undefined) {",
        "        return \"None\";",
        "    }",
        "    if (typeof val === \"boolean\") {",
        "        return val ? \"true\" : \"false\";",
        "    }",
        "    if (typeof val === \"number\") {",
        "        if (Number.isNaN(val)) return \"nan\";",
        "        if (val === Infinity) return \"inf\";",
        "        if (val === -Infinity) return \"-inf\";",
        "        if (Number.isFinite(val) && Math.trunc(val) === val && val >= -9007199254740992 && val <= 9007199254740992) {",
        "            return Object.is(val, -0) ? \"-0\" : String(Math.trunc(val));",
        "        }",
        "        return String(val);",
        "    }",
        "    if (typeof val === \"string\") {",
        "        return val;",
        "    }",
        "    if (val instanceof Uint8Array) {",
        "        return `Bytes(${val.length})`;",
        "    }",
        "    if (val instanceof Float64Array) {",
        "        return `FloatBuffer(${val.length})`;",
        "    }",
        "    if (Array.isArray(val)) {",
        "        return \"[\" + val.map((x) => _meme_fmt(x)).join(\", \") + \"]\";",
        "    }",
        "    if (val instanceof Map) {",
        "        const entries: [string, string][] = [];",
        "        for (const [k, v] of val.entries()) {",
        "            entries.push([_meme_fmt(k), _meme_fmt(v)]);",
        "        }",
        "        entries.sort((a, b) => (a[0] < b[0] ? -1 : (a[0] > b[0] ? 1 : 0)));",
        "        return \"{\" + entries.map(([k, v]) => `${k}: ${v}`).join(\", \") + \"}\";",
        "    }",
        "    if (typeof val === \"object\" && \"_meme_type\" in val && typeof _meme_record_formatters[val._meme_type] === \"function\") {",
        "        return _meme_record_formatters[val._meme_type](val);",
        "    }",
        "    return String(val);",
        "}",
        "",
        "function _meme_eq(a: any, b: any): boolean {",
        "    if (a instanceof Float64Array && b instanceof Float64Array) {",
        "        if (a.length !== b.length) return false;",
        "        for (let i = 0; i < a.length; i++) {",
        "            if (a[i] !== b[i]) return false;",
        "        }",
        "        return true;",
        "    }",
        "    if (a === b) return true;",
        "    if (a === null || a === undefined || b === null || b === undefined) return a === b;",
        "    if (typeof a !== \"object\" || typeof b !== \"object\") return false;",
        "    if (a instanceof Uint8Array && b instanceof Uint8Array) {",
        "        if (a.length !== b.length) return false;",
        "        for (let i = 0; i < a.length; i++) {",
        "            if (a[i] !== b[i]) return false;",
        "        }",
        "        return true;",
        "    }",
        "    if (Array.isArray(a) && Array.isArray(b)) {",
        "        if (a.length !== b.length) return false;",
        "        for (let i = 0; i < a.length; i++) {",
        "            if (!_meme_eq(a[i], b[i])) return false;",
        "        }",
        "        return true;",
        "    }",
        "    if (a instanceof Map && b instanceof Map) {",
        "        if (a.size !== b.size) return false;",
        "        for (const [k, v] of a.entries()) {",
        "            if (!b.has(k) || !_meme_eq(v, b.get(k))) return false;",
        "        }",
        "        return true;",
        "    }",
        "    if (\"_meme_type\" in a && \"_meme_type\" in b) {",
        "        if (a._meme_type !== b._meme_type) return false;",
        "        const keysA = Object.keys(a);",
        "        const keysB = Object.keys(b);",
        "        if (keysA.length !== keysB.length) return false;",
        "        for (const k of keysA) {",
        "            if (!_meme_eq(a[k], b[k])) return false;",
        "        }",
        "        return true;",
        "    }",
        "    return false;",
        "}",
        "",
        "function _meme_list_get<T>(arr: T[], idx: number): T {",
        "    if (idx < 0 || idx >= arr.length) {",
        "        console.log(\"Error: list index out of range\");",
        "        process.exit(1);",
        "    }",
        "    return arr[idx];",
        "}",
        "",
        "function _meme_list_set<T>(arr: T[], idx: number, val: T): void {",
        "    if (idx < 0 || idx >= arr.length) {",
        "        console.log(\"Error: list index out of range\");",
        "        process.exit(1);",
        "    }",
        "    arr[idx] = val;",
        "}",
        "",
        "function _meme_list_insert<T>(arr: T[], idx: number, val: T): void {",
        "    if (idx < 0) idx = 0;",
        "    if (idx > arr.length) idx = arr.length;",
        "    arr.splice(idx, 0, val);",
        "}",
        "",
        "function _meme_list_remove<T>(arr: T[], idx: number): void {",
        "    if (idx < 0 || idx >= arr.length) {",
        "        console.log(\"Error: list index out of range\");",
        "        process.exit(1);",
        "    }",
        "    arr.splice(idx, 1);",
        "}",
        "",
        "function _meme_list_remove_last<T>(arr: T[]): void {",
        "    if (arr.length === 0) {",
        "        console.log(\"Error: list index out of range\");",
        "        process.exit(1);",
        "    }",
        "    arr.pop();",
        "}",
        "",
        "function _meme_sort<T>(arr: T[], desc: boolean): void {",
        "    const withIdx = arr.map((val, idx) => ({ val, idx }));",
        "    withIdx.sort((a, b) => {",
        "        let cmp = 0;",
        "        if (typeof a.val === \"string\" && typeof b.val === \"string\") {",
        "            cmp = a.val < b.val ? -1 : (a.val > b.val ? 1 : 0);",
        "        } else if (typeof a.val === \"number\" && typeof b.val === \"number\") {",
        "            cmp = a.val < b.val ? -1 : (a.val > b.val ? 1 : 0);",
        "        } else if (typeof a.val === \"boolean\" && typeof b.val === \"boolean\") {",
        "            cmp = Number(a.val) - Number(b.val);",
        "        }",
        "        if (desc) cmp = -cmp;",
        "        if (cmp !== 0) return cmp;",
        "        return a.idx - b.idx;",
        "    });",
        "    for (let i = 0; i < arr.length; i++) {",
        "        arr[i] = withIdx[i].val;",
        "    }",
        "}",
        "",
        "function _meme_map_get<K, V>(m: Map<K, V>, key: K, dflt?: V): V {",
        "    if (m.has(key)) {",
        "        return m.get(key)!;",
        "    }",
        "    if (dflt !== undefined) {",
        "        return dflt;",
        "    }",
        "    console.log(\"Error: key not found in map\");",
        "    process.exit(1);",
        "    throw new Error();",
        "}",
        "",
        "function _meme_map_sorted_keys<K>(m: Map<K, any>): K[] {",
        "    const keys = Array.from(m.keys());",
        "    keys.sort((a, b) => {",
        "        if (typeof a === \"string\" && typeof b === \"string\") {",
        "            return a < b ? -1 : (a > b ? 1 : 0);",
        "        }",
        "        return (a as any) < (b as any) ? -1 : ((a as any) > (b as any) ? 1 : 0);",
        "    });",
        "    return keys;",
        "}",
        "",
        "function _meme_unwrap<T>(opt: T): NonNullable<T> {",
        "    if (opt === null || opt === undefined) {",
        "        console.log(\"Unwrap failed: Optional value is nothing\");",
        "        process.exit(1);",
        "    }",
        "    return opt as NonNullable<T>;",
        "}",
        "",
        "function _meme_set_contains<T>(arr: T[], val: T, cmp: (a: T, b: T) => number): boolean {",
        "    return arr.some((x) => cmp(x, val) === 0);",
        "}",
        "",
        "function _meme_set_add<T>(arr: T[], val: T, cmp: (a: T, b: T) => number): T[] {",
        "    if (_meme_set_contains(arr, val, cmp)) return arr;",
        "    const out = arr.slice();",
        "    out.push(val);",
        "    out.sort(cmp);",
        "    return out;",
        "}",
        "",
        "function _meme_set_remove<T>(arr: T[], val: T, cmp: (a: T, b: T) => number): T[] {",
        "    return arr.filter((x) => cmp(x, val) !== 0);",
        "}",
        "",
        "function _meme_set_from<T>(items: T[], cmp: (a: T, b: T) => number): T[] {",
        "    let out: T[] = [];",
        "    for (const item of items) {",
        "        out = _meme_set_add(out, item, cmp);",
        "    }",
        "    return out;",
        "}",
        "",
        "function _meme_unwrap_or_else<T, D>(opt: T, dflt: () => D): NonNullable<T> | D {",
        "    if (opt !== null && opt !== undefined) {",
        "        return opt as NonNullable<T>;",
        "    }",
        "    return dflt();",
        "}",
        "",
        "function _meme_char_at(s: string, idx: number): string {",
        "    const cps = Array.from(s);",
        "    if (idx < 0 || idx >= cps.length) {",
        "        console.log(`Error: string index ${idx} out of range`);",
        "        process.exit(1);",
        "    }",
        "    return cps[idx];",
        "}",
        "",
        "function _meme_str_index_of(s: string, sub: string): number {",
        "    const idx = s.indexOf(sub);",
        "    if (idx <= 0) return idx;",
        "    return Array.from(s.slice(0, idx)).length;",
        "}",
        "",
        "function _meme_number_of(s: string): number {",
        "    if (s.length === 0) {",
        "        console.log(\"Error: empty string in number of\");",
        "        process.exit(1);",
        "    }",
        "    return s.codePointAt(0)!;",
        "}",
        "",
        "function _meme_character_of(cp: number): string {",
        "    if (cp < 0 || cp > 0x10FFFF || (cp >= 0xD800 && cp <= 0xDFFF)) {",
        "        console.log(`Error: invalid codepoint ${cp}`);",
        "        process.exit(1);",
        "    }",
        "    return String.fromCodePoint(cp);",
        "}",
        "",
        "function _meme_str_slice(s: string, start: number, end: number): string {",
        "    if (start < 0) start = 0;",
        "    if (end <= start) return \"\";",
        "    return s.slice(start, end);",
        "}",
        "",
        "function _meme_str_replace(s: string, old_sub: string, new_sub: string): string {",
        "    if (old_sub === \"\") {",
        "        return new_sub + s.split(\"\").join(new_sub) + new_sub;",
        "    }",
        "    return s.split(old_sub).join(new_sub);",
        "}",
        "",
        "function _meme_str_split(s: string, sep: string): string[] {",
        "    if (sep === \"\") {",
        "        console.log(\"Error: empty separator in split\");",
        "        process.exit(1);",
        "    }",
        "    return s.split(sep);",
        "}",
        "",
        "function _meme_resolve_path(filePath: string): string {",
        "    const p = filePath.trim();",
        "    if (_fs.existsSync(p) || p.startsWith(\"/\")) return p;",
        "    const sd = process.env[\"MEME_SOURCE_DIR\"];",
        "    if (sd) {",
        "        const sds = sd.trim();",
        "        if (sds.length > 0) {",
        "            const cand = sds + \"/\" + p;",
        "            if (_fs.existsSync(cand)) return cand;",
        "        }",
        "    }",
        "    return p;",
        "}",
        "",
        "function _meme_file_exists(filePath: string): boolean {",
        "    const rp = _meme_resolve_path(filePath);",
        "    try {",
        "        const st = _fs.statSync(rp);",
        "        return st.isFile();",
        "    } catch {",
        "        return false;",
        "    }",
        "}",
        "",
        "function _meme_read_file_string(filePath: string): string {",
        "    const rp = _meme_resolve_path(filePath);",
        "    try {",
        "        const st = _fs.statSync(rp);",
        "        if (!st.isFile()) {",
        "            console.log(`Error reading file: ${filePath}`);",
        "            process.exit(1);",
        "        }",
        "        return _fs.readFileSync(rp, \"utf-8\");",
        "    } catch {",
        "        console.log(`Error reading file: ${filePath}`);",
        "        process.exit(1);",
        "    }",
        "}",
        "",
        "function _meme_read_file_lines(filePath: string): string[] {",
        "    const raw = _meme_read_file_string(filePath);",
        "    if (raw.length === 0) {",
        "        return [];",
        "    }",
        "    const s = raw.endsWith(\"\\n\") ? raw.slice(0, -1) : raw;",
        "    return s.split(\"\\n\");",
        "}",
        "",
        "function _meme_read_file_string_opt(filePath: string): string | null {",
        "    const rp = _meme_resolve_path(filePath);",
        "    try {",
        "        const st = _fs.statSync(rp);",
        "        if (!st.isFile()) return null;",
        "        return _fs.readFileSync(rp, \"utf-8\");",
        "    } catch {",
        "        return null;",
        "    }",
        "}",
        "",
        "function _meme_read_file_lines_opt(filePath: string): string[] | null {",
        "    const raw = _meme_read_file_string_opt(filePath);",
        "    if (raw === null) return null;",
        "    if (raw.length === 0) return [];",
        "    const s = raw.endsWith(\"\\n\") ? raw.slice(0, -1) : raw;",
        "    return s.split(\"\\n\");",
        "}",
        "",
        "let _memeTmpSeq = 0;",
        "function _meme_has_symlink_ancestor(p: string): boolean {",
        "    if (!p) return false;",
        "    for (let i = 1; i < p.length; i++) {",
        "        if (p[i] === \"/\" && p[i - 1] !== \"/\") {",
        "            try {",
        "                if (_fs.lstatSync(p.slice(0, i)).isSymbolicLink()) {",
        "                    return true;",
        "                }",
        "            } catch {}",
        "        }",
        "    }",
        "    return false;",
        "}",
        "function _meme_check_writable_target(p: string): void {",
        "    try {",
        "        const lst = _fs.lstatSync(p);",
        "        if (lst.isSymbolicLink() || !lst.isFile()) {",
        "            throw new Error(\"not a regular file\");",
        "        }",
        "    } catch (e: any) {",
        "        if (e && e.code === \"ENOENT\") return;",
        "        throw e;",
        "    }",
        "}",
        "function _meme_write_file(filePath: string, content: string): void {",
        "    const p = filePath.trim();",
        "    let tmp: string | null = null;",
        "    let fd: number | null = null;",
        "    try {",
        "        if (!p || p.endsWith(\"/\") || _meme_has_symlink_ancestor(p)) throw new Error(\"invalid path\");",
        "        _meme_check_writable_target(p);",
        "        const dir = _path.dirname(p) || \".\";",
        "        const noFollow = (_fs.constants && _fs.constants.O_NOFOLLOW) ? _fs.constants.O_NOFOLLOW : 0;",
        "        for (let attempt = 0; attempt < 32; attempt++) {",
        "            const cand = _path.join(dir, `.meme_tmp_${_crypto.randomBytes(8).toString(\"hex\")}`);",
        "            try {",
        "                fd = _fs.openSync(cand, _fs.constants.O_WRONLY | _fs.constants.O_CREAT | _fs.constants.O_EXCL | noFollow, 0o644);",
        "                tmp = cand;",
        "                break;",
        "            } catch (e: any) {",
        "                if (e && e.code === \"EEXIST\") continue;",
        "                throw e;",
        "            }",
        "        }",
        "        if (fd === null || tmp === null) throw new Error(\"temp create failed\");",
        "        _fs.writeFileSync(fd, content, \"utf-8\");",
        "        _fs.closeSync(fd);",
        "        fd = null;",
        "        _meme_check_writable_target(p);",
        "        _fs.renameSync(tmp, p);",
        "        tmp = null;",
        "    } catch {",
        "        if (fd !== null) { try { _fs.closeSync(fd); } catch {} }",
        "        if (tmp !== null) { try { _fs.unlinkSync(tmp); } catch {} }",
        "        console.log(`Error writing file: ${filePath}`);",
        "        process.exit(1);",
        "    }",
        "}",
        "",
        "function _meme_append_file(filePath: string, content: string): void {",
        "    const p = filePath.trim();",
        "    let fd: number | null = null;",
        "    try {",
        "        if (!p || p.endsWith(\"/\") || _meme_has_symlink_ancestor(p)) throw new Error(\"invalid path\");",
        "        _meme_check_writable_target(p);",
        "        const noFollow = (_fs.constants && _fs.constants.O_NOFOLLOW) ? _fs.constants.O_NOFOLLOW : 0;",
        "        fd = _fs.openSync(p, _fs.constants.O_WRONLY | _fs.constants.O_CREAT | _fs.constants.O_APPEND | noFollow, 0o644);",
        "        if (!_fs.fstatSync(fd).isFile()) throw new Error(\"not a regular file\");",
        "        _fs.writeFileSync(fd, content, \"utf-8\");",
        "        _fs.closeSync(fd);",
        "        fd = null;",
        "    } catch {",
        "        if (fd !== null) { try { _fs.closeSync(fd); } catch {} }",
        "        console.log(`Error writing file: ${filePath}`);",
        "        process.exit(1);",
        "    }",
        "}",
        "",
        "function _meme_safe_copy_bytes(sp: string, dst: string): void {",
        "    const p = dst.trim();",
        "    if (!p || p.endsWith(\"/\") || _meme_has_symlink_ancestor(p)) throw new Error(\"invalid path\");",
        "    _meme_check_writable_target(p);",
        "    const data = _fs.readFileSync(sp);",
        "    const dir = _path.dirname(p) || \".\";",
        "    const noFollow = (_fs.constants && _fs.constants.O_NOFOLLOW) ? _fs.constants.O_NOFOLLOW : 0;",
        "    let tmp: string | null = null;",
        "    let fd: number | null = null;",
        "    try {",
        "        for (let attempt = 0; attempt < 32; attempt++) {",
        "            const cand = _path.join(dir, `.meme_tmp_${_crypto.randomBytes(8).toString(\"hex\")}`);",
        "            try {",
        "                fd = _fs.openSync(cand, _fs.constants.O_WRONLY | _fs.constants.O_CREAT | _fs.constants.O_EXCL | noFollow, 0o644);",
        "                tmp = cand;",
        "                break;",
        "            } catch (e: any) {",
        "                if (e && e.code === \"EEXIST\") continue;",
        "                throw e;",
        "            }",
        "        }",
        "        if (fd === null || tmp === null) throw new Error(\"temp create failed\");",
        "        _fs.writeFileSync(fd, data);",
        "        _fs.closeSync(fd);",
        "        fd = null;",
        "        _meme_check_writable_target(p);",
        "        _fs.renameSync(tmp, p);",
        "        tmp = null;",
        "    } catch (e) {",
        "        if (fd !== null) { try { _fs.closeSync(fd); } catch {} }",
        "        if (tmp !== null) { try { _fs.unlinkSync(tmp); } catch {} }",
        "        throw e;",
        "    }",
        "}",
        "",
        "function _meme_copy_file(src: string, dst: string): void {",
        "    const sp = _meme_resolve_path(src);",
        "    try {",
        "        if (!_fs.statSync(sp).isFile()) {",
        "            console.log(`Error copying file: ${src}`);",
        "            process.exit(1);",
        "        }",
        "        _meme_safe_copy_bytes(sp, dst);",
        "    } catch {",
        "        console.log(`Error copying file: ${src}`);",
        "        process.exit(1);",
        "    }",
        "}",
        "",
        "function _meme_move_file(src: string, dst: string): void {",
        "    const sp = src.trim();",
        "    try {",
        "        if (!sp || sp.endsWith(\"/\") || _meme_has_symlink_ancestor(sp)) throw new Error(\"invalid source\");",
        "        const srcLst = _fs.lstatSync(sp);",
        "        if (srcLst.isSymbolicLink() || !srcLst.isFile()) {",
        "            console.log(`Error moving file: ${src}`);",
        "            process.exit(1);",
        "        }",
        "        const target = dst.trim();",
        "        if (!target || target.endsWith(\"/\") || _meme_has_symlink_ancestor(target)) throw new Error(\"invalid target\");",
        "        _meme_check_writable_target(target);",
        "        try {",
        "            _fs.renameSync(sp, target);",
        "        } catch (e: any) {",
        "            if (!e || e.code !== \"EXDEV\") throw e;",
        "            _meme_safe_copy_bytes(sp, target);",
        "            _fs.unlinkSync(sp);",
        "        }",
        "    } catch {",
        "        console.log(`Error moving file: ${src}`);",
        "        process.exit(1);",
        "    }",
        "}",
        "",
        "function _meme_rename_file(filePath: string, newName: string): void {",
        "    const sp = filePath.trim();",
        "    try {",
        "        if (!sp || sp.endsWith(\"/\") || _meme_has_symlink_ancestor(sp)) throw new Error(\"invalid source\");",
        "        const srcLst = _fs.lstatSync(sp);",
        "        if (srcLst.isSymbolicLink() || !srcLst.isFile()) {",
        "            console.log(`Error renaming file: ${filePath}`);",
        "            process.exit(1);",
        "        }",
        "        const nn = newName.trim();",
        "        if (!nn || nn === \".\" || nn === \"..\" || nn.includes(\"/\") || nn.includes(\"\\\\\")) {",
        "            throw new Error(\"invalid new name\");",
        "        }",
        "        const slash = sp.lastIndexOf(\"/\");",
        "        const target = slash >= 0 ? sp.slice(0, slash + 1) + nn : nn;",
        "        if (!target) throw new Error(\"empty path\");",
        "        _meme_check_writable_target(target);",
        "        try {",
        "            _fs.renameSync(sp, target);",
        "        } catch (e: any) {",
        "            if (!e || e.code !== \"EXDEV\") throw e;",
        "            _meme_safe_copy_bytes(sp, target);",
        "            _fs.unlinkSync(sp);",
        "        }",
        "    } catch {",
        "        console.log(`Error renaming file: ${filePath}`);",
        "        process.exit(1);",
        "    }",
        "}",
        "",
        "function _meme_delete_file(filePath: string): void {",
        "    const p = filePath.trim();",
        "    try {",
        "        if (!p || p.endsWith(\"/\") || _meme_has_symlink_ancestor(p)) throw new Error(\"invalid path\");",
        "        const lst = _fs.lstatSync(p);",
        "        if (lst.isSymbolicLink() || !lst.isFile()) {",
        "            console.log(`Error deleting file: ${filePath}`);",
        "            process.exit(1);",
        "        }",
        "        _fs.unlinkSync(p);",
        "    } catch {",
        "        console.log(`Error deleting file: ${filePath}`);",
        "        process.exit(1);",
        "    }",
        "}",
        "",
        "function _meme_ensure_dir_seg(seg: string): boolean {",
        "    try {",
        "        _fs.mkdirSync(seg, 0o755);",
        "        return true;",
        "    } catch (e: any) {",
        "        if (!e || e.code !== \"EEXIST\") return false;",
        "        try {",
        "            const lst = _fs.lstatSync(seg);",
        "            return !lst.isSymbolicLink() && lst.isDirectory();",
        "        } catch {",
        "            return false;",
        "        }",
        "    }",
        "}",
        "",
        "function _meme_create_directory(dirPath: string): void {",
        "    const p = dirPath.trim();",
        "    if (!p) return;",
        "    try {",
        "        if (p.includes(\"\\0\") || _meme_has_symlink_ancestor(p)) {",
        "            throw new Error(\"invalid directory\");",
        "        }",
        "        let target = p;",
        "        while (target.length > 1 && target.endsWith(\"/\")) {",
        "            target = target.slice(0, -1);",
        "        }",
        "        for (let i = 1; i < target.length; i++) {",
        "            if (target[i] === \"/\" && target[i - 1] !== \"/\") {",
        "                if (!_meme_ensure_dir_seg(target.slice(0, i))) {",
        "                    throw new Error(\"mkdir segment failed\");",
        "                }",
        "            }",
        "        }",
        "        if (!_meme_ensure_dir_seg(target)) {",
        "            throw new Error(\"mkdir failed\");",
        "        }",
        "    } catch {",
        "        console.log(`Error creating directory: ${dirPath}`);",
        "        process.exit(1);",
        "    }",
        "}",
        "",
        "function _meme_list_files(dirPath: string): string[] {",
        "    const rp = _meme_resolve_path(dirPath);",
        "    try {",
        "        if (!_fs.statSync(rp).isDirectory()) {",
        "            console.log(`Error listing directory: ${dirPath}`);",
        "            process.exit(1);",
        "        }",
        "        const entries: string[] = _fs.readdirSync(rp);",
        "        entries.sort();",
        "        return entries;",
        "    } catch {",
        "        console.log(`Error listing directory: ${dirPath}`);",
        "        process.exit(1);",
        "    }",
        "}",
        "",
        "function _meme_read_line_opt(prompt: string): string | null {",
        "    const q = (process.env[\"MEME_QUIET_PROMPTS\"] || \"\").trim().toLowerCase();",
        "    const quiet = q === \"1\" || q === \"true\" || q === \"yes\";",
        "    if (prompt && !quiet) {",
        "        process.stdout.write(prompt);",
        "    }",
        "    const byteBuf = Buffer.allocUnsafe(1);",
        "    let cap = 128;",
        "    let len = 0;",
        "    let buf = Buffer.allocUnsafe(cap);",
        "    while (true) {",
        "        let n = 0;",
        "        try {",
        "            n = _fs.readSync(0, byteBuf, 0, 1, null);",
        "        } catch (err: any) {",
        "            if (err && err.code === \"EINTR\") {",
        "                continue;",
        "            }",
        "            break;",
        "        }",
        "        if (n === 0) break;",
        "        const b: number = byteBuf[0];",
        "        if (len >= cap) {",
        "            cap *= 2;",
        "            const nextBuf = Buffer.allocUnsafe(cap);",
        "            buf.copy(nextBuf, 0, 0, len);",
        "            buf = nextBuf;",
        "        }",
        "        buf[len++] = b;",
        "        if (b === 10) break;",
        "    }",
        "    if (len === 0) return null;",
        "    if (len > 0 && buf[len - 1] === 10) {",
        "        len -= 1;",
        "    }",
        "    if (len > 0 && buf[len - 1] === 13) {",
        "        len -= 1;",
        "    }",
        "    return buf.toString(\"utf8\", 0, len);",
        "}",
        "",
        "function _meme_read_line(prompt: string): string {",
        "    return _meme_read_line_opt(prompt) ?? \"\";",
        "}",
        "",
        "function _meme_parse_int(s: string): number {",
        "    const ts = s.trim();",
        "    if (!/^[+-]?\\d+$/.test(ts)) {",
        "        console.log(`Error parsing integer: ${s}`);",
        "        process.exit(1);",
        "    }",
        "    try {",
        "        const b = BigInt(ts);",
        "        if (b < -9223372036854775808n || b > 9223372036854775807n) {",
        "            console.log(`Error parsing integer: ${s}`);",
        "            process.exit(1);",
        "        }",
        "        return Number(b);",
        "    } catch {",
        "        console.log(`Error parsing integer: ${s}`);",
        "        process.exit(1);",
        "    }",
        "}",
        "",
        "function _meme_parse_int_or_else(s: string, defaultFn: () => number): number {",
        "    const ts = s.trim();",
        "    if (!/^[+-]?\\d+$/.test(ts)) {",
        "        return defaultFn();",
        "    }",
        "    try {",
        "        const b = BigInt(ts);",
        "        if (b < -9223372036854775808n || b > 9223372036854775807n) {",
        "            return defaultFn();",
        "        }",
        "        return Number(b);",
        "    } catch {",
        "        return defaultFn();",
        "    }",
        "}",
        "",
        "function _meme_is_digit(s: string): boolean {",
        "    return s.length === 1 && s >= \"0\" && s <= \"9\";",
        "}",
        "function _meme_is_letter(s: string): boolean {",
        "    return s.length === 1 && ((s >= \"A\" && s <= \"Z\") || (s >= \"a\" && s <= \"z\"));",
        "}",
        "function _meme_is_upper(s: string): boolean {",
        "    return s.length === 1 && s >= \"A\" && s <= \"Z\";",
        "}",
        "function _meme_is_lower(s: string): boolean {",
        "    return s.length === 1 && s >= \"a\" && s <= \"z\";",
        "}",
        "",
        "function _meme_format_float(v: number, n: number): string {",
        "    let neg = v < 0.0;",
        "    const mag = Math.abs(v);",
        "    if (n === 0) {",
        "        const r = Math.floor(mag + 0.5);",
        "        if (r === 0) neg = false;",
        "        return (neg ? \"-\" : \"\") + r.toFixed(0);",
        "    }",
        "    const factor = Math.pow(10, n);",
        "    const roundedTotal = Math.floor(mag * factor + 0.5);",
        "    const intPart = Math.floor(roundedTotal / factor);",
        "    const fracPart = Math.round(roundedTotal - intPart * factor);",
        "    if (intPart === 0 && fracPart === 0) neg = false;",
        "    const fracStr = fracPart.toString().padStart(n, \"0\");",
        "    const s = intPart.toFixed(0) + \".\" + fracStr;",
        "    return (neg ? \"-\" : \"\") + s;",
        "}",
        "",
        "function _meme_parse_float(s: string): number {",
        "    const v = parseFloat(s.trim());",
        "    return Number.isNaN(v) ? 0 : v;",
        "}",
        "",
        "function _meme_parse_bool(s: string): boolean {",
        "    const t = s.trim().toLowerCase();",
        "    return t === \"true\" || t === \"1\" || t === \"yes\";",
        "}",
        "",
        "let _meme_rng_state = 88172645463325252n;",
        "const _MEME_U64_MASK = 0xFFFFFFFFFFFFFFFFn;",
        "function _meme_seed_random(seed: number): void {",
        "    _meme_rng_state = BigInt.asUintN(64, BigInt(Math.trunc(seed)));",
        "}",
        "function _meme_rand64(): bigint {",
        "    _meme_rng_state = (_meme_rng_state + 0x9E3779B97F4A7C15n) & _MEME_U64_MASK;",
        "    let z = _meme_rng_state;",
        "    z = ((z ^ (z >> 30n)) * 0xBF58476D1CE4E5B9n) & _MEME_U64_MASK;",
        "    z = ((z ^ (z >> 27n)) * 0x94D049BB133111EBn) & _MEME_U64_MASK;",
        "    return (z ^ (z >> 31n)) & _MEME_U64_MASK;",
        "}",
        "function _meme_rand_float(): number {",
        "    return Number(_meme_rand64() >> 11n) * (1.0 / 9007199254740992.0);",
        "}",
        "function _meme_nextafter(from: number, to: number): number {",
        "    if (Number.isNaN(from) || Number.isNaN(to)) return NaN;",
        "    if (from === to) return to;",
        "    const buf = new ArrayBuffer(8);",
        "    const dv = new DataView(buf);",
        "    if (from === 0) {",
        "        dv.setBigUint64(0, to > 0 ? 1n : (1n << 63n) | 1n, false);",
        "        return dv.getFloat64(0, false);",
        "    }",
        "    dv.setFloat64(0, from, false);",
        "    let bits = dv.getBigUint64(0, false);",
        "    bits = (to > from) === (from > 0) ? bits + 1n : bits - 1n;",
        "    dv.setBigUint64(0, bits, false);",
        "    return dv.getFloat64(0, false);",
        "}",
        "function _meme_rand_float_range(lo: number, hi: number): number {",
        "    if (!Number.isFinite(lo) || !Number.isFinite(hi) || lo > hi || !Number.isFinite(hi - lo)) {",
        "        process.stderr.write(\"Error: random float range invalid\\n\");",
        "        process.exit(1);",
        "    }",
        "    const r = _meme_rand_float();",
        "    if (lo === hi) return lo;",
        "    let v = lo + r * (hi - lo);",
        "    if (v >= hi) v = _meme_nextafter(hi, lo);",
        "    return v;",
        "}",
        "function _meme_rand_int(lo: number, hi: number): number {",
        "    if (hi < lo) {",
        "        process.stderr.write(\"Error: random integer range invalid\\n\");",
        "        process.exit(1);",
        "    }",
        "    if (hi === lo) return lo;",
        "    const loU = BigInt.asUintN(64, BigInt(Math.trunc(lo)));",
        "    const hiU = BigInt.asUintN(64, BigInt(Math.trunc(hi)));",
        "    const diff = (hiU - loU) & _MEME_U64_MASK;",
        "    if (diff === _MEME_U64_MASK) return Number(BigInt.asIntN(64, _meme_rand64()));",
        "    const range = diff + 1n;",
        "    const threshold = (0x10000000000000000n - range) % range;",
        "    for (;;) {",
        "        const r = _meme_rand64();",
        "        if (r >= threshold) return Number(BigInt.asIntN(64, (loU + (r % range)) & _MEME_U64_MASK));",
        "    }",
        "}",
        "",
        "function _meme_rand_list(count: number, lo: number, hi: number): number[] {",
        "    const out: number[] = [];",
        "    for (let i = 0; i < count; i++) {",
        "        out.push(_meme_rand_int(lo, hi));",
        "    }",
        "    return out;",
        "}",
        "",
        "function _meme_read_json_list_int(filePath: string): number[] {",
        "    const raw = _meme_read_file_string(filePath);",
        "    let parsed: any;",
        "    try {",
        "        parsed = JSON.parse(raw);",
        "    } catch {",
        "        console.log(`Error reading JSON file: cannot parse JSON in ${filePath}`);",
        "        process.exit(1);",
        "    }",
        "    if (!Array.isArray(parsed)) {",
        "        console.log(`Error reading JSON file: expected JSON array in ${filePath}`);",
        "        process.exit(1);",
        "    }",
        "    for (const item of parsed) {",
        "        if (item === null || typeof item !== \"number\" || !Number.isInteger(item) || typeof item === \"boolean\") {",
        "            console.log(`Error reading JSON file: expected Int element, got ${item}`);",
        "            process.exit(1);",
        "        }",
        "    }",
        "    return parsed;",
        "}",
        "",
        "function _meme_read_json_list_float(filePath: string): number[] {",
        "    const raw = _meme_read_file_string(filePath);",
        "    let parsed: any;",
        "    try {",
        "        parsed = JSON.parse(raw);",
        "    } catch {",
        "        console.log(`Error reading JSON file: cannot parse JSON in ${filePath}`);",
        "        process.exit(1);",
        "    }",
        "    if (!Array.isArray(parsed)) {",
        "        console.log(`Error reading JSON file: expected JSON array in ${filePath}`);",
        "        process.exit(1);",
        "    }",
        "    for (const item of parsed) {",
        "        if (item === null || typeof item !== \"number\" || typeof item === \"boolean\") {",
        "            console.log(`Error reading JSON file: expected Float element, got ${item}`);",
        "            process.exit(1);",
        "        }",
        "    }",
        "    return parsed;",
        "}",
        "",
        "function _meme_read_json_list_string(filePath: string): string[] {",
        "    const raw = _meme_read_file_string(filePath);",
        "    let parsed: any;",
        "    try {",
        "        parsed = JSON.parse(raw);",
        "    } catch {",
        "        console.log(`Error reading JSON file: cannot parse JSON in ${filePath}`);",
        "        process.exit(1);",
        "    }",
        "    if (!Array.isArray(parsed)) {",
        "        console.log(`Error reading JSON file: expected JSON array in ${filePath}`);",
        "        process.exit(1);",
        "    }",
        "    for (const item of parsed) {",
        "        if (typeof item !== \"string\") {",
        "            console.log(`Error reading JSON file: expected String element, got ${item}`);",
        "            process.exit(1);",
        "        }",
        "    }",
        "    return parsed;",
        "}",
        "",
        "function _meme_read_json_list_bool(filePath: string): boolean[] {",
        "    const raw = _meme_read_file_string(filePath);",
        "    let parsed: any;",
        "    try {",
        "        parsed = JSON.parse(raw);",
        "    } catch {",
        "        console.log(`Error reading JSON file: cannot parse JSON in ${filePath}`);",
        "        process.exit(1);",
        "    }",
        "    if (!Array.isArray(parsed)) {",
        "        console.log(`Error reading JSON file: expected JSON array in ${filePath}`);",
        "        process.exit(1);",
        "    }",
        "    for (const item of parsed) {",
        "        if (typeof item !== \"boolean\") {",
        "            console.log(`Error reading JSON file: expected Bool element, got ${item}`);",
        "            process.exit(1);",
        "        }",
        "    }",
        "    return parsed;",
        "}",
        "",
        "function _meme_read_json_list_int_opt(filePath: string): number[] | null {",
        "    const raw = _meme_read_file_string_opt(filePath);",
        "    if (raw === null) return null;",
        "    let parsed: any;",
        "    try {",
        "        parsed = JSON.parse(raw);",
        "    } catch {",
        "        return null;",
        "    }",
        "    if (!Array.isArray(parsed)) return null;",
        "    for (const item of parsed) {",
        "        if (item === null || typeof item !== \"number\" || !Number.isInteger(item) || typeof item === \"boolean\") {",
        "            return null;",
        "        }",
        "    }",
        "    return parsed;",
        "}",
        "",
        "function _meme_read_json_list_float_opt(filePath: string): number[] | null {",
        "    const raw = _meme_read_file_string_opt(filePath);",
        "    if (raw === null) return null;",
        "    let parsed: any;",
        "    try {",
        "        parsed = JSON.parse(raw);",
        "    } catch {",
        "        return null;",
        "    }",
        "    if (!Array.isArray(parsed)) return null;",
        "    for (const item of parsed) {",
        "        if (item === null || typeof item !== \"number\" || typeof item === \"boolean\") {",
        "            return null;",
        "        }",
        "    }",
        "    return parsed;",
        "}",
        "",
        "function _meme_read_json_list_string_opt(filePath: string): string[] | null {",
        "    const raw = _meme_read_file_string_opt(filePath);",
        "    if (raw === null) return null;",
        "    let parsed: any;",
        "    try {",
        "        parsed = JSON.parse(raw);",
        "    } catch {",
        "        return null;",
        "    }",
        "    if (!Array.isArray(parsed)) return null;",
        "    for (const item of parsed) {",
        "        if (typeof item !== \"string\") {",
        "            return null;",
        "        }",
        "    }",
        "    return parsed;",
        "}",
        "",
        "function _meme_read_json_list_bool_opt(filePath: string): boolean[] | null {",
        "    const raw = _meme_read_file_string_opt(filePath);",
        "    if (raw === null) return null;",
        "    let parsed: any;",
        "    try {",
        "        parsed = JSON.parse(raw);",
        "    } catch {",
        "        return null;",
        "    }",
        "    if (!Array.isArray(parsed)) return null;",
        "    for (const item of parsed) {",
        "        if (typeof item !== \"boolean\") {",
        "            return null;",
        "        }",
        "    }",
        "    return parsed;",
        "}",
        "",
    ]

    record_blocks: list[str] = []
    for r in records:
        r_name = _ts_ident(r.name)
        record_blocks.append(f"interface {r_name} {{")
        record_blocks.append(f"    _meme_type: {json.dumps(r.name)};")
        for f in r.fields:
            record_blocks.append(f"    {_ts_ident(f.name)}: {_ts_type(f.field_type)};")
        record_blocks.append("}")
        if not r.fields:
            record_blocks.append(f"_meme_record_formatters[{json.dumps(r.name)}] = (r: any) => {json.dumps(f'{r.name}()')};")
        else:
            fmt_parts = [f"{json.dumps(f'{f.name}=')} + _meme_fmt(r.{_ts_ident(f.name)})" for f in r.fields]
            record_blocks.append(
                f'_meme_record_formatters[{json.dumps(r.name)}] = (r: any) => {json.dumps(f"{r.name}(")} + [{", ".join(fmt_parts)}].join(", ") + ")";'
            )
        record_blocks.append("")

    fn_blocks: list[str] = []
    for fn in funcs:
        fn_blocks.extend(gen.gen_func(fn))
        fn_blocks.append("")

    main_scope: dict[str, MemeType] = {}
    main_lines: list[str] = [
        "function main(): void {",
    ]
    if test_blocks:
        main_lines.append("    if (process.argv.length > 3 && process.argv[2] === \"--meme-test\") {")
        main_lines.append("        const _targetTest = process.argv[3];")
        for tb in test_blocks:
            main_lines.append(f"        if (_targetTest === {json.dumps(tb.name)}) {{")
            tb_scope = dict(main_scope)
            for s in tb.body:
                main_lines.extend(gen.gen_stmt(s, tb_scope, indent=3))
            main_lines.append("            return;")
            main_lines.append("        }")
        main_lines.append("        process.stderr.write(`Unknown test block: ${_targetTest}\\n`);")
        main_lines.append("        process.exit(1);")
        main_lines.append("    }")
    for stmt in main_stmts:
        main_lines.extend(gen.gen_stmt(stmt, main_scope, indent=1))
    main_lines.append("}")
    main_lines.append("main();")
    if gen.uses_read_key:
        main_lines.append("_meme_finish_if_key_worker();")
    main_lines.append("")

    # Record comparators for sets (lexicographic by field order); generated
    # after statement generation so gen.set_cmp_records is fully populated.
    for r_name in sorted(gen.set_cmp_records):
        r_def = next((r for r in records if r.name == r_name), None)
        if r_def is None:
            continue
        cmp_name = f"_meme_set_cmp_{_ts_ident(r_name)}"
        if any(b.startswith(f"function {cmp_name}") for b in record_blocks):
            continue
        record_blocks.append(
            f"function {cmp_name}(a: {_ts_ident(r_name)}, b: {_ts_ident(r_name)}): number {{"
        )
        for f in r_def.fields:
            f_ident = _ts_ident(f.name)
            if f.field_type in ("String", "Int", "Float", "Bool"):
                record_blocks.append(
                    f"    if (a.{f_ident} !== b.{f_ident}) return a.{f_ident} < b.{f_ident} ? -1 : 1;"
                )
            elif f.field_type.startswith("Optional<"):
                record_blocks.append(
                    f"    if ((a.{f_ident} === null) !== (b.{f_ident} === null)) return a.{f_ident} === null ? -1 : 1;"
                )
                if not f.field_type.startswith("Optional<List<") and not f.field_type.startswith("Optional<Map<"):
                    record_blocks.append(
                        f"    if (a.{f_ident} !== null && a.{f_ident} !== b.{f_ident}) return a.{f_ident} < b.{f_ident} ? -1 : 1;"
                    )
        record_blocks.append("    return 0;")
        record_blocks.append("}")

    reader_blocks: list[str] = []
    if gen.uses_json_records:
        all_read = _get_transitive_json_records(gen.json_records_read | gen.json_record_lists_read, gen.records)
        for r_name in sorted(all_read):
            r_fields = gen.records.get(r_name, {})
            reader_blocks.extend(_emit_ts_json_record_reader(r_name, r_fields))

    writer_blocks: list[str] = []
    if gen.uses_json_write:
        writer_blocks.extend([
            "function _meme_format_json_float(v: number): string {",
            "    let s = _meme_format_float(v, 6);",
            "    if (s.includes('.')) {",
            "        while (s.endsWith('0')) {",
            "            s = s.slice(0, -1);",
            "        }",
            "        if (s.endsWith('.')) {",
            "            s += '0';",
            "        }",
            "    }",
            "    return s;",
            "}",
            "",
            "function _meme_escape_json_str(s: string): string {",
            "    let out = '\"';",
            "    for (let i = 0; i < s.length; i++) {",
            "        const c = s[i];",
            "        const code = s.charCodeAt(i);",
            "        if (c === '\"') out += '\\\\\"';",
            "        else if (c === '\\\\') out += '\\\\\\\\';",
            "        else if (c === '\\n') out += '\\\\n';",
            "        else if (c === '\\r') out += '\\\\r';",
            "        else if (c === '\\t') out += '\\\\t';",
            "        else if (code < 0x20) {",
            "            out += '\\\\u' + code.toString(16).padStart(4, '0');",
            "        } else {",
            "            out += c;",
            "        }",
            "    }",
            "    out += '\"';",
            "    return out;",
            "}",
            "",
        ])
        all_write = _get_transitive_json_records(gen.json_records_write, gen.records)
        for r_name in sorted(all_write):
            r_fields = gen.records.get(r_name, {})
            writer_blocks.extend(_emit_ts_json_record_writer(r_name, r_fields))

    process_blocks: list[str] = []
    if gen.uses_run_command or gen.uses_run_interactive:
        process_blocks.extend([
            "const _cp = require(\"node:child_process\");",
            "const _os = require(\"node:os\");",
            "",
            "function _meme_valid_argv(argv: string[]): boolean {",
            "    if (argv.length === 0 || argv[0] === \"\") return false;",
            "    for (let i = 0; i < argv.length; i++) {",
            "        if (argv[i].includes(\"\\0\")) return false;",
            "    }",
            "    return true;",
            "}",
            "",
            "function _meme_spawn_exit_code(res: any): number {",
            "    if (res.status !== null && res.status !== undefined) {",
            "        return res.status;",
            "    }",
            "    if (res.signal) {",
            "        const sigMap: Record<string, number> = (_os.constants && _os.constants.signals) || {};",
            "        const sigNum = sigMap[res.signal];",
            "        return 128 + (typeof sigNum === \"number\" ? sigNum : 15);",
            "    }",
            "    return 1;",
            "}",
            "",
        ])

    if gen.uses_run_command:
        pr_type = _ts_ident("ProcessResult")
        pr_ec = _ts_ident("exit_code")
        pr_out = _ts_ident("stdout")
        pr_err = _ts_ident("stderr")
        process_blocks.extend([
            f"function _meme_run_command(argv: string[]): {pr_type} | null {{",
            "    if (!_meme_valid_argv(argv)) return null;",
            "    const res = _cp.spawnSync(argv[0], argv.slice(1), {",
            "        shell: false,",
            "        stdio: [\"ignore\", \"pipe\", \"pipe\"],",
            "        encoding: \"utf8\",",
            "        maxBuffer: Infinity,",
            "    });",
            "    if (res.error) return null;",
            "    return {",
            "        _meme_type: \"ProcessResult\",",
            f"        {pr_ec}: _meme_spawn_exit_code(res),",
            f"        {pr_out}: res.stdout ?? \"\",",
            f"        {pr_err}: res.stderr ?? \"\",",
            "    };",
            "}",
            "",
        ])

    if gen.uses_run_interactive:
        process_blocks.extend([
            "function _meme_run_interactive(argv: string[]): number | null {",
            "    if (!_meme_valid_argv(argv)) return null;",
            "    const noop = () => {};",
            "    process.on(\"SIGINT\", noop);",
            "    process.on(\"SIGQUIT\", noop);",
            "    try {",
            "        const res = _cp.spawnSync(argv[0], argv.slice(1), {",
            "            shell: false,",
            "            stdio: \"inherit\",",
            "        });",
            "        if (res.error) return null;",
            "        return _meme_spawn_exit_code(res);",
            "    } finally {",
            "        process.removeListener(\"SIGINT\", noop);",
            "        process.removeListener(\"SIGQUIT\", noop);",
            "    }",
            "}",
            "",
        ])

    if gen.uses_current_dir:
        process_blocks.extend([
            "function _meme_current_dir(): string {",
            "    try {",
            "        return process.cwd();",
            "    } catch {",
            "        console.log(\"Error getting current directory\");",
            "        process.exit(1);",
            "    }",
            "}",
            "",
        ])

    if gen.uses_change_dir:
        process_blocks.extend([
            "function _meme_try_change_dir(dirPath: string): boolean {",
            "    const p = dirPath.trim();",
            "    if (!p || p.includes(\"\\0\")) return false;",
            "    try {",
            "        process.chdir(p);",
            "        return true;",
            "    } catch {",
            "        return false;",
            "    }",
            "}",
            "",
            "function _meme_change_dir(dirPath: string): void {",
            "    if (!_meme_try_change_dir(dirPath)) {",
            "        console.log(`Error changing directory: ${dirPath}`);",
            "        process.exit(1);",
            "    }",
            "}",
            "",
        ])

    if gen.uses_set_env_var:
        process_blocks.extend([
            "function _meme_set_env_var(name: string, val: string): void {",
            "    if (!name || name.includes(\"=\") || name.includes(\"\\0\") || val.includes(\"\\0\")) {",
            "        console.log(`Error setting environment variable: ${name}`);",
            "        process.exit(1);",
            "    }",
            "    try {",
            "        process.env[name] = val;",
            "    } catch {",
            "        console.log(`Error setting environment variable: ${name}`);",
            "        process.exit(1);",
            "    }",
            "}",
            "",
        ])

    terminal_blocks: list[str] = []
    if gen.uses_sleep_ms:
        terminal_blocks.extend([
            "const _meme_sleep_buf = new Int32Array(new SharedArrayBuffer(4));",
            "",
        ])

    if gen.uses_raw_mode:
        terminal_blocks.extend([
            "let _meme_raw_mode_active = false;",
            "let _meme_raw_exit_registered = false;",
            "",
            "function _meme_exit_raw_mode(): void {",
            "    if (!_meme_raw_mode_active) return;",
            "    _meme_raw_mode_active = false;",
            '    if (process.stdin.isTTY && typeof process.stdin.setRawMode === "function") {',
            "        try {",
            "            process.stdin.setRawMode(false);",
            "        } catch {}",
            "    }",
            "}",
            "",
            "function _meme_enter_raw_mode(): void {",
            "    if (_meme_raw_mode_active) return;",
            '    if (!process.stdin.isTTY || typeof process.stdin.setRawMode !== "function") return;',
            "    try {",
            *(["        _meme_ensure_key_worker();"] if gen.uses_read_key else []),
            "        process.stdin.setRawMode(true);",
            "        _meme_raw_mode_active = true;",
            "        if (!_meme_raw_exit_registered) {",
            '            process.on("exit", _meme_exit_raw_mode);',
            "            _meme_raw_exit_registered = true;",
            "        }",
            "    } catch {}",
            "}",
            "",
        ])

    if gen.uses_terminal_size:
        ts_type = _ts_ident("TerminalSize")
        ts_rows = _ts_ident("rows")
        ts_cols = _ts_ident("cols")
        terminal_blocks.extend([
            f"function _meme_terminal_size(): {ts_type} | null {{",
            "    const outRows = process.stdout.rows;",
            "    const outCols = process.stdout.columns;",
            '    if (typeof outRows === "number" && typeof outCols === "number" && outRows > 0 && outCols > 0) {',
            f'        return {{ _meme_type: "TerminalSize", {ts_rows}: outRows, {ts_cols}: outCols }};',
            "    }",
            "    const inRows = process.stdin.rows;",
            "    const inCols = process.stdin.columns;",
            '    if (typeof inRows === "number" && typeof inCols === "number" && inRows > 0 && inCols > 0) {',
            f'        return {{ _meme_type: "TerminalSize", {ts_rows}: inRows, {ts_cols}: inCols }};',
            "    }",
            "    return null;",
            "}",
            "",
        ])

    if gen.uses_file_stat:
        fs_type = _ts_ident("FileStat")
        fs_size = _ts_ident("size")
        fs_mtime = _ts_ident("mtime")
        fs_ctime = _ts_ident("ctime")
        fs_is_file = _ts_ident("is_file")
        fs_is_dir = _ts_ident("is_dir")
        fs_is_symlink = _ts_ident("is_symlink")
        terminal_blocks.extend([
            f"function _meme_file_stat(filePath: string): {fs_type} | null {{",
            "    const p = filePath.trim();",
            '    if (!p || p.includes("\\0")) return null;',
            "    try {",
            "        const st = _fs.lstatSync(p, { bigint: true });",
            "        return {",
            '            _meme_type: "FileStat",',
            f"            {fs_size}: Number(st.size),",
            f"            {fs_mtime}: Number(st.mtimeNs >= 0n ? st.mtimeNs / 1000000000n : (st.mtimeNs - 999999999n) / 1000000000n),",
            f"            {fs_ctime}: Number(st.ctimeNs >= 0n ? st.ctimeNs / 1000000000n : (st.ctimeNs - 999999999n) / 1000000000n),",
            f"            {fs_is_file}: st.isFile(),",
            f"            {fs_is_dir}: st.isDirectory(),",
            f"            {fs_is_symlink}: st.isSymbolicLink(),",
            "        };",
            "    } catch {",
            "        return null;",
            "    }",
            "}",
            "",
        ])

    if gen.uses_realpath or gen.uses_path_within:
        terminal_blocks.extend([
            "function _meme_realpath(filePath: string): string | null {",
            "    const p = filePath.trim();",
            '    if (!p || p.includes("\\0")) return null;',
            "    try {",
            "        return _fs.realpathSync(p);",
            "    } catch {",
            "        return null;",
            "    }",
            "}",
            "",
        ])

    if gen.uses_path_within:
        terminal_blocks.extend([
            "function _meme_path_within(filePath: string, root: string): boolean {",
            "    const rp = _meme_realpath(filePath);",
            "    const rr = _meme_realpath(root);",
            "    if (rp === null || rr === null) return false;",
            "    if (rp === rr) return true;",
            '    if (rr === "/") return rp.startsWith("/");',
            '    return rp.startsWith(rr + "/");',
            "}",
            "",
        ])

    if gen.uses_monotonic_ms:
        terminal_blocks.extend([
            "function _meme_monotonic_ms(): number {",
            "    return Number(process.hrtime.bigint() / 1000000n);",
            "}",
            "",
        ])

    if gen.uses_read_key:
        csi_entries = ", ".join(f'"{seq}": "{name}"' for seq, name in CSI_KEY_TABLE)
        ss3_entries = ", ".join(f'{ord(ch)}: "{name}"' for ch, name in SS3_KEY_TABLE)
        worker_src = "\n".join([
            'const { workerData, parentPort } = require("node:worker_threads");',
            "const ctrl = new Int32Array(workerData);",
            "const SLOT_STATE = 0, SLOT_BYTE = 1, SLOT_INIT = 2;",
            "const S_IDLE = 0, S_REQ = 1, S_READY = 2, S_DONE = 3, S_POLL = 4, S_EMPTY = 5;",
            "let stream = null;",
            "let pumpFn = null;",
            "let finishing = false;",
            "function finish() {",
            "    if (finishing) return;",
            "    finishing = true;",
            "    if (stream !== null) {",
            "        try { stream.pause(); stream.destroy(); } catch {}",
            "    }",
            "    Atomics.store(ctrl, SLOT_STATE, S_DONE);",
            "    Atomics.notify(ctrl, SLOT_STATE, 1);",
            "    if (Atomics.load(ctrl, SLOT_INIT) === 0) {",
            "        Atomics.store(ctrl, SLOT_INIT, 2);",
            "        Atomics.notify(ctrl, SLOT_INIT, 1);",
            "    }",
            "    if (parentPort) { try { parentPort.close(); } catch {} }",
            "}",
            'process.on("uncaughtException", finish);',
            'process.on("unhandledRejection", finish);',
            "try {",
            "    if (parentPort) {",
            '        parentPort.on("message", () => {',
            "            const cur = Atomics.load(ctrl, SLOT_STATE);",
            "            if (cur === S_DONE) { finish(); return; }",
            "            if (stream !== null && cur === S_IDLE) { stream.pause(); }",
            "            if (pumpFn !== null) pumpFn();",
            "        });",
            "    }",
            '    const fs = require("node:fs");',
            '    const tty = require("node:tty");',
            '    const net = require("node:net");',
            "    let isRegularFile = false;",
            "    try {",
            "        if (tty.isatty(0)) {",
            "            stream = new tty.ReadStream(0);",
            "        } else {",
            "            const st = fs.fstatSync(0);",
            "            if (st.isFIFO() || st.isSocket()) {",
            "                stream = new net.Socket({ fd: 0, readable: true, writable: false });",
            "            } else if (st.isFile()) {",
            "                isRegularFile = true;",
            "            }",
            "        }",
            "    } catch {",
            "        stream = null;",
            "    }",
            "    function readByteOnce(buf) {",
            "        while (true) {",
            "            try {",
            "                return fs.readSync(0, buf, 0, 1, null);",
            "            } catch (err) {",
            "                const code = err && err.code;",
            '                if (code === "EINTR") continue;',
            '                if (code === "EAGAIN" || code === "EWOULDBLOCK") return -2;',
            "                return 0;",
            "            }",
            "        }",
            "    }",
            "    if (stream !== null) {",
            "        const queue = [];",
            "        const pollBuf = Buffer.allocUnsafe(1);",
            "        let qHead = 0;",
            "        let ended = false;",
            "        let waiting = false;",
            "        stream.pause();",
            "        function pump() {",
            "            while (true) {",
            "                const s = Atomics.load(ctrl, SLOT_STATE);",
            "                if (s === S_DONE) { finish(); return; }",
            "                if (s !== S_REQ && s !== S_POLL) {",
            "                    stream.pause();",
            "                    if (waiting) return;",
            "                    waiting = true;",
            "                    const r = Atomics.waitAsync(ctrl, SLOT_STATE, s);",
            "                    if (r.async) {",
            "                        r.value.then(() => { waiting = false; pump(); });",
            "                    } else {",
            "                        setImmediate(() => { waiting = false; pump(); });",
            "                    }",
            "                    return;",
            "                }",
            "                if (qHead < queue.length) {",
            "                    const b = queue[qHead];",
            "                    Atomics.store(ctrl, SLOT_BYTE, b);",
            "                    if (Atomics.compareExchange(ctrl, SLOT_STATE, s, S_READY) === s) {",
            "                        qHead++;",
            "                        if (qHead === queue.length) { queue.length = 0; qHead = 0; }",
            "                        Atomics.notify(ctrl, SLOT_STATE, 1);",
            "                    }",
            "                    continue;",
            "                }",
            "                if (ended) { finish(); return; }",
            "                if (s === S_POLL) {",
            "                    stream.pause();",
            "                    const got = readByteOnce(pollBuf);",
            "                    if (got === 1) {",
            "                        Atomics.store(ctrl, SLOT_BYTE, pollBuf[0]);",
            "                        if (Atomics.compareExchange(ctrl, SLOT_STATE, S_POLL, S_READY) === S_POLL) {",
            "                            Atomics.notify(ctrl, SLOT_STATE, 1);",
            "                        }",
            "                        continue;",
            "                    }",
            "                    if (got === 0) { finish(); return; }",
            "                    if (Atomics.compareExchange(ctrl, SLOT_STATE, S_POLL, S_EMPTY) === S_POLL) {",
            "                        Atomics.notify(ctrl, SLOT_STATE, 1);",
            "                    }",
            "                    continue;",
            "                }",
            "                stream.resume();",
            "                return;",
            "            }",
            "        }",
            '        stream.on("data", (chunk) => {',
            "            for (let i = 0; i < chunk.length; i++) queue.push(chunk[i]);",
            "            stream.pause();",
            "            pump();",
            "        });",
            '        stream.on("end", () => { ended = true; pump(); });',
            '        stream.on("error", () => { ended = true; pump(); });',
            "        pumpFn = pump;",
            "        Atomics.store(ctrl, SLOT_INIT, 1);",
            "        Atomics.notify(ctrl, SLOT_INIT, 1);",
            "        pump();",
            "    } else {",
            "        const buf = Buffer.allocUnsafe(1);",
            "        let waiting = false;",
            "        function waitSyncReq() {",
            "            while (true) {",
            "                const s = Atomics.load(ctrl, SLOT_STATE);",
            "                if (s === S_DONE) { finish(); return; }",
            "                if (s !== S_REQ && s !== S_POLL) {",
            "                    if (waiting) return;",
            "                    waiting = true;",
            "                    const r = Atomics.waitAsync(ctrl, SLOT_STATE, s);",
            "                    if (r.async) {",
            "                        r.value.then(() => { waiting = false; waitSyncReq(); });",
            "                    } else {",
            "                        setImmediate(() => { waiting = false; waitSyncReq(); });",
            "                    }",
            "                    return;",
            "                }",
            "                if (s === S_POLL && !isRegularFile) {",
            "                    if (Atomics.compareExchange(ctrl, SLOT_STATE, S_POLL, S_EMPTY) === S_POLL) {",
            "                        Atomics.notify(ctrl, SLOT_STATE, 1);",
            "                    }",
            "                    continue;",
            "                }",
            "                const n = readByteOnce(buf);",
            "                if (n === -2) {",
            "                    if (s === S_POLL) {",
            "                        if (Atomics.compareExchange(ctrl, SLOT_STATE, S_POLL, S_EMPTY) === S_POLL) {",
            "                            Atomics.notify(ctrl, SLOT_STATE, 1);",
            "                        }",
            "                        continue;",
            "                    }",
            "                    setTimeout(waitSyncReq, 1);",
            "                    return;",
            "                }",
            "                if (n === 0) { finish(); return; }",
            "                Atomics.store(ctrl, SLOT_BYTE, buf[0]);",
            "                Atomics.compareExchange(ctrl, SLOT_STATE, s, S_READY);",
            "                Atomics.notify(ctrl, SLOT_STATE, 1);",
            "            }",
            "        }",
            "        pumpFn = waitSyncReq;",
            "        Atomics.store(ctrl, SLOT_INIT, 1);",
            "        Atomics.notify(ctrl, SLOT_INIT, 1);",
            "        waitSyncReq();",
            "    }",
            "} catch {",
            "    finish();",
            "}",
        ])
        terminal_blocks.extend([
            'const _workerThreads = require("node:worker_threads");',
            "interface _MemeWorker {",
            "    unref(): void;",
            "    postMessage(value: any): void;",
            "    on(event: string, listener: (...args: any[]) => void): any;",
            "}",
            "const _MEME_SLOT_STATE = 0, _MEME_SLOT_BYTE = 1, _MEME_SLOT_INIT = 2;",
            "const _MEME_S_IDLE = 0, _MEME_S_REQ = 1, _MEME_S_READY = 2, _MEME_S_DONE = 3, _MEME_S_POLL = 4, _MEME_S_EMPTY = 5;",
            f"const _meme_csi_keys: Record<string, string> = {{ {csi_entries} }};",
            f"const _meme_ss3_keys: Record<number, string> = {{ {ss3_entries} }};",
            "const _meme_key_sab = new SharedArrayBuffer(12);",
            "const _meme_key_ctrl = new Int32Array(_meme_key_sab);",
            "let _meme_key_worker: _MemeWorker | null = null;",
            "let _meme_key_worker_done = false;",
            f"const _meme_key_worker_src = {json.dumps(worker_src)};",
            "",
            "function _meme_mark_worker_done(): void {",
            "    _meme_key_worker_done = true;",
            "    if (Atomics.load(_meme_key_ctrl, _MEME_SLOT_INIT) === 0) {",
            "        Atomics.store(_meme_key_ctrl, _MEME_SLOT_INIT, 2);",
            "        Atomics.notify(_meme_key_ctrl, _MEME_SLOT_INIT, 1);",
            "    }",
            "    if (Atomics.load(_meme_key_ctrl, _MEME_SLOT_STATE) !== _MEME_S_READY) {",
            "        Atomics.store(_meme_key_ctrl, _MEME_SLOT_STATE, _MEME_S_DONE);",
            "        Atomics.notify(_meme_key_ctrl, _MEME_SLOT_STATE, 1);",
            "    }",
            "}",
            "",
            "function _meme_take_key_byte(): number {",
            "    const b = Atomics.load(_meme_key_ctrl, _MEME_SLOT_BYTE);",
            "    Atomics.store(_meme_key_ctrl, _MEME_SLOT_STATE, _meme_key_worker_done ? _MEME_S_DONE : _MEME_S_IDLE);",
            "    if (!_meme_key_worker_done) Atomics.notify(_meme_key_ctrl, _MEME_SLOT_STATE, 1);",
            "    return b;",
            "}",
            "",
            "function _meme_ensure_key_worker(): void {",
            "    if (_meme_key_worker !== null) return;",
            "    try {",
            "        const w: _MemeWorker = new _workerThreads.Worker(_meme_key_worker_src, { eval: true, workerData: _meme_key_sab });",
            '        w.on("error", _meme_mark_worker_done);',
            '        w.on("exit", _meme_mark_worker_done);',
            "        w.unref();",
            "        _meme_key_worker = w;",
            "        if (Atomics.load(_meme_key_ctrl, _MEME_SLOT_INIT) === 0) {",
            "            Atomics.wait(_meme_key_ctrl, _MEME_SLOT_INIT, 0, 5000);",
            "        }",
            "    } catch {",
            "        _meme_mark_worker_done();",
            "    }",
            "}",
            "",
            "function _meme_read_byte(timeoutMs: number | null): number | null {",
            "    _meme_ensure_key_worker();",
            "    let hasTo = timeoutMs !== null;",
            "    let zeroTo = false;",
            "    let deadlineNs = 0n;",
            "    if (hasTo) {",
            "        const ms = (timeoutMs as number) < 0 ? 0 : (timeoutMs as number);",
            "        if (!Number.isFinite(ms) || ms > 9007199254740) {",
            "            hasTo = false;",
            "        } else {",
            "            const truncMs = Math.trunc(ms);",
            "            if (truncMs === 0) {",
            "                zeroTo = true;",
            "            } else {",
            "                deadlineNs = process.hrtime.bigint() + BigInt(truncMs) * 1000000n;",
            "            }",
            "        }",
            "    }",
            "    let state = Atomics.load(_meme_key_ctrl, _MEME_SLOT_STATE);",
            "    if (state === _MEME_S_DONE) return null;",
            "    if (state === _MEME_S_READY) return _meme_take_key_byte();",
            "    if (state === _MEME_S_EMPTY) {",
            "        Atomics.store(_meme_key_ctrl, _MEME_SLOT_STATE, _meme_key_worker_done ? _MEME_S_DONE : _MEME_S_IDLE);",
            "        state = Atomics.load(_meme_key_ctrl, _MEME_SLOT_STATE);",
            "    }",
            "    if (state === _MEME_S_DONE) return null;",
            "    if (zeroTo) {",
            "        Atomics.store(_meme_key_ctrl, _MEME_SLOT_STATE, _MEME_S_POLL);",
            "        Atomics.notify(_meme_key_ctrl, _MEME_SLOT_STATE, 1);",
            "        if (_meme_key_worker !== null) {",
            "            try { _meme_key_worker.postMessage(0); } catch {}",
            "        }",
            "        for (let tries = 0; tries < 20; tries++) {",
            "            state = Atomics.load(_meme_key_ctrl, _MEME_SLOT_STATE);",
            "            if (state === _MEME_S_READY) return _meme_take_key_byte();",
            "            if (state === _MEME_S_DONE) return null;",
            "            if (state === _MEME_S_EMPTY) {",
            "                Atomics.store(_meme_key_ctrl, _MEME_SLOT_STATE, _meme_key_worker_done ? _MEME_S_DONE : _MEME_S_IDLE);",
            "                if (!_meme_key_worker_done) Atomics.notify(_meme_key_ctrl, _MEME_SLOT_STATE, 1);",
            "                return null;",
            "            }",
            "            Atomics.wait(_meme_key_ctrl, _MEME_SLOT_STATE, state, 50);",
            "        }",
            "        Atomics.compareExchange(_meme_key_ctrl, _MEME_SLOT_STATE, _MEME_S_POLL, _MEME_S_IDLE);",
            "        return null;",
            "    }",
            "    if (state === _MEME_S_IDLE) {",
            "        Atomics.store(_meme_key_ctrl, _MEME_SLOT_STATE, _MEME_S_REQ);",
            "        Atomics.notify(_meme_key_ctrl, _MEME_SLOT_STATE, 1);",
            "    }",
            "    while (true) {",
            "        state = Atomics.load(_meme_key_ctrl, _MEME_SLOT_STATE);",
            "        if (state === _MEME_S_READY) return _meme_take_key_byte();",
            "        if (state === _MEME_S_DONE) return null;",
            "        if (hasTo) {",
            "            const remNs = deadlineNs - process.hrtime.bigint();",
            "            if (remNs <= 0n) {",
            "                const prev = Atomics.compareExchange(_meme_key_ctrl, _MEME_SLOT_STATE, _MEME_S_REQ, _MEME_S_IDLE);",
            "                if (prev === _MEME_S_READY) return _meme_take_key_byte();",
            "                if (prev === _MEME_S_REQ) {",
            "                    Atomics.notify(_meme_key_ctrl, _MEME_SLOT_STATE, 1);",
            "                    if (_meme_key_worker !== null) {",
            "                        try { _meme_key_worker.postMessage(0); } catch {}",
            "                    }",
            "                }",
            "                return null;",
            "            }",
            "            const remMs = Number((remNs + 999999n) / 1000000n);",
            "            const waitMs = remMs > 2147483647 ? 2147483647 : remMs;",
            "            Atomics.wait(_meme_key_ctrl, _MEME_SLOT_STATE, _MEME_S_REQ, waitMs);",
            "        } else {",
            "            Atomics.wait(_meme_key_ctrl, _MEME_SLOT_STATE, _MEME_S_REQ);",
            "        }",
            "    }",
            "}",
            "",
            "function _meme_read_key(timeoutMs: number | null): string | null {",
            "    const b0 = _meme_read_byte(timeoutMs);",
            "    if (b0 === null) return null;",
            '    if (b0 === 0x0D || b0 === 0x0A) return "enter";',
            '    if (b0 === 0x09) return "tab";',
            '    if (b0 === 0x7F || b0 === 0x08) return "backspace";',
            '    if (b0 === 0x00) return "ctrl+space";',
            '    if (b0 >= 0x01 && b0 <= 0x1A) return "ctrl+" + String.fromCharCode(b0 + 0x60);',
            "    if (b0 === 0x1B) {",
            f"        const b1 = _meme_read_byte({READ_KEY_ESC_TIMEOUT_MS});",
            '        if (b1 === null) return "escape";',
            "        if (b1 === 0x5B) {",
            "            const seq: number[] = [0x5B];",
            f"            while (seq.length < {READ_KEY_CSI_MAX_LEN}) {{",
            f"                const nb = _meme_read_byte({READ_KEY_ESC_TIMEOUT_MS});",
            "                if (nb === null) break;",
            "                seq.push(nb);",
            "                if (nb >= 0x40 && nb <= 0x7E) break;",
            "            }",
            '            if (seq.length === 1) return "alt+[";',
            "            const key = String.fromCharCode(...seq);",
            '            return Object.prototype.hasOwnProperty.call(_meme_csi_keys, key) ? _meme_csi_keys[key] : "unknown";',
            "        }",
            "        if (b1 === 0x4F) {",
            f"            const b2 = _meme_read_byte({READ_KEY_ESC_TIMEOUT_MS});",
            '            if (b2 === null) return "alt+O";',
            '            return Object.prototype.hasOwnProperty.call(_meme_ss3_keys, b2) ? _meme_ss3_keys[b2] : "unknown";',
            "        }",
            '        if (b1 >= 0x20 && b1 <= 0x7E) return "alt+" + String.fromCharCode(b1);',
            '        return "unknown";',
            "    }",
            "    if (b0 >= 0x20 && b0 <= 0x7E) return String.fromCharCode(b0);",
            "    if (b0 >= 0xC2 && b0 <= 0xF4) {",
            "        const need = b0 <= 0xDF ? 2 : (b0 <= 0xEF ? 3 : 4);",
            "        const u: number[] = [b0];",
            "        for (let i = 1; i < need; i++) {",
            f"            const nb = _meme_read_byte({READ_KEY_ESC_TIMEOUT_MS});",
            '            if (nb === null || (nb & 0xC0) !== 0x80) return "unknown";',
            "            u.push(nb);",
            "        }",
            "        let cp = 0;",
            "        if (need === 2) {",
            "            cp = ((u[0] & 0x1F) << 6) | (u[1] & 0x3F);",
            '            if (cp < 0x80 || cp > 0x7FF) return "unknown";',
            "        } else if (need === 3) {",
            "            cp = ((u[0] & 0x0F) << 12) | ((u[1] & 0x3F) << 6) | (u[2] & 0x3F);",
            '            if (cp < 0x800 || cp > 0xFFFF || (cp >= 0xD800 && cp <= 0xDFFF)) return "unknown";',
            "        } else {",
            "            cp = ((u[0] & 0x07) << 18) | ((u[1] & 0x3F) << 12) | ((u[2] & 0x3F) << 6) | (u[3] & 0x3F);",
            '            if (cp < 0x10000 || cp > 0x10FFFF) return "unknown";',
            "        }",
            "        return String.fromCodePoint(cp);",
            "    }",
            '    return "unknown";',
            "}",
            "",
            "function _meme_finish_if_key_worker(): void {",
            "    if (_meme_key_worker !== null && !_meme_key_worker_done) {",
            "        Atomics.store(_meme_key_ctrl, _MEME_SLOT_STATE, _MEME_S_DONE);",
            "        Atomics.notify(_meme_key_ctrl, _MEME_SLOT_STATE, 1);",
            "        try { _meme_key_worker.postMessage(0); } catch {}",
            '        const code = typeof process.exitCode === "number" ? process.exitCode : 0;',
            "        if ((process.stdout.writableLength ?? 0) > 0) {",
            '            process.stdout.write("", () => { process.exit(code); });',
            "        } else {",
            "            process.exit(code);",
            "        }",
            "    }",
            "}",
            "",
        ])

    if gen.uses_sleep_ms:
        terminal_blocks.extend([
            "function _meme_sleep_ms(ms: number): void {",
            "    if (!(Number.isFinite(ms) && ms > 0)) return;",
            "    let rem = ms > 9007199254740 ? 9007199254740 : Math.trunc(ms);",
            "    const maxChunk = 2147483647;",
            "    while (rem > 0) {",
            "        const step = rem > maxChunk ? maxChunk : rem;",
            "        Atomics.wait(_meme_sleep_buf, 0, 0, step);",
            "        const prev = rem;",
            "        rem -= step;",
            "        if (rem >= prev) break;",
            "    }",
            "}",
            "",
        ])

    if gen.uses_math_helpers:
        terminal_blocks.extend([
            "function _meme_check_i64(r: number, name: string): number {",
            "    if (!Number.isFinite(r) || r < -9223372036854775808.0 || r >= 9223372036854775808.0) {",
            "        console.log(`Error: ${name} requires finite value in Int range`);",
            "        process.exit(1);",
            "    }",
            "    const t = Math.trunc(r);",
            "    return t === 0 ? 0 : t;",
            "}",
            "function _meme_int_of(x: number): number { return _meme_check_i64(x, \"int of\"); }",
            "function _meme_floor(x: number): number { return _meme_check_i64(Math.floor(x), \"floor\"); }",
            "function _meme_ceil(x: number): number { return _meme_check_i64(Math.ceil(x), \"ceil\"); }",
            "function _meme_round(x: number): number {",
            "    if (!Number.isFinite(x)) {",
            "        console.log(\"Error: round requires finite value in Int range\");",
            "        process.exit(1);",
            "    }",
            "    const ax = Math.abs(x);",
            "    const f = Math.floor(ax);",
            "    const r = (ax - f) >= 0.5 ? f + 1.0 : f;",
            "    return _meme_check_i64(x < 0.0 ? -r : r, \"round\");",
            "}",
            "function _meme_abs_int(x: number): number {",
            "    if (x === -9223372036854775808) {",
            "        console.log(\"Error: integer overflow in abs\");",
            "        process.exit(1);",
            "    }",
            "    const r = Math.abs(x);",
            "    return r === 0 ? 0 : r;",
            "}",
            "function _meme_clamp(x: number, lo: number, hi: number): number {",
            "    if (Number.isNaN(lo) || Number.isNaN(hi) || lo > hi) {",
            "        console.log(\"Error: clamp requires low <= high\");",
            "        process.exit(1);",
            "    }",
            "    if (x < lo) return lo;",
            "    if (x > hi) return hi;",
            "    return x;",
            "}",
            "function _meme_sqrt(x: number): number {",
            "    if (Number.isNaN(x) || x < 0.0) {",
            "        console.log(\"Error: sqrt requires non-negative value\");",
            "        process.exit(1);",
            "    }",
            "    return Math.sqrt(x);",
            "}",
            "function _meme_log(x: number): number {",
            "    if (Number.isNaN(x) || x <= 0.0) {",
            "        console.log(\"Error: log requires positive value\");",
            "        process.exit(1);",
            "    }",
            "    return Math.log(x);",
            "}",
            "function _meme_pow(a: number, b: number): number {",
            "    if (Number.isNaN(a) || Number.isNaN(b) || (a === 0.0 && b < 0.0) || (a < 0.0 && (!Number.isFinite(b) || Math.floor(b) !== b))) {",
            "        console.log(\"Error: pow domain or range error\");",
            "        process.exit(1);",
            "    }",
            "    const r = Math.pow(a, b);",
            "    if (!Number.isFinite(r)) {",
            "        console.log(\"Error: pow domain or range error\");",
            "        process.exit(1);",
            "    }",
            "    return r;",
            "}",
            "function _meme_exp(x: number): number {",
            "    if (Number.isNaN(x)) {",
            "        console.log(\"Error: exp overflow or domain error\");",
            "        process.exit(1);",
            "    }",
            "    const r = Math.exp(x);",
            "    if (!Number.isFinite(r)) {",
            "        console.log(\"Error: exp overflow or domain error\");",
            "        process.exit(1);",
            "    }",
            "    return r;",
            "}",
            "function _meme_hypot(a: number, b: number): number {",
            "    const r = Math.hypot(a, b);",
            "    if (!Number.isFinite(r)) {",
            "        console.log(\"Error: hypot overflow\");",
            "        process.exit(1);",
            "    }",
            "    return r;",
            "}",
            "",
        ])

    opt_s3_blocks: list[str] = []
    if gen.uses_csprng:
        opt_s3_blocks.extend([
            "function _meme_secure_random_hex(nBytes: number): string {",
            "    if (nBytes < 0 || nBytes > 1048576 || !Number.isFinite(nBytes)) {",
            "        process.stderr.write(\"Error: secure random byte count out of range (0..1048576)\\n\");",
            "        process.exit(1);",
            "    }",
            "    const n = Math.trunc(nBytes);",
            "    if (n === 0) return \"\";",
            "    return _crypto.randomBytes(n).toString(\"hex\");",
            "}",
            "function _meme_csprng_u64(): bigint {",
            "    const b = _crypto.randomBytes(8);",
            "    let v = 0n;",
            "    for (let i = 0; i < 8; i++) v |= BigInt(b[i]) << BigInt(i * 8);",
            "    return v;",
            "}",
            "function _meme_secure_random_int(lo: number, hi: number): number {",
            "    if (hi < lo) {",
            "        process.stderr.write(\"Error: secure random range invalid\\n\");",
            "        process.exit(1);",
            "    }",
            "    if (hi === lo) return lo;",
            "    const loU = BigInt.asUintN(64, BigInt(Math.trunc(lo)));",
            "    const hiU = BigInt.asUintN(64, BigInt(Math.trunc(hi)));",
            "    const diff = (hiU - loU) & _MEME_U64_MASK;",
            "    if (diff === _MEME_U64_MASK) return Number(BigInt.asIntN(64, _meme_csprng_u64()));",
            "    const range = diff + 1n;",
            "    const threshold = (0x10000000000000000n - range) % range;",
            "    for (;;) {",
            "        const r = _meme_csprng_u64();",
            "        if (r >= threshold) return Number(BigInt.asIntN(64, (loU + (r % range)) & _MEME_U64_MASK));",
            "    }",
            "}",
            "function _meme_random_uuid(): string {",
            "    const b = _crypto.randomBytes(16);",
            "    b[6] = (b[6] & 0x0f) | 0x40;",
            "    b[8] = (b[8] & 0x3f) | 0x80;",
            "    const h = b.toString(\"hex\");",
            "    return `${h.slice(0, 8)}-${h.slice(8, 12)}-${h.slice(12, 16)}-${h.slice(16, 20)}-${h.slice(20, 32)}`;",
            "}",
            "",
        ])
    if gen.uses_fbuf:
        opt_s3_blocks.extend([
            "function _meme_fbuf_of_size(n: number): Float64Array {",
            "    const ni = Math.trunc(n);",
            "    if (!Number.isFinite(n) || ni < 0 || ni > 33554432) {",
            "        process.stderr.write(\"Error: float buffer size out of range (0..33554432)\\n\");",
            "        process.exit(1);",
            "    }",
            "    return new Float64Array(ni);",
            "}",
            "function _meme_fbuf_get(fb: Float64Array, idx: number): number {",
            "    const i = Math.trunc(idx);",
            "    if (!Number.isFinite(idx) || i < 0 || i >= fb.length) {",
            "        process.stderr.write(\"Error: float buffer index out of range\\n\");",
            "        process.exit(1);",
            "    }",
            "    return fb[i];",
            "}",
            "function _meme_fbuf_set(fb: Float64Array, idx: number, val: number): void {",
            "    const i = Math.trunc(idx);",
            "    if (!Number.isFinite(idx) || i < 0 || i >= fb.length) {",
            "        process.stderr.write(\"Error: float buffer index out of range\\n\");",
            "        process.exit(1);",
            "    }",
            "    fb[i] = val;",
            "}",
            "function _meme_fbuf_slice(fb: Float64Array, start: number, end: number): Float64Array {",
            "    const n = fb.length;",
            "    const s = Math.max(0, Math.min(n, Math.trunc(start)));",
            "    const e = Math.max(0, Math.min(n, Math.trunc(end)));",
            "    if (e <= s) return new Float64Array(0);",
            "    return new Float64Array(fb.subarray(s, e));",
            "}",
            "function _meme_fbuf_fill(fb: Float64Array, val: number): void {",
            "    fb.fill(val);",
            "}",
            "function _meme_fbuf_dot(a: Float64Array, b: Float64Array): number {",
            "    if (a.length !== b.length) {",
            "        process.stderr.write(\"Error: float buffer length mismatch\\n\");",
            "        process.exit(1);",
            "    }",
            "    let acc = 0.0;",
            "    for (let i = 0; i < a.length; i++) acc += a[i] * b[i];",
            "    return acc;",
            "}",
            "function _meme_fbuf_sum(fb: Float64Array): number {",
            "    let acc = 0.0;",
            "    for (let i = 0; i < fb.length; i++) acc += fb[i];",
            "    return acc;",
            "}",
            "",
        ])
    if gen.uses_fbuf and gen.uses_bytes:
        opt_s3_blocks.extend([
            "function _meme_bytes_from_fbuf(fb: Float64Array): Uint8Array {",
            "    const out = new Uint8Array(fb.length * 8);",
            "    const dv = new DataView(out.buffer, out.byteOffset, out.byteLength);",
            "    for (let i = 0; i < fb.length; i++) dv.setFloat64(i * 8, fb[i], true);",
            "    return out;",
            "}",
            "function _meme_fbuf_from_bytes(b: Uint8Array): Float64Array | null {",
            "    if (b.length % 8 !== 0) return null;",
            "    const n = b.length / 8;",
            "    const out = new Float64Array(n);",
            "    const dv = new DataView(b.buffer, b.byteOffset, b.byteLength);",
            "    for (let i = 0; i < n; i++) out[i] = dv.getFloat64(i * 8, true);",
            "    return out;",
            "}",
            "",
        ])
    if gen.uses_bytes:
        opt_s3_blocks.extend([
            "function _meme_sha256_bytes(b: Uint8Array): string {",
            "    return _crypto.createHash(\"sha256\").update(b).digest(\"hex\");",
            "}",
            "function _meme_bytes_of_size(n: number): Uint8Array {",
            "    const ni = Math.trunc(n);",
            "    if (!Number.isFinite(n) || ni < 0 || ni > 268435456) {",
            "        process.stderr.write(\"Error: bytes size out of range (0..268435456)\\n\");",
            "        process.exit(1);",
            "    }",
            "    return new Uint8Array(ni);",
            "}",
            "function _meme_bytes_from_list(xs: number[]): Uint8Array {",
            "    const out = new Uint8Array(xs.length);",
            "    for (let i = 0; i < xs.length; i++) {",
            "        const v = Math.trunc(xs[i]);",
            "        if (v < 0 || v > 255) {",
            "            process.stderr.write(\"Error: byte value out of range (0..255)\\n\");",
            "            process.exit(1);",
            "        }",
            "        out[i] = v;",
            "    }",
            "    return out;",
            "}",
            "function _meme_bytes_get(b: Uint8Array, idx: number): number {",
            "    const i = Math.trunc(idx);",
            "    if (i < 0 || i >= b.length) {",
            "        process.stderr.write(\"Error: bytes index out of range\\n\");",
            "        process.exit(1);",
            "    }",
            "    return b[i];",
            "}",
            "function _meme_bytes_set(b: Uint8Array, idx: number, val: number): void {",
            "    const i = Math.trunc(idx);",
            "    if (i < 0 || i >= b.length) {",
            "        process.stderr.write(\"Error: bytes index out of range\\n\");",
            "        process.exit(1);",
            "    }",
            "    const v = Math.trunc(val);",
            "    if (v < 0 || v > 255) {",
            "        process.stderr.write(\"Error: byte value out of range (0..255)\\n\");",
            "        process.exit(1);",
            "    }",
            "    b[i] = v;",
            "}",
            "function _meme_bytes_slice(b: Uint8Array, start: number, end: number): Uint8Array {",
            "    const n = b.length;",
            "    const s = Math.max(0, Math.min(n, Math.trunc(start)));",
            "    const e = Math.max(0, Math.min(n, Math.trunc(end)));",
            "    if (e <= s) return new Uint8Array(0);",
            "    return new Uint8Array(b.subarray(s, e));",
            "}",
            "function _meme_string_from_bytes(b: Uint8Array): string | null {",
            "    if (b.includes(0)) return null;",
            "    try {",
            "        return new TextDecoder(\"utf-8\", { fatal: true, ignoreBOM: true }).decode(b);",
            "    } catch {",
            "        return null;",
            "    }",
            "}",
            "",
        ])
    if gen.uses_base64:
        opt_s3_blocks.extend([
            "function _meme_base64_decode(s: string): Uint8Array | null {",
            "    if (s === \"\") return new Uint8Array(0);",
            "    if (s.length % 4 !== 0) return null;",
            "    if (!/^(?:[A-Za-z0-9+/]{4})*(?:[A-Za-z0-9+/]{2}==|[A-Za-z0-9+/]{3}=)?$/.test(s)) return null;",
            "    const buf = Buffer.from(s, \"base64\");",
            "    if (buf.toString(\"base64\") !== s) return null;",
            "    return new Uint8Array(buf);",
            "}",
            "",
        ])
    if gen.uses_sha256_file or gen.uses_file_bytes:
        opt_s3_blocks.extend([
            "function _meme_open_readonly_nofollow(path: string): number | null {",
            "    const p = path.trim();",
            "    if (!p || p.endsWith(\"/\") || p.includes(\"\\0\") || _meme_has_symlink_ancestor(p)) return null;",
            "    try {",
            "        const flags = _fs.constants.O_RDONLY | (_fs.constants.O_NOFOLLOW || 0) | (_fs.constants.O_NONBLOCK || 0);",
            "        const fd = _fs.openSync(p, flags);",
            "        const st = _fs.fstatSync(fd);",
            "        if (!st.isFile()) { _fs.closeSync(fd); return null; }",
            "        return fd;",
            "    } catch {",
            "        return null;",
            "    }",
            "}",
            "",
        ])
    if gen.uses_sha256_file:
        opt_s3_blocks.extend([
            "function _meme_sha256_file(path: string): string | null {",
            "    const fd = _meme_open_readonly_nofollow(path);",
            "    if (fd === null) return null;",
            "    try {",
            "        const h = _crypto.createHash(\"sha256\");",
            "        const buf = Buffer.allocUnsafe(65536);",
            "        for (;;) {",
            "            const n = _fs.readSync(fd, buf, 0, 65536, null);",
            "            if (n === 0) break;",
            "            h.update(buf.subarray(0, n));",
            "        }",
            "        return h.digest(\"hex\");",
            "    } catch {",
            "        return null;",
            "    } finally {",
            "        try { _fs.closeSync(fd); } catch {}",
            "    }",
            "}",
            "",
        ])
    if gen.uses_file_bytes:
        opt_s3_blocks.extend([
            "function _meme_read_file_bytes(path: string): Uint8Array | null {",
            "    const fd = _meme_open_readonly_nofollow(path);",
            "    if (fd === null) return null;",
            "    try {",
            "        const st = _fs.fstatSync(fd);",
            "        if (st.size < 0 || st.size > 268435456) return null;",
            "        const chunks: Buffer[] = [];",
            "        let total = 0;",
            "        const tmp = Buffer.allocUnsafe(65536);",
            "        for (;;) {",
            "            let n: number;",
            "            try {",
            "                n = _fs.readSync(fd, tmp, 0, tmp.length, null);",
            "            } catch (e: any) {",
            "                if (e?.code === \"EINTR\" || e?.code === \"EAGAIN\") continue;",
            "                throw e;",
            "            }",
            "            if (n === 0) break;",
            "            total += n;",
            "            if (total > 268435456) return null;",
            "            chunks.push(Buffer.from(tmp.subarray(0, n)));",
            "        }",
            "        if (total === 0) return new Uint8Array(0);",
            "        return new Uint8Array(Buffer.concat(chunks, total));",
            "    } catch {",
            "        return null;",
            "    } finally {",
            "        try { _fs.closeSync(fd); } catch {}",
            "    }",
            "}",
            "function _meme_read_file_bytes_chunk(count: number, path: string, offset: number): Uint8Array | null {",
            "    const cnt = Math.trunc(count);",
            "    const off = Math.trunc(offset);",
            "    if (cnt < 0 || cnt > 268435456 || off < 0) return null;",
            "    const fd = _meme_open_readonly_nofollow(path);",
            "    if (fd === null) return null;",
            "    try {",
            "        const st = _fs.fstatSync(fd);",
            "        if (cnt === 0 || off >= st.size) return new Uint8Array(0);",
            "        const want = Math.min(cnt, st.size - off);",
            "        const out = Buffer.allocUnsafe(want);",
            "        let got = 0;",
            "        while (got < want) {",
            "            const n = _fs.readSync(fd, out, got, Math.min(65536, want - got), off + got);",
            "            if (n === 0) break;",
            "            got += n;",
            "        }",
            "        return new Uint8Array(out.subarray(0, got));",
            "    } catch {",
            "        return null;",
            "    } finally {",
            "        try { _fs.closeSync(fd); } catch {}",
            "    }",
            "}",
            "function _meme_write_file_bytes(path: string, data: Uint8Array): void {",
            "    const p = path.trim();",
            "    if (!p || p.endsWith(\"/\") || p.includes(\"\\0\") || _meme_has_symlink_ancestor(p)) {",
            "        console.log(`Error writing file: ${path}`);",
            "        process.exit(1);",
            "    }",
            "    try {",
            "        const st = _fs.lstatSync(p);",
            "        if (st.isSymbolicLink() || !st.isFile()) throw new Error(\"invalid target\");",
            "    } catch (e: any) {",
            "        if (e?.code !== \"ENOENT\") { console.log(`Error writing file: ${path}`); process.exit(1); }",
            "    }",
            "    const dir = _path.dirname(p) || \".\";",
            "    const tmp = _path.join(dir, `.meme_tmp_${process.pid}_${Date.now()}_${_crypto.randomBytes(6).toString(\"hex\")}`);",
            "    let fd: number | null = null;",
            "    try {",
            "        fd = _fs.openSync(tmp, _fs.constants.O_WRONLY | _fs.constants.O_CREAT | _fs.constants.O_EXCL, 0o666);",
            "        let off = 0;",
            "        while (off < data.length) {",
            "            const n = _fs.writeSync(fd, data, off, data.length - off);",
            "            if (n <= 0) throw new Error(\"short write\");",
            "            off += n;",
            "        }",
            "        _fs.closeSync(fd);",
            "        fd = null;",
            "        try {",
            "            const st = _fs.lstatSync(p);",
            "            if (st.isSymbolicLink() || !st.isFile()) throw new Error(\"invalid target\");",
            "        } catch (e: any) {",
            "            if (e?.code !== \"ENOENT\") throw e;",
            "        }",
            "        _fs.renameSync(tmp, p);",
            "    } catch {",
            "        if (fd !== null) { try { _fs.closeSync(fd); } catch {} }",
            "        try { _fs.unlinkSync(tmp); } catch {}",
            "        console.log(`Error writing file: ${path}`);",
            "        process.exit(1);",
            "    }",
            "}",
            "",
        ])

    out = preamble + opt_s3_blocks + record_blocks + process_blocks + terminal_blocks + reader_blocks + writer_blocks + fn_blocks + main_lines
    return "\n".join(out)

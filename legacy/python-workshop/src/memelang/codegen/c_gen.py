"""Deterministic C11 (`gcc -std=c11 -O2 <file>.c -o <bin> -lm`) code generator for Memelang ProgramIR.

Emits clean, standard C11 code covering the full Memelang surface:
- Records -> structs (typedef struct) with per-record equality and formatting
- Lists -> growable typed arrays
- Maps -> sorted dynamic array of key-value pairs (maintains sorted-key invariant at all times)
- Optional<T> -> struct { bool present; T value; } with lazy unwrap-or-else
- File I/O -> stdio (fopen/fread/fwrite/fprintf) and stat()
- argv -> program argv (argc includes program name)
- Memory -> malloc/realloc bounds-checked allocation (CLI-lifetime programs)
"""

from __future__ import annotations

import json
import math
import re

from memelang.codegen.base import (
    BaseGen,
    CSI_KEY_TABLE,
    READ_KEY_CSI_MAX_LEN,
    READ_KEY_ESC_TIMEOUT_MS,
    SS3_KEY_TABLE,
    _get_transitive_json_records,
    _map_types_of,
    _set_types_of,
    escape_str,
    used_builtin_records,
    validate_ident,
)
from memelang.ir.canonical import format_expr
from memelang.ir.walk import iter_child_exprs, iter_stmt_bodies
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
    EmptySetExpr,
    SetAddStmt,
    SetContainsExpr,
    SetEnvVarStmt,
    SetLengthExpr,
    SetLiteralExpr,
    SetRemoveStmt,
    MapGetExpr,
    MapHasKeyExpr,
    MapLiteralExpr,
    MapSetStmt,
    MemeType,
    MoveFileStmt,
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
    RecordDefStmt,
    RecordFieldExpr,
    RecordLiteralExpr,
    RecordSetFieldStmt,
    RenameFileStmt,
    ReturnStmt,
    RunCommandExpr,
    RunInteractiveExpr,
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

_C_KEYWORDS = {
    "auto", "break", "case", "char", "const", "continue", "default", "do",
    "double", "else", "enum", "extern", "float", "for", "goto", "if",
    "inline", "int", "long", "register", "restrict", "return", "short",
    "signed", "sizeof", "static", "struct", "switch", "typedef", "union",
    "unsigned", "void", "volatile", "while", "_Alignas", "_Alignof",
    "_Atomic", "_Bool", "_Complex", "_Generic", "_Imaginary", "_Noreturn",
    "_Static_assert", "_Thread_local", "main", "stdin", "stdout", "stderr",
    "exit", "free", "malloc", "realloc", "calloc", "abs", "div", "rand",
    "read", "write", "remove", "rename", "open", "close", "stat", "time",
    "index", "link", "unlink", "signal", "printf", "puts", "strlen", "strcmp",
    "fabs", "copysign", "isnan", "isinf", "isfinite", "signbit", "floor",
    "ceil", "round", "sqrt", "log", "exp", "pow", "hypot", "tanh", "sin",
    "cos", "atan2",
}


def _escape_c_str(val: str) -> str:
    return escape_str(val, "c")


def _c_ident(name: str) -> str:
    cleaned = validate_ident(name)
    if cleaned in _C_KEYWORDS or cleaned.startswith("_meme_"):
        return f"meme_{cleaned}"
    return cleaned


def _mangle_type(meme_type: str) -> str:
    clean = re.sub(r"[^A-Za-z0-9]", "_", meme_type)
    return re.sub(r"_+", "_", clean).strip("_")


def _c_type(meme_type: MemeType | str) -> str:
    if meme_type.startswith("List<") and meme_type.endswith(">"):
        inner = meme_type[5:-1]
        return f"meme_list_{_mangle_type(inner)}"
    if meme_type.startswith("Optional<") and meme_type.endswith(">"):
        inner = meme_type[9:-1]
        return f"meme_opt_{_mangle_type(inner)}"
    map_t = _map_types_of(meme_type)
    if map_t is not None:
        return f"meme_map_{_mangle_type(map_t[0])}_{_mangle_type(map_t[1])}"
    set_t = _set_types_of(meme_type)
    if set_t is not None:
        return f"meme_set_{_mangle_type(set_t)}"
    mapping = {
        "Int": "int64_t",
        "Float": "double",
        "Bool": "bool",
        "String": "const char*",
        "Bytes": "meme_bytes",
        "FloatBuffer": "meme_float_buffer",
        "Void": "void",
    }
    if meme_type in mapping:
        return mapping[meme_type]
    return _c_ident(meme_type)


def _collect_types_from_expr(expr: IRExpr, out: set[str]) -> None:
    if isinstance(expr, ListLiteralExpr):
        out.add(f"List<{expr.element_type}>")
        out.add(expr.element_type)
    elif isinstance(expr, (EmptySetExpr, SetLiteralExpr)):
        out.add(f"Set<{expr.element_type}>")
        out.add(expr.element_type)
    elif isinstance(expr, MapLiteralExpr):
        out.add(f"Map<{expr.key_type}, {expr.value_type}>")
        out.add(expr.key_type)
        out.add(expr.value_type)
    elif isinstance(expr, ReadJsonListExpr):
        out.add(f"List<{expr.element_type}>")
        out.add(expr.element_type)
        if expr.default_val is not None:
            out.add(f"Optional<List<{expr.element_type}>>")
    elif isinstance(expr, (StringSplitExpr, ListFilesExpr)):
        out.add("List<String>")
        out.add("String")
    elif isinstance(expr, RecordLiteralExpr):
        out.add(expr.record_name)
    elif isinstance(expr, ReadJsonRecordExpr):
        out.add(f"Optional<{expr.record_name}>")
        out.add(expr.record_name)
    elif isinstance(expr, ReadJsonRecordsExpr):
        out.add(f"List<{expr.record_name}>")
        out.add(f"Optional<List<{expr.record_name}>>")
        out.add(f"Optional<{expr.record_name}>")
        out.add(expr.record_name)
    elif isinstance(expr, CurrentEpochExpr):
        out.add("Int")
    elif isinstance(expr, RunCommandExpr):
        out.add("ProcessResult")
        out.add("Optional<ProcessResult>")
        out.add("List<String>")
    elif isinstance(expr, RunInteractiveExpr):
        out.add("Optional<Int>")
        out.add("List<String>")
    elif isinstance(expr, CurrentDirExpr):
        out.add("String")
    elif isinstance(expr, TryChangeDirExpr):
        out.add("Bool")
    elif isinstance(expr, (ReadLineOptExpr, ReadInputExpr, EnvVarExpr)):
        out.add("String")
        out.add("Optional<String>")
    elif isinstance(expr, IsTerminalExpr):
        out.add("Bool")
    elif isinstance(expr, TerminalSizeExpr):
        out.add("TerminalSize")
        out.add("Optional<TerminalSize>")
    elif isinstance(expr, FileStatExpr):
        out.add("FileStat")
        out.add("Optional<FileStat>")
    elif isinstance(expr, (RealpathExpr, PathWithinExpr)):
        out.add("String")
        out.add("Optional<String>")
    elif isinstance(expr, (EmptyBytesExpr, BytesOfSizeExpr, BytesFromStringExpr, BytesSliceExpr)):
        out.add("Bytes")
    elif isinstance(expr, BytesFromListExpr):
        out.add("Bytes")
        out.add("List<Int>")
    elif isinstance(expr, (StringFromBytesExpr, Sha256FileExpr)):
        out.add("String")
        out.add("Optional<String>")
    elif isinstance(expr, (ReadFileBytesExpr, ReadFileBytesChunkExpr, Base64DecodeExpr)):
        out.add("Bytes")
        out.add("Optional<Bytes>")
    elif isinstance(expr, (EmptyFloatBufferExpr, FloatBufferOfSizeExpr, FloatBufferSliceExpr)):
        out.add("FloatBuffer")
    elif isinstance(expr, FloatBufferFromListExpr):
        out.add("FloatBuffer")
        out.add("List<Float>")
    elif isinstance(expr, ListFromFloatBufferExpr):
        out.add("FloatBuffer")
        out.add("List<Float>")
    elif isinstance(expr, BytesFromFloatBufferExpr):
        out.add("FloatBuffer")
        out.add("Bytes")
    elif isinstance(expr, FloatBufferFromBytesExpr):
        out.add("Bytes")
        out.add("FloatBuffer")
        out.add("Optional<FloatBuffer>")
    elif isinstance(expr, ReadKeyExpr):
        out.add("String")
        out.add("Optional<String>")
    elif isinstance(expr, ReadFileLinesExpr):
        out.add("List<String>")
        out.add("String")
        out.add("Optional<String>")
        if expr.default_val is not None:
            out.add("Optional<List<String>>")
    elif isinstance(expr, ReadFileStringExpr):
        out.add("String")
        if expr.default_val is not None:
            out.add("Optional<String>")
    for child in iter_child_exprs(expr):
        _collect_types_from_expr(child, out)


def _collect_types_from_stmt(stmt: IRStatement, out: set[str]) -> None:
    if isinstance(stmt, VarDeclStmt):
        out.add(stmt.var_type)
    elif isinstance(stmt, RecordDefStmt):
        out.add(stmt.name)
        for f in stmt.fields:
            out.add(f.field_type)
    elif isinstance(stmt, FuncDefStmt):
        out.add(stmt.return_type)
        for p in stmt.params:
            out.add(p.param_type)
    for expr in iter_child_exprs(stmt):
        _collect_types_from_expr(expr, out)
    for body in iter_stmt_bodies(stmt):
        for s in body:
            _collect_types_from_stmt(s, out)


class _CGen(BaseGen):
    def __init__(self) -> None:
        self.uses_random = False
        self.uses_csprng = False
        self.uses_bytes = False
        self.uses_bytes_from_list = False
        self.uses_fbuf = False
        self.uses_fbuf_from_list = False
        self.uses_list_from_fbuf = False
        self.uses_bytes_from_fbuf = False
        self.uses_fbuf_from_bytes = False
        self.uses_string_from_bytes = False
        self.uses_base64 = False
        self.uses_base64_decode = False
        self.uses_sha256_file = False
        self.uses_read_file_bytes = False
        self.uses_read_file_bytes_chunk = False
        self.uses_write_file_bytes = False
        self.uses_input = False
        self.uses_str_helpers = False
        self.uses_json_io = False
        self.uses_file_io = False
        self.uses_read_file_string_opt = False
        self.uses_read_file_lines_opt = False
        self.uses_json_list_opt = False
        self.json_list_opt_types: set[str] = set()
        self.uses_list_files = False
        self.uses_argv = False
        self.uses_int_div = False
        self.uses_int_mod = False
        self._match_counter = 0
        self._tmp_counter = 0
        self.func_returns: dict[str, MemeType] = {}
        self.func_params: dict[str, list[FuncParam]] = {}
        self.records: dict[str, dict[str, MemeType]] = {}
        self.current_func_return: str | None = None
        self.uses_env = False
        self.uses_env_or = False
        self.uses_json_records = False
        self.uses_json_write = False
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
        self.json_records_read: set[str] = set()
        self.json_record_lists_read: set[str] = set()
        self.json_records_write: set[str] = set()

    def _next_tmp(self) -> int:
        self._tmp_counter += 1
        return self._tmp_counter

    def _maybe_copy_val(self, val: str, t: str) -> str:
        if t == "Bytes":
            return f"_meme_bytes_copy({val})"
        if t == "FloatBuffer":
            return f"_meme_fbuf_copy({val})"
        if t.startswith("List<") and t.endswith(">"):
            el_t = t[5:-1]
            return f"_meme_list_{_mangle_type(el_t)}_copy({val})"
        if t.startswith("Map<") and t.endswith(">"):
            mt = _map_types_of(t)
            if mt:
                return f"_meme_map_{_mangle_type(mt[0])}_{_mangle_type(mt[1])}_copy({val})"
        if t.startswith("Set<") and t.endswith(">"):
            st = _set_types_of(t)
            if st:
                return f"_meme_set_{_mangle_type(st)}_copy({val})"
        if t in self.records:
            return f"{_c_ident(t)}_copy({val})"
        if t.startswith("Optional<") and t.endswith(">"):
            inner = t[9:-1]
            return f"_meme_opt_{_mangle_type(inner)}_copy({val})"
        return val

    def gen_expr(self, expr: IRExpr, scope: dict[str, MemeType], expected_type: str | None = None) -> str:
        if isinstance(expr, LiteralExpr):
            if expr.data_type == "Int":
                return f"{expr.value}LL"
            if expr.data_type == "Float":
                f_val = float(expr.value)
                if math.isnan(f_val):
                    return "NAN"
                if math.isinf(f_val):
                    return "-INFINITY" if f_val < 0 else "INFINITY"
                return str(f_val)
            if expr.data_type == "Bool":
                return "true" if expr.value else "false"
            if expr.data_type == "String":
                return _escape_c_str(str(expr.value))

        if isinstance(expr, VarRefExpr):
            return _c_ident(expr.name)

        if isinstance(expr, ListLiteralExpr):
            m_type = _mangle_type(expr.element_type)
            if not expr.elements:
                return f"_meme_list_{m_type}_new()"
            c_elems = ", ".join(self.gen_expr(e, scope, expr.element_type) for e in expr.elements)
            c_elem_type = _c_type(expr.element_type)
            return f"_meme_list_{m_type}_create({len(expr.elements)}LL, ({c_elem_type}[]){{ {c_elems} }})"

        if isinstance(expr, RandomIntExpr):
            self.uses_random = True
            lo = self.gen_expr(expr.min_val, scope)
            hi = self.gen_expr(expr.max_val, scope)
            return f"_meme_rand_int({lo}, {hi})"

        if isinstance(expr, RandomListExpr):
            self.uses_random = True
            count = self.gen_expr(expr.count, scope)
            lo = self.gen_expr(expr.min_val, scope)
            hi = self.gen_expr(expr.max_val, scope)
            return f"_meme_rand_list({count}, {lo}, {hi})"

        if isinstance(expr, UnaryOpExpr):
            if expr.op == "not":
                return f"(!{self.gen_expr(expr.operand, scope)})"
            return f"(-{self.gen_expr(expr.operand, scope)})"

        if isinstance(expr, BinaryOpExpr):
            left_t = self.infer_type(expr.left, scope)
            left = self.gen_expr(expr.left, scope)
            right = self.gen_expr(expr.right, scope)

            if left_t == "Bytes":
                self.uses_bytes = True
                if expr.op == "==":
                    return f"_meme_bytes_eq({left}, {right})"
                if expr.op == "!=":
                    return f"(!_meme_bytes_eq({left}, {right}))"
            if left_t == "FloatBuffer":
                self.uses_fbuf = True
                if expr.op == "==":
                    return f"_meme_fbuf_eq({left}, {right})"
                if expr.op == "!=":
                    return f"(!_meme_fbuf_eq({left}, {right}))"

            if left_t == "String":
                self.uses_str_helpers = True
                if expr.op == "+":
                    return f"_meme_str_concat({left}, {right})"
                if expr.op == "==":
                    return f"(strcmp({left}, {right}) == 0)"
                if expr.op == "!=":
                    return f"(strcmp({left}, {right}) != 0)"
                if expr.op == "<":
                    return f"(strcmp({left}, {right}) < 0)"
                if expr.op == "<=":
                    return f"(strcmp({left}, {right}) <= 0)"
                if expr.op == ">":
                    return f"(strcmp({left}, {right}) > 0)"
                if expr.op == ">=":
                    return f"(strcmp({left}, {right}) >= 0)"

            cmp_t = left_t if left_t not in ("Int", "Optional<Void>") else self.infer_type(expr.right, scope)
            if cmp_t in self.records:
                rec_name = _c_ident(cmp_t)
                if expr.op == "==":
                    return f"{rec_name}_eq({left}, {right})"
                if expr.op == "!=":
                    return f"(!{rec_name}_eq({left}, {right}))"

            if cmp_t.startswith("Optional<") and cmp_t.endswith(">"):
                inner = cmp_t[9:-1]
                m_type = _mangle_type(inner)
                if expr.op == "==":
                    return f"_meme_opt_{m_type}_eq({left}, {right})"
                if expr.op == "!=":
                    return f"(!_meme_opt_{m_type}_eq({left}, {right}))"

            if cmp_t.startswith("List<") and cmp_t.endswith(">"):
                el_t = cmp_t[5:-1]
                m_type = _mangle_type(el_t)
                if expr.op == "==":
                    return f"_meme_list_{m_type}_eq({left}, {right})"
                if expr.op == "!=":
                    return f"(!_meme_list_{m_type}_eq({left}, {right}))"

            if cmp_t.startswith("Map<") and cmp_t.endswith(">"):
                map_t = _map_types_of(cmp_t)
                m_k = _mangle_type(map_t[0]) if map_t else "Int"
                m_v = _mangle_type(map_t[1]) if map_t else "String"
                if expr.op == "==":
                    return f"_meme_map_{m_k}_{m_v}_eq({left}, {right})"
                if expr.op == "!=":
                    return f"(!_meme_map_{m_k}_{m_v}_eq({left}, {right}))"

            if cmp_t.startswith("Set<") and cmp_t.endswith(">"):
                el_t = cmp_t[4:-1]
                m_type = _mangle_type(el_t)
                if expr.op == "==":
                    return f"_meme_set_{m_type}_eq({left}, {right})"
                if expr.op == "!=":
                    return f"(!_meme_set_{m_type}_eq({left}, {right}))"

            if expr.op in ("/", "//") and left_t == "Int":
                self.uses_int_div = True
                return f"_meme_int_div({left}, {right})"

            if expr.op == "%" and left_t == "Int":
                self.uses_int_mod = True
                return f"_meme_int_mod({left}, {right})"

            if expr.op == "%" and left_t == "Float":
                return f"fmod({left}, {right})"

            op_map = {"and": "&&", "or": "||"}
            c_op = op_map.get(expr.op, expr.op)
            return f"({left} {c_op} {right})"

        if isinstance(expr, ListLengthExpr):
            tgt = self.gen_expr(expr.target, scope)
            return f"({tgt}.len)"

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
                k_t, v_t = _map_types_of(tgt_t)  # type: ignore[misc]
                m_type = f"{_mangle_type(k_t)}_{_mangle_type(v_t)}"
                return f"_meme_map_{m_type}_get({tgt}, {idx})"
            if tgt_t.startswith("List<"):
                el_t = tgt_t[5:-1]
                m_type = _mangle_type(el_t)
                return f"_meme_list_{m_type}_get({tgt}, {idx})"
            return f"_meme_list_Int_get({tgt}, {idx})"

        if isinstance(expr, CallExpr):
            param_types = [p.param_type for p in self.func_params.get(expr.func_name, [])]
            args: list[str] = []
            for i, a in enumerate(expr.args):
                expected = param_types[i] if i < len(param_types) else None
                args.append(self.gen_expr(a, scope, expected))
            args_str = ", ".join(args)
            return f"{_c_ident(expr.func_name)}({args_str})"

        if isinstance(expr, ReadInputExpr):
            self.uses_input = True
            raw = f"_meme_read_line({_escape_c_str(expr.prompt)})"
            if expr.target_type == "Int":
                return f"_meme_parse_int({raw})"
            if expr.target_type == "Float":
                return f"_meme_parse_float({raw})"
            if expr.target_type == "Bool":
                return f"_meme_parse_bool({raw})"
            return raw

        if isinstance(expr, StrEndsWithExpr):
            self.uses_str_helpers = True
            return f"_meme_ends_with_ci({self.gen_expr(expr.target, scope)}, {self.gen_expr(expr.suffix, scope)})"

        if isinstance(expr, StrStartsWithExpr):
            self.uses_str_helpers = True
            return f"_meme_starts_with({self.gen_expr(expr.target, scope)}, {self.gen_expr(expr.prefix, scope)})"

        if isinstance(expr, StrContainsExpr):
            self.uses_str_helpers = True
            return f"_meme_str_contains({self.gen_expr(expr.target, scope)}, {self.gen_expr(expr.substring, scope)})"

        if isinstance(expr, StringReplaceExpr):
            self.uses_str_helpers = True
            return f"_meme_str_replace({self.gen_expr(expr.target, scope)}, {self.gen_expr(expr.old, scope)}, {self.gen_expr(expr.new, scope)})"

        if isinstance(expr, StringUpperExpr):
            self.uses_str_helpers = True
            return f"_meme_str_upper({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, StringLowerExpr):
            self.uses_str_helpers = True
            return f"_meme_str_lower({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, StringTrimExpr):
            self.uses_str_helpers = True
            return f"_meme_trim({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, StringSplitExpr):
            self.uses_str_helpers = True
            return f"_meme_str_split({self.gen_expr(expr.target, scope)}, {self.gen_expr(expr.separator, scope)})"

        if isinstance(expr, StringJoinExpr):
            self.uses_str_helpers = True
            return f"_meme_str_join({self.gen_expr(expr.items, scope)}, {self.gen_expr(expr.separator, scope)})"

        if isinstance(expr, StringIndexOfExpr):
            self.uses_str_helpers = True
            return f"_meme_str_index_of({self.gen_expr(expr.target, scope)}, {self.gen_expr(expr.substring, scope)})"

        if isinstance(expr, StringCharAtExpr):
            self.uses_str_helpers = True
            return f"_meme_char_at({self.gen_expr(expr.target, scope)}, {self.gen_expr(expr.index, scope)})"

        if isinstance(expr, StringLengthExpr):
            self.uses_str_helpers = True
            return f"_meme_str_len({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, StringSliceExpr):
            self.uses_str_helpers = True
            tgt = self.gen_expr(expr.target, scope)
            start = self.gen_expr(expr.start, scope)
            end = self.gen_expr(expr.end, scope)
            return f"_meme_str_slice({tgt}, {start}, {end})"

        if isinstance(expr, ParseIntExpr):
            self.uses_str_helpers = True
            return f"_meme_parse_int({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, ParseIntOrDefaultExpr):
            self.uses_str_helpers = True
            tgt = self.gen_expr(expr.target, scope)
            dflt = self.gen_expr(expr.default_val, scope)
            vname = f"_meme_val_{self._next_tmp()}"
            return f"__extension__ ({{ int64_t {vname} = 0; _meme_try_parse_int({tgt}, &{vname}) ? {vname} : ({dflt}); }})"

        if isinstance(expr, IsDigitExpr):
            tgt = self.gen_expr(expr.target, scope)
            return f"_meme_is_digit({tgt})"

        if isinstance(expr, IsLetterExpr):
            tgt = self.gen_expr(expr.target, scope)
            return f"_meme_is_letter({tgt})"

        if isinstance(expr, IsUpperExpr):
            tgt = self.gen_expr(expr.target, scope)
            return f"_meme_is_upper({tgt})"

        if isinstance(expr, IsLowerExpr):
            tgt = self.gen_expr(expr.target, scope)
            return f"_meme_is_lower({tgt})"

        if isinstance(expr, FormatIntExpr):
            return f"_meme_fmt_int({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, FormatFloatExpr):
            tgt = self.gen_expr(expr.target, scope)
            dec = self.gen_expr(expr.decimals, scope)
            return f"_meme_format_float({tgt}, {dec})"

        if isinstance(expr, FloatOfExpr):
            return f"((double)({self.gen_expr(expr.target, scope, 'Int')}))"

        if isinstance(expr, IntOfExpr):
            self.uses_math_helpers = True
            return f"_meme_int_of({self.gen_expr(expr.target, scope, 'Float')})"

        if isinstance(expr, MathConstExpr):
            return "3.14159265358979323846"

        if isinstance(expr, MathFuncExpr):
            self.uses_math_helpers = True
            fn = expr.func
            arg_codes = [self.gen_expr(a, scope) for a in expr.args]
            if fn == "abs":
                at = self.infer_type(expr.args[0], scope)
                return f"_meme_abs_int({arg_codes[0]})" if at == "Int" else f"_meme_abs_float({arg_codes[0]})"
            if fn in ("min", "max"):
                at = self.infer_type(expr.args[0], scope)
                suffix = "int" if at == "Int" else "float"
                return f"_meme_{fn}_{suffix}({arg_codes[0]}, {arg_codes[1]})"
            if fn == "clamp":
                at = self.infer_type(expr.args[0], scope)
                suffix = "int" if at == "Int" else "float"
                return f"_meme_clamp_{suffix}({arg_codes[0]}, {arg_codes[1]}, {arg_codes[2]})"
            if fn in ("floor", "ceil", "round", "sqrt", "log", "exp", "tanh", "sin", "cos"):
                return f"_meme_{fn}({arg_codes[0]})"
            if fn in ("pow", "hypot", "atan2"):
                return f"_meme_{fn}({arg_codes[0]}, {arg_codes[1]})"
            raise ValueError(f"Unsupported math function: {fn}")

        if isinstance(expr, NumberOfExpr):
            self.uses_str_helpers = True
            tgt = self.gen_expr(expr.target, scope, "String")
            return f"_meme_number_of({tgt})"

        if isinstance(expr, CharacterOfExpr):
            self.uses_str_helpers = True
            tgt = self.gen_expr(expr.target, scope, "Int")
            return f"_meme_character_of({tgt})"

        if isinstance(expr, Sha256Expr):
            self.uses_str_helpers = True
            if self.infer_type(expr.target, scope) == "Bytes":
                self.uses_bytes = True
                tgt = self.gen_expr(expr.target, scope, "Bytes")
                return f"_meme_sha256_bytes({tgt})"
            tgt = self.gen_expr(expr.target, scope, "String")
            return f"_meme_sha256({tgt})"

        if isinstance(expr, CurrentEpochExpr):
            return "(int64_t)time(NULL)"

        if isinstance(expr, EnvVarExpr):
            v = self.gen_expr(expr.var_name, scope, "String")
            if expr.default_val is not None and not isinstance(expr.default_val, OptionalNoneExpr):
                d = self.gen_expr(expr.default_val, scope, "String")
                self.uses_env_or = True
                return f"_meme_env_var_or({v}, {d})"
            self.uses_env = True
            return f"_meme_env_var({v})"

        if isinstance(expr, ReadJsonListExpr):
            if expr.element_type not in ("Int", "Float", "String", "Bool"):
                raise ValueError(f"Unsupported ReadJsonList element type: {expr.element_type!r}")
            self.uses_str_helpers = True
            self.uses_json_io = True
            el_t = expr.element_type
            el_lower = el_t.lower()
            p = self.gen_expr(expr.filepath, scope)
            if expr.default_val is not None:
                self.uses_json_list_opt = True
                self.json_list_opt_types.add(el_lower)
                if not isinstance(expr.default_val, OptionalNoneExpr):
                    d = self.gen_expr(expr.default_val, scope, f"List<{el_t}>")
                    return f"_meme_read_json_list_{el_lower}_or({p}, {d})"
                return f"_meme_read_json_list_{el_lower}_opt({p})"
            return f"_meme_read_json_list_{el_lower}({p})"

        if isinstance(expr, ReadJsonRecordExpr):
            self.uses_json_records = True
            self.uses_str_helpers = True
            self.json_records_read.add(expr.record_name)
            p = self.gen_expr(expr.filepath, scope)
            call = f"_meme_read_json_record_{_c_ident(expr.record_name)}({p})"
            if expr.default_val is not None and not isinstance(expr.default_val, OptionalNoneExpr):
                d = self.gen_expr(expr.default_val, scope, expr.record_name)
                return f"_meme_read_json_record_{_c_ident(expr.record_name)}_or({p}, {d})"
            return call

        if isinstance(expr, ReadJsonRecordsExpr):
            self.uses_json_records = True
            self.uses_str_helpers = True
            self.json_record_lists_read.add(expr.record_name)
            p = self.gen_expr(expr.filepath, scope)
            call = f"_meme_read_json_records_{_c_ident(expr.record_name)}({p})"
            if expr.default_val is not None and not isinstance(expr.default_val, OptionalNoneExpr):
                d = self.gen_expr(expr.default_val, scope, f"List<{expr.record_name}>")
                return f"_meme_read_json_records_{_c_ident(expr.record_name)}_or({p}, {d})"
            return call

        if isinstance(expr, FileExistsExpr):
            self.uses_str_helpers = True
            self.uses_file_io = True
            return f"_meme_file_exists({self.gen_expr(expr.filepath, scope)})"

        if isinstance(expr, ReadFileStringExpr):
            self.uses_str_helpers = True
            self.uses_file_io = True
            p = self.gen_expr(expr.filepath, scope)
            if expr.default_val is not None:
                self.uses_read_file_string_opt = True
                if not isinstance(expr.default_val, OptionalNoneExpr):
                    d = self.gen_expr(expr.default_val, scope, "String")
                    return f"_meme_read_file_string_or({p}, {d})"
                return f"_meme_read_file_string_opt({p})"
            return f"_meme_read_file_string({p})"

        if isinstance(expr, ReadFileLinesExpr):
            self.uses_str_helpers = True
            self.uses_file_io = True
            p = self.gen_expr(expr.filepath, scope)
            if expr.default_val is not None:
                self.uses_read_file_lines_opt = True
                self.uses_read_file_string_opt = True
                if not isinstance(expr.default_val, OptionalNoneExpr):
                    d = self.gen_expr(expr.default_val, scope, "List<String>")
                    return f"_meme_read_file_lines_or({p}, {d})"
                return f"_meme_read_file_lines_opt({p})"
            return f"_meme_read_file_lines({p})"

        if isinstance(expr, ListFilesExpr):
            self.uses_str_helpers = True
            self.uses_file_io = True
            self.uses_list_files = True
            return f"_meme_list_files({self.gen_expr(expr.path, scope)})"

        if isinstance(expr, ArgCountExpr):
            self.uses_argv = True
            return "((int64_t)_meme_argc)"

        if isinstance(expr, ArgAtExpr):
            self.uses_argv = True
            return f"_meme_arg_at({self.gen_expr(expr.index, scope)})"

        if isinstance(expr, RecordLiteralExpr):
            rec_def = self.records.get(expr.record_name)
            if rec_def:
                field_map = {f.name: f.value for f in expr.fields}
                ordered_fields = [
                    (fname, field_map[fname]) for fname in rec_def if fname in field_map
                ]
            else:
                ordered_fields = [(f.name, f.value) for f in expr.fields]
            field_inits: list[str] = []
            for fname, fval in ordered_fields:
                f_t = rec_def.get(fname) if rec_def else None
                f_ident = _c_ident(fname)
                val_str = self.gen_expr(fval, scope, f_t)
                if f_t and isinstance(fval, VarRefExpr):
                    val_str = self._maybe_copy_val(val_str, f_t)
                field_inits.append(f".{f_ident} = {val_str}")
            return f"({_c_ident(expr.record_name)}){{ {', '.join(field_inits)} }}"

        if isinstance(expr, RecordFieldExpr):
            raw_access = f"{self.gen_expr(expr.target, scope)}.{_c_ident(expr.field_name)}"
            field_t = self.infer_type(expr, scope)
            return _c_copy_expr(field_t, raw_access, self)

        if isinstance(expr, MapLiteralExpr):
            m_type = f"{_mangle_type(expr.key_type)}_{_mangle_type(expr.value_type)}"
            if not expr.entries:
                return f"_meme_map_{m_type}_new()"
            entry_type = f"meme_entry_{m_type}"
            entries_str = ", ".join(
                f"{{ {self.gen_expr(e.key, scope, expr.key_type)}, {self.gen_expr(e.value, scope, expr.value_type)} }}"
                for e in expr.entries
            )
            return f"_meme_map_{m_type}_literal({len(expr.entries)}LL, ({entry_type}[]){{ {entries_str} }})"

        if isinstance(expr, MapGetExpr):
            tgt = self.gen_expr(expr.target, scope)
            k = self.gen_expr(expr.key, scope)
            tgt_t = self.infer_type(expr.target, scope)
            k_t, v_t = _map_types_of(tgt_t) if _map_types_of(tgt_t) else ("String", "Int")
            m_type = f"{_mangle_type(k_t)}_{_mangle_type(v_t)}"
            if expr.default_val is not None:
                def_val = self.gen_expr(expr.default_val, scope, v_t)
                return f"_meme_map_{m_type}_get_default({tgt}, {k}, {def_val})"
            return f"_meme_map_{m_type}_get({tgt}, {k})"

        if isinstance(expr, MapHasKeyExpr):
            tgt = self.gen_expr(expr.target, scope)
            k = self.gen_expr(expr.key, scope)
            tgt_t = self.infer_type(expr.target, scope)
            k_t, v_t = _map_types_of(tgt_t) if _map_types_of(tgt_t) else ("String", "Int")
            m_type = f"{_mangle_type(k_t)}_{_mangle_type(v_t)}"
            return f"_meme_map_{m_type}_has_key({tgt}, {k})"

        if isinstance(expr, EmptySetExpr):
            return f"_meme_set_{_mangle_type(expr.element_type)}_new()"

        if isinstance(expr, SetLiteralExpr):
            m_type = _mangle_type(expr.element_type)
            if not expr.elements:
                return f"_meme_set_{m_type}_new()"
            c_el = _c_type(expr.element_type)
            elems = ", ".join(self.gen_expr(e, scope, expr.element_type) for e in expr.elements)
            return f"_meme_set_{m_type}_literal({len(expr.elements)}LL, ({c_el}[]){{ {elems} }})"

        if isinstance(expr, SetContainsExpr):
            tgt = self.gen_expr(expr.target, scope)
            v = self.gen_expr(expr.value, scope)
            tgt_t = self.infer_type(expr.target, scope)
            el_t = _set_types_of(tgt_t) if _set_types_of(tgt_t) else "String"
            return f"_meme_set_{_mangle_type(el_t)}_contains({tgt}, {v})"

        if isinstance(expr, SetLengthExpr):
            return f"((int64_t)({self.gen_expr(expr.target, scope)}).len)"

        if isinstance(expr, OptionalNoneExpr):
            if expected_type and expected_type.startswith("Optional<"):
                return f"({_c_type(expected_type)}){{0}}"
            return "{0}"

        if isinstance(expr, OptionalWrapExpr):
            inner_t = self.infer_type(expr.value, scope)
            if expected_type and expected_type.startswith("Optional<"):
                inner_t = expected_type[9:-1]
            m_type = _mangle_type(inner_t)
            val = self.gen_expr(expr.value, scope, inner_t)
            return f"_meme_opt_{m_type}_some({val})"

        if isinstance(expr, OptionalIsNothingExpr):
            tgt = self.gen_expr(expr.target, scope)
            if expr.negated:
                return f"(({tgt}).present)"
            return f"(!({tgt}).present)"

        if isinstance(expr, OptionalUnwrapExpr):
            tgt_t = self.infer_type(expr.target, scope)
            inner_t = tgt_t[9:-1] if tgt_t.startswith("Optional<") else "Int"
            m_type = _mangle_type(inner_t)
            tgt = self.gen_expr(expr.target, scope)
            return f"_meme_opt_{m_type}_unwrap({tgt})"

        if isinstance(expr, OptionalUnwrapOrDefaultExpr):
            tgt_t = self.infer_type(expr.target, scope)
            inner_t = tgt_t[9:-1] if tgt_t.startswith("Optional<") else "Int"
            c_opt_t = _c_type(tgt_t)
            tgt = self.gen_expr(expr.target, scope)
            def_val = self.gen_expr(expr.default_val, scope, inner_t)
            oname = f"_meme_o_{self._next_tmp()}"
            if inner_t in self.records:
                pres_val = f"{_c_ident(inner_t)}_copy(*({oname}.value))"
                def_expr = _c_copy_expr(inner_t, f"({def_val})", self)
                return f"__extension__ ({{ {c_opt_t} {oname} = ({tgt}); {oname}.present ? {pres_val} : {def_expr}; }})"
            pres_val = _c_copy_expr(inner_t, f"{oname}.value", self)
            def_expr = _c_copy_expr(inner_t, f"({def_val})", self)
            return f"__extension__ ({{ {c_opt_t} {oname} = ({tgt}); {oname}.present ? {pres_val} : {def_expr}; }})"

        if isinstance(expr, RunCommandExpr):
            self.uses_run_command = True
            return f"_meme_run_command({self.gen_expr(expr.argv, scope, 'List<String>')})"

        if isinstance(expr, RunInteractiveExpr):
            self.uses_run_interactive = True
            return f"_meme_run_interactive({self.gen_expr(expr.argv, scope, 'List<String>')})"

        if isinstance(expr, CurrentDirExpr):
            self.uses_current_dir = True
            return "_meme_current_dir()"

        if isinstance(expr, TryChangeDirExpr):
            self.uses_str_helpers = True
            self.uses_change_dir = True
            return f"_meme_try_change_dir({self.gen_expr(expr.path, scope, 'String')})"

        if isinstance(expr, ReadLineOptExpr):
            self.uses_read_line_opt = True
            call = f"_meme_read_line_opt({_escape_c_str(expr.prompt)})"
            if expr.default_val is not None and not isinstance(expr.default_val, OptionalNoneExpr):
                d = self.gen_expr(expr.default_val, scope, "String")
                tmp_o = f"_meme_o_{self._next_tmp()}"
                return f"__extension__ ({{ meme_opt_String {tmp_o} = ({call}); {tmp_o}.present ? {tmp_o}.value : ({d}); }})"
            return call

        if isinstance(expr, IsTerminalExpr):
            return "((bool)(isatty(STDIN_FILENO) && isatty(STDOUT_FILENO)))"

        if isinstance(expr, TerminalSizeExpr):
            self.uses_terminal_size = True
            return "_meme_terminal_size()"

        if isinstance(expr, FileStatExpr):
            self.uses_file_stat = True
            return f"_meme_file_stat({self.gen_expr(expr.filepath, scope, 'String')})"

        if isinstance(expr, RealpathExpr):
            self.uses_realpath = True
            return f"_meme_realpath({self.gen_expr(expr.filepath, scope, 'String')})"

        if isinstance(expr, PathWithinExpr):
            self.uses_realpath = True
            self.uses_path_within = True
            return f"_meme_path_within({self.gen_expr(expr.filepath, scope, 'String')}, {self.gen_expr(expr.root, scope, 'String')})"

        if isinstance(expr, MonotonicMsExpr):
            self.uses_monotonic_ms = True
            return "_meme_monotonic_ms()"

        if isinstance(expr, RandomFloatExpr):
            self.uses_random = True
            if expr.min_val is not None and expr.max_val is not None:
                return f"_meme_rand_float_range({self.gen_expr(expr.min_val, scope, 'Float')}, {self.gen_expr(expr.max_val, scope, 'Float')})"
            return "_meme_rand_float()"

        if isinstance(expr, SecureRandomHexExpr):
            self.uses_csprng = True
            return f"_meme_secure_random_hex({self.gen_expr(expr.num_bytes, scope, 'Int')})"

        if isinstance(expr, SecureRandomIntExpr):
            self.uses_csprng = True
            return f"_meme_secure_random_int({self.gen_expr(expr.min_val, scope, 'Int')}, {self.gen_expr(expr.max_val, scope, 'Int')})"

        if isinstance(expr, RandomUuidExpr):
            self.uses_csprng = True
            return "_meme_random_uuid()"

        if isinstance(expr, EmptyBytesExpr):
            self.uses_bytes = True
            return "_meme_bytes_new()"

        if isinstance(expr, BytesOfSizeExpr):
            self.uses_bytes = True
            return f"_meme_bytes_of_size({self.gen_expr(expr.size, scope, 'Int')})"

        if isinstance(expr, BytesFromStringExpr):
            self.uses_bytes = True
            return f"_meme_bytes_from_string({self.gen_expr(expr.target, scope, 'String')})"

        if isinstance(expr, BytesFromListExpr):
            self.uses_bytes = True
            self.uses_bytes_from_list = True
            return f"_meme_bytes_from_list({self.gen_expr(expr.target, scope, 'List<Int>')})"

        if isinstance(expr, StringFromBytesExpr):
            self.uses_bytes = True
            self.uses_string_from_bytes = True
            return f"_meme_string_from_bytes({self.gen_expr(expr.target, scope, 'Bytes')})"

        if isinstance(expr, BytesToHexExpr):
            self.uses_bytes = True
            return f"_meme_bytes_to_hex({self.gen_expr(expr.target, scope, 'Bytes')})"

        if isinstance(expr, BytesLengthExpr):
            self.uses_bytes = True
            return f"(({self.gen_expr(expr.target, scope, 'Bytes')}).len)"

        if isinstance(expr, BytesSliceExpr):
            self.uses_bytes = True
            return (
                f"_meme_bytes_slice({self.gen_expr(expr.target, scope, 'Bytes')}, "
                f"{self.gen_expr(expr.start, scope, 'Int')}, {self.gen_expr(expr.end, scope, 'Int')})"
            )

        if isinstance(expr, Sha256FileExpr):
            self.uses_str_helpers = True
            self.uses_file_io = True
            self.uses_sha256_file = True
            return f"_meme_sha256_file({self.gen_expr(expr.filepath, scope, 'String')})"

        if isinstance(expr, ReadFileBytesExpr):
            self.uses_str_helpers = True
            self.uses_file_io = True
            self.uses_bytes = True
            self.uses_read_file_bytes = True
            return f"_meme_read_file_bytes({self.gen_expr(expr.filepath, scope, 'String')})"

        if isinstance(expr, ReadFileBytesChunkExpr):
            self.uses_str_helpers = True
            self.uses_file_io = True
            self.uses_bytes = True
            self.uses_read_file_bytes_chunk = True
            return (
                f"_meme_read_file_bytes_chunk({self.gen_expr(expr.count, scope, 'Int')}, "
                f"{self.gen_expr(expr.filepath, scope, 'String')}, {self.gen_expr(expr.offset, scope, 'Int')})"
            )

        if isinstance(expr, Base64EncodeExpr):
            self.uses_bytes = True
            self.uses_base64 = True
            return f"_meme_base64_encode({self.gen_expr(expr.target, scope, 'Bytes')})"

        if isinstance(expr, Base64DecodeExpr):
            self.uses_bytes = True
            self.uses_base64 = True
            self.uses_base64_decode = True
            return f"_meme_base64_decode({self.gen_expr(expr.target, scope, 'String')})"

        if isinstance(expr, EmptyFloatBufferExpr):
            self.uses_fbuf = True
            return "_meme_fbuf_new()"

        if isinstance(expr, FloatBufferOfSizeExpr):
            self.uses_fbuf = True
            return f"_meme_fbuf_of_size({self.gen_expr(expr.size, scope, 'Int')})"

        if isinstance(expr, FloatBufferFromListExpr):
            self.uses_fbuf = True
            self.uses_fbuf_from_list = True
            return f"_meme_fbuf_from_list({self.gen_expr(expr.target, scope, 'List<Float>')})"

        if isinstance(expr, ListFromFloatBufferExpr):
            self.uses_fbuf = True
            self.uses_list_from_fbuf = True
            return f"_meme_list_from_fbuf({self.gen_expr(expr.target, scope, 'FloatBuffer')})"

        if isinstance(expr, BytesFromFloatBufferExpr):
            self.uses_fbuf = True
            self.uses_bytes = True
            self.uses_bytes_from_fbuf = True
            return f"_meme_bytes_from_fbuf({self.gen_expr(expr.target, scope, 'FloatBuffer')})"

        if isinstance(expr, FloatBufferFromBytesExpr):
            self.uses_fbuf = True
            self.uses_bytes = True
            self.uses_fbuf_from_bytes = True
            return f"_meme_fbuf_from_bytes({self.gen_expr(expr.target, scope, 'Bytes')})"

        if isinstance(expr, FloatBufferLengthExpr):
            self.uses_fbuf = True
            return f"((int64_t)({self.gen_expr(expr.target, scope, 'FloatBuffer')}).len)"

        if isinstance(expr, FloatBufferSliceExpr):
            self.uses_fbuf = True
            return (
                f"_meme_fbuf_slice({self.gen_expr(expr.target, scope, 'FloatBuffer')}, "
                f"{self.gen_expr(expr.start, scope, 'Int')}, {self.gen_expr(expr.end, scope, 'Int')})"
            )

        if isinstance(expr, FloatBufferDotExpr):
            self.uses_fbuf = True
            return (
                f"_meme_fbuf_dot({self.gen_expr(expr.left, scope, 'FloatBuffer')}, "
                f"{self.gen_expr(expr.right, scope, 'FloatBuffer')})"
            )

        if isinstance(expr, FloatBufferSumExpr):
            self.uses_fbuf = True
            return f"_meme_fbuf_sum({self.gen_expr(expr.target, scope, 'FloatBuffer')})"

        if isinstance(expr, ReadKeyExpr):
            self.uses_read_key = True
            if expr.timeout_ms is None:
                return "_meme_read_key(false, 0LL)"
            return f"_meme_read_key(true, {self.gen_expr(expr.timeout_ms, scope, 'Int')})"

        raise NotImplementedError(f"Unsupported expression: {type(expr).__name__}")

    def gen_stmt(self, stmt: IRStatement, scope: dict[str, MemeType], indent: int = 1) -> list[str]:
        pad = "    " * indent

        if isinstance(stmt, VarDeclStmt):
            scope[stmt.name] = stmt.var_type
            ident = _c_ident(stmt.name)
            c_t = _c_type(stmt.var_type)
            val = self.gen_expr(stmt.value, scope, stmt.var_type)
            if isinstance(stmt.value, VarRefExpr):
                val = self._maybe_copy_val(val, stmt.var_type)
            return [
                f"{pad}{c_t} {ident} = {val};",
                f"{pad}(void){ident};",
            ]

        if isinstance(stmt, AssignStmt):
            ident = _c_ident(stmt.name)
            tgt_t = scope.get(stmt.name)
            val = self.gen_expr(stmt.value, scope, tgt_t)
            if isinstance(stmt.value, VarRefExpr) and tgt_t:
                val = self._maybe_copy_val(val, tgt_t)
            return [f"{pad}{ident} = {val};"]

        if isinstance(stmt, CompoundAssignStmt):
            ident = _c_ident(stmt.target)
            val = self.gen_expr(stmt.value, scope)
            return [f"{pad}{ident} {stmt.operator}= {val};"]

        if isinstance(stmt, SortCollectionStmt):
            tgt = _c_ident(stmt.target)
            col_t = scope.get(stmt.target, "List<Int>")
            el_t = col_t[5:-1] if col_t.startswith("List<") else "Int"
            m_type = _mangle_type(el_t)
            desc_flag = "true" if stmt.direction == "descending" else "false"
            return [f"{pad}_meme_list_{m_type}_sort(&{tgt}, {desc_flag});"]

        if isinstance(stmt, ClampCollectionStmt):
            tgt = _c_ident(stmt.target)
            col_t = scope.get(stmt.target, "List<Int>")
            el_t = col_t[5:-1] if col_t.startswith("List<") else "Int"
            c_elem = _c_type(el_t)
            lo = self.gen_expr(stmt.min_val, scope, el_t)
            hi = self.gen_expr(stmt.max_val, scope, el_t)
            return [
                f"{pad}{{",
                f"{pad}    _meme_list_{_mangle_type(el_t)}_detach(&{tgt});",
                f"{pad}    {c_elem} _lo = {lo};",
                f"{pad}    {c_elem} _hi = {hi};",
                f"{pad}    if (_lo <= _hi) {{",
                f"{pad}        for (int64_t _i = 0; _i < {tgt}.len; ++_i) {{",
                f"{pad}            if ({tgt}.data[_i] < _lo) {tgt}.data[_i] = _lo;",
                f"{pad}            else if ({tgt}.data[_i] > _hi) {tgt}.data[_i] = _hi;",
                f"{pad}        }}",
                f"{pad}    }}",
                f"{pad}}}",
            ]

        if isinstance(stmt, FilterCollectionStmt):
            tgt = _c_ident(stmt.target)
            iv = _c_ident(stmt.item_var)
            col_t = scope.get(stmt.target, "List<Int>")
            el_t = col_t[5:-1] if col_t.startswith("List<") else "Int"
            c_elem = _c_type(el_t)
            sub = dict(scope)
            sub[stmt.item_var] = el_t  # type: ignore[assignment]
            pred = self.gen_expr(stmt.predicate, sub)
            return [
                f"{pad}{{",
                f"{pad}    _meme_list_{_mangle_type(el_t)}_detach(&{tgt});",
                f"{pad}    int64_t _w = 0;",
                f"{pad}    for (int64_t _r = 0; _r < {tgt}.len; ++_r) {{",
                f"{pad}        {c_elem} {iv} = {tgt}.data[_r];",
                f"{pad}        (void){iv};",
                f"{pad}        if ({pred}) {{",
                f"{pad}            {tgt}.data[_w++] = {tgt}.data[_r];",
                f"{pad}        }}",
                f"{pad}    }}",
                f"{pad}    {tgt}.len = _w;",
                f"{pad}}}",
            ]

        if isinstance(stmt, ListAppendStmt):
            tgt = _c_ident(stmt.target)
            col_t = scope.get(stmt.target, "List<Int>")
            el_t = col_t[5:-1] if col_t.startswith("List<") else "Int"
            m_type = _mangle_type(el_t)
            val = self.gen_expr(stmt.value, scope, el_t)
            return [f"{pad}_meme_list_{m_type}_append(&{tgt}, {val});"]

        if isinstance(stmt, ListInsertStmt):
            tgt = _c_ident(stmt.target)
            col_t = scope.get(stmt.target, "List<Int>")
            el_t = col_t[5:-1] if col_t.startswith("List<") else "Int"
            m_type = _mangle_type(el_t)
            idx = self.gen_expr(stmt.index, scope)
            val = self.gen_expr(stmt.value, scope, el_t)
            return [f"{pad}_meme_list_{m_type}_insert(&{tgt}, {idx}, {val});"]

        if isinstance(stmt, ListSetIndexStmt):
            tgt = _c_ident(stmt.target)
            col_t = scope.get(stmt.target, "List<Int>")
            if col_t == "Bytes":
                self.uses_bytes = True
                idx = self.gen_expr(stmt.index, scope, "Int")
                val = self.gen_expr(stmt.value, scope, "Int")
                return [f"{pad}_meme_bytes_set(&{tgt}, {idx}, {val});"]
            if col_t == "FloatBuffer":
                self.uses_fbuf = True
                idx = self.gen_expr(stmt.index, scope, "Int")
                val = self.gen_expr(stmt.value, scope, "Float")
                return [f"{pad}_meme_fbuf_set(&{tgt}, {idx}, {val});"]
            el_t = col_t[5:-1] if col_t.startswith("List<") else "Int"
            m_type = _mangle_type(el_t)
            idx = self.gen_expr(stmt.index, scope)
            val = self.gen_expr(stmt.value, scope, el_t)
            if stmt.nested_index is not None:
                nidx = self.gen_expr(stmt.nested_index, scope, "Int")
                inner_elem_t = (
                    el_t[5:-1] if el_t.startswith("List<") else el_t
                )
                val = self.gen_expr(stmt.value, scope, inner_elem_t)
                return [
                    f"{pad}_meme_list_{_mangle_type(inner_elem_t)}_set(_meme_list_{m_type}_ptr(&{tgt}, {idx}), {nidx}, {val});"
                ]
            return [f"{pad}_meme_list_{m_type}_set(&{tgt}, {idx}, {val});"]

        if isinstance(stmt, ListRemoveStmt):
            tgt = _c_ident(stmt.target)
            col_t = scope.get(stmt.target, "List<Int>")
            el_t = col_t[5:-1] if col_t.startswith("List<") else "Int"
            m_type = _mangle_type(el_t)
            if stmt.index is not None:
                idx = self.gen_expr(stmt.index, scope)
                return [f"{pad}_meme_list_{m_type}_remove(&{tgt}, {idx});"]
            return [f"{pad}_meme_list_{m_type}_remove_last(&{tgt});"]

        if isinstance(stmt, FailStmt):
            msg = self.gen_expr(stmt.message, scope)
            return [
                f"{pad}printf(\"%s\\n\", _meme_fmt_string({msg}));",
                f"{pad}exit(1);",
            ]

        if isinstance(stmt, ExitStmt):
            code = self.gen_expr(stmt.code, scope)
            return [f"{pad}exit((int)(({code}) & 0xFF));"]

        if isinstance(stmt, AssertStmt):
            cond = self.gen_expr(stmt.condition, scope)
            line = stmt.source_line if stmt.source_line is not None else 1
            src_text = stmt.source_text if getattr(stmt, "source_text", None) else format_expr(stmt.condition)
            escaped_src = _escape_c_str(src_text)
            return [
                f"{pad}if (!({cond})) {{",
                f"{pad}    fprintf(stderr, \"ASSERT FAILED line %d: %s\\n\", {line}, {escaped_src});",
                f"{pad}    exit(1);",
                f"{pad}}}",
            ]

        if isinstance(stmt, (PrintStmt, PrintErrorStmt, PrintRawStmt)):
            is_err = isinstance(stmt, PrintErrorStmt)
            is_raw = isinstance(stmt, PrintRawStmt)
            target_fn = "fprintf(stderr, " if is_err else "printf("
            if not stmt.expressions:
                return [f"{pad}fflush(stdout);"] if is_raw else [f'{pad}{target_fn}"\\n");']
            fmts = [f"{self._fmt_function_name(self.infer_type(e, scope))}({self.gen_expr(e, scope)})" for e in stmt.expressions]
            suffix = "" if is_raw else "\\n"
            fmt_str = " ".join(["%s"] * len(stmt.expressions)) + suffix
            if len(fmts) == 1:
                lines = [f'{pad}{target_fn}"{fmt_str}", {fmts[0]});']
                if is_raw:
                    lines.append(f"{pad}fflush(stdout);")
                return lines
            lines = [f"{pad}{{"]
            pvars: list[str] = []
            for idx, fmt_expr in enumerate(fmts):
                pv = f"_meme_print_arg_{idx}"
                lines.append(f"{pad}    const char* {pv} = {fmt_expr};")
                pvars.append(pv)
            lines.append(f'{pad}    {target_fn}"{fmt_str}", {", ".join(pvars)});')
            if is_raw:
                lines.append(f"{pad}    fflush(stdout);")
            lines.append(f"{pad}}}")
            return lines

        if isinstance(stmt, EnterRawModeStmt):
            self.uses_raw_mode = True
            return [f"{pad}_meme_enter_raw_mode();"]

        if isinstance(stmt, ExitRawModeStmt):
            self.uses_raw_mode = True
            return [f"{pad}_meme_exit_raw_mode();"]

        if isinstance(stmt, SleepMsStmt):
            self.uses_sleep_ms = True
            return [f"{pad}_meme_sleep_ms({self.gen_expr(stmt.duration_ms, scope, 'Int')});"]

        if isinstance(stmt, SeedRandomStmt):
            self.uses_random = True
            return [f"{pad}_meme_seed_random({self.gen_expr(stmt.seed, scope, 'Int')});"]

        if isinstance(stmt, IfStmt):
            lines = [f"{pad}if ({self.gen_expr(stmt.condition, scope)}) {{"]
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

        if isinstance(stmt, SwitchStmt):
            self._match_counter += 1
            m_var = f"_meme_m{self._match_counter}"
            tgt_t = self.infer_type(stmt.target, scope)
            c_tgt_t = _c_type(tgt_t)
            lines = [f"{pad}{{"]
            lines.append(f"{pad}    {c_tgt_t} {m_var} = {self.gen_expr(stmt.target, scope)};")
            lines.append(f"{pad}    (void){m_var};")
            if stmt.cases:
                for i, case in enumerate(stmt.cases):
                    kw = "if" if i == 0 else "} else if"
                    case_val = self.gen_expr(case.value, scope, tgt_t)
                    if tgt_t == "String":
                        cond = f"(strcmp({m_var}, {case_val}) == 0)"
                    else:
                        cond = f"({m_var} == {case_val})"
                    lines.append(f"{pad}    {kw} {cond} {{")
                    case_scope = dict(scope)
                    for ch in case.body:
                        lines.extend(self.gen_stmt(ch, case_scope, indent + 2))
                if stmt.default_body:
                    lines.append(f"{pad}    }} else {{")
                    def_scope = dict(scope)
                    for ch in stmt.default_body:
                        lines.extend(self.gen_stmt(ch, def_scope, indent + 2))
                lines.append(f"{pad}    }}")
            elif stmt.default_body:
                def_scope = dict(scope)
                for ch in stmt.default_body:
                    lines.extend(self.gen_stmt(ch, def_scope, indent + 1))
            lines.append(f"{pad}}}")
            return lines

        if isinstance(stmt, ForEachStmt):
            col_expr = (
                stmt.collection_expr
                if stmt.collection_expr is not None
                else VarRefExpr(name=stmt.collection)
            )
            sub = dict(scope)
            col_t = self.infer_type(col_expr, scope)
            col_ident = (
                _c_ident(stmt.collection)
                if isinstance(col_expr, VarRefExpr)
                else f"({self.gen_expr(col_expr, scope)})"
            )
            item_ident = _c_ident(stmt.item_var)
            map_t = _map_types_of(col_t)

            if map_t is not None:
                k_t, v_t = map_t
                sub[stmt.item_var] = k_t  # type: ignore[assignment]
                c_k_t = _c_type(k_t)
                m_type = f"{_mangle_type(k_t)}_{_mangle_type(v_t)}"
                key_init = _c_copy_expr(k_t, "_meme_col.data[_meme_idx].key", self)
                lines = [
                    f"{pad}{{",
                    f"{pad}    meme_map_{m_type} _meme_col = _meme_map_{m_type}_copy({col_ident});",
                    f"{pad}    for (int64_t _meme_idx = 0; _meme_idx < _meme_col.len; ++_meme_idx) {{",
                    f"{pad}        {c_k_t} {item_ident} = {key_init};",
                    f"{pad}        (void){item_ident};",
                ]
                if stmt.index_var is not None:
                    sub[stmt.index_var] = "Int"
                    idx_ident = _c_ident(stmt.index_var)
                    lines.append(f"{pad}        int64_t {idx_ident} = _meme_idx;")
                    lines.append(f"{pad}        (void){idx_ident};")
                for ch in stmt.body:
                    lines.extend(self.gen_stmt(ch, sub, indent + 2))
                lines.append(f"{pad}    }}")
                lines.append(f"{pad}}}")
                return lines
            elif _set_types_of(col_t) is not None:
                el_t = _set_types_of(col_t)
                sub[stmt.item_var] = el_t  # type: ignore[assignment]
                c_el_t = _c_type(el_t)
                m_type = _mangle_type(el_t)
                set_init = _c_copy_expr(el_t, "_meme_col.data[_meme_idx]", self)
                lines = [
                    f"{pad}{{",
                    f"{pad}    meme_set_{m_type} _meme_col = _meme_set_{m_type}_copy({col_ident});",
                    f"{pad}    for (int64_t _meme_idx = 0; _meme_idx < _meme_col.len; ++_meme_idx) {{",
                    f"{pad}        {c_el_t} {item_ident} = {set_init};",
                    f"{pad}        (void){item_ident};",
                ]
                if stmt.index_var is not None:
                    sub[stmt.index_var] = "Int"
                    idx_ident = _c_ident(stmt.index_var)
                    lines.append(f"{pad}        int64_t {idx_ident} = _meme_idx;")
                    lines.append(f"{pad}        (void){idx_ident};")
                for ch in stmt.body:
                    lines.extend(self.gen_stmt(ch, sub, indent + 2))
                lines.append(f"{pad}    }}")
                lines.append(f"{pad}}}")
                return lines
            else:
                el_t = col_t[5:-1] if col_t.startswith("List<") else "Int"
                sub[stmt.item_var] = el_t  # type: ignore[assignment]
                c_el_t = _c_type(el_t)
                m_type = _mangle_type(el_t)
                list_init = _c_copy_expr(el_t, "_meme_col.data[_meme_idx]", self)
                lines = [
                    f"{pad}{{",
                    f"{pad}    meme_list_{m_type} _meme_col = _meme_list_{m_type}_copy({col_ident});",
                    f"{pad}    for (int64_t _meme_idx = 0; _meme_idx < _meme_col.len; ++_meme_idx) {{",
                    f"{pad}        {c_el_t} {item_ident} = {list_init};",
                    f"{pad}        (void){item_ident};",
                ]
                if stmt.index_var is not None:
                    sub[stmt.index_var] = "Int"
                    idx_ident = _c_ident(stmt.index_var)
                    lines.append(f"{pad}        int64_t {idx_ident} = _meme_idx;")
                    lines.append(f"{pad}        (void){idx_ident};")
                for ch in stmt.body:
                    lines.extend(self.gen_stmt(ch, sub, indent + 2))
                lines.append(f"{pad}    }}")
                lines.append(f"{pad}}}")
                return lines

        if isinstance(stmt, ForRangeStmt):
            lines = [f"{pad}{{"]
            start = self.gen_expr(stmt.start, scope)
            end = self.gen_expr(stmt.end, scope)
            loop_var = _c_ident(stmt.loop_var)
            lines.append(f"{pad}    int64_t _start = {start};")
            lines.append(f"{pad}    int64_t _end = {end};")
            lines.append(f"{pad}    for (int64_t {loop_var} = _start; {loop_var} <= _end; ++{loop_var}) {{")
            sub = dict(scope)
            sub[stmt.loop_var] = "Int"
            for ch in stmt.body:
                lines.extend(self.gen_stmt(ch, sub, indent + 2))
            lines.append(f"{pad}    }}")
            lines.append(f"{pad}}}")
            return lines

        if isinstance(stmt, WhileStmt):
            lines = [f"{pad}while ({self.gen_expr(stmt.condition, scope)}) {{"]
            sub = dict(scope)
            for ch in stmt.body:
                lines.extend(self.gen_stmt(ch, sub, indent + 1))
            lines.append(f"{pad}}}")
            return lines

        if isinstance(stmt, BreakStmt):
            return [f"{pad}break;"]

        if isinstance(stmt, ContinueStmt):
            return [f"{pad}continue;"]

        if isinstance(stmt, ReturnStmt):
            if stmt.value is None:
                return [f"{pad}return;"]
            return [f"{pad}return {self.gen_expr(stmt.value, scope, self.current_func_return)};"]

        if isinstance(stmt, RecordDefStmt):
            return []

        if isinstance(stmt, RecordSetFieldStmt):
            tgt = _c_ident(stmt.target)
            fld = _c_ident(stmt.field_name)
            rec_t = scope.get(stmt.target, "")
            expected_f_t = self.records.get(rec_t, {}).get(stmt.field_name)
            val = self.gen_expr(stmt.value, scope, expected_f_t)
            if expected_f_t and isinstance(stmt.value, VarRefExpr):
                val = self._maybe_copy_val(val, expected_f_t)
            return [f"{pad}{tgt}.{fld} = {val};"]

        if isinstance(stmt, MapSetStmt):
            tgt = _c_ident(stmt.target)
            col_t = scope.get(stmt.target, "")
            k_t, v_t = _map_types_of(col_t) if _map_types_of(col_t) else ("String", "Int")
            m_type = f"{_mangle_type(k_t)}_{_mangle_type(v_t)}"
            k = self.gen_expr(stmt.key, scope, k_t)
            val = self.gen_expr(stmt.value, scope, v_t)
            return [f"{pad}_meme_map_{m_type}_set(&{tgt}, {k}, {val});"]

        if isinstance(stmt, SetAddStmt):
            tgt = _c_ident(stmt.target)
            col_t = scope.get(stmt.target, "")
            el_t = _set_types_of(col_t) if _set_types_of(col_t) else "String"
            val = self.gen_expr(stmt.value, scope, el_t)
            return [f"{pad}_meme_set_{_mangle_type(el_t)}_add(&{tgt}, {val});"]

        if isinstance(stmt, SetRemoveStmt):
            tgt = _c_ident(stmt.target)
            col_t = scope.get(stmt.target, "")
            el_t = _set_types_of(col_t) if _set_types_of(col_t) else "String"
            val = self.gen_expr(stmt.value, scope, el_t)
            return [f"{pad}_meme_set_{_mangle_type(el_t)}_remove(&{tgt}, {val});"]

        if isinstance(stmt, WriteFileStmt):
            self.uses_str_helpers = True
            self.uses_file_io = True
            path = self.gen_expr(stmt.filepath, scope)
            content = self.gen_expr(stmt.content, scope)
            return [f"{pad}_meme_write_file({path}, {content});"]

        if isinstance(stmt, WriteFileBytesStmt):
            self.uses_str_helpers = True
            self.uses_file_io = True
            self.uses_bytes = True
            self.uses_write_file_bytes = True
            path = self.gen_expr(stmt.filepath, scope, "String")
            data = self.gen_expr(stmt.data, scope, "Bytes")
            return [f"{pad}_meme_write_file_bytes({path}, {data});"]

        if isinstance(stmt, FillFloatBufferStmt):
            self.uses_fbuf = True
            val = self.gen_expr(stmt.value, scope, "Float")
            return [f"{pad}_meme_fbuf_fill(&{_c_ident(stmt.target)}, {val});"]

        if isinstance(stmt, WriteJsonStmt):
            self.uses_str_helpers = True
            self.uses_file_io = True
            self.uses_json_write = True
            tgt_t = self.infer_type(stmt.target, scope)
            path = self.gen_expr(stmt.filepath, scope)
            tgt = self.gen_expr(stmt.target, scope)
            if tgt_t in self.records:
                self.json_records_write.add(tgt_t)
                r_ident = _c_ident(tgt_t)
                return [
                    f"{pad}{{",
                    f"{pad}    char* _jstr = _meme_serialize_json_record_{r_ident}({tgt});",
                    f"{pad}    _meme_write_file({path}, _jstr);",
                    f"{pad}    free(_jstr);",
                    f"{pad}}}",
                ]
            elif tgt_t.startswith("List<") and tgt_t.endswith(">"):
                r_name = tgt_t[5:-1]
                self.json_records_write.add(r_name)
                r_ident = _c_ident(r_name)
                return [
                    f"{pad}{{",
                    f"{pad}    char* _jstr = _meme_serialize_json_records_{r_ident}({tgt});",
                    f"{pad}    _meme_write_file({path}, _jstr);",
                    f"{pad}    free(_jstr);",
                    f"{pad}}}",
                ]

        if isinstance(stmt, AppendFileStmt):
            self.uses_str_helpers = True
            self.uses_file_io = True
            path = self.gen_expr(stmt.filepath, scope)
            content = self.gen_expr(stmt.content, scope)
            return [f"{pad}_meme_append_file({path}, {content});"]

        if isinstance(stmt, CopyFileStmt):
            self.uses_str_helpers = True
            self.uses_file_io = True
            src = self.gen_expr(stmt.src, scope)
            dst = self.gen_expr(stmt.dst, scope)
            return [f"{pad}_meme_copy_file({src}, {dst});"]

        if isinstance(stmt, MoveFileStmt):
            self.uses_str_helpers = True
            self.uses_file_io = True
            src = self.gen_expr(stmt.src, scope)
            dst = self.gen_expr(stmt.dst, scope)
            return [f"{pad}_meme_move_file({src}, {dst});"]

        if isinstance(stmt, RenameFileStmt):
            self.uses_str_helpers = True
            self.uses_file_io = True
            path = self.gen_expr(stmt.path, scope)
            new_name = self.gen_expr(stmt.new_name, scope)
            return [f"{pad}_meme_rename_file({path}, {new_name});"]

        if isinstance(stmt, DeleteFileStmt):
            self.uses_str_helpers = True
            self.uses_file_io = True
            path = self.gen_expr(stmt.path, scope)
            return [f"{pad}_meme_delete_file({path});"]

        if isinstance(stmt, CreateDirectoryStmt):
            self.uses_str_helpers = True
            self.uses_file_io = True
            path = self.gen_expr(stmt.path, scope)
            return [f"{pad}_meme_create_directory({path});"]

        if isinstance(stmt, ChangeDirStmt):
            self.uses_str_helpers = True
            self.uses_change_dir = True
            path = self.gen_expr(stmt.path, scope, "String")
            return [f"{pad}_meme_change_dir({path});"]

        if isinstance(stmt, SetEnvVarStmt):
            self.uses_set_env_var = True
            vn = self.gen_expr(stmt.var_name, scope, "String")
            val = self.gen_expr(stmt.value, scope, "String")
            return [f"{pad}_meme_set_env_var({vn}, {val});"]

        if isinstance(stmt, CallStmt):
            param_types = [p.param_type for p in self.func_params.get(stmt.func_name, [])]
            args: list[str] = []
            for i, a in enumerate(stmt.args):
                expected = param_types[i] if i < len(param_types) else None
                args.append(self.gen_expr(a, scope, expected))
            return [f"{pad}{_c_ident(stmt.func_name)}({', '.join(args)});"]

        if isinstance(stmt, (ImportStmt, TestBlockStmt)):
            return []

        raise NotImplementedError(f"Unsupported statement: {type(stmt).__name__}")

    def _fmt_function_name(self, meme_type: str) -> str:
        if meme_type == "Int":
            return "_meme_fmt_int"
        if meme_type == "Float":
            return "_meme_fmt_float"
        if meme_type == "Bool":
            return "_meme_fmt_bool"
        if meme_type == "String":
            return "_meme_fmt_string"
        if meme_type == "Bytes":
            return "_meme_fmt_bytes"
        if meme_type == "FloatBuffer":
            return "_meme_fmt_float_buffer"
        if meme_type.startswith("List<") and meme_type.endswith(">"):
            inner = meme_type[5:-1]
            return f"_meme_fmt_list_{_mangle_type(inner)}"
        if meme_type.startswith("Optional<") and meme_type.endswith(">"):
            inner = meme_type[9:-1]
            return f"_meme_fmt_opt_{_mangle_type(inner)}"
        map_t = _map_types_of(meme_type)
        if map_t is not None:
            return f"_meme_fmt_map_{_mangle_type(map_t[0])}_{_mangle_type(map_t[1])}"
        set_t = _set_types_of(meme_type)
        if set_t is not None:
            return f"_meme_fmt_set_{_mangle_type(set_t)}"
        return f"_meme_fmt_{_c_ident(meme_type)}"

    def gen_func(self, fn: FuncDefStmt) -> list[str]:
        self.func_returns[fn.name] = fn.return_type
        self.func_params[fn.name] = fn.params
        self.current_func_return = fn.return_type
        params = ", ".join(f"{_c_type(p.param_type)} {_c_ident(p.name)}" for p in fn.params)
        fn_scope = {p.name: p.param_type for p in fn.params}
        c_ret = _c_type(fn.return_type)
        lines = [f"{c_ret} {_c_ident(fn.name)}({params}) {{"]
        for p in fn.params:
            p_ident = _c_ident(p.name)
            lines.append(f"    (void){p_ident};")
            if (
                p.param_type.startswith("List<")
                or p.param_type == "Bytes"
                or p.param_type == "FloatBuffer"
                or p.param_type.startswith("Map<")
                or p.param_type.startswith("Set<")
                or p.param_type.startswith("Optional<")
                or p.param_type in self.records
            ):
                lines.append(f"    {p_ident} = {self._maybe_copy_val(p_ident, p.param_type)};")
        for ch in fn.body:
            lines.extend(self.gen_stmt(ch, fn_scope, indent=1))
        if fn.return_type != "Void" and not (fn.body and isinstance(fn.body[-1], ReturnStmt)):
            lines.append(f"    return ({c_ret}){{0}};")
        lines.append("}")
        self.current_func_return = None
        return lines

def _c_copy_expr(t: str, val: str, gen: _CGen) -> str:
    if t == "Bytes":
        return f"_meme_bytes_copy({val})"
    if t == "FloatBuffer":
        return f"_meme_fbuf_copy({val})"
    if t.startswith("List<") and t.endswith(">"):
        el_t = t[5:-1]
        return f"_meme_list_{_mangle_type(el_t)}_copy({val})"
    if t.startswith("Map<") and t.endswith(">"):
        mt = _map_types_of(t)
        if mt:
            return f"_meme_map_{_mangle_type(mt[0])}_{_mangle_type(mt[1])}_copy({val})"
    if t.startswith("Set<") and t.endswith(">"):
        st = _set_types_of(t)
        if st:
            return f"_meme_set_{_mangle_type(st)}_copy({val})"
    if t in gen.records:
        return f"{_c_ident(t)}_copy({val})"
    if t.startswith("Optional<") and t.endswith(">"):
        inner = t[9:-1]
        return f"_meme_opt_{_mangle_type(inner)}_copy({val})"
    return val


def _c_checked_grow_lines(ptr_expr: str, cap_expr: str, c_elem: str, indent: str = "        ") -> list[str]:
    """Emit overflow- and NULL-checked doubling realloc for a C dynamic array."""
    return [
        f"{indent}if ({cap_expr} > INT64_MAX / 2) {{ printf(\"Error: out of memory\\n\"); exit(1); }}",
        f"{indent}int64_t _ncap = {cap_expr} == 0 ? 4 : {cap_expr} * 2;",
        f"{indent}if ((uint64_t)_ncap > SIZE_MAX / sizeof({c_elem})) {{ printf(\"Error: out of memory\\n\"); exit(1); }}",
        f"{indent}{c_elem}* _ndata = ({c_elem}*)realloc({ptr_expr}, sizeof({c_elem}) * (size_t)_ncap);",
        f"{indent}if (!_ndata) {{ printf(\"Error: out of memory\\n\"); exit(1); }}",
        f"{indent}{ptr_expr} = _ndata;",
        f"{indent}{cap_expr} = _ncap;",
    ]


def _sort_records_by_deps(records: list[RecordDefStmt]) -> list[RecordDefStmt]:
    rec_by_name = {r.name: r for r in records}
    deps: dict[str, set[str]] = {r.name: set() for r in records}
    for r in records:
        for f in r.fields:
            if f.field_type in rec_by_name:
                deps[r.name].add(f.field_type)
            elif f.field_type.startswith("Map<") and f.field_type.endswith(">"):
                mt = _map_types_of(f.field_type)
                if mt:
                    if mt[0] in rec_by_name:
                        deps[r.name].add(mt[0])
                    if mt[1] in rec_by_name:
                        deps[r.name].add(mt[1])
    sorted_recs: list[RecordDefStmt] = []
    visited: set[str] = set()
    visiting: set[str] = set()

    def visit(name: str) -> None:
        if name in visited:
            return
        if name in visiting:
            return
        visiting.add(name)
        for dep in sorted(deps.get(name, set())):
            if dep in rec_by_name:
                visit(dep)
        visiting.remove(name)
        visited.add(name)
        sorted_recs.append(rec_by_name[name])

    for r in records:
        if r.name not in visited:
            visit(r.name)
    return sorted_recs


def _emit_list_struct(el_t: str) -> list[str]:
    m_type = _mangle_type(el_t)
    c_elem = _c_type(el_t)
    return [
        f"// List<{el_t}>",
        "typedef struct {",
        f"    {c_elem}* data;",
        "    int64_t len;",
        "    int64_t cap;",
        "    int64_t* rc;",
        f"}} meme_list_{m_type};",
    ]


def _emit_list_proto(el_t: str, gen: _CGen) -> list[str]:
    m_type = _mangle_type(el_t)
    c_elem = _c_type(el_t)
    is_sortable = el_t in ("Int", "Float", "String", "Bool")
    sort_proto: list[str] = []
    if is_sortable:
        sort_proto.extend([
            f"static void _meme_merge_sort_{m_type}({c_elem}* arr, {c_elem}* temp, int64_t left, int64_t right, bool desc);",
            f"static inline void _meme_list_{m_type}_sort(meme_list_{m_type}* l, bool desc);",
        ])
    return [
        f"static inline meme_list_{m_type} _meme_list_{m_type}_new(void);",
        f"static inline meme_list_{m_type} _meme_list_{m_type}_create(int64_t count, {c_elem} const* items);",
        f"static inline meme_list_{m_type} _meme_list_{m_type}_copy(meme_list_{m_type} l);",
        f"static inline void _meme_list_{m_type}_detach(meme_list_{m_type}* l);",
        f"static inline void _meme_list_{m_type}_append(meme_list_{m_type}* l, {c_elem} val);",
        f"static inline void _meme_list_{m_type}_insert(meme_list_{m_type}* l, int64_t idx, {c_elem} val);",
        f"static inline {c_elem} _meme_list_{m_type}_get(meme_list_{m_type} l, int64_t idx);",
        f"static inline void _meme_list_{m_type}_set(meme_list_{m_type}* l, int64_t idx, {c_elem} val);",
        f"static inline void _meme_list_{m_type}_remove(meme_list_{m_type}* l, int64_t idx);",
        f"static inline void _meme_list_{m_type}_remove_last(meme_list_{m_type}* l);",
        f"static inline const char* _meme_fmt_list_{m_type}(meme_list_{m_type} l);",
        f"static inline bool _meme_list_{m_type}_eq(meme_list_{m_type} a, meme_list_{m_type} b);",
        *sort_proto,
    ]


def _emit_list_body(el_t: str, gen: _CGen) -> list[str]:
    m_type = _mangle_type(el_t)
    c_elem = _c_type(el_t)
    is_sortable = el_t in ("Int", "Float", "String", "Bool")
    elem_fmt_call = gen._fmt_function_name(el_t)

    if el_t == "String":
        elem_eq = '(strcmp(a.data[i] ? a.data[i] : "", b.data[i] ? b.data[i] : "") == 0)'
    elif el_t == "Bytes":
        elem_eq = "_meme_bytes_eq(a.data[i], b.data[i])"
    elif el_t == "FloatBuffer":
        elem_eq = "_meme_fbuf_eq(a.data[i], b.data[i])"
    elif el_t in gen.records:
        elem_eq = f"{_c_ident(el_t)}_eq(a.data[i], b.data[i])"
    elif el_t.startswith("List<") and el_t.endswith(">"):
        inner_m = _mangle_type(el_t[5:-1])
        elem_eq = f"_meme_list_{inner_m}_eq(a.data[i], b.data[i])"
    elif el_t.startswith("Map<") and el_t.endswith(">"):
        inner_map = _map_types_of(el_t)
        inner_m = f"{_mangle_type(inner_map[0])}_{_mangle_type(inner_map[1])}" if inner_map else "unknown"
        elem_eq = f"_meme_map_{inner_m}_eq(a.data[i], b.data[i])"
    elif el_t.startswith("Set<") and el_t.endswith(">"):
        st = _set_types_of(el_t)
        elem_eq = f"_meme_set_{_mangle_type(st)}_eq(a.data[i], b.data[i])"
    elif el_t.startswith("Optional<") and el_t.endswith(">"):
        inner_m = _mangle_type(el_t[9:-1])
        elem_eq = f"_meme_opt_{inner_m}_eq(a.data[i], b.data[i])"
    else:
        elem_eq = "(a.data[i] == b.data[i])"

    detach_copy_expr = _c_copy_expr(el_t, "l->data[i]", gen)
    if detach_copy_expr == "l->data[i]":
        detach_copy_block = [f"        if (l->len > 0 && l->data) {{ memcpy(nd, l->data, sizeof({c_elem}) * l->len); }}"]
    else:
        detach_copy_block = [
            "        if (l->len > 0 && l->data) {",
            f"            for (int64_t i = 0; i < l->len; ++i) {{ nd[i] = {detach_copy_expr}; }}",
            "        }",
        ]
    create_copy_expr = _c_copy_expr(el_t, "items[i]", gen)
    if create_copy_expr == "items[i]":
        create_copy_lines = [f"    if (count > 0 && items) {{ memcpy(l.data, items, sizeof({c_elem}) * (size_t)count); }}"]
    else:
        create_copy_lines = [
            "    if (count > 0 && items) {",
            f"        for (int64_t i = 0; i < count; ++i) {{ l.data[i] = {create_copy_expr}; }}",
            "    }",
        ]
    val_copy_expr = _c_copy_expr(el_t, "val", gen)
    get_copy_expr = _c_copy_expr(el_t, "l.data[idx]", gen)

    list_lines = [
        f"static inline meme_list_{m_type} _meme_list_{m_type}_new(void) {{",
        f"    meme_list_{m_type} l;",
        "    l.data = NULL; l.len = 0; l.cap = 0; l.rc = NULL;",
        "    return l;",
        "}",
        f"static inline meme_list_{m_type} _meme_list_{m_type}_create(int64_t count, {c_elem} const* items) {{",
        f"    meme_list_{m_type} l;",
        "    l.len = count;",
        "    l.cap = count > 0 ? count : 4;",
        f"    if (count < 0 || (uint64_t)l.cap > SIZE_MAX / sizeof({c_elem})) {{ printf(\"Error: out of memory\\n\"); exit(1); }}",
        f"    l.data = ({c_elem}*)malloc(sizeof({c_elem}) * (size_t)l.cap);",
        "    l.rc = (int64_t*)malloc(sizeof(int64_t));",
        '    if (!l.data || !l.rc) { printf("Error: out of memory\\n"); exit(1); }',
        "    *l.rc = 1;",
        *create_copy_lines,
        "    return l;",
        "}",
        f"static inline meme_list_{m_type} _meme_list_{m_type}_copy(meme_list_{m_type} l) {{",
        "    if (l.rc) { (*l.rc)++; }",
        "    return l;",
        "}",
        f"static inline void _meme_list_{m_type}_detach(meme_list_{m_type}* l) {{",
        "    if (l->rc && *l->rc > 1) {",
        "        (*l->rc)--;",
        "        int64_t new_cap = l->len > 0 ? l->len : 4;",
        f"        if ((uint64_t)new_cap > SIZE_MAX / sizeof({c_elem})) {{ printf(\"Error: out of memory\\n\"); exit(1); }}",
        f"        {c_elem}* nd = ({c_elem}*)malloc(sizeof({c_elem}) * (size_t)new_cap);",
        "        int64_t* nrc = (int64_t*)malloc(sizeof(int64_t));",
        '        if (!nd || !nrc) { printf("Error: out of memory\\n"); exit(1); }',
        "        *nrc = 1;",
        *detach_copy_block,
        "        l->data = nd;",
        "        l->cap = new_cap;",
        "        l->rc = nrc;",
        "    } else if (!l->rc && l->data) {",
        "        l->rc = (int64_t*)malloc(sizeof(int64_t));",
        '        if (!l->rc) { printf("Error: out of memory\\n"); exit(1); }',
        "        *l->rc = 1;",
        "    }",
        "}",
        f"static inline void _meme_list_{m_type}_append(meme_list_{m_type}* l, {c_elem} val) {{",
        f"    _meme_list_{m_type}_detach(l);",
        "    if (l->len >= l->cap) {",
        *_c_checked_grow_lines("l->data", "l->cap", c_elem),
        "        if (!l->rc) {",
        "            l->rc = (int64_t*)malloc(sizeof(int64_t));",
        '            if (!l->rc) { printf("Error: out of memory\\n"); exit(1); }',
        "            *l->rc = 1;",
        "        }",
        "    }",
        f"    l->data[l->len++] = {val_copy_expr};",
        "}",
        f"static inline void _meme_list_{m_type}_insert(meme_list_{m_type}* l, int64_t idx, {c_elem} val) {{",
        f"    _meme_list_{m_type}_detach(l);",
        "    if (idx < 0) idx = 0;",
        "    if (idx > l->len) idx = l->len;",
        "    if (l->len >= l->cap) {",
        *_c_checked_grow_lines("l->data", "l->cap", c_elem),
        "        if (!l->rc) {",
        "            l->rc = (int64_t*)malloc(sizeof(int64_t));",
        '            if (!l->rc) { printf("Error: out of memory\\n"); exit(1); }',
        "            *l->rc = 1;",
        "        }",
        "    }",
        "    for (int64_t i = l->len; i > idx; --i) l->data[i] = l->data[i - 1];",
        f"    l->data[idx] = {val_copy_expr};",
        "    l->len++;",
        "}",
        f"static inline {c_elem} _meme_list_{m_type}_get(meme_list_{m_type} l, int64_t idx) {{",
        "    if (idx < 0 || idx >= l.len) {",
        '        printf("Error: list index out of range\\n");',
        "        exit(1);",
        "    }",
        f"    return {get_copy_expr};",
        "}",
        f"static inline void _meme_list_{m_type}_set(meme_list_{m_type}* l, int64_t idx, {c_elem} val) {{",
        "    if (idx < 0 || idx >= l->len) {",
        '        printf("Error: list index out of range\\n");',
        "        exit(1);",
        "    }",
        f"    _meme_list_{m_type}_detach(l);",
        f"    l->data[idx] = {val_copy_expr};",
        "}",
        f"static inline {c_elem}* _meme_list_{m_type}_ptr(meme_list_{m_type}* l, int64_t idx) {{",
        "    if (idx < 0 || idx >= l->len) {",
        '        printf("Error: list index out of range\\n");',
        "        exit(1);",
        "    }",
        f"    _meme_list_{m_type}_detach(l);",
        "    return &l->data[idx];",
        "}",
        f"static inline void _meme_list_{m_type}_remove(meme_list_{m_type}* l, int64_t idx) {{",
        "    if (idx < 0 || idx >= l->len) {",
        '        printf("Error: list index out of range\\n");',
        "        exit(1);",
        "    }",
        f"    _meme_list_{m_type}_detach(l);",
        "    for (int64_t i = idx; i < l->len - 1; ++i) l->data[i] = l->data[i + 1];",
        "    l->len--;",
        "}",
        f"static inline void _meme_list_{m_type}_remove_last(meme_list_{m_type}* l) {{",
        "    if (l->len <= 0) {",
        '        printf("Error: list index out of range\\n");',
        "        exit(1);",
        "    }",
        f"    _meme_list_{m_type}_detach(l);",
        "    l->len--;",
        "}",
        f"static inline const char* _meme_fmt_list_{m_type}(meme_list_{m_type} l) {{",
        "    _MemeSB sb = _meme_sb_new();",
        "    _meme_sb_append_char(&sb, '[');",
        "    for (int64_t i = 0; i < l.len; ++i) {",
        '        if (i > 0) _meme_sb_append(&sb, ", ");',
        f"        _meme_sb_append(&sb, {elem_fmt_call}(l.data[i]));",
        "    }",
        "    _meme_sb_append_char(&sb, ']');",
        "    return sb.data;",
        "}",
        f"static inline bool _meme_list_{m_type}_eq(meme_list_{m_type} a, meme_list_{m_type} b) {{",
        "    if (a.len != b.len) return false;",
        "    for (int64_t i = 0; i < a.len; ++i) {",
        f"        if (!{elem_eq}) return false;",
        "    }",
        "    return true;",
        "}",
    ]

    if is_sortable:
        cmp_fn = f"_cmp_{el_t}"
        list_lines.extend([
            f"static void _meme_merge_sort_{m_type}({c_elem}* arr, {c_elem}* temp, int64_t left, int64_t right, bool desc) {{",
            "    if (left >= right) return;",
            "    int64_t mid = left + (right - left) / 2;",
            f"    _meme_merge_sort_{m_type}(arr, temp, left, mid, desc);",
            f"    _meme_merge_sort_{m_type}(arr, temp, mid + 1, right, desc);",
            "    int64_t i = left, j = mid + 1, k = left;",
            "    while (i <= mid && j <= right) {",
            f"        bool take_left = !desc ? ({cmp_fn}(arr[i], arr[j]) <= 0) : ({cmp_fn}(arr[i], arr[j]) >= 0);",
            "        if (take_left) temp[k++] = arr[i++];",
            "        else temp[k++] = arr[j++];",
            "    }",
            "    while (i <= mid) temp[k++] = arr[i++];",
            "    while (j <= right) temp[k++] = arr[j++];",
            "    for (i = left; i <= right; i++) arr[i] = temp[i];",
            "}",
            f"static inline void _meme_list_{m_type}_sort(meme_list_{m_type}* l, bool desc) {{",
            "    if (l->len <= 1) return;",
            f"    _meme_list_{m_type}_detach(l);",
            f"    if ((uint64_t)l->len > SIZE_MAX / sizeof({c_elem})) {{ printf(\"Error: out of memory\\n\"); exit(1); }}",
            f"    {c_elem}* temp = ({c_elem}*)malloc(sizeof({c_elem}) * (size_t)l->len);",
            '    if (!temp) { printf("Error: out of memory\\n"); exit(1); }',
            f"    _meme_merge_sort_{m_type}(l->data, temp, 0, l->len - 1, desc);",
            "    free(temp);",
            "}",
        ])
    return list_lines


def _emit_map_struct(k_t: str, v_t: str) -> list[str]:
    m_type = f"{_mangle_type(k_t)}_{_mangle_type(v_t)}"
    c_k_t = _c_type(k_t)
    c_v_t = _c_type(v_t)
    return [
        f"// Map<{k_t}, {v_t}>",
        "typedef struct {",
        f"    {c_k_t} key;",
        f"    {c_v_t} value;",
        f"}} meme_entry_{m_type};",
        "typedef struct {",
        f"    meme_entry_{m_type}* data;",
        "    int64_t len;",
        "    int64_t cap;",
        f"}} meme_map_{m_type};",
    ]


def _emit_map_proto(k_t: str, v_t: str, gen: _CGen) -> list[str]:
    m_type = f"{_mangle_type(k_t)}_{_mangle_type(v_t)}"
    c_k_t = _c_type(k_t)
    c_v_t = _c_type(v_t)
    return [
        f"static inline meme_map_{m_type} _meme_map_{m_type}_new(void);",
        f"static inline meme_map_{m_type} _meme_map_{m_type}_copy(meme_map_{m_type} m);",
        f"static inline int64_t _meme_map_{m_type}_find(const meme_map_{m_type}* m, {c_k_t} key);",
        f"static inline void _meme_map_{m_type}_set(meme_map_{m_type}* m, {c_k_t} key, {c_v_t} value);",
        f"static inline bool _meme_map_{m_type}_has_key(meme_map_{m_type} m, {c_k_t} key);",
        f"static inline {c_v_t} _meme_map_{m_type}_get(meme_map_{m_type} m, {c_k_t} key);",
        f"static inline {c_v_t} _meme_map_{m_type}_get_default(meme_map_{m_type} m, {c_k_t} key, {c_v_t} default_val);",
        f"static inline meme_map_{m_type} _meme_map_{m_type}_literal(int64_t count, const meme_entry_{m_type}* entries);",
        f"static inline const char* _meme_fmt_map_{m_type}(meme_map_{m_type} m);",
        f"static inline bool _meme_map_{m_type}_eq(meme_map_{m_type} a, meme_map_{m_type} b);",
    ]


def _emit_map_body(k_t: str, v_t: str, gen: _CGen) -> list[str]:
    m_type = f"{_mangle_type(k_t)}_{_mangle_type(v_t)}"
    c_k_t = _c_type(k_t)
    c_v_t = _c_type(v_t)
    cmp_fn = f"_cmp_{k_t}"
    k_fmt_call = gen._fmt_function_name(k_t)
    v_fmt_call = gen._fmt_function_name(v_t)

    if v_t == "String":
        val_eq = '(strcmp(a.data[i].value ? a.data[i].value : "", b.data[i].value ? b.data[i].value : "") == 0)'
    elif v_t == "Bytes":
        val_eq = "_meme_bytes_eq(a.data[i].value, b.data[i].value)"
    elif v_t == "FloatBuffer":
        val_eq = "_meme_fbuf_eq(a.data[i].value, b.data[i].value)"
    elif v_t in gen.records:
        val_eq = f"{_c_ident(v_t)}_eq(a.data[i].value, b.data[i].value)"
    elif v_t.startswith("List<") and v_t.endswith(">"):
        el_t = v_t[5:-1]
        val_eq = f"_meme_list_{_mangle_type(el_t)}_eq(a.data[i].value, b.data[i].value)"
    elif v_t.startswith("Map<") and v_t.endswith(">"):
        mt = _map_types_of(v_t)
        m_k = _mangle_type(mt[0]) if mt else "Int"
        m_v = _mangle_type(mt[1]) if mt else "String"
        val_eq = f"_meme_map_{m_k}_{m_v}_eq(a.data[i].value, b.data[i].value)"
    elif v_t.startswith("Set<") and v_t.endswith(">"):
        st = _set_types_of(v_t)
        val_eq = f"_meme_set_{_mangle_type(st)}_eq(a.data[i].value, b.data[i].value)"
    elif v_t.startswith("Optional<") and v_t.endswith(">"):
        inner = v_t[9:-1]
        val_eq = f"_meme_opt_{_mangle_type(inner)}_eq(a.data[i].value, b.data[i].value)"
    else:
        val_eq = "(a.data[i].value == b.data[i].value)"

    k_copy = _c_copy_expr(k_t, "m.data[i].key", gen)
    v_copy = _c_copy_expr(v_t, "m.data[i].value", gen)
    if k_copy == "m.data[i].key" and v_copy == "m.data[i].value":
        copy_block = [f"    if (m.len > 0 && m.data) {{ memcpy(res.data, m.data, sizeof(meme_entry_{m_type}) * m.len); }}"]
    else:
        copy_block = [
            "    if (m.len > 0 && m.data) {",
            "        for (int64_t i = 0; i < m.len; ++i) {",
            f"            res.data[i].key = {k_copy};",
            f"            res.data[i].value = {v_copy};",
            "        }",
            "    }",
        ]

    return [
        f"static inline meme_map_{m_type} _meme_map_{m_type}_new(void) {{",
        f"    meme_map_{m_type} m;",
        "    m.data = NULL; m.len = 0; m.cap = 0;",
        "    return m;",
        "}",
        f"static inline meme_map_{m_type} _meme_map_{m_type}_copy(meme_map_{m_type} m) {{",
        f"    meme_map_{m_type} res;",
        "    res.len = m.len;",
        "    res.cap = m.len > 0 ? m.len : 4;",
        f"    if ((uint64_t)res.cap > SIZE_MAX / sizeof(meme_entry_{m_type})) {{ printf(\"Error: out of memory\\n\"); exit(1); }}",
        f"    res.data = (meme_entry_{m_type}*)malloc(sizeof(meme_entry_{m_type}) * (size_t)res.cap);",
        '    if (!res.data) { printf("Error: out of memory\\n"); exit(1); }',
        *copy_block,
        "    return res;",
        "}",
        f"static inline int64_t _meme_map_{m_type}_find(const meme_map_{m_type}* m, {c_k_t} key) {{",
        "    int64_t lo = 0, hi = m->len - 1;",
        "    while (lo <= hi) {",
        "        int64_t mid = lo + (hi - lo) / 2;",
        f"        int cmp = {cmp_fn}(m->data[mid].key, key);",
        "        if (cmp == 0) return mid;",
        "        if (cmp < 0) lo = mid + 1;",
        "        else hi = mid - 1;",
        "    }",
        "    return -1 - lo;",
        "}",
        f"static inline void _meme_map_{m_type}_set(meme_map_{m_type}* m, {c_k_t} key, {c_v_t} value) {{",
        f"    int64_t idx = _meme_map_{m_type}_find(m, key);",
        "    if (idx >= 0) {",
        f"        m->data[idx].value = {_c_copy_expr(v_t, 'value', gen)};",
        "    } else {",
        "        int64_t ins = -1 - idx;",
        "        if (m->len >= m->cap) {",
        *_c_checked_grow_lines("m->data", "m->cap", f"meme_entry_{m_type}"),
        "        }",
        "        for (int64_t i = m->len; i > ins; --i) m->data[i] = m->data[i - 1];",
        f"        m->data[ins].key = {_c_copy_expr(k_t, 'key', gen)};",
        f"        m->data[ins].value = {_c_copy_expr(v_t, 'value', gen)};",
        "        m->len++;",
        "    }",
        "}",
        f"static inline bool _meme_map_{m_type}_has_key(meme_map_{m_type} m, {c_k_t} key) {{",
        f"    return _meme_map_{m_type}_find(&m, key) >= 0;",
        "}",
        f"static inline {c_v_t} _meme_map_{m_type}_get(meme_map_{m_type} m, {c_k_t} key) {{",
        f"    int64_t idx = _meme_map_{m_type}_find(&m, key);",
        "    if (idx < 0) {",
        '        printf("Error: key not found in map\\n");',
        "        exit(1);",
        "    }",
        f"    return {_c_copy_expr(v_t, 'm.data[idx].value', gen)};",
        "}",
        f"static inline {c_v_t} _meme_map_{m_type}_get_default(meme_map_{m_type} m, {c_k_t} key, {c_v_t} default_val) {{",
        f"    int64_t idx = _meme_map_{m_type}_find(&m, key);",
        f"    if (idx >= 0) return {_c_copy_expr(v_t, 'm.data[idx].value', gen)};",
        f"    return {_c_copy_expr(v_t, 'default_val', gen)};",
        "}",
        f"static inline meme_map_{m_type} _meme_map_{m_type}_literal(int64_t count, const meme_entry_{m_type}* entries) {{",
        f"    meme_map_{m_type} res = _meme_map_{m_type}_new();",
        "    for (int64_t i = 0; i < count; ++i) {",
        f"        _meme_map_{m_type}_set(&res, entries[i].key, entries[i].value);",
        "    }",
        "    return res;",
        "}",
        f"static inline const char* _meme_fmt_map_{m_type}(meme_map_{m_type} m) {{",
        "    _MemeSB sb = _meme_sb_new();",
        "    _meme_sb_append_char(&sb, '{');",
        "    for (int64_t i = 0; i < m.len; ++i) {",
        '        if (i > 0) _meme_sb_append(&sb, ", ");',
        f"        _meme_sb_append(&sb, {k_fmt_call}(m.data[i].key));",
        '        _meme_sb_append(&sb, ": ");',
        f"        _meme_sb_append(&sb, {v_fmt_call}(m.data[i].value));",
        "    }",
        "    _meme_sb_append_char(&sb, '}');",
        "    return sb.data;",
        "}",
        f"static inline bool _meme_map_{m_type}_eq(meme_map_{m_type} a, meme_map_{m_type} b) {{",
        "    if (a.len != b.len) return false;",
        "    for (int64_t i = 0; i < a.len; ++i) {",
        f"        if ({cmp_fn}(a.data[i].key, b.data[i].key) != 0) return false;",
        f"        if (!{val_eq}) return false;",
        "    }",
        "    return true;",
        "}",
    ]


def _emit_set_struct(el_t: str) -> list[str]:
    m_type = _mangle_type(el_t)
    c_el = _c_type(el_t)
    return [
        f"// Set<{el_t}>",
        "typedef struct {",
        f"    {c_el}* data;",
        "    int64_t len;",
        "    int64_t cap;",
        f"}} meme_set_{m_type};",
    ]


def _emit_set_proto(el_t: str, gen: _CGen) -> list[str]:
    m_type = _mangle_type(el_t)
    c_el = _c_type(el_t)
    cmp_proto: list[str] = []
    if el_t in gen.records:
        cmp_proto.append(f"static inline int _meme_set_cmp_{m_type}({_c_ident(el_t)} a, {_c_ident(el_t)} b);")
    return [
        *cmp_proto,
        f"static inline meme_set_{m_type} _meme_set_{m_type}_new(void);",
        f"static inline meme_set_{m_type} _meme_set_{m_type}_literal(int64_t count, {c_el} const* items);",
        f"static inline int64_t _meme_set_{m_type}_find(const meme_set_{m_type}* s, {c_el} val);",
        f"static inline void _meme_set_{m_type}_add(meme_set_{m_type}* s, {c_el} val);",
        f"static inline void _meme_set_{m_type}_remove(meme_set_{m_type}* s, {c_el} val);",
        f"static inline bool _meme_set_{m_type}_contains(meme_set_{m_type} s, {c_el} val);",
        f"static inline meme_set_{m_type} _meme_set_{m_type}_copy(meme_set_{m_type} s);",
        f"static inline const char* _meme_set_{m_type}_fmt(meme_set_{m_type} s);",
        f"static inline const char* _meme_fmt_set_{m_type}(meme_set_{m_type} s);",
        f"static inline bool _meme_set_{m_type}_eq(meme_set_{m_type} a, meme_set_{m_type} b);",
    ]


def _emit_set_body(el_t: str, gen: _CGen) -> list[str]:
    m_type = _mangle_type(el_t)
    c_el = _c_type(el_t)
    fmt_call = gen._fmt_function_name(el_t)
    if el_t == "String":
        elem_eq = '(strcmp(a.data[i] ? a.data[i] : "", b.data[i] ? b.data[i] : "") == 0)'
    elif el_t in gen.records:
        elem_eq = f"{_c_ident(el_t)}_eq(a.data[i], b.data[i])"
    elif el_t.startswith("List<") and el_t.endswith(">"):
        inner = el_t[5:-1]
        elem_eq = f"_meme_list_{_mangle_type(inner)}_eq(a.data[i], b.data[i])"
    elif el_t.startswith("Map<") and el_t.endswith(">"):
        mt = _map_types_of(el_t)
        m_k = _mangle_type(mt[0]) if mt else "Int"
        m_v = _mangle_type(mt[1]) if mt else "String"
        elem_eq = f"_meme_map_{m_k}_{m_v}_eq(a.data[i], b.data[i])"
    elif el_t.startswith("Set<") and el_t.endswith(">"):
        inner = _set_types_of(el_t)
        elem_eq = f"_meme_set_{_mangle_type(inner)}_eq(a.data[i], b.data[i])"
    elif el_t.startswith("Optional<") and el_t.endswith(">"):
        inner = el_t[9:-1]
        elem_eq = f"_meme_opt_{_mangle_type(inner)}_eq(a.data[i], b.data[i])"
    else:
        elem_eq = "(a.data[i] == b.data[i])"

    if el_t in gen.records:
        cmp_fn = f"_meme_set_cmp_{m_type}"
        field_cmps: list[str] = []
        for f_name, f_type in gen.records[el_t].items():
            f_ident = _c_ident(f_name)
            if f_type == "String":
                field_cmps.append(
                    f'    {{ int _c = strcmp((a.{f_ident} ? a.{f_ident} : ""), (b.{f_ident} ? b.{f_ident} : "")); if (_c != 0) return _c; }}'
                )
            elif f_type in ("Int", "Float", "Bool"):
                field_cmps.append(
                    f'    {{ if (a.{f_ident} != b.{f_ident}) return (a.{f_ident} > b.{f_ident}) - (a.{f_ident} < b.{f_ident}); }}'
                )
            elif f_type.startswith("Optional<"):
                field_cmps.append(
                    f'    {{ if (a.{f_ident}.present != b.{f_ident}.present) return a.{f_ident}.present ? 1 : -1; }}'
                )
                if f_type.startswith("Optional<List<"):
                    continue
                inner_v_t = f_type[9:-1]
                if inner_v_t == "String":
                    field_cmps.append(
                        f'    {{ if (a.{f_ident}.present) {{ int _c = strcmp(a.{f_ident}.value, b.{f_ident}.value); if (_c != 0) return _c; }} }}'
                    )
                elif inner_v_t in ("Int", "Float", "Bool"):
                    field_cmps.append(
                        f'    {{ if (a.{f_ident}.present && a.{f_ident}.value != b.{f_ident}.value) return (a.{f_ident}.value > b.{f_ident}.value) - (a.{f_ident}.value < b.{f_ident}.value); }}'
                    )
        cmp_lines = [
            f"static inline int _meme_set_cmp_{m_type}({_c_ident(el_t)} a, {_c_ident(el_t)} b) {{",
            *field_cmps,
            "    return 0;",
            "}",
        ]
    else:
        cmp_fn = f"_cmp_{el_t}"
        cmp_lines = []

    copy_expr = _c_copy_expr(el_t, "s.data[i]", gen)
    if copy_expr == "s.data[i]":
        copy_block = [f"    if (s.len > 0 && s.data) {{ memcpy(res.data, s.data, sizeof({c_el}) * s.len); }}"]
    else:
        copy_block = [
            "    if (s.len > 0 && s.data) {",
            f"        for (int64_t i = 0; i < s.len; ++i) {{ res.data[i] = {copy_expr}; }}",
            "    }",
        ]

    return [
        *cmp_lines,
        f"static inline meme_set_{m_type} _meme_set_{m_type}_new(void) {{",
        f"    meme_set_{m_type} s = {{ .data = NULL, .len = 0, .cap = 0 }};",
        "    return s;",
        "}",
        f"static inline int64_t _meme_set_{m_type}_find(const meme_set_{m_type}* s, {c_el} val) {{",
        "    int64_t lo = 0, hi = s->len - 1;",
        "    while (lo <= hi) {",
        "        int64_t mid = lo + (hi - lo) / 2;",
        f"        int cmp = {cmp_fn}(s->data[mid], val);",
        "        if (cmp == 0) return mid;",
        "        if (cmp < 0) lo = mid + 1;",
        "        else hi = mid - 1;",
        "    }",
        "    return -1 - lo;",
        "}",
        f"static inline void _meme_set_{m_type}_add(meme_set_{m_type}* s, {c_el} val) {{",
        f"    int64_t idx = _meme_set_{m_type}_find(s, val);",
        "    if (idx >= 0) return;",
        "    int64_t ins = -1 - idx;",
        "    if (s->len >= s->cap) {",
        *_c_checked_grow_lines("s->data", "s->cap", c_el, indent="        "),
        "    }",
        "    for (int64_t i = s->len; i > ins; --i) s->data[i] = s->data[i - 1];",
        f"    s->data[ins] = {_c_copy_expr(el_t, 'val', gen)};",
        "    s->len++;",
        "}",
        f"static inline meme_set_{m_type} _meme_set_{m_type}_literal(int64_t count, {c_el} const* items) {{",
        f"    meme_set_{m_type} s = _meme_set_{m_type}_new();",
        "    for (int64_t i = 0; i < count; ++i) {",
        f"        _meme_set_{m_type}_add(&s, items[i]);",
        "    }",
        "    return s;",
        "}",
        f"static inline void _meme_set_{m_type}_remove(meme_set_{m_type}* s, {c_el} val) {{",
        f"    int64_t idx = _meme_set_{m_type}_find(s, val);",
        "    if (idx < 0) return;",
        "    for (int64_t i = idx; i < s->len - 1; ++i) s->data[i] = s->data[i + 1];",
        "    s->len--;",
        "}",
        f"static inline bool _meme_set_{m_type}_contains(meme_set_{m_type} s, {c_el} val) {{",
        f"    return _meme_set_{m_type}_find(&s, val) >= 0;",
        "}",
        f"static inline meme_set_{m_type} _meme_set_{m_type}_copy(meme_set_{m_type} s) {{",
        f"    meme_set_{m_type} res;",
        "    res.len = s.len;",
        "    res.cap = s.len > 0 ? s.len : 4;",
        f"    if ((uint64_t)res.cap > SIZE_MAX / sizeof({c_el})) {{ printf(\"Error: out of memory\\n\"); exit(1); }}",
        f"    res.data = ({c_el}*)malloc(sizeof({c_el}) * (size_t)res.cap);",
        '    if (!res.data) { printf("Error: out of memory\\n"); exit(1); }',
        *copy_block,
        "    return res;",
        "}",
        f"static inline const char* _meme_set_{m_type}_fmt(meme_set_{m_type} s) {{",
        "    _MemeSB sb = _meme_sb_new();",
        '    _meme_sb_append(&sb, "{");',
        "    for (int64_t i = 0; i < s.len; ++i) {",
        '        if (i > 0) _meme_sb_append(&sb, ", ");',
        f"        _meme_sb_append(&sb, {fmt_call}(s.data[i]));",
        "    }",
        '    _meme_sb_append(&sb, "}");',
        "    return sb.data;",
        "}",
        f"static inline const char* _meme_fmt_set_{m_type}(meme_set_{m_type} s) {{",
        f"    return _meme_set_{m_type}_fmt(s);",
        "}",
        f"static inline bool _meme_set_{m_type}_eq(meme_set_{m_type} a, meme_set_{m_type} b) {{",
        "    if (a.len != b.len) return false;",
        "    for (int64_t i = 0; i < a.len; ++i) {",
        f"        if (!{elem_eq}) return false;",
        "    }",
        "    return true;",
        "}",
    ]


def _emit_opt_struct(inner: str, gen: _CGen | None = None) -> list[str]:
    m_type = _mangle_type(inner)
    if gen and inner in gen.records:
        c_inner = f"{_c_ident(inner)}*"
    else:
        c_inner = _c_type(inner)
    return [
        f"// Optional<{inner}>",
        "typedef struct {",
        "    bool present;",
        f"    {c_inner} value;",
        f"}} meme_opt_{m_type};",
    ]


def _emit_opt_proto(inner: str, gen: _CGen) -> list[str]:
    m_type = _mangle_type(inner)
    c_inner = _c_type(inner)
    return [
        f"static inline meme_opt_{m_type} _meme_opt_{m_type}_some({c_inner} val);",
        f"static inline {c_inner} _meme_opt_{m_type}_unwrap(meme_opt_{m_type} opt);",
        f"static inline meme_opt_{m_type} _meme_opt_{m_type}_copy(meme_opt_{m_type} opt);",
        f"static inline const char* _meme_fmt_opt_{m_type}(meme_opt_{m_type} opt);",
        f"static inline bool _meme_opt_{m_type}_eq(meme_opt_{m_type} a, meme_opt_{m_type} b);",
    ]


def _emit_opt_body(inner: str, gen: _CGen) -> list[str]:
    m_type = _mangle_type(inner)
    c_inner = _c_type(inner)
    inner_fmt_call = gen._fmt_function_name(inner)

    if inner in gen.records:
        r_id = _c_ident(inner)
        return [
            f"static inline meme_opt_{m_type} _meme_opt_{m_type}_some({c_inner} val) {{",
            f"    meme_opt_{m_type} o;",
            "    o.present = true;",
            f"    o.value = ({c_inner}*)malloc(sizeof({c_inner}));",
            '    if (!o.value) { printf("Error: out of memory\\n"); exit(1); }',
            f"    *o.value = {r_id}_copy(val);",
            "    return o;",
            "}",
            f"static inline {c_inner} _meme_opt_{m_type}_unwrap(meme_opt_{m_type} opt) {{",
            "    if (!opt.present || opt.value == NULL) {",
            '        printf("Unwrap failed: Optional value is nothing\\n");',
            "        exit(1);",
            "    }",
            f"    return {r_id}_copy(*opt.value);",
            "}",
            f"static inline meme_opt_{m_type} _meme_opt_{m_type}_copy(meme_opt_{m_type} opt) {{",
            "    if (!opt.present || opt.value == NULL) {",
            f"        meme_opt_{m_type} r = {{0}};",
            "        return r;",
            "    }",
            f"    meme_opt_{m_type} res;",
            "    res.present = true;",
            f"    res.value = ({c_inner}*)malloc(sizeof({c_inner}));",
            '    if (!res.value) { printf("Error: out of memory\\n"); exit(1); }',
            f"    *res.value = {r_id}_copy(*opt.value);",
            "    return res;",
            "}",
            f"static inline const char* _meme_fmt_opt_{m_type}(meme_opt_{m_type} opt) {{",
            f"    if (opt.present && opt.value != NULL) return {inner_fmt_call}(*opt.value);",
            '    return "None";',
            "}",
            f"static inline bool _meme_opt_{m_type}_eq(meme_opt_{m_type} a, meme_opt_{m_type} b) {{",
            "    if (a.present != b.present) return false;",
            "    if (!a.present) return true;",
            "    if (a.value == NULL || b.value == NULL) return a.value == b.value;",
            f"    return {r_id}_eq(*a.value, *b.value);",
            "}",
        ]
    elif inner == "String":
        val_eq = '(strcmp(a.value ? a.value : "", b.value ? b.value : "") == 0)'
    elif inner == "Bytes":
        val_eq = "_meme_bytes_eq(a.value, b.value)"
    elif inner == "FloatBuffer":
        val_eq = "_meme_fbuf_eq(a.value, b.value)"
    elif inner.startswith("List<") and inner.endswith(">"):
        el_t = inner[5:-1]
        val_eq = f"_meme_list_{_mangle_type(el_t)}_eq(a.value, b.value)"
    elif inner.startswith("Map<") and inner.endswith(">"):
        mt = _map_types_of(inner)
        m_k = _mangle_type(mt[0]) if mt else "Int"
        m_v = _mangle_type(mt[1]) if mt else "String"
        val_eq = f"_meme_map_{m_k}_{m_v}_eq(a.value, b.value)"
    elif inner.startswith("Set<") and inner.endswith(">"):
        st = _set_types_of(inner)
        val_eq = f"_meme_set_{_mangle_type(st)}_eq(a.value, b.value)"
    elif inner.startswith("Optional<") and inner.endswith(">"):
        inner_sub = inner[9:-1]
        val_eq = f"_meme_opt_{_mangle_type(inner_sub)}_eq(a.value, b.value)"
    else:
        val_eq = "(a.value == b.value)"

    some_copy = _c_copy_expr(inner, "val", gen)
    unwrap_copy = _c_copy_expr(inner, "opt.value", gen)
    copy_call = _c_copy_expr(inner, "opt.value", gen)

    return [
        f"static inline meme_opt_{m_type} _meme_opt_{m_type}_some({c_inner} val) {{",
        f"    meme_opt_{m_type} o;",
        f"    o.present = true; o.value = {some_copy};",
        "    return o;",
        "}",
        f"static inline {c_inner} _meme_opt_{m_type}_unwrap(meme_opt_{m_type} opt) {{",
        "    if (!opt.present) {",
        '        printf("Unwrap failed: Optional value is nothing\\n");',
        "        exit(1);",
        "    }",
        f"    return {unwrap_copy};",
        "}",
        f"static inline meme_opt_{m_type} _meme_opt_{m_type}_copy(meme_opt_{m_type} opt) {{",
        "    if (!opt.present) return opt;",
        f"    meme_opt_{m_type} res;",
        "    res.present = true;",
        f"    res.value = {copy_call};",
        "    return res;",
        "}",
        f"static inline const char* _meme_fmt_opt_{m_type}(meme_opt_{m_type} opt) {{",
        f"    if (opt.present) return {inner_fmt_call}(opt.value);",
        '    return "None";',
        "}",
        f"static inline bool _meme_opt_{m_type}_eq(meme_opt_{m_type} a, meme_opt_{m_type} b) {{",
        "    if (a.present != b.present) return false;",
        "    if (!a.present) return true;",
        f"    return {val_eq};",
        "}",
    ]


def _emit_record_decl(r: RecordDefStmt, gen: _CGen) -> list[str]:
    r_ident = _c_ident(r.name)
    lines = [f"struct {r_ident} {{"]
    for f in r.fields:
        lines.append(f"    {_c_type(f.field_type)} {_c_ident(f.name)};")
    lines.append("};")
    return lines


def _emit_record_proto(r: RecordDefStmt, gen: _CGen) -> list[str]:
    r_ident = _c_ident(r.name)
    return [
        f"static inline bool {r_ident}_eq({r_ident} a, {r_ident} b);",
        f"static inline {r_ident} {r_ident}_copy({r_ident} r);",
        f"static inline const char* _meme_fmt_{r_ident}({r_ident} r);",
    ]


def _emit_record_body(r: RecordDefStmt, gen: _CGen) -> list[str]:
    r_ident = _c_ident(r.name)
    lines: list[str] = []

    # Record equality
    lines.append(f"static inline bool {r_ident}_eq({r_ident} a, {r_ident} b) {{")
    if not r.fields:
        lines.append("    (void)a; (void)b; return true;")
    else:
        conds: list[str] = []
        for f in r.fields:
            f_ident = _c_ident(f.name)
            if f.field_type == "String":
                conds.append(f'(strcmp(a.{f_ident} ? a.{f_ident} : "", b.{f_ident} ? b.{f_ident} : "") == 0)')
            elif f.field_type == "Bytes":
                conds.append(f"_meme_bytes_eq(a.{f_ident}, b.{f_ident})")
            elif f.field_type == "FloatBuffer":
                conds.append(f"_meme_fbuf_eq(a.{f_ident}, b.{f_ident})")
            elif f.field_type in gen.records:
                conds.append(f"{_c_ident(f.field_type)}_eq(a.{f_ident}, b.{f_ident})")
            elif f.field_type.startswith("List<") and f.field_type.endswith(">"):
                el_t = f.field_type[5:-1]
                conds.append(f"_meme_list_{_mangle_type(el_t)}_eq(a.{f_ident}, b.{f_ident})")
            elif f.field_type.startswith("Map<") and f.field_type.endswith(">"):
                mt = _map_types_of(f.field_type)
                m_k = _mangle_type(mt[0]) if mt else "Int"
                m_v = _mangle_type(mt[1]) if mt else "String"
                conds.append(f"_meme_map_{m_k}_{m_v}_eq(a.{f_ident}, b.{f_ident})")
            elif f.field_type.startswith("Set<") and f.field_type.endswith(">"):
                st = _set_types_of(f.field_type)
                conds.append(f"_meme_set_{_mangle_type(st)}_eq(a.{f_ident}, b.{f_ident})")
            elif f.field_type.startswith("Optional<") and f.field_type.endswith(">"):
                inner = f.field_type[9:-1]
                conds.append(f"_meme_opt_{_mangle_type(inner)}_eq(a.{f_ident}, b.{f_ident})")
            else:
                conds.append(f"(a.{f_ident} == b.{f_ident})")
        lines.append(f"    return {' && '.join(conds)};")
    lines.append("}")

    # Record copy
    lines.append(f"static inline {r_ident} {r_ident}_copy({r_ident} r) {{")
    lines.append(f"    {r_ident} res = r;")
    for f in r.fields:
        f_ident = _c_ident(f.name)
        copy_expr = _c_copy_expr(f.field_type, f"r.{f_ident}", gen)
        if copy_expr != f"r.{f_ident}":
            lines.append(f"    res.{f_ident} = {copy_expr};")
    lines.append("    return res;")
    lines.append("}")

    # Record formatting
    lines.append(f"static inline const char* _meme_fmt_{r_ident}({r_ident} r) {{")
    if not r.fields:
        lines.append(f"    (void)r; return {_escape_c_str(f'{r.name}()')};")
    else:
        lines.append("    _MemeSB sb = _meme_sb_new();")
        lines.append(f"    _meme_sb_append(&sb, {_escape_c_str(f'{r.name}(')});")
        for idx, f in enumerate(r.fields):
            f_ident = _c_ident(f.name)
            fmt_fn = gen._fmt_function_name(f.field_type)
            if idx > 0:
                lines.append('    _meme_sb_append(&sb, ", ");')
            lines.append(f"    _meme_sb_append(&sb, {_escape_c_str(f'{f.name}=')});")
            lines.append(f"    _meme_sb_append(&sb, {fmt_fn}(r.{f_ident}));")
        lines.append("    _meme_sb_append_char(&sb, ')');")
        lines.append("    return sb.data;")
    lines.append("}")
    return lines


_C_JSON_PARSER_HELPERS = [
    "typedef enum { _MEME_J_NULL, _MEME_J_BOOL, _MEME_J_NUM, _MEME_J_STR, _MEME_J_ARR, _MEME_J_OBJ } _MemeJK;",
    "typedef struct _MemeJV _MemeJV;",
    "typedef struct { char* key; _MemeJV* val; } _MemeJField;",
    "struct _MemeJV {",
    "    _MemeJK kind;",
    "    bool b;",
    "    double num;",
    "    bool is_int;",
    "    int64_t i_val;",
    "    char* str;",
    "    _MemeJV** arr;",
    "    size_t arr_len;",
    "    _MemeJField* obj;",
    "    size_t obj_len;",
    "};",
    "",
    "static void _meme_free_jv(_MemeJV* v) {",
    "    if (!v) return;",
    "    if (v->kind == _MEME_J_STR) free(v->str);",
    "    else if (v->kind == _MEME_J_ARR) {",
    "        for (size_t i = 0; i < v->arr_len; ++i) _meme_free_jv(v->arr[i]);",
    "        free(v->arr);",
    "    } else if (v->kind == _MEME_J_OBJ) {",
    "        for (size_t i = 0; i < v->obj_len; ++i) {",
    "            free(v->obj[i].key);",
    "            _meme_free_jv(v->obj[i].val);",
    "        }",
    "        free(v->obj);",
    "    }",
    "    free(v);",
    "}",
    "",
    "static inline void _meme_skip_ws(const char* s, size_t* i) {",
    "    while (s[*i] && isspace((unsigned char)s[*i])) (*i)++;",
    "}",
    "",
    "static bool _meme_parse_jv(const char* s, size_t* i, _MemeJV** out, int depth);",
    "",
    "static bool _meme_parse_jv_str(const char* s, size_t* i, char** out) {",
    "    if (s[*i] != '\"') return false;",
    "    (*i)++;",
    "    _MemeSB sb = _meme_sb_new();",
    "    while (s[*i] && s[*i] != '\"') {",
    "        if (s[*i] == '\\\\') {",
    "            (*i)++;",
    "            if (!s[*i]) { free(sb.data); return false; }",
    "            char c = s[(*i)++];",
    "            if (c == '\"') _meme_sb_append_char(&sb, '\"');",
    "            else if (c == '\\\\') _meme_sb_append_char(&sb, '\\\\');",
    "            else if (c == '/') _meme_sb_append_char(&sb, '/');",
    "            else if (c == 'b') _meme_sb_append_char(&sb, '\\b');",
    "            else if (c == 'f') _meme_sb_append_char(&sb, '\\f');",
    "            else if (c == 'n') _meme_sb_append_char(&sb, '\\n');",
    "            else if (c == 'r') _meme_sb_append_char(&sb, '\\r');",
    "            else if (c == 't') _meme_sb_append_char(&sb, '\\t');",
    "            else if (c == 'u') {",
    "                unsigned int cp = 0;",
    "                for (int k = 0; k < 4; ++k) {",
    "                    char h = s[(*i)++];",
    "                    if (!h) { free(sb.data); return false; }",
    "                    cp <<= 4;",
    "                    if (h >= '0' && h <= '9') cp |= (h - '0');",
    "                    else if (h >= 'a' && h <= 'f') cp |= (h - 'a' + 10);",
    "                    else if (h >= 'A' && h <= 'F') cp |= (h - 'A' + 10);",
    "                    else { free(sb.data); return false; }",
    "                }",
    "                char ubuf[5] = {0};",
    "                if (cp <= 0x7F) { ubuf[0] = (char)cp; }",
    "                else if (cp <= 0x7FF) {",
    "                    ubuf[0] = (char)(0xC0 | (cp >> 6));",
    "                    ubuf[1] = (char)(0x80 | (cp & 0x3F));",
    "                } else {",
    "                    ubuf[0] = (char)(0xE0 | (cp >> 12));",
    "                    ubuf[1] = (char)(0x80 | ((cp >> 6) & 0x3F));",
    "                    ubuf[2] = (char)(0x80 | (cp & 0x3F));",
    "                }",
    "                _meme_sb_append(&sb, ubuf);",
    "            } else { free(sb.data); return false; }",
    "        } else {",
    "            _meme_sb_append_char(&sb, s[(*i)++]);",
    "        }",
    "    }",
    "    if (s[*i] != '\"') { free(sb.data); return false; }",
    "    (*i)++;",
    "    *out = sb.data;",
    "    return true;",
    "}",
    "",
    "static bool _meme_parse_jv(const char* s, size_t* i, _MemeJV** out, int depth) {",
    "    if (depth > 512) return false;",
    "    _meme_skip_ws(s, i);",
    "    if (!s[*i]) return false;",
    "    _MemeJV* v = (_MemeJV*)calloc(1, sizeof(_MemeJV));",
    "    if (!v) return false;",
    "    if (strncmp(s + *i, \"null\", 4) == 0) {",
    "        *i += 4; v->kind = _MEME_J_NULL; *out = v; return true;",
    "    }",
    "    if (strncmp(s + *i, \"true\", 4) == 0) {",
    "        *i += 4; v->kind = _MEME_J_BOOL; v->b = true; *out = v; return true;",
    "    }",
    "    if (strncmp(s + *i, \"false\", 5) == 0) {",
    "        *i += 5; v->kind = _MEME_J_BOOL; v->b = false; *out = v; return true;",
    "    }",
    "    if (s[*i] == '\"') {",
    "        v->kind = _MEME_J_STR;",
    "        if (!_meme_parse_jv_str(s, i, &v->str)) { free(v); return false; }",
    "        *out = v; return true;",
    "    }",
    "    if (s[*i] == '-' || (s[*i] >= '0' && s[*i] <= '9')) {",
    "        size_t start = *i;",
    "        bool has_dot_or_exp = false;",
    "        if (s[*i] == '-') (*i)++;",
    "        while (s[*i] >= '0' && s[*i] <= '9') (*i)++;",
    "        if (s[*i] == '.') {",
    "            has_dot_or_exp = true; (*i)++;",
    "            while (s[*i] >= '0' && s[*i] <= '9') (*i)++;",
    "        }",
    "        if (s[*i] == 'e' || s[*i] == 'E') {",
    "            has_dot_or_exp = true; (*i)++;",
    "            if (s[*i] == '+' || s[*i] == '-') (*i)++;",
    "            while (s[*i] >= '0' && s[*i] <= '9') (*i)++;",
    "        }",
    "        size_t nlen = *i - start;",
    "        char nbuf[64];",
    "        if (nlen >= sizeof(nbuf)) { free(v); return false; }",
    "        memcpy(nbuf, s + start, nlen);",
    "        nbuf[nlen] = '\\0';",
    "        char* end = NULL;",
    "        v->num = strtod(nbuf, &end);",
    "        if (!end || *end != '\\0' || !isfinite(v->num)) { free(v); return false; }",
    "        v->kind = _MEME_J_NUM;",
    "        if (!has_dot_or_exp) {",
    "            errno = 0;",
    "            char* iend = NULL;",
    "            long long iv = strtoll(nbuf, &iend, 10);",
    "            if (errno == ERANGE || !iend || *iend != '\\0') { free(v); return false; }",
    "            v->is_int = true;",
    "            v->i_val = (int64_t)iv;",
    "        } else if (isfinite(v->num) && v->num >= -9223372036854775808.0 && v->num < 9223372036854775808.0 && v->num == (double)((int64_t)v->num)) {",
    "            v->is_int = true;",
    "            v->i_val = (int64_t)v->num;",
    "        } else {",
    "            v->is_int = false;",
    "        }",
    "        *out = v; return true;",
    "    }",
    "    if (s[*i] == '[') {",
    "        (*i)++;",
    "        v->kind = _MEME_J_ARR;",
    "        size_t cap = 8;",
    "        v->arr = (_MemeJV**)malloc(sizeof(_MemeJV*) * cap);",
    "        if (!v->arr) { free(v); return false; }",
    "        v->arr_len = 0;",
    "        _meme_skip_ws(s, i);",
    "        if (s[*i] == ']') { (*i)++; *out = v; return true; }",
    "        while (s[*i]) {",
    "            _MemeJV* elem = NULL;",
    "            if (!_meme_parse_jv(s, i, &elem, depth + 1)) { _meme_free_jv(v); return false; }",
    "            if (v->arr_len >= cap) {",
    "                if (cap > SIZE_MAX / 2 / sizeof(_MemeJV*)) { _meme_free_jv(elem); _meme_free_jv(v); return false; }",
    "                cap *= 2;",
    "                _MemeJV** tmp_arr = (_MemeJV**)realloc(v->arr, sizeof(_MemeJV*) * cap);",
    "                if (!tmp_arr) { _meme_free_jv(elem); _meme_free_jv(v); return false; }",
    "                v->arr = tmp_arr;",
    "            }",
    "            v->arr[v->arr_len++] = elem;",
    "            _meme_skip_ws(s, i);",
    "            if (s[*i] == ',') { (*i)++; continue; }",
    "            if (s[*i] == ']') { (*i)++; *out = v; return true; }",
    "            _meme_free_jv(v); return false;",
    "        }",
    "        _meme_free_jv(v); return false;",
    "    }",
    "    if (s[*i] == '{') {",
    "        (*i)++;",
    "        v->kind = _MEME_J_OBJ;",
    "        size_t cap = 8;",
    "        v->obj = (_MemeJField*)malloc(sizeof(_MemeJField) * cap);",
    "        if (!v->obj) { free(v); return false; }",
    "        v->obj_len = 0;",
    "        _meme_skip_ws(s, i);",
    "        if (s[*i] == '}') { (*i)++; *out = v; return true; }",
    "        while (s[*i]) {",
    "            _meme_skip_ws(s, i);",
    "            char* key = NULL;",
    "            if (!_meme_parse_jv_str(s, i, &key)) { _meme_free_jv(v); return false; }",
    "            _meme_skip_ws(s, i);",
    "            if (s[*i] != ':') { free(key); _meme_free_jv(v); return false; }",
    "            (*i)++;",
    "            _MemeJV* val = NULL;",
    "            if (!_meme_parse_jv(s, i, &val, depth + 1)) { free(key); _meme_free_jv(v); return false; }",
    "            if (v->obj_len >= cap) {",
    "                if (cap > SIZE_MAX / 2 / sizeof(_MemeJField)) { _meme_free_jv(val); free(key); _meme_free_jv(v); return false; }",
    "                cap *= 2;",
    "                _MemeJField* tmp_obj = (_MemeJField*)realloc(v->obj, sizeof(_MemeJField) * cap);",
    "                if (!tmp_obj) { _meme_free_jv(val); free(key); _meme_free_jv(v); return false; }",
    "                v->obj = tmp_obj;",
    "            }",
    "            v->obj[v->obj_len].key = key;",
    "            v->obj[v->obj_len].val = val;",
    "            v->obj_len++;",
    "            _meme_skip_ws(s, i);",
    "            if (s[*i] == ',') { (*i)++; continue; }",
    "            if (s[*i] == '}') { (*i)++; *out = v; return true; }",
    "            _meme_free_jv(v); return false;",
    "        }",
    "        _meme_free_jv(v); return false;",
    "    }",
    "    free(v);",
    "    return false;",
    "}",
    "",
    "static const _MemeJV* _meme_jv_find_field(const _MemeJV* obj, const char* key) {",
    "    if (!obj || obj->kind != _MEME_J_OBJ) return NULL;",
    "    for (size_t i = 0; i < obj->obj_len; ++i) {",
    "        if (strcmp(obj->obj[i].key, key) == 0) return obj->obj[i].val;",
    "    }",
    "    return NULL;",
    "}",
    "",
    "static _MemeJV* _meme_read_json_file(const char* path) {",
    "    char* buf = NULL;",
    "    if (!_meme_try_read_file_bytes(path, &buf, NULL)) return NULL;",
    "    size_t i = 0;",
    "    _MemeJV* root = NULL;",
    "    if (!_meme_parse_jv(buf, &i, &root, 0)) { free(buf); return NULL; }",
    "    _meme_skip_ws(buf, &i);",
    "    if (buf[i] != '\\0') { _meme_free_jv(root); free(buf); return NULL; }",
    "    free(buf);",
    "    return root;",
    "}",
    "",
]


def _c_json_decode_val(jv_ptr: str, ftype: str, indent: str, records: set[str] | None = None) -> tuple[str, list[str]]:
    if ftype == "Int":
        temp_val = f"_v_{abs(hash(ftype + jv_ptr)) % 1000000}"
        code = [
            f"{indent}if (!{jv_ptr} || {jv_ptr}->kind != _MEME_J_NUM || !{jv_ptr}->is_int) return false;",
            f"{indent}int64_t {temp_val} = {jv_ptr}->i_val;",
        ]
        return temp_val, code
    if ftype == "Float":
        temp_val = f"_v_{abs(hash(ftype + jv_ptr)) % 1000000}"
        code = [
            f"{indent}if (!{jv_ptr} || {jv_ptr}->kind != _MEME_J_NUM) return false;",
            f"{indent}double {temp_val} = {jv_ptr}->num;",
        ]
        return temp_val, code
    if ftype == "String":
        temp_val = f"_v_{abs(hash(ftype + jv_ptr)) % 1000000}"
        code = [
            f"{indent}if (!{jv_ptr} || {jv_ptr}->kind != _MEME_J_STR) return false;",
            f"{indent}char* {temp_val} = (char*)malloc(strlen({jv_ptr}->str) + 1);",
            f"{indent}if (!{temp_val}) return false;",
            f"{indent}strcpy({temp_val}, {jv_ptr}->str);",
        ]
        return temp_val, code
    if ftype == "Bool":
        temp_val = f"_v_{abs(hash(ftype + jv_ptr)) % 1000000}"
        code = [
            f"{indent}if (!{jv_ptr} || {jv_ptr}->kind != _MEME_J_BOOL) return false;",
            f"{indent}bool {temp_val} = {jv_ptr}->b;",
        ]
        return temp_val, code
    if ftype.startswith("Optional<") and ftype.endswith(">"):
        inner = ftype[9:-1]
        m_inner = _mangle_type(inner)
        temp_opt = f"_opt_{abs(hash(ftype + jv_ptr)) % 1000000}"
        inner_val, inner_code = _c_json_decode_val(jv_ptr, inner, indent + "    ", records)
        code = [
            f"{indent}meme_opt_{m_inner} {temp_opt} = (meme_opt_{m_inner}){{0}};",
            f"{indent}if ({jv_ptr} && {jv_ptr}->kind != _MEME_J_NULL) {{",
            *inner_code,
            f"{indent}    {temp_opt} = _meme_opt_{m_inner}_some({inner_val});",
            f"{indent}}}",
        ]
        return temp_opt, code
    if ftype.startswith("List<") and ftype.endswith(">"):
        el_t = ftype[5:-1]
        m_el = _mangle_type(el_t)
        temp_list = f"_l_{abs(hash(ftype + jv_ptr)) % 1000000}"
        temp_i = f"_i_{abs(hash(ftype + jv_ptr)) % 1000000}"
        el_val, el_code = _c_json_decode_val(f"{jv_ptr}->arr[{temp_i}]", el_t, indent + "    ", records)
        code = [
            f"{indent}if (!{jv_ptr} || {jv_ptr}->kind != _MEME_J_ARR) return false;",
            f"{indent}meme_list_{m_el} {temp_list} = _meme_list_{m_el}_new();",
            f"{indent}for (size_t {temp_i} = 0; {temp_i} < {jv_ptr}->arr_len; ++{temp_i}) {{",
            *el_code,
            f"{indent}    _meme_list_{m_el}_append(&{temp_list}, {el_val});",
            f"{indent}}}",
        ]
        return temp_list, code
    if ftype.startswith("Set<") and ftype.endswith(">"):
        el_t = ftype[4:-1]
        m_el = _mangle_type(el_t)
        temp_set = f"_s_{abs(hash(ftype + jv_ptr)) % 1000000}"
        temp_i = f"_i_{abs(hash(ftype + jv_ptr)) % 1000000}"
        el_val, el_code = _c_json_decode_val(f"{jv_ptr}->arr[{temp_i}]", el_t, indent + "    ", records)
        code = [
            f"{indent}if (!{jv_ptr} || {jv_ptr}->kind != _MEME_J_ARR) return false;",
            f"{indent}meme_set_{m_el} {temp_set} = _meme_set_{m_el}_new();",
            f"{indent}for (size_t {temp_i} = 0; {temp_i} < {jv_ptr}->arr_len; ++{temp_i}) {{",
            *el_code,
            f"{indent}    _meme_set_{m_el}_add(&{temp_set}, {el_val});",
            f"{indent}}}",
        ]
        return temp_set, code
    if ftype.startswith("Map<") and ftype.endswith(">"):
        mt = _map_types_of(ftype)
        assert mt is not None
        k_t, v_t = mt
        m_k = _mangle_type(k_t)
        m_v = _mangle_type(v_t)
        temp_map = f"_m_{abs(hash(ftype + jv_ptr)) % 1000000}"
        temp_i = f"_i_{abs(hash(ftype + jv_ptr)) % 1000000}"
        v_val, v_code = _c_json_decode_val(f"{jv_ptr}->obj[{temp_i}].val", v_t, indent + "    ", records)
        code = [
            f"{indent}if (!{jv_ptr} || {jv_ptr}->kind != _MEME_J_OBJ) return false;",
            f"{indent}meme_map_{m_k}_{m_v} {temp_map} = _meme_map_{m_k}_{m_v}_new();",
            f"{indent}for (size_t {temp_i} = 0; {temp_i} < {jv_ptr}->obj_len; ++{temp_i}) {{",
            f"{indent}    const char* _k_str = {jv_ptr}->obj[{temp_i}].key;",
        ]
        if k_t == "Int":
            code.extend([
                f"{indent}    char* _endptr = NULL;",
                f"{indent}    errno = 0;",
                f"{indent}    int64_t _k_val = strtoll(_k_str, &_endptr, 10);",
                f"{indent}    if (errno != 0 || _endptr == _k_str || *_endptr != '\\0') return false;",
            ])
            key_access = "_k_val"
        else:
            code.extend([
                f"{indent}    char* _k_val = (char*)malloc(strlen(_k_str) + 1);",
                f"{indent}    if (!_k_val) return false;",
                f"{indent}    strcpy(_k_val, _k_str);",
            ])
            key_access = "_k_val"
        code.extend(v_code)
        code.append(f"{indent}    _meme_map_{m_k}_{m_v}_set(&{temp_map}, {key_access}, {v_val});")
        code.append(f"{indent}}}")
        return temp_map, code
    if records is not None and ftype in records:
        r_ident = _c_ident(ftype)
        temp_val = f"_rec_{abs(hash(ftype + jv_ptr)) % 1000000}"
        code = [
            f"{indent}if (!{jv_ptr} || {jv_ptr}->kind != _MEME_J_OBJ) return false;",
            f"{indent}{r_ident} {temp_val};",
            f"{indent}if (!_meme_parse_record_{r_ident}({jv_ptr}, &{temp_val})) return false;",
        ]
        return temp_val, code
    return jv_ptr, []


def _c_json_serialize_val(val_expr: str, ftype: str, indent: str, records: set[str] | None = None) -> list[str]:
    if ftype == "Int":
        return [
            f"{indent}{{",
            f"{indent}    char buf[32];",
            f"{indent}    snprintf(buf, sizeof(buf), \"%lld\", (long long)({val_expr}));",
            f"{indent}    _meme_sb_append(&sb, buf);",
            f"{indent}}}",
        ]
    if ftype == "Float":
        return [
            f"{indent}{{",
            f"{indent}    char* f_str = _meme_format_json_float({val_expr});",
            f"{indent}    _meme_sb_append(&sb, f_str);",
            f"{indent}    free(f_str);",
            f"{indent}}}",
        ]
    if ftype == "String":
        return [
            f"{indent}{{",
            f"{indent}    char* s_str = _meme_escape_json_str({val_expr});",
            f"{indent}    _meme_sb_append(&sb, s_str);",
            f"{indent}    free(s_str);",
            f"{indent}}}",
        ]
    if ftype == "Bool":
        return [
            f"{indent}_meme_sb_append(&sb, ({val_expr}) ? \"true\" : \"false\");",
        ]
    if ftype.startswith("Optional<") and ftype.endswith(">"):
        inner = ftype[9:-1]
        inner_val = f"*({val_expr}).value" if (records and inner in records) else f"({val_expr}).value"
        inner_code = _c_json_serialize_val(inner_val, inner, indent + "    ", records)
        return [
            f"{indent}if (!({val_expr}).present) {{",
            f"{indent}    _meme_sb_append(&sb, \"null\");",
            f"{indent}}} else {{",
            *inner_code,
            f"{indent}}}",
        ]
    if ftype.startswith("List<") and ftype.endswith(">"):
        el_t = ftype[5:-1]
        temp_i = f"_i_{abs(hash(ftype + val_expr)) % 1000000}"
        el_code = _c_json_serialize_val(f"({val_expr}).data[{temp_i}]", el_t, indent + "        ", records)
        return [
            f"{indent}{{",
            f"{indent}    _meme_sb_append_char(&sb, '[');",
            f"{indent}    for (int64_t {temp_i} = 0; {temp_i} < ({val_expr}).len; ++{temp_i}) {{",
            f"{indent}        if ({temp_i} > 0) _meme_sb_append_char(&sb, ',');",
            *el_code,
            f"{indent}    }}",
            f"{indent}    _meme_sb_append_char(&sb, ']');",
            f"{indent}}}",
        ]
    if ftype.startswith("Set<") and ftype.endswith(">"):
        el_t = ftype[4:-1]
        temp_i = f"_i_{abs(hash(ftype + val_expr)) % 1000000}"
        el_code = _c_json_serialize_val(f"({val_expr}).data[{temp_i}]", el_t, indent + "        ", records)
        return [
            f"{indent}{{",
            f"{indent}    _meme_sb_append_char(&sb, '[');",
            f"{indent}    for (int64_t {temp_i} = 0; {temp_i} < ({val_expr}).len; ++{temp_i}) {{",
            f"{indent}        if ({temp_i} > 0) _meme_sb_append_char(&sb, ',');",
            *el_code,
            f"{indent}    }}",
            f"{indent}    _meme_sb_append_char(&sb, ']');",
            f"{indent}}}",
        ]
    if ftype.startswith("Map<") and ftype.endswith(">"):
        mt = _map_types_of(ftype)
        assert mt is not None
        k_t, v_t = mt
        temp_i = f"_i_{abs(hash(ftype + val_expr)) % 1000000}"
        v_code = _c_json_serialize_val(f"({val_expr}).data[{temp_i}].value", v_t, indent + "        ", records)
        lines = [
            f"{indent}{{",
            f"{indent}    _meme_sb_append_char(&sb, '{{');",
            f"{indent}    for (int64_t {temp_i} = 0; {temp_i} < ({val_expr}).len; ++{temp_i}) {{",
            f"{indent}        if ({temp_i} > 0) _meme_sb_append_char(&sb, ',');",
        ]
        if k_t == "Int":
            lines.extend([
                f"{indent}        char _kbuf[32];",
                f"{indent}        snprintf(_kbuf, sizeof(_kbuf), \"\\\"%lld\\\"\", (long long)({val_expr}).data[{temp_i}].key);",
                f"{indent}        _meme_sb_append(&sb, _kbuf);",
            ])
        else:
            lines.extend([
                f"{indent}        char* _k_esc = _meme_escape_json_str(({val_expr}).data[{temp_i}].key);",
                f"{indent}        _meme_sb_append(&sb, _k_esc);",
                f"{indent}        free(_k_esc);",
            ])
        lines.extend([
            f"{indent}        _meme_sb_append_char(&sb, ':');",
            *v_code,
            f"{indent}    }}",
            f"{indent}    _meme_sb_append_char(&sb, '}}');",
            f"{indent}}}",
        ])
        return lines
    if records is not None and ftype in records:
        r_ident = _c_ident(ftype)
        temp_s = f"_s_{abs(hash(ftype + val_expr)) % 1000000}"
        return [
            f"{indent}char* {temp_s} = _meme_serialize_json_record_{r_ident}({val_expr});",
            f"{indent}_meme_sb_append(&sb, {temp_s});",
            f"{indent}free({temp_s});",
        ]
    return [f"{indent}_meme_sb_append(&sb, \"null\");"]


def _emit_c_json_record_reader(r_name: str, fields: dict[str, MemeType], records: set[str] | None = None) -> list[str]:
    ident = _c_ident(r_name)
    lines = [
        f"static inline bool _meme_parse_record_{ident}(const _MemeJV* _jv, {ident}* _out) {{",
        "    if (!_jv || _jv->kind != _MEME_J_OBJ) return false;",
    ]
    for fname, ftype in fields.items():
        validate_ident(fname)
        fn_str = json.dumps(fname)
        f_ident = _c_ident(fname)
        lines.append(f"    const _MemeJV* _f_{fname} = _meme_jv_find_field(_jv, {fn_str});")
        if ftype.startswith("Optional<"):
            inner = ftype[9:-1]
            m_inner = _mangle_type(inner)
            dec_val, dec_code = _c_json_decode_val(f"_f_{fname}", inner, "        ", records)
            lines.extend([
                f"    if (!_f_{fname} || _f_{fname}->kind == _MEME_J_NULL) {{",
                f"        _out->{f_ident} = (meme_opt_{m_inner}){{0}};",
                "    } else {",
                *dec_code,
                f"        _out->{f_ident} = _meme_opt_{m_inner}_some({dec_val});",
                "    }",
            ])
        else:
            dec_val, dec_code = _c_json_decode_val(f"_f_{fname}", ftype, "    ", records)
            lines.extend(dec_code)
            lines.append(f"    _out->{f_ident} = {dec_val};")

    lines.append("    return true;")
    lines.append("}")
    lines.append("")
    lines.extend([
        f"static inline meme_opt_{ident} _meme_read_json_record_{ident}(const char* path) {{",
        "    _MemeJV* root = _meme_read_json_file(path);",
        f"    if (!root) return (meme_opt_{ident}){{0}};",
        f"    {ident} rec;",
        f"    bool ok = _meme_parse_record_{ident}(root, &rec);",
        "    _meme_free_jv(root);",
        f"    if (!ok) return (meme_opt_{ident}){{0}};",
        f"    return _meme_opt_{ident}_some(rec);",
        "}",
        "",
        f"static inline {ident} _meme_read_json_record_{ident}_or(const char* path, {ident} dflt) {{",
        f"    meme_opt_{ident} o = _meme_read_json_record_{ident}(path);",
        "    return o.present ? *o.value : dflt;",
        "}",
        "",
        f"static inline meme_opt_List_{ident} _meme_read_json_records_{ident}(const char* path) {{",
        "    _MemeJV* root = _meme_read_json_file(path);",
        f"    if (!root || root->kind != _MEME_J_ARR) {{",
        "        _meme_free_jv(root);",
        f"        return (meme_opt_List_{ident}){{0}};",
        "    }",
        f"    meme_list_{ident} list = _meme_list_{ident}_new();",
        "    for (size_t i = 0; i < root->arr_len; ++i) {",
        f"        {ident} rec;",
        f"        if (!_meme_parse_record_{ident}(root->arr[i], &rec)) {{",
        "            _meme_free_jv(root);",
        f"            return (meme_opt_List_{ident}){{0}};",
        "        }",
        f"        _meme_list_{ident}_append(&list, rec);",
        "    }",
        "    _meme_free_jv(root);",
        f"    return (meme_opt_List_{ident}){{ .present = true, .value = list }};",
        "}",
        "",
        f"static inline meme_list_{ident} _meme_read_json_records_{ident}_or(const char* path, meme_list_{ident} dflt) {{",
        f"    meme_opt_List_{ident} o = _meme_read_json_records_{ident}(path);",
        "    return o.present ? o.value : dflt;",
        "}",
        "",
    ])
    return lines


def _emit_c_json_record_writer(r_name: str, fields: dict[str, MemeType], records: set[str] | None = None) -> list[str]:
    ident = _c_ident(r_name)
    lines = [
        f"static inline char* _meme_serialize_json_record_{ident}({ident} rec) {{",
        "    _MemeSB sb = _meme_sb_new();",
        "    _meme_sb_append_char(&sb, '{');",
    ]
    for idx, (fname, ftype) in enumerate(fields.items()):
        fn_str = json.dumps(fname) + ":"
        f_ident = _c_ident(fname)
        if idx > 0:
            lines.append("    _meme_sb_append_char(&sb, ',');")
        lines.append(f"    _meme_sb_append(&sb, {json.dumps(fn_str)});")
        lines.extend(_c_json_serialize_val(f"rec.{f_ident}", ftype, "    ", records))
    lines.extend([
        "    _meme_sb_append_char(&sb, '}');",
        "    return sb.data;",
        "}",
        "",
        f"static inline char* _meme_serialize_json_records_{ident}(meme_list_{ident} recs) {{",
        "    _MemeSB sb = _meme_sb_new();",
        "    _meme_sb_append_char(&sb, '[');",
        "    for (int64_t i = 0; i < recs.len; ++i) {",
        "        if (i > 0) _meme_sb_append_char(&sb, ',');",
        f"        char* s = _meme_serialize_json_record_{ident}(recs.data[i]);",
        "        _meme_sb_append(&sb, s);",
        "        free(s);",
        "    }",
        "    _meme_sb_append_char(&sb, ']');",
        "    return sb.data;",
        "}",
        "",
    ])
    return lines


def generate_c(ir: ProgramIR) -> str:
    gen = _CGen()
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

    # Collect all types used across the entire IR
    used_types: set[str] = set()
    for stmt in all_stmts:
        _collect_types_from_stmt(stmt, used_types)

    for r_name in gen.records:
        used_types.add(r_name)
        used_types.add(f"Optional<{r_name}>")
        used_types.add(f"List<{r_name}>")
        used_types.add(f"Optional<List<{r_name}>>")

    # Expand compound types recursively
    expanded = True
    while expanded:
        prev_len = len(used_types)
        curr = list(used_types)
        for t in curr:
            if t.startswith("List<") and t.endswith(">"):
                inner = t[5:-1]
                used_types.add(inner)
            elif t.startswith("Optional<") and t.endswith(">"):
                inner = t[9:-1]
                used_types.add(inner)
            map_t = _map_types_of(t)
            if map_t is not None:
                used_types.add(map_t[0])
                used_types.add(map_t[1])
            set_t = _set_types_of(t)
            if set_t is not None:
                used_types.add(set_t)
            if t in gen.records:
                for f_type in gen.records[t].values():
                    used_types.add(f_type)
        expanded = len(used_types) > prev_len

    if "Bytes" in used_types:
        gen.uses_bytes = True
    if "FloatBuffer" in used_types:
        gen.uses_fbuf = True

    # Identify distinct lists, maps, optionals
    list_elem_types: list[str] = ["Int", "Float", "String", "Bool"]
    map_types: list[tuple[str, str]] = []
    opt_types: list[str] = []
    set_elem_types: list[str] = []

    for t in used_types:
        if t.startswith("List<") and t.endswith(">"):
            el_t = t[5:-1]
            if el_t not in list_elem_types:
                list_elem_types.append(el_t)
        elif t.startswith("Optional<") and t.endswith(">"):
            inner = t[9:-1]
            if inner not in opt_types and inner != "Void":
                opt_types.append(inner)
        map_t = _map_types_of(t)
        if map_t is not None and map_t not in map_types:
            map_types.append(map_t)
        set_t = _set_types_of(t)
        if set_t is not None and set_t not in set_elem_types:
            set_elem_types.append(set_t)

    list_elem_types.sort(key=lambda x: (x.count("<"), len(x)))

    # Standard headers (process headers gated after fn_blocks/main_lines run)
    headers: list[str] = [
        "// Generated by Memelang C Backend (C11 standard)",
        "// Leaks are acceptable for CLI-lifetime execution; all helpers are bounds-checked.",
        "#if defined(__APPLE__) && !defined(_DARWIN_C_SOURCE)",
        "#define _DARWIN_C_SOURCE",
        "#endif",
        "#if !defined(__APPLE__) && !defined(_XOPEN_SOURCE)",
        "#define _XOPEN_SOURCE 700",
        "#endif",
        "#ifndef _POSIX_C_SOURCE",
        "#define _POSIX_C_SOURCE 200809L",
        "#endif",
        "#include <stdio.h>",
        "#include <stdlib.h>",
        "#include <stdbool.h>",
        "#include <stdint.h>",
        "#include <limits.h>",
        "#include <string.h>",
        "#include <math.h>",
        "#include <ctype.h>",
        "#include <errno.h>",
        "#include <fcntl.h>",
        "#include <sys/stat.h>",
        "#include <dirent.h>",
        "#include <unistd.h>",
        "#include <time.h>",
        "",
    ]

    # Forward typedefs for records so containers can reference them
    sorted_records = _sort_records_by_deps(records)
    record_fwd_decls: list[str] = []
    for r in sorted_records:
        r_ident = _c_ident(r.name)
        record_fwd_decls.append(f"typedef struct {r_ident} {r_ident};")
    if record_fwd_decls:
        record_fwd_decls.append("")

    # Global runtime helpers
    runtime_helpers: list[str] = [
        "// String builder",
        "typedef struct {",
        "    char* data;",
        "    size_t len;",
        "    size_t cap;",
        "} _MemeSB;",
        "",
        "static inline _MemeSB _meme_sb_new(void) {",
        "    _MemeSB sb;",
        "    sb.cap = 64;",
        "    sb.len = 0;",
        "    sb.data = (char*)malloc(sb.cap);",
        "    if (!sb.data) { printf(\"Error: out of memory\\n\"); exit(1); }",
        "    sb.data[0] = '\\0';",
        "    return sb;",
        "}",
        "",
        "static inline void _meme_sb_append(_MemeSB* sb, const char* s) {",
        "    if (!s) return;",
        "    size_t slen = strlen(s);",
        "    if (slen > SIZE_MAX - 1 - sb->len) {",
        "        printf(\"Error: out of memory\\n\");",
        "        exit(1);",
        "    }",
        "    size_t needed = sb->len + slen + 1;",
        "    if (needed > sb->cap) {",
        "        size_t ncap = (needed <= SIZE_MAX / 2) ? (needed * 2) : needed;",
        "        char* nb = (char*)realloc(sb->data, ncap);",
        "        if (!nb) {",
        "            printf(\"Error: out of memory\\n\");",
        "            exit(1);",
        "        }",
        "        sb->data = nb;",
        "        sb->cap = ncap;",
        "    }",
        "    memcpy(sb->data + sb->len, s, slen);",
        "    sb->len += slen;",
        "    sb->data[sb->len] = '\\0';",
        "}",
        "",
        "static inline void _meme_sb_append_char(_MemeSB* sb, char c) {",
        "    if (sb->len > SIZE_MAX - 2) {",
        "        printf(\"Error: out of memory\\n\");",
        "        exit(1);",
        "    }",
        "    size_t needed = sb->len + 2;",
        "    if (needed > sb->cap) {",
        "        size_t ncap = (sb->cap <= SIZE_MAX / 2) ? (sb->cap * 2) : SIZE_MAX;",
        "        if (ncap < needed) ncap = needed;",
        "        char* nb = (char*)realloc(sb->data, ncap);",
        "        if (!nb) {",
        "            printf(\"Error: out of memory\\n\");",
        "            exit(1);",
        "        }",
        "        sb->data = nb;",
        "        sb->cap = ncap;",
        "    }",
        "    sb->data[sb->len++] = c;",
        "    sb->data[sb->len] = '\\0';",
        "}",
        "",
        "// Primitive formatters and comparators",
        "static inline const char* _meme_fmt_bool(bool v) { return v ? \"true\" : \"false\"; }",
        "static inline const char* _meme_fmt_int(int64_t v) {",
        "    char* buf = (char*)malloc(32);",
        "    if (!buf) { printf(\"Error: out of memory\\n\"); exit(1); }",
        "    snprintf(buf, 32, \"%lld\", (long long)v);",
        "    return buf;",
        "}",
        "static inline const char* _meme_fmt_float(double v) {",
        "    if (isnan(v)) return signbit(v) ? \"-nan\" : \"nan\";",
        "    if (isinf(v)) return v < 0 ? \"-inf\" : \"inf\";",
        "    if (isfinite(v) && trunc(v) == v && v >= -9007199254740992.0 && v <= 9007199254740992.0) {",
        "        char* buf = (char*)malloc(32);",
        "        if (!buf) { printf(\"Error: out of memory\\n\"); exit(1); }",
        "        snprintf(buf, 32, \"%lld\", (long long)v);",
        "        return buf;",
        "    }",
        "    char* buf = (char*)malloc(64);",
        "    if (!buf) { printf(\"Error: out of memory\\n\"); exit(1); }",
        "    snprintf(buf, 64, \"%.6g\", v);",
        "    return buf;",
        "}",
        "static inline char* _meme_format_float(double v, int64_t n) {",
        "    bool neg = (v < 0.0);",
        "    double mag = fabs(v);",
        "    if (n == 0) {",
        "        double r = floor(mag + 0.5);",
        "        if (r == 0.0) neg = false;",
        "        char* buf = (char*)malloc(64);",
        "        if (!buf) { printf(\"Error: out of memory\\n\"); exit(1); }",
        "        if (neg) snprintf(buf, 64, \"-%.0f\", r);",
        "        else snprintf(buf, 64, \"%.0f\", r);",
        "        return buf;",
        "    }",
        "    double factor = pow(10.0, (double)n);",
        "    double rounded_total = floor(mag * factor + 0.5);",
        "    double int_part = floor(rounded_total / factor);",
        "    uint64_t frac_part = (uint64_t)(rounded_total - int_part * factor + 0.5);",
        "    if (int_part == 0.0 && frac_part == 0) neg = false;",
        "    char* buf = (char*)malloc(128);",
        "    if (!buf) { printf(\"Error: out of memory\\n\"); exit(1); }",
        "    if (neg) snprintf(buf, 128, \"-%.0f.%0*llu\", int_part, (int)n, (unsigned long long)frac_part);",
        "    else snprintf(buf, 128, \"%.0f.%0*llu\", int_part, (int)n, (unsigned long long)frac_part);",
        "    return buf;",
        "}",
        "static inline const char* _meme_fmt_string(const char* s) { return s ? s : \"\"; }",
        "static inline int _cmp_Int(int64_t a, int64_t b) { return (a > b) - (a < b); }",
        "static inline int _cmp_Float(double a, double b) { return (a > b) - (a < b); }",
        "static inline int _cmp_Bool(bool a, bool b) { return (int)a - (int)b; }",
        "static inline int _cmp_String(const char* a, const char* b) { return strcmp(a ? a : \"\", b ? b : \"\"); }",
        "static inline int64_t _meme_int_div(int64_t a, int64_t b) { return a / b; }",
        "static inline int64_t _meme_int_mod(int64_t a, int64_t b) { return a % b; }",
        "",
    ]

    # String verbs preamble
    str_helpers = [
        "static inline const char* _meme_str_concat(const char* a, const char* b) {",
        "    if (!a) a = \"\";",
        "    if (!b) b = \"\";",
        "    size_t la = strlen(a);",
        "    size_t lb = strlen(b);",
        "    if (la > SIZE_MAX - 1 || lb > SIZE_MAX - 1 - la) { printf(\"Error: out of memory\\n\"); exit(1); }",
        "    char* res = (char*)malloc(la + lb + 1);",
        "    if (!res) { printf(\"Error: out of memory\\n\"); exit(1); }",
        "    memcpy(res, a, la);",
        "    memcpy(res + la, b, lb);",
        "    res[la + lb] = '\\0';",
        "    return res;",
        "}",
        "static inline const char* _meme_trim(const char* s) {",
        "    if (!s) return \"\";",
        "    size_t a = 0;",
        "    while (s[a] && isspace((unsigned char)s[a])) a++;",
        "    size_t b = strlen(s);",
        "    while (b > a && isspace((unsigned char)s[b - 1])) b--;",
        "    size_t len = b - a;",
        "    char* res = (char*)malloc(len + 1);",
        "    if (!res) { printf(\"Error: out of memory\\n\"); exit(1); }",
        "    memcpy(res, s + a, len);",
        "    res[len] = '\\0';",
        "    return res;",
        "}",
        "static inline int64_t _meme_str_len(const char* s) {",
        "    if (!s) return 0;",
        "    int64_t count = 0;",
        "    const unsigned char* p = (const unsigned char*)s;",
        "    while (*p) {",
        "        if ((*p & 0xC0) != 0x80) count++;",
        "        p++;",
        "    }",
        "    return count;",
        "}",
        "static inline const char* _meme_str_slice(const char* s, int64_t start, int64_t end) {",
        "    if (!s || start < 0) start = 0;",
        "    if (end <= start) {",
        "        char* empty = (char*)malloc(1);",
        "        if (!empty) { printf(\"Error: out of memory\\n\"); exit(1); }",
        "        empty[0] = '\\0';",
        "        return empty;",
        "    }",
        "    size_t slen = strlen(s);",
        "    size_t byte_start = slen;",
        "    size_t byte_end = slen;",
        "    int64_t cp_idx = 0;",
        "    for (size_t i = 0; i < slen; ++i) {",
        "        unsigned char c = (unsigned char)s[i];",
        "        if ((c & 0xC0) != 0x80) {",
        "            if (cp_idx == start) byte_start = i;",
        "            if (cp_idx == end) { byte_end = i; break; }",
        "            cp_idx++;",
        "        }",
        "    }",
        "    if (byte_start >= slen || byte_end <= byte_start) {",
        "        char* empty = (char*)malloc(1);",
        "        if (!empty) { printf(\"Error: out of memory\\n\"); exit(1); }",
        "        empty[0] = '\\0';",
        "        return empty;",
        "    }",
        "    size_t len = byte_end - byte_start;",
        "    char* res = (char*)malloc(len + 1);",
        "    if (!res) { printf(\"Error: out of memory\\n\"); exit(1); }",
        "    memcpy(res, s + byte_start, len);",
        "    res[len] = '\\0';",
        "    return res;",
        "}",
        "static inline bool _meme_ends_with_ci(const char* s, const char* suf) {",
        "    const char* ts = _meme_trim(s);",
        "    size_t tlen = strlen(ts);",
        "    size_t slen = strlen(suf);",
        "    if (tlen < slen) return false;",
        "    size_t off = tlen - slen;",
        "    for (size_t i = 0; i < slen; ++i) {",
        "        if (tolower((unsigned char)ts[off + i]) != tolower((unsigned char)suf[i])) return false;",
        "    }",
        "    return true;",
        "}",
        "static inline bool _meme_starts_with(const char* s, const char* pre) {",
        "    if (!s || !pre) return false;",
        "    size_t slen = strlen(s);",
        "    size_t plen = strlen(pre);",
        "    if (slen < plen) return false;",
        "    return strncmp(s, pre, plen) == 0;",
        "}",
        "static inline bool _meme_str_contains(const char* s, const char* sub) {",
        "    if (!s || !sub) return false;",
        "    return strstr(s, sub) != NULL;",
        "}",
        "static inline int64_t _meme_str_index_of(const char* s, const char* sub) {",
        "    if (!s || !sub) return -1;",
        "    const char* p = strstr(s, sub);",
        "    if (!p) return -1;",
        "    int64_t cp = 0;",
        "    for (const char* q = s; q < p; ++q) {",
        "        if (((unsigned char)*q & 0xC0) != 0x80) cp++;",
        "    }",
        "    return cp;",
        "}",
        "static inline const char* _meme_char_at(const char* s, int64_t idx) {",
        "    if (!s || idx < 0) {",
        "        printf(\"Error: string index %lld out of range\\n\", (long long)idx);",
        "        exit(1);",
        "    }",
        "    int64_t cp_idx = 0;",
        "    size_t byte_start = 0;",
        "    size_t byte_end = 0;",
        "    bool found = false;",
        "    bool has_end = false;",
        "    size_t i = 0;",
        "    for (; s[i] != '\\0'; ++i) {",
        "        unsigned char c = (unsigned char)s[i];",
        "        if ((c & 0xC0) != 0x80) {",
        "            if (found) {",
        "                byte_end = i;",
        "                has_end = true;",
        "                break;",
        "            }",
        "            if (cp_idx == idx) {",
        "                byte_start = i;",
        "                found = true;",
        "            }",
        "            cp_idx++;",
        "        }",
        "    }",
        "    if (!found) {",
        "        printf(\"Error: string index %lld out of range\\n\", (long long)idx);",
        "        exit(1);",
        "    }",
        "    if (!has_end) byte_end = i;",
        "    size_t char_len = byte_end - byte_start;",
        "    char* res = (char*)malloc(char_len + 1);",
        "    if (!res) { printf(\"Error: out of memory\\n\"); exit(1); }",
        "    memcpy(res, s + byte_start, char_len);",
        "    res[char_len] = '\\0';",
        "    return res;",
        "}",
        "static inline int64_t _meme_number_of(const char* s) {",
        "    if (s == NULL || s[0] == '\\0') {",
        "        printf(\"Error: empty string in number of\\n\");",
        "        exit(1);",
        "    }",
        "    const unsigned char* p = (const unsigned char*)s;",
        "    unsigned char c = p[0];",
        "    if (c < 0x80) return (int64_t)c;",
        "    if ((c & 0xE0) == 0xC0 && p[1] != '\\0') {",
        "        return (int64_t)(((c & 0x1F) << 6) | (p[1] & 0x3F));",
        "    }",
        "    if ((c & 0xF0) == 0xE0 && p[1] != '\\0' && p[2] != '\\0') {",
        "        return (int64_t)(((c & 0x0F) << 12) | ((p[1] & 0x3F) << 6) | (p[2] & 0x3F));",
        "    }",
        "    if ((c & 0xF8) == 0xF0 && p[1] != '\\0' && p[2] != '\\0' && p[3] != '\\0') {",
        "        return (int64_t)(((c & 0x07) << 18) | ((p[1] & 0x3F) << 12) | ((p[2] & 0x3F) << 6) | (p[3] & 0x3F));",
        "    }",
        "    return (int64_t)c;",
        "}",
        "static inline const char* _meme_character_of(int64_t cp) {",
        "    if (cp < 0 || cp > 0x10FFFF || (cp >= 0xD800 && cp <= 0xDFFF)) {",
        "        printf(\"Error: invalid codepoint %lld\\n\", (long long)cp);",
        "        exit(1);",
        "    }",
        "    char* buf = (char*)malloc(5);",
        "    if (buf == NULL) { exit(1); }",
        "    if (cp <= 0x7F) {",
        "        buf[0] = (char)cp;",
        "        buf[1] = '\\0';",
        "    } else if (cp <= 0x7FF) {",
        "        buf[0] = (char)(0xC0 | (cp >> 6));",
        "        buf[1] = (char)(0x80 | (cp & 0x3F));",
        "        buf[2] = '\\0';",
        "    } else if (cp <= 0xFFFF) {",
        "        buf[0] = (char)(0xE0 | (cp >> 12));",
        "        buf[1] = (char)(0x80 | ((cp >> 6) & 0x3F));",
        "        buf[2] = (char)(0x80 | (cp & 0x3F));",
        "        buf[3] = '\\0';",
        "    } else {",
        "        buf[0] = (char)(0xF0 | (cp >> 18));",
        "        buf[1] = (char)(0x80 | ((cp >> 12) & 0x3F));",
        "        buf[2] = (char)(0x80 | ((cp >> 6) & 0x3F));",
        "        buf[3] = (char)(0x80 | (cp & 0x3F));",
        "        buf[4] = '\\0';",
        "    }",
        "    return buf;",
        "}",
        "static inline const char* _meme_str_upper(const char* s) {",
        "    if (!s) return \"\";",
        "    size_t len = strlen(s);",
        "    if (len == SIZE_MAX) { printf(\"Error: out of memory\\n\"); exit(1); }",
        "    char* res = (char*)malloc(len + 1);",
        "    if (!res) { printf(\"Error: out of memory\\n\"); exit(1); }",
        "    for (size_t i = 0; i < len; ++i) res[i] = (char)toupper((unsigned char)s[i]);",
        "    res[len] = '\\0';",
        "    return res;",
        "}",
        "static inline const char* _meme_str_lower(const char* s) {",
        "    if (!s) return \"\";",
        "    size_t len = strlen(s);",
        "    if (len == SIZE_MAX) { printf(\"Error: out of memory\\n\"); exit(1); }",
        "    char* res = (char*)malloc(len + 1);",
        "    if (!res) { printf(\"Error: out of memory\\n\"); exit(1); }",
        "    for (size_t i = 0; i < len; ++i) res[i] = (char)tolower((unsigned char)s[i]);",
        "    res[len] = '\\0';",
        "    return res;",
        "}",
        "static inline const char* _meme_str_replace(const char* s, const char* old_sub, const char* new_sub) {",
        "    if (!s) return \"\";",
        "    if (!old_sub) old_sub = \"\";",
        "    if (!new_sub) new_sub = \"\";",
        "    size_t old_len = strlen(old_sub);",
        "    size_t new_len = strlen(new_sub);",
        "    size_t s_len = strlen(s);",
        "    if (old_len == 0) {",
        "        if (s_len >= SIZE_MAX - 1 || (new_len > 0 && s_len + 1 > (SIZE_MAX - s_len - 1) / new_len)) {",
        "            printf(\"Error: out of memory\\n\"); exit(1);",
        "        }",
        "        size_t cap = (s_len + 1) * new_len + s_len + 1;",
        "        char* res = (char*)malloc(cap);",
        "        if (!res) { printf(\"Error: out of memory\\n\"); exit(1); }",
        "        size_t w = 0;",
        "        for (size_t i = 0; i < s_len; ++i) {",
        "            memcpy(res + w, new_sub, new_len);",
        "            w += new_len;",
        "            res[w++] = s[i];",
        "        }",
        "        memcpy(res + w, new_sub, new_len);",
        "        w += new_len;",
        "        res[w] = '\\0';",
        "        return res;",
        "    }",
        "    size_t count = 0;",
        "    const char* p = s;",
        "    while ((p = strstr(p, old_sub)) != NULL) {",
        "        count++;",
        "        p += old_len;",
        "    }",
        "    size_t res_len;",
        "    if (new_len >= old_len) {",
        "        size_t diff = new_len - old_len;",
        "        if (s_len >= SIZE_MAX || (diff > 0 && count > (SIZE_MAX - 1 - s_len) / diff)) {",
        "            printf(\"Error: out of memory\\n\"); exit(1);",
        "        }",
        "        res_len = s_len + count * diff;",
        "    } else {",
        "        if (s_len >= SIZE_MAX) { printf(\"Error: out of memory\\n\"); exit(1); }",
        "        res_len = s_len - count * (old_len - new_len);",
        "    }",
        "    char* res = (char*)malloc(res_len + 1);",
        "    if (!res) { printf(\"Error: out of memory\\n\"); exit(1); }",
        "    size_t w = 0;",
        "    p = s;",
        "    while (1) {",
        "        const char* next = strstr(p, old_sub);",
        "        if (!next) {",
        "            size_t tail = strlen(p);",
        "            memcpy(res + w, p, tail);",
        "            w += tail;",
        "            break;",
        "        }",
        "        size_t chunk = next - p;",
        "        memcpy(res + w, p, chunk);",
        "        w += chunk;",
        "        memcpy(res + w, new_sub, new_len);",
        "        w += new_len;",
        "        p = next + old_len;",
        "    }",
        "    res[w] = '\\0';",
        "    return res;",
        "}",
        "static inline uint32_t _meme_ror32(uint32_t x, uint32_t n) {",
        "    return (x >> n) | (x << (32 - n));",
        "}",
        "typedef struct {",
        "    uint32_t h[8];",
        "    uint8_t buf[64];",
        "    size_t buf_len;",
        "    uint64_t bit_len;",
        "} _MemeSha256Ctx;",
        "static const uint32_t _MEME_SHA256_IV[8] = {",
        "    0x6a09e667u, 0xbb67ae85u, 0x3c6ef372u, 0xa54ff53au, 0x510e527fu, 0x9b05688cu, 0x1f83d9abu, 0x5be0cd19u",
        "};",
        "static const uint32_t _MEME_SHA256_K[64] = {",
        "    0x428a2f98u, 0x71374491u, 0xb5c0fbcfu, 0xe9b5dba5u, 0x3956c25bu, 0x59f111f1u, 0x923f82a4u, 0xab1c5ed5u,",
        "    0xd807aa98u, 0x12835b01u, 0x243185beu, 0x550c7dc3u, 0x72be5d74u, 0x80deb1feu, 0x9bdc06a7u, 0xc19bf174u,",
        "    0xe49b69c1u, 0xefbe4786u, 0x0fc19dc6u, 0x240ca1ccu, 0x2de92c6fu, 0x4a7484aau, 0x5cb0a9dcu, 0x76f988dau,",
        "    0x983e5152u, 0xa831c66du, 0xb00327c8u, 0xbf597fc7u, 0xc6e00bf3u, 0xd5a79147u, 0x06ca6351u, 0x14292967u,",
        "    0x27b70a85u, 0x2e1b2138u, 0x4d2c6dfcu, 0x53380d13u, 0x650a7354u, 0x766a0abbu, 0x81c2c92eu, 0x92722c85u,",
        "    0xa2bfe8a1u, 0xa81a664bu, 0xc24b8b70u, 0xc76c51a3u, 0xd192e819u, 0xd6990624u, 0xf40e3585u, 0x106aa070u,",
        "    0x19a4c116u, 0x1e376c08u, 0x2748774cu, 0x34b0bcb5u, 0x391c0cb3u, 0x4ed8aa4au, 0x5b9cca4fu, 0x682e6ff3u,",
        "    0x748f82eeu, 0x78a5636fu, 0x84c87814u, 0x8cc70208u, 0x90befffau, 0xa4506cebu, 0xbef9a3f7u, 0xc67178f2u",
        "};",
        "static inline void _meme_sha256_init(_MemeSha256Ctx* ctx) {",
        "    memcpy(ctx->h, _MEME_SHA256_IV, sizeof(_MEME_SHA256_IV));",
        "    ctx->buf_len = 0;",
        "    ctx->bit_len = 0;",
        "}",
        "static inline void _meme_sha256_compress(_MemeSha256Ctx* ctx, const uint8_t* chunk) {",
        "    uint32_t w[64];",
        "    for (int i = 0; i < 16; ++i) {",
        "        w[i] = ((uint32_t)chunk[4*i] << 24) | ((uint32_t)chunk[4*i+1] << 16) | ((uint32_t)chunk[4*i+2] << 8) | (uint32_t)chunk[4*i+3];",
        "    }",
        "    for (int i = 16; i < 64; ++i) {",
        "        uint32_t s0 = _meme_ror32(w[i - 15], 7) ^ _meme_ror32(w[i - 15], 18) ^ (w[i - 15] >> 3);",
        "        uint32_t s1 = _meme_ror32(w[i - 2], 17) ^ _meme_ror32(w[i - 2], 19) ^ (w[i - 2] >> 10);",
        "        w[i] = w[i - 16] + s0 + w[i - 7] + s1;",
        "    }",
        "    uint32_t a = ctx->h[0], b = ctx->h[1], c = ctx->h[2], d = ctx->h[3];",
        "    uint32_t e = ctx->h[4], f = ctx->h[5], g = ctx->h[6], hh = ctx->h[7];",
        "    for (int i = 0; i < 64; ++i) {",
        "        uint32_t s1 = _meme_ror32(e, 6) ^ _meme_ror32(e, 11) ^ _meme_ror32(e, 25);",
        "        uint32_t ch = (e & f) ^ ((~e) & g);",
        "        uint32_t t1 = hh + s1 + ch + _MEME_SHA256_K[i] + w[i];",
        "        uint32_t s0 = _meme_ror32(a, 2) ^ _meme_ror32(a, 13) ^ _meme_ror32(a, 22);",
        "        uint32_t maj = (a & b) ^ (a & c) ^ (b & c);",
        "        uint32_t t2 = s0 + maj;",
        "        hh = g; g = f; f = e; e = d + t1;",
        "        d = c; c = b; b = a; a = t1 + t2;",
        "    }",
        "    ctx->h[0] += a; ctx->h[1] += b; ctx->h[2] += c; ctx->h[3] += d;",
        "    ctx->h[4] += e; ctx->h[5] += f; ctx->h[6] += g; ctx->h[7] += hh;",
        "}",
        "static inline void _meme_sha256_update(_MemeSha256Ctx* ctx, const uint8_t* data, size_t len) {",
        "    ctx->bit_len += (uint64_t)len * 8ULL;",
        "    size_t pos = 0;",
        "    while (pos < len) {",
        "        size_t take = 64 - ctx->buf_len;",
        "        if (len - pos < take) take = len - pos;",
        "        memcpy(ctx->buf + ctx->buf_len, data + pos, take);",
        "        ctx->buf_len += take; pos += take;",
        "        if (ctx->buf_len == 64) { _meme_sha256_compress(ctx, ctx->buf); ctx->buf_len = 0; }",
        "    }",
        "}",
        "static inline const char* _meme_sha256_final(_MemeSha256Ctx* ctx) {",
        "    uint64_t bl = ctx->bit_len;",
        "    ctx->buf[ctx->buf_len++] = 0x80;",
        "    if (ctx->buf_len > 56) {",
        "        memset(ctx->buf + ctx->buf_len, 0, 64 - ctx->buf_len);",
        "        _meme_sha256_compress(ctx, ctx->buf);",
        "        ctx->buf_len = 0;",
        "    }",
        "    memset(ctx->buf + ctx->buf_len, 0, 56 - ctx->buf_len);",
        "    for (int i = 0; i < 8; ++i) ctx->buf[56 + i] = (uint8_t)((bl >> ((7 - i) * 8)) & 0xFF);",
        "    _meme_sha256_compress(ctx, ctx->buf);",
        "    char* res = (char*)malloc(65);",
        "    if (!res) exit(1);",
        "    for (int i = 0; i < 8; ++i) snprintf(res + (i * 8), 9, \"%08x\", ctx->h[i]);",
        "    res[64] = '\\0';",
        "    return res;",
        "}",
        "static inline const char* _meme_sha256_raw(const uint8_t* data, size_t len) {",
        "    _MemeSha256Ctx ctx; _meme_sha256_init(&ctx); if (len > 0) _meme_sha256_update(&ctx, data, len); return _meme_sha256_final(&ctx);",
        "}",
        "static inline const char* _meme_sha256(const char* s) {",
        "    if (!s) s = \"\";",
        "    return _meme_sha256_raw((const uint8_t*)s, strlen(s));",
        "}",
        "",
    ]

    # File I/O helpers
    file_helpers = [
        "static inline bool _meme_has_symlink_ancestor(const char* p) {",
        "    if (!p || p[0] == '\\0') return false;",
        "    size_t plen = strlen(p);",
        "    char* buf = (char*)malloc(plen + 1);",
        "    if (!buf) { printf(\"Error: out of memory\\n\"); exit(1); }",
        "    memcpy(buf, p, plen + 1);",
        "    for (size_t i = 1; i < plen; i++) {",
        "        if (buf[i] == '/' && buf[i - 1] != '/') {",
        "            buf[i] = '\\0';",
        "            struct stat lst;",
        "            if (lstat(buf, &lst) == 0 && S_ISLNK(lst.st_mode)) {",
        "                free(buf);",
        "                return true;",
        "            }",
        "            buf[i] = '/';",
        "        }",
        "    }",
        "    free(buf);",
        "    return false;",
        "}",
        "static inline const char* _meme_resolve_path(const char* path) {",
        "    const char* p = _meme_trim(path);",
        "    struct stat st;",
        "    if (stat(p, &st) == 0 || (p[0] == '/')) return p;",
        "    const char* sd = getenv(\"MEME_SOURCE_DIR\");",
        "    if (sd) {",
        "        const char* sds = _meme_trim(sd);",
        "        if (strlen(sds) > 0) {",
        "            size_t ccap = strlen(sds) + strlen(p) + 2;",
        "            char* cand = (char*)malloc(ccap);",
        "            if (!cand) { printf(\"Error: out of memory\\n\"); exit(1); }",
        "            snprintf(cand, ccap, \"%s/%s\", sds, p);",
        "            if (stat(cand, &st) == 0) return cand;",
        "        }",
        "    }",
        "    return p;",
        "}",
        "static inline bool _meme_file_exists(const char* path) {",
        "    const char* rp = _meme_resolve_path(path);",
        "    struct stat st;",
        "    if (stat(rp, &st) != 0) return false;",
        "    return S_ISREG(st.st_mode);",
        "}",
        "static inline bool _meme_try_read_file_bytes(const char* path, char** out, size_t* out_len) {",
        "    *out = NULL;",
        "    if (out_len) *out_len = 0;",
        "    const char* rp = _meme_resolve_path(path);",
        "    int fd = open(rp, O_RDONLY | O_NONBLOCK);",
        "    if (fd < 0) return false;",
        "    struct stat st;",
        "    if (fstat(fd, &st) != 0 || !S_ISREG(st.st_mode)) {",
        "        close(fd);",
        "        return false;",
        "    }",
        "    int fl = fcntl(fd, F_GETFL, 0);",
        "    if (fl >= 0) fcntl(fd, F_SETFL, fl & ~O_NONBLOCK);",
        "    if (st.st_size < 0 || (uint64_t)st.st_size >= (uint64_t)SIZE_MAX) {",
        "        close(fd);",
        "        return false;",
        "    }",
        "    FILE* f = fdopen(fd, \"rb\");",
        "    if (!f) {",
        "        close(fd);",
        "        return false;",
        "    }",
        "    size_t sz = (size_t)st.st_size;",
        "    char* buf = (char*)malloc(sz + 1);",
        "    if (!buf) {",
        "        fclose(f);",
        "        return false;",
        "    }",
        "    size_t n = fread(buf, 1, sz, f);",
        "    int rerr = ferror(f);",
        "    fclose(f);",
        "    if (rerr) {",
        "        free(buf);",
        "        return false;",
        "    }",
        "    buf[n] = '\\0';",
        "    *out = buf;",
        "    if (out_len) *out_len = n;",
        "    return true;",
        "}",
        "static inline bool _meme_try_read_file_string(const char* path, char** out) {",
        "    return _meme_try_read_file_bytes(path, out, NULL);",
        "}",
        "static inline const char* _meme_read_file_string(const char* path) {",
        "    char* buf = NULL;",
        "    if (!_meme_try_read_file_string(path, &buf)) {",
        "        printf(\"Error reading file: %s\\n\", path ? path : \"\");",
        "        exit(1);",
        "    }",
        "    return buf;",
        "}",
        "static inline void _meme_write_file(const char* path, const char* content) {",
        "    const char* p = _meme_trim(path);",
        "    size_t p_len = strlen(p);",
        "    if (!p || p[0] == '\\0' || p[p_len - 1] == '/' || _meme_has_symlink_ancestor(p)) {",
        "        printf(\"Error writing file: %s\\n\", path ? path : \"\");",
        "        exit(1);",
        "    }",
        "    struct stat lst;",
        "    if (lstat(p, &lst) == 0 && (S_ISLNK(lst.st_mode) || !S_ISREG(lst.st_mode))) {",
        "        printf(\"Error writing file: %s\\n\", path ? path : \"\");",
        "        exit(1);",
        "    }",
        "    const char* slash = strrchr(p, '/');",
        "    size_t dir_len = slash ? (size_t)(slash - p + 1) : 0;",
        "    char* tmp_path = (char*)malloc(dir_len + 32);",
        "    if (!tmp_path) {",
        "        printf(\"Error writing file: %s\\n\", path ? path : \"\");",
        "        exit(1);",
        "    }",
        "    if (dir_len > 0) memcpy(tmp_path, p, dir_len);",
        "    memcpy(tmp_path + dir_len, \".meme_tmp_XXXXXX\", 17);",
        "    int fd = mkstemp(tmp_path);",
        "    if (fd >= 0) {",
        "        mode_t _m = umask(0); umask(_m);",
        "        if (fchmod(fd, 0666 & ~_m) != 0) {",
        "            close(fd); unlink(tmp_path); fd = -1;",
        "        }",
        "    }",
        "    if (fd < 0) {",
        "        free(tmp_path);",
        "        printf(\"Error writing file: %s\\n\", path ? path : \"\");",
        "        exit(1);",
        "    }",
        "    if (content) {",
        "        size_t len = strlen(content);",
        "        size_t off = 0;",
        "        while (off < len) {",
        "            ssize_t w = write(fd, content + off, len - off);",
        "            if (w <= 0) {",
        "                if (w < 0 && errno == EINTR) continue;",
        "                close(fd);",
        "                unlink(tmp_path);",
        "                free(tmp_path);",
        "                printf(\"Error writing file: %s\\n\", path ? path : \"\");",
        "                exit(1);",
        "            }",
        "            off += (size_t)w;",
        "        }",
        "    }",
        "    if (close(fd) != 0) {",
        "        unlink(tmp_path);",
        "        free(tmp_path);",
        "        printf(\"Error writing file: %s\\n\", path ? path : \"\");",
        "        exit(1);",
        "    }",
        "    if (lstat(p, &lst) == 0 && (S_ISLNK(lst.st_mode) || !S_ISREG(lst.st_mode))) {",
        "        unlink(tmp_path);",
        "        free(tmp_path);",
        "        printf(\"Error writing file: %s\\n\", path ? path : \"\");",
        "        exit(1);",
        "    }",
        "    if (rename(tmp_path, p) != 0) {",
        "        unlink(tmp_path);",
        "        free(tmp_path);",
        "        printf(\"Error writing file: %s\\n\", path ? path : \"\");",
        "        exit(1);",
        "    }",
        "    free(tmp_path);",
        "}",
        "static inline void _meme_append_file(const char* path, const char* content) {",
        "    const char* p = _meme_trim(path);",
        "    size_t p_len = strlen(p);",
        "    if (!p || p[0] == '\\0' || p[p_len - 1] == '/' || _meme_has_symlink_ancestor(p)) {",
        "        printf(\"Error writing file: %s\\n\", path ? path : \"\");",
        "        exit(1);",
        "    }",
        "    struct stat lst;",
        "    if (lstat(p, &lst) == 0 && (S_ISLNK(lst.st_mode) || !S_ISREG(lst.st_mode))) {",
        "        printf(\"Error writing file: %s\\n\", path ? path : \"\");",
        "        exit(1);",
        "    }",
        "    int fd = open(p, O_WRONLY | O_CREAT | O_APPEND | O_NOFOLLOW | O_NONBLOCK, 0644);",
        "    if (fd < 0) {",
        "        printf(\"Error writing file: %s\\n\", path ? path : \"\");",
        "        exit(1);",
        "    }",
        "    struct stat fst;",
        "    if (fstat(fd, &fst) != 0 || !S_ISREG(fst.st_mode)) {",
        "        close(fd);",
        "        printf(\"Error writing file: %s\\n\", path ? path : \"\");",
        "        exit(1);",
        "    }",
        "    int fl = fcntl(fd, F_GETFL, 0);",
        "    if (fl >= 0) fcntl(fd, F_SETFL, fl & ~O_NONBLOCK);",
        "    if (content) {",
        "        size_t len = strlen(content);",
        "        size_t off = 0;",
        "        while (off < len) {",
        "            ssize_t w = write(fd, content + off, len - off);",
        "            if (w <= 0) {",
        "                if (w < 0 && errno == EINTR) continue;",
        "                close(fd);",
        "                printf(\"Error writing file: %s\\n\", path ? path : \"\");",
        "                exit(1);",
        "            }",
        "            off += (size_t)w;",
        "        }",
        "    }",
        "    if (close(fd) != 0) {",
        "        printf(\"Error writing file: %s\\n\", path ? path : \"\");",
        "        exit(1);",
        "    }",
        "}",
        "static inline void _meme_copy_file_raw(const char* rsrc, const char* dst, const char* err_verb, const char* orig_src) {",
        "    const char* p = _meme_trim(dst);",
        "    size_t p_len = strlen(p);",
        "    if (!p || p[0] == '\\0' || p[p_len - 1] == '/' || _meme_has_symlink_ancestor(p)) {",
        "        printf(\"Error %s file: %s\\n\", err_verb, orig_src ? orig_src : \"\");",
        "        exit(1);",
        "    }",
        "    struct stat lst;",
        "    if (lstat(p, &lst) == 0 && (S_ISLNK(lst.st_mode) || !S_ISREG(lst.st_mode))) {",
        "        printf(\"Error %s file: %s\\n\", err_verb, orig_src ? orig_src : \"\");",
        "        exit(1);",
        "    }",
        "    int fin_fd = open(rsrc, O_RDONLY | O_NONBLOCK);",
        "    if (fin_fd < 0) {",
        "        printf(\"Error %s file: %s\\n\", err_verb, orig_src ? orig_src : \"\");",
        "        exit(1);",
        "    }",
        "    struct stat st;",
        "    if (fstat(fin_fd, &st) != 0 || !S_ISREG(st.st_mode)) {",
        "        close(fin_fd);",
        "        printf(\"Error %s file: %s\\n\", err_verb, orig_src ? orig_src : \"\");",
        "        exit(1);",
        "    }",
        "    int fl = fcntl(fin_fd, F_GETFL, 0);",
        "    if (fl >= 0) fcntl(fin_fd, F_SETFL, fl & ~O_NONBLOCK);",
        "    FILE* fin = fdopen(fin_fd, \"rb\");",
        "    if (!fin) {",
        "        close(fin_fd);",
        "        printf(\"Error %s file: %s\\n\", err_verb, orig_src ? orig_src : \"\");",
        "        exit(1);",
        "    }",
        "    const char* slash = strrchr(p, '/');",
        "    size_t dir_len = slash ? (size_t)(slash - p + 1) : 0;",
        "    char* tmp_path = (char*)malloc(dir_len + 32);",
        "    if (!tmp_path) {",
        "        fclose(fin);",
        "        printf(\"Error %s file: %s\\n\", err_verb, orig_src ? orig_src : \"\");",
        "        exit(1);",
        "    }",
        "    if (dir_len > 0) memcpy(tmp_path, p, dir_len);",
        "    memcpy(tmp_path + dir_len, \".meme_tmp_XXXXXX\", 17);",
        "    int fd = mkstemp(tmp_path);",
        "    if (fd >= 0) {",
        "        mode_t _m = umask(0); umask(_m);",
        "        if (fchmod(fd, 0666 & ~_m) != 0) {",
        "            close(fd); unlink(tmp_path); fd = -1;",
        "        }",
        "    }",
        "    if (fd < 0) {",
        "        free(tmp_path);",
        "        fclose(fin);",
        "        printf(\"Error %s file: %s\\n\", err_verb, orig_src ? orig_src : \"\");",
        "        exit(1);",
        "    }",
        "    char buf[8192];",
        "    size_t n;",
        "    while ((n = fread(buf, 1, sizeof(buf), fin)) > 0) {",
        "        size_t off = 0;",
        "        while (off < n) {",
        "            ssize_t w = write(fd, buf + off, n - off);",
        "            if (w <= 0) {",
        "                if (w < 0 && errno == EINTR) continue;",
        "                fclose(fin); close(fd); unlink(tmp_path); free(tmp_path);",
        "                printf(\"Error %s file: %s\\n\", err_verb, orig_src ? orig_src : \"\");",
        "                exit(1);",
        "            }",
        "            off += (size_t)w;",
        "        }",
        "    }",
        "    int rerr = ferror(fin);",
        "    fclose(fin);",
        "    if (rerr || close(fd) != 0) {",
        "        unlink(tmp_path); free(tmp_path);",
        "        printf(\"Error %s file: %s\\n\", err_verb, orig_src ? orig_src : \"\");",
        "        exit(1);",
        "    }",
        "    if (lstat(p, &lst) == 0 && (S_ISLNK(lst.st_mode) || !S_ISREG(lst.st_mode))) {",
        "        unlink(tmp_path); free(tmp_path);",
        "        printf(\"Error %s file: %s\\n\", err_verb, orig_src ? orig_src : \"\");",
        "        exit(1);",
        "    }",
        "    if (rename(tmp_path, p) != 0) {",
        "        unlink(tmp_path); free(tmp_path);",
        "        printf(\"Error %s file: %s\\n\", err_verb, orig_src ? orig_src : \"\");",
        "        exit(1);",
        "    }",
        "    free(tmp_path);",
        "}",
        "static inline void _meme_copy_file(const char* src, const char* dst) {",
        "    _meme_copy_file_raw(_meme_resolve_path(src), dst, \"copying\", src);",
        "}",
        "static inline void _meme_move_file(const char* src, const char* dst) {",
        "    const char* rsrc = _meme_trim(src);",
        "    size_t rlen = strlen(rsrc);",
        "    if (!rsrc || rsrc[0] == '\\0' || rsrc[rlen - 1] == '/' || _meme_has_symlink_ancestor(rsrc)) {",
        "        printf(\"Error moving file: %s\\n\", src ? src : \"\");",
        "        exit(1);",
        "    }",
        "    struct stat st;",
        "    if (lstat(rsrc, &st) != 0 || S_ISLNK(st.st_mode) || !S_ISREG(st.st_mode)) {",
        "        printf(\"Error moving file: %s\\n\", src ? src : \"\");",
        "        exit(1);",
        "    }",
        "    const char* target = _meme_trim(dst);",
        "    size_t t_len = strlen(target);",
        "    struct stat lst;",
        "    if (!target || target[0] == '\\0' || target[t_len - 1] == '/' || _meme_has_symlink_ancestor(target) || (lstat(target, &lst) == 0 && (S_ISLNK(lst.st_mode) || !S_ISREG(lst.st_mode)))) {",
        "        printf(\"Error moving file: %s\\n\", src ? src : \"\");",
        "        exit(1);",
        "    }",
        "    if (rename(rsrc, target) != 0) {",
        "        if (errno != EXDEV) {",
        "            printf(\"Error moving file: %s\\n\", src ? src : \"\");",
        "            exit(1);",
        "        }",
        "        _meme_copy_file_raw(rsrc, target, \"moving\", src);",
        "        if (unlink(rsrc) != 0) {",
        "            printf(\"Error moving file: %s\\n\", src ? src : \"\");",
        "            exit(1);",
        "        }",
        "    }",
        "}",
        "static inline void _meme_rename_file(const char* path, const char* new_name) {",
        "    const char* p = _meme_trim(path);",
        "    size_t plen = strlen(p);",
        "    if (!p || p[0] == '\\0' || p[plen - 1] == '/' || _meme_has_symlink_ancestor(p)) {",
        "        printf(\"Error renaming file: %s\\n\", path ? path : \"\");",
        "        exit(1);",
        "    }",
        "    struct stat st;",
        "    if (lstat(p, &st) != 0 || S_ISLNK(st.st_mode) || !S_ISREG(st.st_mode)) {",
        "        printf(\"Error renaming file: %s\\n\", path ? path : \"\");",
        "        exit(1);",
        "    }",
        "    const char* nn = _meme_trim(new_name);",
        "    if (!nn || nn[0] == '\\0' || strcmp(nn, \".\") == 0 || strcmp(nn, \"..\") == 0 || strchr(nn, '/') != NULL || strchr(nn, '\\\\') != NULL) {",
        "        printf(\"Error renaming file: %s\\n\", path ? path : \"\");",
        "        exit(1);",
        "    }",
        "    const char* last_slash_p = strrchr(p, '/');",
        "    size_t nn_len = strlen(nn);",
        "    size_t tcap = (last_slash_p ? (size_t)(last_slash_p - p) + 1 : 0) + nn_len + 1;",
        "    char* target = (char*)malloc(tcap);",
        "    if (!target) { printf(\"Error renaming file: %s\\n\", path ? path : \"\"); exit(1); }",
        "    if (last_slash_p) {",
        "        size_t dir_len = (size_t)(last_slash_p - p);",
        "        memcpy(target, p, dir_len);",
        "        target[dir_len] = '/';",
        "        memcpy(target + dir_len + 1, nn, nn_len + 1);",
        "    } else {",
        "        memcpy(target, nn, nn_len + 1);",
        "    }",
        "    struct stat lst;",
        "    if (target[0] == '\\0' || (lstat(target, &lst) == 0 && (S_ISLNK(lst.st_mode) || !S_ISREG(lst.st_mode)))) {",
        "        free(target);",
        "        printf(\"Error renaming file: %s\\n\", path ? path : \"\");",
        "        exit(1);",
        "    }",
        "    if (rename(p, target) != 0) {",
        "        if (errno != EXDEV) {",
        "            free(target);",
        "            printf(\"Error renaming file: %s\\n\", path ? path : \"\");",
        "            exit(1);",
        "        }",
        "        _meme_copy_file_raw(p, target, \"renaming\", path);",
        "        if (unlink(p) != 0) {",
        "            free(target);",
        "            printf(\"Error renaming file: %s\\n\", path ? path : \"\");",
        "            exit(1);",
        "        }",
        "    }",
        "    free(target);",
        "}",
        "static inline void _meme_delete_file(const char* path) {",
        "    const char* p = _meme_trim(path);",
        "    size_t p_len = p ? strlen(p) : 0;",
        "    if (!p || p_len == 0 || p[p_len - 1] == '/' || _meme_has_symlink_ancestor(p)) {",
        "        printf(\"Error deleting file: %s\\n\", path ? path : \"\");",
        "        exit(1);",
        "    }",
        "    struct stat lst;",
        "    if (lstat(p, &lst) != 0 || !S_ISREG(lst.st_mode)) {",
        "        printf(\"Error deleting file: %s\\n\", path ? path : \"\");",
        "        exit(1);",
        "    }",
        "    if (unlink(p) != 0) {",
        "        printf(\"Error deleting file: %s\\n\", path ? path : \"\");",
        "        exit(1);",
        "    }",
        "}",
        "static inline void _meme_create_directory(const char* path) {",
        "    const char* p = _meme_trim(path);",
        "    size_t plen = strlen(p);",
        "    if (plen == 0) return;",
        "    if (_meme_has_symlink_ancestor(p)) {",
        "        printf(\"Error creating directory: %s\\n\", path ? path : \"\");",
        "        exit(1);",
        "    }",
        "    char* tmp = (char*)malloc(plen + 1);",
        "    if (!tmp) { printf(\"Error creating directory: %s\\n\", path ? path : \"\"); exit(1); }",
        "    memcpy(tmp, p, plen + 1);",
        "    size_t len = plen;",
        "    while (len > 1 && tmp[len - 1] == '/') { tmp[--len] = '\\0'; }",
        "    for (char* s = tmp + 1; *s; s++) {",
        "        if (*s == '/' && s > tmp && s[-1] != '/') {",
        "            *s = '\\0';",
        "            if (mkdir(tmp, 0755) != 0) {",
        "                struct stat lst;",
        "                if (errno != EEXIST || lstat(tmp, &lst) != 0 || !S_ISDIR(lst.st_mode)) {",
        "                    free(tmp);",
        "                    printf(\"Error creating directory: %s\\n\", path ? path : \"\");",
        "                    exit(1);",
        "                }",
        "            }",
        "            *s = '/';",
        "        }",
        "    }",
        "    if (mkdir(tmp, 0755) != 0) {",
        "        struct stat lst;",
        "        if (errno != EEXIST || lstat(tmp, &lst) != 0 || !S_ISDIR(lst.st_mode)) {",
        "            free(tmp);",
        "            printf(\"Error creating directory: %s\\n\", path ? path : \"\");",
        "            exit(1);",
        "        }",
        "    }",
        "    free(tmp);",
        "}",
        "",
    ]

    # File container helpers
    file_container_helpers = [
        "static inline int _meme_strcmp_qsort(const void* a, const void* b) {",
        "    const char* const* sa = (const char* const*)a;",
        "    const char* const* sb = (const char* const*)b;",
        "    return strcmp(*sa, *sb);",
        "}",
        "static inline meme_list_String _meme_list_files(const char* path) {",
        "    const char* rpath = _meme_resolve_path(path);",
        "    struct stat st;",
        "    if (stat(rpath, &st) != 0 || !S_ISDIR(st.st_mode)) {",
        "        printf(\"Error listing directory: %s\\n\", path ? path : \"\");",
        "        exit(1);",
        "    }",
        "    DIR* d = opendir(rpath);",
        "    if (!d) {",
        "        printf(\"Error listing directory: %s\\n\", path ? path : \"\");",
        "        exit(1);",
        "    }",
        "    meme_list_String res = _meme_list_String_new();",
        "    struct dirent* ent;",
        "    while ((ent = readdir(d)) != NULL) {",
        "        if (strcmp(ent->d_name, \".\") == 0 || strcmp(ent->d_name, \"..\") == 0) continue;",
        "        size_t elen = strlen(ent->d_name);",
        "        char* item = (char*)malloc(elen + 1);",
        "        if (!item) { closedir(d); printf(\"Error: out of memory\\n\"); exit(1); }",
        "        memcpy(item, ent->d_name, elen + 1);",
        "        _meme_list_String_append(&res, item);",
        "    }",
        "    closedir(d);",
        "    if (res.len > 1) {",
        "        qsort(res.data, (size_t)res.len, sizeof(const char*), _meme_strcmp_qsort);",
        "    }",
        "    return res;",
        "}",
        "static inline meme_list_String _meme_split_lines(const char* raw) {",
        "    meme_list_String res = _meme_list_String_new();",
        "    if (!raw || raw[0] == '\\0') {",
        "        return res;",
        "    }",
        "    size_t len = strlen(raw);",
        "    if (len > 0 && raw[len - 1] == '\\n') {",
        "        len--;",
        "    }",
        "    const char* p = raw;",
        "    const char* end = raw + len;",
        "    while (p <= end) {",
        "        const char* next_nl = (const char*)memchr(p, '\\n', (size_t)(end - p));",
        "        size_t part_len = next_nl ? (size_t)(next_nl - p) : (size_t)(end - p);",
        "        char* part = (char*)malloc(part_len + 1);",
        "        if (!part) { printf(\"Error: out of memory\\n\"); exit(1); }",
        "        memcpy(part, p, part_len);",
        "        part[part_len] = '\\0';",
        "        _meme_list_String_append(&res, part);",
        "        if (!next_nl) break;",
        "        p = next_nl + 1;",
        "    }",
        "    return res;",
        "}",
        "static inline meme_list_String _meme_read_file_lines(const char* path) {",
        "    return _meme_split_lines(_meme_read_file_string(path));",
        "}",
        "",
    ]

    # Input helpers
    input_helpers = [
        "static inline int _meme_strcasecmp(const char* s1, const char* s2) {",
        "    if (!s1) s1 = \"\";",
        "    if (!s2) s2 = \"\";",
        "    while (*s1 && *s2) {",
        "        int d = tolower((unsigned char)*s1) - tolower((unsigned char)*s2);",
        "        if (d != 0) return d;",
        "        s1++; s2++;",
        "    }",
        "    return tolower((unsigned char)*s1) - tolower((unsigned char)*s2);",
        "}",
        "static inline int64_t _meme_parse_int(const char* s) {",
        "    if (!s) {",
        "        printf(\"Error parsing integer: \\n\");",
        "        exit(1);",
        "    }",
        "    const char* ts = _meme_trim(s);",
        "    if (!ts || !*ts) {",
        "        printf(\"Error parsing integer: %s\\n\", s);",
        "        exit(1);",
        "    }",
        "    char* end = NULL;",
        "    errno = 0;",
        "    long long v = strtoll(ts, &end, 10);",
        "    if (errno != 0 || end == ts || *end != '\\0') {",
        "        printf(\"Error parsing integer: %s\\n\", s);",
        "        exit(1);",
        "    }",
        "    return (int64_t)v;",
        "}",
        "static inline bool _meme_try_parse_int(const char* s, int64_t* out) {",
        "    if (!s) return false;",
        "    const char* ts = _meme_trim(s);",
        "    if (!ts || !*ts) return false;",
        "    char* end = NULL;",
        "    errno = 0;",
        "    long long v = strtoll(ts, &end, 10);",
        "    if (errno != 0 || end == ts || *end != '\\0') return false;",
        "    *out = (int64_t)v;",
        "    return true;",
        "}",
        "static inline bool _meme_is_digit(const char* s) {",
        "    return (s != NULL && strlen(s) == 1 && s[0] >= '0' && s[0] <= '9');",
        "}",
        "static inline bool _meme_is_letter(const char* s) {",
        "    return (s != NULL && strlen(s) == 1 && ((s[0] >= 'A' && s[0] <= 'Z') || (s[0] >= 'a' && s[0] <= 'z')));",
        "}",
        "static inline bool _meme_is_upper(const char* s) {",
        "    return (s != NULL && strlen(s) == 1 && s[0] >= 'A' && s[0] <= 'Z');",
        "}",
        "static inline bool _meme_is_lower(const char* s) {",
        "    return (s != NULL && strlen(s) == 1 && s[0] >= 'a' && s[0] <= 'z');",
        "}",
        "static inline double _meme_parse_float(const char* s) {",
        "    if (!s) return 0.0;",
        "    char* end = NULL;",
        "    return strtod(s, &end);",
        "}",
        "static inline bool _meme_parse_bool(const char* s) {",
        "    if (!s) return false;",
        "    const char* ts = _meme_trim(s);",
        "    return (_meme_strcasecmp(ts, \"true\") == 0 || strcmp(ts, \"1\") == 0 || _meme_strcasecmp(ts, \"yes\") == 0);",
        "}",
        "",
    ]

    # Argv helpers
    argv_helpers = [
        "static int _meme_argc = 0;",
        "static char** _meme_argv = NULL;",
        "static inline const char* _meme_arg_at(int64_t idx) {",
        "    if (idx < 0 || idx >= _meme_argc) {",
        "        printf(\"Error: argument index %lld out of range\\n\", (long long)idx);",
        "        exit(1);",
        "    }",
        "    return _meme_argv[idx];",
        "}",
        "",
    ]

    # Random helpers (SplitMix64)
    random_helpers = [
        "static uint64_t _meme_rng_state = 88172645463325252ULL;",
        "static inline void _meme_seed_random(int64_t seed) {",
        "    _meme_rng_state = (uint64_t)seed;",
        "}",
        "static inline uint64_t _meme_rand64(void) {",
        "    _meme_rng_state += 0x9E3779B97F4A7C15ULL;",
        "    uint64_t z = _meme_rng_state;",
        "    z = (z ^ (z >> 30)) * 0xBF58476D1CE4E5B9ULL;",
        "    z = (z ^ (z >> 27)) * 0x94D049BB133111EBULL;",
        "    return z ^ (z >> 31);",
        "}",
        "static inline double _meme_rand_float(void) {",
        "    return (double)(_meme_rand64() >> 11) * (1.0 / 9007199254740992.0);",
        "}",
        "static inline double _meme_rand_float_range(double lo, double hi) {",
        "    if (!isfinite(lo) || !isfinite(hi) || lo > hi || !isfinite(hi - lo)) {",
        "        fprintf(stderr, \"Error: random float range invalid\\n\");",
        "        exit(1);",
        "    }",
        "    double r = _meme_rand_float();",
        "    if (lo == hi) return lo;",
        "    double v = lo + r * (hi - lo);",
        "    if (v >= hi) v = nextafter(hi, lo);",
        "    return v;",
        "}",
        "static inline int64_t _meme_rand_int(int64_t lo, int64_t hi) {",
        "    if (hi < lo) {",
        "        fprintf(stderr, \"Error: random integer range invalid\\n\");",
        "        exit(1);",
        "    }",
        "    if (hi == lo) return lo;",
        "    uint64_t diff = (uint64_t)hi - (uint64_t)lo;",
        "    if (diff == UINT64_MAX) return (int64_t)_meme_rand64();",
        "    uint64_t range = diff + 1ULL;",
        "    uint64_t threshold = (0ULL - range) % range;",
        "    for (;;) {",
        "        uint64_t r = _meme_rand64();",
        "        if (r >= threshold) return (int64_t)((uint64_t)lo + (r % range));",
        "    }",
        "}",
        "",
    ]

    # JSON parser helpers
    json_helpers = [
        "typedef enum { _MEME_JSON_STR, _MEME_JSON_BOOL, _MEME_JSON_NUM } _MemeJsonKind;",
        "typedef struct {",
        "    _MemeJsonKind kind;",
        "    char* s;",
        "    bool b;",
        "} _MemeJsonTok;",
        "_Noreturn static inline void _meme_json_fail(const char* msg) {",
        "    fprintf(stderr, \"Error reading JSON file: %s\\n\", msg);",
        "    exit(1);",
        "}",
        "static inline void _meme_append_utf8(_MemeSB* sb, unsigned int cp) {",
        "    if (cp <= 0x7F) {",
        "        _meme_sb_append_char(sb, (char)cp);",
        "    } else if (cp <= 0x7FF) {",
        "        _meme_sb_append_char(sb, (char)(0xC0 | (cp >> 6)));",
        "        _meme_sb_append_char(sb, (char)(0x80 | (cp & 0x3F)));",
        "    } else if (cp <= 0xFFFF) {",
        "        _meme_sb_append_char(sb, (char)(0xE0 | (cp >> 12)));",
        "        _meme_sb_append_char(sb, (char)(0x80 | ((cp >> 6) & 0x3F)));",
        "        _meme_sb_append_char(sb, (char)(0x80 | (cp & 0x3F)));",
        "    } else if (cp <= 0x10FFFF) {",
        "        _meme_sb_append_char(sb, (char)(0xF0 | (cp >> 18)));",
        "        _meme_sb_append_char(sb, (char)(0x80 | ((cp >> 12) & 0x3F)));",
        "        _meme_sb_append_char(sb, (char)(0x80 | ((cp >> 6) & 0x3F)));",
        "        _meme_sb_append_char(sb, (char)(0x80 | (cp & 0x3F)));",
        "    }",
        "}",
        "static inline void _meme_push_json_tok(_MemeJsonTok** toks, size_t* count, size_t* cap, _MemeJsonKind kind, char* s, bool b) {",
        "    if (*count >= *cap) {",
        "        if (*cap > SIZE_MAX / 2 / sizeof(_MemeJsonTok)) {",
        "            printf(\"Error: out of memory\\n\");",
        "            exit(1);",
        "        }",
        "        size_t ncap = (*cap) * 2;",
        "        _MemeJsonTok* nt = (_MemeJsonTok*)realloc(*toks, sizeof(_MemeJsonTok) * ncap);",
        "        if (!nt) {",
        "            printf(\"Error: out of memory\\n\");",
        "            exit(1);",
        "        }",
        "        *toks = nt;",
        "        *cap = ncap;",
        "    }",
        "    (*toks)[*count].kind = kind;",
        "    (*toks)[*count].s = s;",
        "    (*toks)[*count].b = b;",
        "    (*count)++;",
        "}",
        "static inline size_t _meme_parse_json_tokens(const char* path, _MemeJsonTok** out_tokens) {",
        "    char* raw = NULL;",
        "    size_t n = 0;",
        "    if (!_meme_try_read_file_bytes(path, &raw, &n)) {",
        "        char buf[256]; snprintf(buf, sizeof(buf), \"cannot open %s\", path); _meme_json_fail(buf);",
        "    }",
        "    size_t i = 0;",
        "    while (i < n && isspace((unsigned char)raw[i])) i++;",
        "    if (i >= n || raw[i] != '[') _meme_json_fail(\"expected JSON array\");",
        "    i++;",
        "    while (i < n && isspace((unsigned char)raw[i])) i++;",
        "    size_t cap = 16;",
        "    size_t count = 0;",
        "    _MemeJsonTok* toks = (_MemeJsonTok*)malloc(sizeof(_MemeJsonTok) * cap);",
        "    if (!toks) { printf(\"Error: out of memory\\n\"); exit(1); }",
        "    if (i < n && raw[i] == ']') {",
        "        i++;",
        "        while (i < n && isspace((unsigned char)raw[i])) i++;",
        "        if (i != n) _meme_json_fail(\"trailing data after JSON array\");",
        "        *out_tokens = toks;",
        "        return 0;",
        "    }",
        "    while (true) {",
        "        while (i < n && isspace((unsigned char)raw[i])) i++;",
        "        if (i >= n) _meme_json_fail(\"unterminated JSON array\");",
        "        if (raw[i] == '\"') {",
        "            i++;",
        "            _MemeSB sb = _meme_sb_new();",
        "            while (i < n && raw[i] != '\"') {",
        "                if (raw[i] == '\\\\') {",
        "                    i++;",
        "                    if (i >= n) _meme_json_fail(\"unterminated string escape\");",
        "                    switch (raw[i]) {",
        "                        case '\"': _meme_sb_append_char(&sb, '\"'); break;",
        "                        case '\\\\': _meme_sb_append_char(&sb, '\\\\'); break;",
        "                        case '/': _meme_sb_append_char(&sb, '/'); break;",
        "                        case 'b': _meme_sb_append_char(&sb, '\\b'); break;",
        "                        case 'f': _meme_sb_append_char(&sb, '\\f'); break;",
        "                        case 'n': _meme_sb_append_char(&sb, '\\n'); break;",
        "                        case 'r': _meme_sb_append_char(&sb, '\\r'); break;",
        "                        case 't': _meme_sb_append_char(&sb, '\\t'); break;",
        "                        case 'u': {",
        "                            if (n - i <= 4) _meme_json_fail(\"invalid unicode escape\");",
        "                            char hex[5] = { raw[i+1], raw[i+2], raw[i+3], raw[i+4], '\\0' };",
        "                            char* hend = NULL;",
        "                            unsigned long cp = strtoul(hex, &hend, 16);",
        "                            if (hend != hex + 4) _meme_json_fail(\"invalid unicode escape\");",
        "                            _meme_append_utf8(&sb, (unsigned int)cp);",
        "                            i += 4;",
        "                            break;",
        "                        }",
        "                        default: _meme_json_fail(\"invalid escape sequence\");",
        "                    }",
        "                } else {",
        "                    _meme_sb_append_char(&sb, raw[i]);",
        "                }",
        "                i++;",
        "            }",
        "            if (i >= n || raw[i] != '\"') _meme_json_fail(\"unterminated string literal\");",
        "            i++;",
        "            _meme_push_json_tok(&toks, &count, &cap, _MEME_JSON_STR, sb.data, false);",
        "        } else {",
        "            size_t start = i;",
        "            while (i < n && !isspace((unsigned char)raw[i]) && raw[i] != ',' && raw[i] != ']') {",
        "                if (raw[i] == '[' || raw[i] == '{' || raw[i] == '}' || raw[i] == '\"') {",
        "                    _meme_json_fail(\"unexpected nested or malformed token\");",
        "                }",
        "                i++;",
        "            }",
        "            if (i == start) _meme_json_fail(\"expected element\");",
        "            size_t tlen = i - start;",
        "            if (tlen > SIZE_MAX - 1) { printf(\"Error: out of memory\\n\"); exit(1); }",
        "            char* tok = (char*)malloc(tlen + 1);",
        "            if (!tok) { printf(\"Error: out of memory\\n\"); exit(1); }",
        "            memcpy(tok, raw + start, tlen);",
        "            tok[tlen] = '\\0';",
        "            if (strcmp(tok, \"true\") == 0) {",
        "                _meme_push_json_tok(&toks, &count, &cap, _MEME_JSON_BOOL, tok, true);",
        "            } else if (strcmp(tok, \"false\") == 0) {",
        "                _meme_push_json_tok(&toks, &count, &cap, _MEME_JSON_BOOL, tok, false);",
        "            } else if (strcmp(tok, \"null\") == 0) {",
        "                _meme_json_fail(\"JSON null is not allowed\");",
        "            } else {",
        "                _meme_push_json_tok(&toks, &count, &cap, _MEME_JSON_NUM, tok, false);",
        "            }",
        "        }",
        "        while (i < n && isspace((unsigned char)raw[i])) i++;",
        "        if (i < n && raw[i] == ',') { i++; continue; }",
        "        else if (i < n && raw[i] == ']') { i++; break; }",
        "        else { _meme_json_fail(\"expected `,` or `]`\"); }",
        "    }",
        "    while (i < n && isspace((unsigned char)raw[i])) i++;",
        "    if (i != n) _meme_json_fail(\"trailing data after JSON array\");",
        "    *out_tokens = toks;",
        "    return count;",
        "}",
        "",
    ]

        # Struct declarations in dependency order
    struct_decls: list[str] = []

    for el_t in list_elem_types:
        struct_decls.extend(_emit_list_struct(el_t))
    struct_decls.append("")

    for el_t in set_elem_types:
        struct_decls.extend(_emit_set_struct(el_t))
    struct_decls.append("")

    emitted_maps: set[tuple[str, str]] = set()
    for k_t, v_t in map_types:
        if k_t not in gen.records and v_t not in gen.records:
            struct_decls.extend(_emit_map_struct(k_t, v_t))
            emitted_maps.add((k_t, v_t))
    struct_decls.append("")

    # All optionals (primitives, records, lists, sets, non-record maps)
    emitted_opts: set[str] = set()
    for inner in opt_types:
        if not (inner.startswith("Map<") and any(r in inner for r in gen.records)):
            struct_decls.extend(_emit_opt_struct(inner, gen))
            emitted_opts.add(inner)
    struct_decls.append("")

    # Records in dependency order, emitting map and opt types as dependencies are satisfied
    emitted_records: set[str] = set()
    for r in sorted_records:
        struct_decls.extend(_emit_record_decl(r, gen))
        struct_decls.append("")
        emitted_records.add(r.name)
        for k_t, v_t in map_types:
            if (k_t, v_t) not in emitted_maps:
                k_ok = k_t not in gen.records or k_t in emitted_records
                v_ok = v_t not in gen.records or v_t in emitted_records
                if k_ok and v_ok:
                    struct_decls.extend(_emit_map_struct(k_t, v_t))
                    struct_decls.append("")
                    emitted_maps.add((k_t, v_t))
        for inner in opt_types:
            if inner not in emitted_opts:
                mt = _map_types_of(inner)
                if mt and mt in emitted_maps:
                    struct_decls.extend(_emit_opt_struct(inner, gen))
                    struct_decls.append("")
                    emitted_opts.add(inner)

    # Any remaining maps
    for k_t, v_t in map_types:
        if (k_t, v_t) not in emitted_maps:
            struct_decls.extend(_emit_map_struct(k_t, v_t))
            struct_decls.append("")
            emitted_maps.add((k_t, v_t))

    # Any remaining optionals
    for inner in opt_types:
        if inner not in emitted_opts:
            struct_decls.extend(_emit_opt_struct(inner, gen))
            struct_decls.append("")
            emitted_opts.add(inner)

    # Prototypes for all container & record helpers
    all_protos: list[str] = []
    for el_t in list_elem_types:
        all_protos.extend(_emit_list_proto(el_t, gen))
    for el_t in set_elem_types:
        all_protos.extend(_emit_set_proto(el_t, gen))
    for k_t, v_t in map_types:
        all_protos.extend(_emit_map_proto(k_t, v_t, gen))
    for inner in opt_types:
        all_protos.extend(_emit_opt_proto(inner, gen))
    for r in sorted_records:
        all_protos.extend(_emit_record_proto(r, gen))
    if all_protos:
        all_protos.append("")

    # Specialized JSON readers for primitive element types
    json_readers = [
        "static inline meme_list_Int _meme_read_json_list_int(const char* path) {",
        "    _MemeJsonTok* toks = NULL;",
        "    size_t n = _meme_parse_json_tokens(path, &toks);",
        "    meme_list_Int out = _meme_list_Int_new();",
        "    for (size_t i = 0; i < n; ++i) {",
        "        if (toks[i].kind != _MEME_JSON_NUM) _meme_json_fail(\"expected Int element\");",
        "        char* end = NULL;",
        "        errno = 0;",
        "        int64_t v = strtoll(toks[i].s, &end, 10);",
        "        if (errno == ERANGE || !end || *end != '\\0') {",
        "            char buf[256]; snprintf(buf, sizeof(buf), \"expected Int, got `%s`\", toks[i].s);",
        "            _meme_json_fail(buf);",
        "        }",
        "        _meme_list_Int_append(&out, v);",
        "    }",
        "    return out;",
        "}",
        "static inline meme_list_Float _meme_read_json_list_float(const char* path) {",
        "    _MemeJsonTok* toks = NULL;",
        "    size_t n = _meme_parse_json_tokens(path, &toks);",
        "    meme_list_Float out = _meme_list_Float_new();",
        "    for (size_t i = 0; i < n; ++i) {",
        "        if (toks[i].kind != _MEME_JSON_NUM) _meme_json_fail(\"expected Float element\");",
        "        char* end = NULL;",
        "        double v = strtod(toks[i].s, &end);",
        "        if (!end || *end != '\\0' || !isfinite(v)) {",
        "            char buf[256]; snprintf(buf, sizeof(buf), \"expected Float, got `%s`\", toks[i].s);",
        "            _meme_json_fail(buf);",
        "        }",
        "        _meme_list_Float_append(&out, v);",
        "    }",
        "    return out;",
        "}",
        "static inline meme_list_String _meme_read_json_list_string(const char* path) {",
        "    _MemeJsonTok* toks = NULL;",
        "    size_t n = _meme_parse_json_tokens(path, &toks);",
        "    meme_list_String out = _meme_list_String_new();",
        "    for (size_t i = 0; i < n; ++i) {",
        "        if (toks[i].kind != _MEME_JSON_STR) _meme_json_fail(\"expected String element\");",
        "        _meme_list_String_append(&out, toks[i].s);",
        "    }",
        "    return out;",
        "}",
        "static inline meme_list_Bool _meme_read_json_list_bool(const char* path) {",
        "    _MemeJsonTok* toks = NULL;",
        "    size_t n = _meme_parse_json_tokens(path, &toks);",
        "    meme_list_Bool out = _meme_list_Bool_new();",
        "    for (size_t i = 0; i < n; ++i) {",
        "        if (toks[i].kind != _MEME_JSON_BOOL) _meme_json_fail(\"expected Bool element\");",
        "        _meme_list_Bool_append(&out, toks[i].b);",
        "    }",
        "    return out;",
        "}",
        "static inline meme_list_Int _meme_rand_list(int64_t count, int64_t lo, int64_t hi) {",
        "    meme_list_Int out = _meme_list_Int_new();",
        "    if (count > 0) {",
        "        for (int64_t i = 0; i < count; ++i) _meme_list_Int_append(&out, _meme_rand_int(lo, hi));",
        "    }",
        "    return out;",
        "}",
        "",
    ]

    # String verbs that return/take meme_list_String
    str_container_helpers = [
        "static inline meme_list_String _meme_str_split(const char* s, const char* sep) {",
        "    if (!sep || strlen(sep) == 0) {",
        "        printf(\"Error: empty separator in split\\n\");",
        "        exit(1);",
        "    }",
        "    meme_list_String out = _meme_list_String_new();",
        "    if (!s) s = \"\";",
        "    size_t sep_len = strlen(sep);",
        "    const char* p = s;",
        "    while (1) {",
        "        const char* found = strstr(p, sep);",
        "        if (!found) {",
        "            size_t tail_len = strlen(p);",
        "            if (tail_len == SIZE_MAX) { printf(\"Error: out of memory\\n\"); exit(1); }",
        "            char* part = (char*)malloc(tail_len + 1);",
        "            if (!part) { printf(\"Error: out of memory\\n\"); exit(1); }",
        "            memcpy(part, p, tail_len);",
        "            part[tail_len] = '\\0';",
        "            _meme_list_String_append(&out, part);",
        "            break;",
        "        }",
        "        size_t part_len = found - p;",
        "        if (part_len == SIZE_MAX) { printf(\"Error: out of memory\\n\"); exit(1); }",
        "        char* part = (char*)malloc(part_len + 1);",
        "        if (!part) { printf(\"Error: out of memory\\n\"); exit(1); }",
        "        memcpy(part, p, part_len);",
        "        part[part_len] = '\\0';",
        "        _meme_list_String_append(&out, part);",
        "        p = found + sep_len;",
        "    }",
        "    return out;",
        "}",
        "static inline const char* _meme_str_join(meme_list_String items, const char* sep) {",
        "    if (!sep) sep = \"\";",
        "    _MemeSB sb = _meme_sb_new();",
        "    for (int64_t i = 0; i < items.len; ++i) {",
        "        if (i > 0) _meme_sb_append(&sb, sep);",
        "        _meme_sb_append(&sb, items.data[i]);",
        "    }",
        "    return sb.data;",
        "}",
        "",
    ]

    # Helper function bodies
    helper_bodies: list[str] = []
    for el_t in list_elem_types:
        helper_bodies.extend(_emit_list_body(el_t, gen))
        helper_bodies.append("")
    for el_t in set_elem_types:
        helper_bodies.extend(_emit_set_body(el_t, gen))
        helper_bodies.append("")
    for k_t, v_t in map_types:
        helper_bodies.extend(_emit_map_body(k_t, v_t, gen))
        helper_bodies.append("")
    for inner in opt_types:
        helper_bodies.extend(_emit_opt_body(inner, gen))
        helper_bodies.append("")
    for r in sorted_records:
        helper_bodies.extend(_emit_record_body(r, gen))
        helper_bodies.append("")

    # Function declarations and definitions
    fn_fwd_decls: list[str] = []
    for fn in funcs:
        params = ", ".join(f"{_c_type(p.param_type)} {_c_ident(p.name)}" for p in fn.params)
        fn_fwd_decls.append(f"{_c_type(fn.return_type)} {_c_ident(fn.name)}({params});")
    if fn_fwd_decls:
        fn_fwd_decls.append("")

    fn_blocks: list[str] = []
    for fn in funcs:
        fn_blocks.extend(gen.gen_func(fn))
        fn_blocks.append("")

    # Main function
    main_scope: dict[str, MemeType] = {}
    main_lines: list[str] = [
        "int main(int meme_argc, char** meme_argv) {",
        "    _meme_argc = meme_argc;",
        "    _meme_argv = meme_argv;",
    ]
    if test_blocks:
        main_lines.append("    if (meme_argc > 2 && strcmp(meme_argv[1], \"--meme-test\") == 0) {")
        for idx, tb in enumerate(test_blocks):
            pfx = "if" if idx == 0 else "else if"
            main_lines.append(f"        {pfx} (strcmp(meme_argv[2], {_escape_c_str(tb.name)}) == 0) {{")
            tb_scope = dict(main_scope)
            for s in tb.body:
                main_lines.extend(gen.gen_stmt(s, tb_scope, indent=3))
            main_lines.append("            return 0;")
            main_lines.append("        }")
        main_lines.append("        else {")
        main_lines.append("            fprintf(stderr, \"Unknown test block: %s\\n\", meme_argv[2]);")
        main_lines.append("            exit(1);")
        main_lines.append("        }")
        main_lines.append("    }")
    for stmt in main_stmts:
        main_lines.extend(gen.gen_stmt(stmt, main_scope, indent=1))
    main_lines.append("    return 0;")
    main_lines.append("}")
    main_lines.append("")

    json_record_helpers: list[str] = []
    record_readers: list[str] = []
    all_read_records = _get_transitive_json_records(
        gen.json_records_read | gen.json_record_lists_read,
        gen.records,
    )
    if gen.uses_json_records or gen.uses_json_list_opt or all_read_records:
        json_record_helpers.extend(_C_JSON_PARSER_HELPERS)
    if all_read_records:
        for r_name in sorted(all_read_records):
            r_ident = _c_ident(r_name)
            record_readers.append(f"static inline bool _meme_parse_record_{r_ident}(const _MemeJV* _jv, {r_ident}* _out);")
        record_readers.append("")
        for r_name in sorted(all_read_records):
            r_fields = gen.records.get(r_name, {})
            record_readers.extend(_emit_c_json_record_reader(r_name, r_fields, set(gen.records.keys())))
            record_readers.append("")

    record_writers: list[str] = []
    all_write_records = _get_transitive_json_records(
        gen.json_records_write,
        gen.records,
    )
    if gen.uses_json_write or all_write_records:
        record_writers.extend([
            "static inline char* _meme_format_json_float(double v) {",
            "    char* s = _meme_format_float(v, 6);",
            "    char* dot = strchr(s, '.');",
            "    if (dot) {",
            "        size_t len = strlen(s);",
            "        while (len > 0 && s[len - 1] == '0') {",
            "            s[len - 1] = '\\0';",
            "            len--;",
            "        }",
            "        if (len > 0 && s[len - 1] == '.') {",
            "            s[len] = '0';",
            "            s[len + 1] = '\\0';",
            "        }",
            "    }",
            "    return s;",
            "}",
            "",
            "static inline char* _meme_escape_json_str(const char* s) {",
            "    if (!s) s = \"\";",
            "    size_t len = strlen(s);",
            "    if (len > (SIZE_MAX - 3) / 6) {",
            "        printf(\"Error: out of memory\\n\");",
            "        exit(1);",
            "    }",
            "    char* buf = (char*)malloc(len * 6 + 3);",
            "    if (!buf) {",
            "        printf(\"Error: out of memory\\n\");",
            "        exit(1);",
            "    }",
            "    char* p = buf;",
            "    *p++ = '\"';",
            "    for (size_t i = 0; i < len; i++) {",
            "        unsigned char c = (unsigned char)s[i];",
            "        if (c == '\"') { *p++ = '\\\\'; *p++ = '\"'; }",
            "        else if (c == '\\\\') { *p++ = '\\\\'; *p++ = '\\\\'; }",
            "        else if (c == '\\n') { *p++ = '\\\\'; *p++ = 'n'; }",
            "        else if (c == '\\r') { *p++ = '\\\\'; *p++ = 'r'; }",
            "        else if (c == '\\t') { *p++ = '\\\\'; *p++ = 't'; }",
            "        else if (c < 0x20) {",
            "            p += sprintf(p, \"\\\\u%04x\", c);",
            "        } else {",
            "            *p++ = c;",
            "        }",
            "    }",
            "    *p++ = '\"';",
            "    *p = '\\0';",
            "    return buf;",
            "}",
            "",
        ])
        for r_name in sorted(all_write_records):
            r_ident = _c_ident(r_name)
            record_writers.append(f"static inline char* _meme_serialize_json_record_{r_ident}({r_ident} rec);")
        record_writers.append("")
        for r_name in sorted(all_write_records):
            r_fields = gen.records.get(r_name, {})
            record_writers.extend(_emit_c_json_record_writer(r_name, r_fields, set(gen.records.keys())))
            record_writers.append("")

    env_helpers: list[str] = []
    if gen.uses_env:
        env_helpers.extend([
            "static inline meme_opt_String _meme_env_var(const char* name) {",
            "    if (!name) return (meme_opt_String){0};",
            "    const char* val = getenv(name);",
            "    if (val != NULL) {",
            "        size_t vn = strlen(val);",
            "        char* copy = (char*)malloc(vn + 1);",
            "        if (!copy) { printf(\"Error: out of memory\\n\"); exit(1); }",
            "        memcpy(copy, val, vn + 1);",
            "        return (meme_opt_String){ .present = true, .value = copy };",
            "    }",
            "    return (meme_opt_String){0};",
            "}",
            "",
        ])
    if gen.uses_env_or:
        env_helpers.extend([
            "static inline const char* _meme_env_var_or(const char* name, const char* fallback) {",
            "    if (!name) return fallback;",
            "    const char* val = getenv(name);",
            "    if (val == NULL) return fallback;",
            "    size_t vn = strlen(val);",
            "    char* copy = (char*)malloc(vn + 1);",
            "    if (!copy) { printf(\"Error: out of memory\\n\"); exit(1); }",
            "    memcpy(copy, val, vn + 1);",
            "    return copy;",
            "}",
            "",
        ])

    opt_file_helpers: list[str] = []
    if gen.uses_read_file_string_opt:
        opt_file_helpers.extend([
            "static inline meme_opt_String _meme_read_file_string_opt(const char* path) {",
            "    char* buf = NULL;",
            "    if (!_meme_try_read_file_string(path, &buf)) return (meme_opt_String){0};",
            "    return (meme_opt_String){ .present = true, .value = buf };",
            "}",
            "",
            "static inline const char* _meme_read_file_string_or(const char* path, const char* dflt) {",
            "    meme_opt_String o = _meme_read_file_string_opt(path);",
            "    return o.present ? o.value : dflt;",
            "}",
            "",
        ])

    if gen.uses_read_file_lines_opt:
        opt_file_helpers.extend([
            "static inline meme_opt_List_String _meme_read_file_lines_opt(const char* path) {",
            "    meme_opt_String o = _meme_read_file_string_opt(path);",
            "    if (!o.present) return (meme_opt_List_String){0};",
            "    return (meme_opt_List_String){ .present = true, .value = _meme_split_lines(o.value) };",
            "}",
            "",
            "static inline meme_list_String _meme_read_file_lines_or(const char* path, meme_list_String dflt) {",
            "    meme_opt_List_String o = _meme_read_file_lines_opt(path);",
            "    return o.present ? o.value : dflt;",
            "}",
            "",
        ])

    for el in sorted(gen.json_list_opt_types):
        if el == "int":
            opt_file_helpers.extend([
                "static inline meme_opt_List_Int _meme_read_json_list_int_opt(const char* path) {",
                "    _MemeJV* root = _meme_read_json_file(path);",
                "    if (!root || root->kind != _MEME_J_ARR) {",
                "        _meme_free_jv(root);",
                "        return (meme_opt_List_Int){0};",
                "    }",
                "    meme_list_Int list = _meme_list_Int_new();",
                "    for (size_t i = 0; i < root->arr_len; ++i) {",
                "        _MemeJV* it = root->arr[i];",
                "        if (!it || it->kind != _MEME_J_NUM || !it->is_int) {",
                "            _meme_free_jv(root);",
                "            return (meme_opt_List_Int){0};",
                "        }",
                "        _meme_list_Int_append(&list, it->i_val);",
                "    }",
                "    _meme_free_jv(root);",
                "    return (meme_opt_List_Int){ .present = true, .value = list };",
                "}",
                "",
                "static inline meme_list_Int _meme_read_json_list_int_or(const char* path, meme_list_Int dflt) {",
                "    meme_opt_List_Int o = _meme_read_json_list_int_opt(path);",
                "    return o.present ? o.value : dflt;",
                "}",
                "",
            ])
        elif el == "float":
            opt_file_helpers.extend([
                "static inline meme_opt_List_Float _meme_read_json_list_float_opt(const char* path) {",
                "    _MemeJV* root = _meme_read_json_file(path);",
                "    if (!root || root->kind != _MEME_J_ARR) {",
                "        _meme_free_jv(root);",
                "        return (meme_opt_List_Float){0};",
                "    }",
                "    meme_list_Float list = _meme_list_Float_new();",
                "    for (size_t i = 0; i < root->arr_len; ++i) {",
                "        _MemeJV* it = root->arr[i];",
                "        if (!it || it->kind != _MEME_J_NUM) {",
                "            _meme_free_jv(root);",
                "            return (meme_opt_List_Float){0};",
                "        }",
                "        _meme_list_Float_append(&list, it->num);",
                "    }",
                "    _meme_free_jv(root);",
                "    return (meme_opt_List_Float){ .present = true, .value = list };",
                "}",
                "",
                "static inline meme_list_Float _meme_read_json_list_float_or(const char* path, meme_list_Float dflt) {",
                "    meme_opt_List_Float o = _meme_read_json_list_float_opt(path);",
                "    return o.present ? o.value : dflt;",
                "}",
                "",
            ])
        elif el == "string":
            opt_file_helpers.extend([
                "static inline meme_opt_List_String _meme_read_json_list_string_opt(const char* path) {",
                "    _MemeJV* root = _meme_read_json_file(path);",
                "    if (!root || root->kind != _MEME_J_ARR) {",
                "        _meme_free_jv(root);",
                "        return (meme_opt_List_String){0};",
                "    }",
                "    meme_list_String list = _meme_list_String_new();",
                "    for (size_t i = 0; i < root->arr_len; ++i) {",
                "        _MemeJV* it = root->arr[i];",
                "        if (!it || it->kind != _MEME_J_STR) {",
                "            _meme_free_jv(root);",
                "            return (meme_opt_List_String){0};",
                "        }",
                "        char* s = (char*)malloc(strlen(it->str) + 1);",
                "        if (!s) { _meme_free_jv(root); printf(\"Error: out of memory\\n\"); exit(1); }",
                "        strcpy(s, it->str);",
                "        _meme_list_String_append(&list, s);",
                "    }",
                "    _meme_free_jv(root);",
                "    return (meme_opt_List_String){ .present = true, .value = list };",
                "}",
                "",
                "static inline meme_list_String _meme_read_json_list_string_or(const char* path, meme_list_String dflt) {",
                "    meme_opt_List_String o = _meme_read_json_list_string_opt(path);",
                "    return o.present ? o.value : dflt;",
                "}",
                "",
            ])
        elif el == "bool":
            opt_file_helpers.extend([
                "static inline meme_opt_List_Bool _meme_read_json_list_bool_opt(const char* path) {",
                "    _MemeJV* root = _meme_read_json_file(path);",
                "    if (!root || root->kind != _MEME_J_ARR) {",
                "        _meme_free_jv(root);",
                "        return (meme_opt_List_Bool){0};",
                "    }",
                "    meme_list_Bool list = _meme_list_Bool_new();",
                "    for (size_t i = 0; i < root->arr_len; ++i) {",
                "        _MemeJV* it = root->arr[i];",
                "        if (!it || it->kind != _MEME_J_BOOL) {",
                "            _meme_free_jv(root);",
                "            return (meme_opt_List_Bool){0};",
                "        }",
                "        _meme_list_Bool_append(&list, it->b);",
                "    }",
                "    _meme_free_jv(root);",
                "    return (meme_opt_List_Bool){ .present = true, .value = list };",
                "}",
                "",
                "static inline meme_list_Bool _meme_read_json_list_bool_or(const char* path, meme_list_Bool dflt) {",
                "    meme_opt_List_Bool o = _meme_read_json_list_bool_opt(path);",
                "    return o.present ? o.value : dflt;",
                "}",
                "",
            ])

    process_helpers: list[str] = []
    if gen.uses_run_command or gen.uses_run_interactive:
        process_helpers.extend([
            "static inline char** _meme_build_c_argv(meme_list_String argv) {",
            "    if (argv.len <= 0 || !argv.data || !argv.data[0] || argv.data[0][0] == '\\0') return NULL;",
            "    for (int64_t i = 0; i < argv.len; ++i) {",
            "        if (!argv.data[i]) return NULL;",
            "    }",
            "    if ((uint64_t)argv.len > (uint64_t)(SIZE_MAX / sizeof(char*)) - 1) {",
            "        printf(\"Error: out of memory\\n\");",
            "        exit(1);",
            "    }",
            "    char** c_argv = (char**)malloc(sizeof(char*) * ((size_t)argv.len + 1));",
            "    if (!c_argv) { printf(\"Error: out of memory\\n\"); exit(1); }",
            "    for (int64_t i = 0; i < argv.len; ++i) {",
            "        size_t slen = strlen(argv.data[i]);",
            "        c_argv[i] = (char*)malloc(slen + 1);",
            "        if (!c_argv[i]) {",
            "            for (int64_t j = 0; j < i; ++j) free(c_argv[j]);",
            "            free(c_argv);",
            "            printf(\"Error: out of memory\\n\");",
            "            exit(1);",
            "        }",
            "        memcpy(c_argv[i], argv.data[i], slen + 1);",
            "    }",
            "    c_argv[argv.len] = NULL;",
            "    return c_argv;",
            "}",
            "",
            "static inline void _meme_free_c_argv(char** c_argv) {",
            "    if (!c_argv) return;",
            "    for (size_t i = 0; c_argv[i] != NULL; ++i) free(c_argv[i]);",
            "    free(c_argv);",
            "}",
            "",
            "static inline bool _meme_set_cloexec(int fd) {",
            "    int fl = fcntl(fd, F_GETFD, 0);",
            "    if (fl < 0) return false;",
            "    return fcntl(fd, F_SETFD, fl | FD_CLOEXEC) == 0;",
            "}",
            "",
            "static inline bool _meme_pipe_cloexec(int p[2]) {",
            "    if (pipe(p) != 0) return false;",
            "    if (!_meme_set_cloexec(p[0]) || !_meme_set_cloexec(p[1])) {",
            "        close(p[0]); close(p[1]);",
            "        return false;",
            "    }",
            "    return true;",
            "}",
            "",
            "_Noreturn static inline void _meme_child_fail_exec(int exec_fd, int err_val) {",
            "    size_t woff = 0;",
            "    const char* ep = (const char*)&err_val;",
            "    while (woff < sizeof(err_val)) {",
            "        ssize_t w = write(exec_fd, ep + woff, sizeof(err_val) - woff);",
            "        if (w < 0) { if (errno == EINTR) continue; break; }",
            "        if (w == 0) break;",
            "        woff += (size_t)w;",
            "    }",
            "    close(exec_fd);",
            "    _exit(127);",
            "}",
            "",
            "static inline int _meme_dup_above_stdio(int fd, bool cloexec) {",
            "    if (fd > STDERR_FILENO) return fd;",
            "#ifdef F_DUPFD_CLOEXEC",
            "    int nfd = cloexec ? fcntl(fd, F_DUPFD_CLOEXEC, 3) : fcntl(fd, F_DUPFD, 3);",
            "#else",
            "    int nfd = fcntl(fd, F_DUPFD, 3);",
            "    if (nfd >= 0 && cloexec && fcntl(nfd, F_SETFD, FD_CLOEXEC) != 0) { close(nfd); return -1; }",
            "#endif",
            "    if (nfd < 0) return -1;",
            "    close(fd);",
            "    return nfd;",
            "}",
            "",
            "static inline bool _meme_spawn_exec(",
            "    meme_list_String argv,",
            "    bool capture_stdio,",
            "    int* out_pipe,",
            "    int* err_pipe,",
            "    int* exec_pipe,",
            "    const struct sigaction* old_int,",
            "    const struct sigaction* old_quit,",
            "    pid_t* out_pid",
            ") {",
            "    char** c_argv = _meme_build_c_argv(argv);",
            "    if (!c_argv) return false;",
            "    if (capture_stdio) {",
            "        if (!_meme_pipe_cloexec(out_pipe)) {",
            "            _meme_free_c_argv(c_argv);",
            "            return false;",
            "        }",
            "        if (!_meme_pipe_cloexec(err_pipe)) {",
            "            close(out_pipe[0]); close(out_pipe[1]);",
            "            _meme_free_c_argv(c_argv);",
            "            return false;",
            "        }",
            "    }",
            "    if (!_meme_pipe_cloexec(exec_pipe)) {",
            "        if (capture_stdio) {",
            "            close(out_pipe[0]); close(out_pipe[1]);",
            "            close(err_pipe[0]); close(err_pipe[1]);",
            "        }",
            "        _meme_free_c_argv(c_argv);",
            "        return false;",
            "    }",
            "    fflush(NULL);",
            "    pid_t pid = fork();",
            "    if (pid < 0) {",
            "        if (capture_stdio) {",
            "            close(out_pipe[0]); close(out_pipe[1]);",
            "            close(err_pipe[0]); close(err_pipe[1]);",
            "        }",
            "        close(exec_pipe[0]); close(exec_pipe[1]);",
            "        _meme_free_c_argv(c_argv);",
            "        return false;",
            "    }",
            "    if (pid == 0) {",
            "        close(exec_pipe[0]);",
            "        if (old_int) sigaction(SIGINT, old_int, NULL);",
            "        if (old_quit) sigaction(SIGQUIT, old_quit, NULL);",
            "        if (capture_stdio) {",
            "            close(out_pipe[0]);",
            "            close(err_pipe[0]);",
            "            exec_pipe[1] = _meme_dup_above_stdio(exec_pipe[1], true);",
            "            if (exec_pipe[1] < 0) _exit(127);",
            "            out_pipe[1] = _meme_dup_above_stdio(out_pipe[1], false);",
            "            if (out_pipe[1] < 0) _meme_child_fail_exec(exec_pipe[1], errno);",
            "            err_pipe[1] = _meme_dup_above_stdio(err_pipe[1], false);",
            "            if (err_pipe[1] < 0) _meme_child_fail_exec(exec_pipe[1], errno);",
            "            int devnull = open(\"/dev/null\", O_RDONLY);",
            "            if (devnull >= 0) {",
            "                if (devnull != STDIN_FILENO) {",
            "                    while (dup2(devnull, STDIN_FILENO) < 0) {",
            "                        if (errno == EINTR) continue;",
            "                        _meme_child_fail_exec(exec_pipe[1], errno);",
            "                    }",
            "                    close(devnull);",
            "                }",
            "            } else {",
            "                close(STDIN_FILENO);",
            "            }",
            "            while (dup2(out_pipe[1], STDOUT_FILENO) < 0) {",
            "                if (errno == EINTR) continue;",
            "                _meme_child_fail_exec(exec_pipe[1], errno);",
            "            }",
            "            while (dup2(err_pipe[1], STDERR_FILENO) < 0) {",
            "                if (errno == EINTR) continue;",
            "                _meme_child_fail_exec(exec_pipe[1], errno);",
            "            }",
            "            if (out_pipe[1] > STDERR_FILENO) close(out_pipe[1]);",
            "            if (err_pipe[1] > STDERR_FILENO && err_pipe[1] != out_pipe[1]) close(err_pipe[1]);",
            "        }",
            "        execvp(c_argv[0], c_argv);",
            "        _meme_child_fail_exec(exec_pipe[1], errno);",
            "    }",
            "    if (capture_stdio) {",
            "        close(out_pipe[1]);",
            "        close(err_pipe[1]);",
            "    }",
            "    close(exec_pipe[1]);",
            "    _meme_free_c_argv(c_argv);",
            "    *out_pid = pid;",
            "    return true;",
            "}",
            "",
            "static inline bool _meme_finish_exec(pid_t pid, int exec_read_fd, int64_t* out_exit_code) {",
            "    int child_exec_errno = 0;",
            "    size_t exec_bytes = 0;",
            "    char* ep_dst = (char*)&child_exec_errno;",
            "    while (exec_bytes < sizeof(child_exec_errno)) {",
            "        ssize_t er = read(exec_read_fd, ep_dst + exec_bytes, sizeof(child_exec_errno) - exec_bytes);",
            "        if (er < 0) { if (errno == EINTR) continue; break; }",
            "        if (er == 0) break;",
            "        exec_bytes += (size_t)er;",
            "    }",
            "    close(exec_read_fd);",
            "    int status = 0;",
            "    pid_t wp;",
            "    do { wp = waitpid(pid, &status, 0); } while (wp < 0 && errno == EINTR);",
            "    if (exec_bytes > 0 || wp < 0) return false;",
            "    int64_t exit_code = 1;",
            "    if (WIFEXITED(status)) exit_code = (int64_t)WEXITSTATUS(status);",
            "    else if (WIFSIGNALED(status)) exit_code = 128LL + (int64_t)WTERMSIG(status);",
            "    *out_exit_code = exit_code;",
            "    return true;",
            "}",
            "",
        ])

    if gen.uses_run_command:
        pr_ec = _c_ident("exit_code")
        pr_out = _c_ident("stdout")
        pr_err = _c_ident("stderr")
        process_helpers.extend([
            "static inline void _meme_abort_run_command_oom(",
            "    pid_t pid, char* out_buf, char* err_buf, int fd0, int fd1, int exec_fd",
            ") {",
            "    free(out_buf);",
            "    free(err_buf);",
            "    if (fd0 >= 0) close(fd0);",
            "    if (fd1 >= 0) close(fd1);",
            "    close(exec_fd);",
            "    kill(pid, SIGKILL);",
            "    int st_oom = 0;",
            "    while (waitpid(pid, &st_oom, 0) < 0 && errno == EINTR) {}",
            "    printf(\"Error: out of memory\\n\");",
            "    exit(1);",
            "}",
            "",
            "static inline meme_opt_ProcessResult _meme_run_command(meme_list_String argv) {",
            "    int out_pipe[2], err_pipe[2], exec_pipe[2];",
            "    pid_t pid = 0;",
            "    if (!_meme_spawn_exec(argv, true, out_pipe, err_pipe, exec_pipe, NULL, NULL, &pid)) {",
            "        return (meme_opt_ProcessResult){0};",
            "    }",
            "    struct pollfd pfds[2];",
            "    pfds[0].fd = out_pipe[0]; pfds[0].events = POLLIN; pfds[0].revents = 0;",
            "    pfds[1].fd = err_pipe[0]; pfds[1].events = POLLIN; pfds[1].revents = 0;",
            "    size_t out_cap = 256, out_len = 0;",
            "    char* out_buf = (char*)malloc(out_cap);",
            "    size_t err_cap = 256, err_len = 0;",
            "    char* err_buf = (char*)malloc(err_cap);",
            "    if (!out_buf || !err_buf) {",
            "        _meme_abort_run_command_oom(pid, out_buf, err_buf, pfds[0].fd, pfds[1].fd, exec_pipe[0]);",
            "        return (meme_opt_ProcessResult){0};",
            "    }",
            "    int open_count = 2;",
            "    while (open_count > 0) {",
            "        int pr = poll(pfds, 2, -1);",
            "        if (pr < 0) {",
            "            if (errno == EINTR) continue;",
            "            break;",
            "        }",
            "        for (int k = 0; k < 2; ++k) {",
            "            if (pfds[k].fd < 0) continue;",
            "            if (pfds[k].revents & (POLLIN | POLLHUP | POLLERR | POLLNVAL)) {",
            "                char tmp[8192];",
            "                ssize_t nr;",
            "                do { nr = read(pfds[k].fd, tmp, sizeof(tmp)); } while (nr < 0 && errno == EINTR);",
            "                if (nr > 0) {",
            "                    size_t chunk = (size_t)nr;",
            "                    char** db = (k == 0) ? &out_buf : &err_buf;",
            "                    size_t* dl = (k == 0) ? &out_len : &err_len;",
            "                    size_t* dc = (k == 0) ? &out_cap : &err_cap;",
            "                    if (chunk > SIZE_MAX - 1 - *dl) {",
            "                        _meme_abort_run_command_oom(pid, out_buf, err_buf, pfds[0].fd, pfds[1].fd, exec_pipe[0]);",
            "                        return (meme_opt_ProcessResult){0};",
            "                    }",
            "                    if (*dl + chunk + 1 > *dc) {",
            "                        size_t ncap = *dc;",
            "                        while (ncap < *dl + chunk + 1) {",
            "                            if (ncap > SIZE_MAX / 2) { ncap = *dl + chunk + 1; break; }",
            "                            ncap *= 2;",
            "                        }",
            "                        char* nb = (char*)realloc(*db, ncap);",
            "                        if (!nb) {",
            "                            _meme_abort_run_command_oom(pid, out_buf, err_buf, pfds[0].fd, pfds[1].fd, exec_pipe[0]);",
            "                            return (meme_opt_ProcessResult){0};",
            "                        }",
            "                        *db = nb;",
            "                        *dc = ncap;",
            "                    }",
            "                    memcpy(*db + *dl, tmp, chunk);",
            "                    *dl += chunk;",
            "                } else {",
            "                    close(pfds[k].fd);",
            "                    pfds[k].fd = -1;",
            "                    open_count--;",
            "                }",
            "            }",
            "        }",
            "    }",
            "    if (pfds[0].fd >= 0) close(pfds[0].fd);",
            "    if (pfds[1].fd >= 0) close(pfds[1].fd);",
            "    int64_t exit_code = 1;",
            "    if (!_meme_finish_exec(pid, exec_pipe[0], &exit_code)) {",
            "        free(out_buf);",
            "        free(err_buf);",
            "        return (meme_opt_ProcessResult){0};",
            "    }",
            "    out_buf[out_len] = '\\0';",
            "    err_buf[err_len] = '\\0';",
            "    ProcessResult* pr = (ProcessResult*)malloc(sizeof(ProcessResult));",
            "    if (!pr) {",
            "        free(out_buf); free(err_buf);",
            "        printf(\"Error: out of memory\\n\");",
            "        exit(1);",
            "    }",
            f"    pr->{pr_ec} = exit_code;",
            f"    pr->{pr_out} = out_buf;",
            f"    pr->{pr_err} = err_buf;",
            "    return (meme_opt_ProcessResult){ .present = true, .value = pr };",
            "}",
            "",
        ])

    if gen.uses_run_interactive:
        process_helpers.extend([
            "static inline meme_opt_Int _meme_run_interactive(meme_list_String argv) {",
            "    int exec_pipe[2];",
            "    pid_t pid = 0;",
            "    struct sigaction sa_ign;",
            "    memset(&sa_ign, 0, sizeof(sa_ign));",
            "    sa_ign.sa_handler = SIG_IGN;",
            "    sigemptyset(&sa_ign.sa_mask);",
            "    struct sigaction old_int, old_quit;",
            "    bool has_int = (sigaction(SIGINT, &sa_ign, &old_int) == 0);",
            "    bool has_quit = (sigaction(SIGQUIT, &sa_ign, &old_quit) == 0);",
            "    if (!_meme_spawn_exec(argv, false, NULL, NULL, exec_pipe, has_int ? &old_int : NULL, has_quit ? &old_quit : NULL, &pid)) {",
            "        if (has_int) sigaction(SIGINT, &old_int, NULL);",
            "        if (has_quit) sigaction(SIGQUIT, &old_quit, NULL);",
            "        return (meme_opt_Int){0};",
            "    }",
            "    int64_t exit_code = 1;",
            "    bool ok = _meme_finish_exec(pid, exec_pipe[0], &exit_code);",
            "    if (has_int) sigaction(SIGINT, &old_int, NULL);",
            "    if (has_quit) sigaction(SIGQUIT, &old_quit, NULL);",
            "    if (!ok) {",
            "        return (meme_opt_Int){0};",
            "    }",
            "    return (meme_opt_Int){ .present = true, .value = exit_code };",
            "}",
            "",
        ])

    if gen.uses_current_dir:
        process_helpers.extend([
            "static inline const char* _meme_current_dir(void) {",
            "    size_t cap = 256;",
            "    for (;;) {",
            "        char* buf = (char*)malloc(cap);",
            "        if (!buf) { printf(\"Error: out of memory\\n\"); exit(1); }",
            "        if (getcwd(buf, cap) != NULL) return buf;",
            "        int err = errno;",
            "        free(buf);",
            "        if (err != ERANGE || cap > SIZE_MAX / 2) {",
            "            printf(\"Error getting current directory\\n\");",
            "            exit(1);",
            "        }",
            "        cap *= 2;",
            "    }",
            "}",
            "",
        ])

    if gen.uses_change_dir:
        process_helpers.extend([
            "static inline bool _meme_try_change_dir(const char* path) {",
            "    if (!path) return false;",
            "    const char* p = _meme_trim(path);",
            "    if (!p || p[0] == '\\0') return false;",
            "    return chdir(p) == 0;",
            "}",
            "",
            "static inline void _meme_change_dir(const char* path) {",
            "    if (!_meme_try_change_dir(path)) {",
            "        printf(\"Error changing directory: %s\\n\", path ? path : \"\");",
            "        exit(1);",
            "    }",
            "}",
            "",
        ])

    if gen.uses_set_env_var:
        # NOTE: meme String values are NUL-terminated `const char*` on the C
        # target, so an embedded NUL cannot be represented at all (it truncates
        # at string construction). The other five targets reject a NUL-in-value
        # with exit 1 here; see docs/WRITING_GUIDE.md (environment variables)
        # for the documented C-target divergence.
        process_helpers.extend([
            "static inline void _meme_set_env_var(const char* name, const char* val) {",
            "    if (!name || name[0] == '\\0' || strchr(name, '=') != NULL) {",
            "        printf(\"Error setting environment variable: %s\\n\", name ? name : \"\");",
            "        exit(1);",
            "    }",
            "    if (setenv(name, val ? val : \"\", 1) != 0) {",
            "        printf(\"Error setting environment variable: %s\\n\", name);",
            "        exit(1);",
            "    }",
            "}",
            "",
        ])

    if gen.uses_read_line_opt or gen.uses_input:
        process_helpers.extend([
            "static inline meme_opt_String _meme_read_line_opt(const char* prompt) {",
            "    const char* q_raw = getenv(\"MEME_QUIET_PROMPTS\");",
            "    bool quiet = false;",
            "    if (q_raw) {",
            "        const char* q = _meme_trim(q_raw);",
            "        if (strcmp(q, \"1\") == 0 || _meme_strcasecmp(q, \"true\") == 0 || _meme_strcasecmp(q, \"yes\") == 0) quiet = true;",
            "    }",
            "    if (prompt && prompt[0] != '\\0' && !quiet) {",
            "        printf(\"%s\", prompt);",
            "        fflush(stdout);",
            "    }",
            "    size_t cap = 128;",
            "    size_t len = 0;",
            "    char* buf = (char*)malloc(cap);",
            "    if (!buf) { printf(\"Error: out of memory\\n\"); exit(1); }",
            "    for (;;) {",
            "        char ch = '\\0';",
            "        ssize_t n = read(STDIN_FILENO, &ch, 1);",
            "        if (n < 0) {",
            "            if (errno == EINTR) continue;",
            "            break;",
            "        }",
            "        if (n == 0) break;",
            "        if (len + 2 > cap) {",
            "            if (cap > SIZE_MAX / 2) { free(buf); printf(\"Error: out of memory\\n\"); exit(1); }",
            "            cap *= 2;",
            "            char* nb = (char*)realloc(buf, cap);",
            "            if (!nb) { free(buf); printf(\"Error: out of memory\\n\"); exit(1); }",
            "            buf = nb;",
            "        }",
            "        buf[len++] = ch;",
            "        if (ch == '\\n') break;",
            "    }",
            "    if (len == 0) {",
            "        free(buf);",
            "        return (meme_opt_String){0};",
            "    }",
            "    if (len > 0 && buf[len - 1] == '\\n') len--;",
            "    if (len > 0 && buf[len - 1] == '\\r') len--;",
            "    buf[len] = '\\0';",
            "    return (meme_opt_String){ .present = true, .value = buf };",
            "}",
            "",
        ])

    if gen.uses_input:
        process_helpers.extend([
            "static inline const char* _meme_read_line(const char* prompt) {",
            "    meme_opt_String o = _meme_read_line_opt(prompt);",
            "    if (o.present && o.value) return o.value;",
            "    return \"\";",
            "}",
            "",
        ])

    terminal_helpers: list[str] = []
    if gen.uses_raw_mode:
        terminal_helpers.extend([
            "static struct termios _meme_orig_termios;",
            "static bool _meme_raw_mode_active = false;",
            "static bool _meme_raw_atexit_registered = false;",
            "",
            "static void _meme_exit_raw_mode(void) {",
            "    if (!_meme_raw_mode_active) return;",
            "    _meme_raw_mode_active = false;",
            "    if (isatty(STDIN_FILENO)) {",
            "        (void)tcsetattr(STDIN_FILENO, TCSAFLUSH, &_meme_orig_termios);",
            "    }",
            "}",
            "",
            "static inline void _meme_enter_raw_mode(void) {",
            "    if (_meme_raw_mode_active) return;",
            "    if (!isatty(STDIN_FILENO)) return;",
            "    struct termios orig;",
            "    if (tcgetattr(STDIN_FILENO, &orig) != 0) return;",
            "    struct termios raw = orig;",
            "    raw.c_iflag &= (tcflag_t)~(BRKINT | ICRNL | INPCK | ISTRIP | IXON);",
            "    raw.c_cflag |= (tcflag_t)CS8;",
            "    raw.c_lflag &= (tcflag_t)~(ECHO | ICANON | IEXTEN | ISIG);",
            "    raw.c_cc[VMIN] = 1;",
            "    raw.c_cc[VTIME] = 0;",
            "    if (tcsetattr(STDIN_FILENO, TCSAFLUSH, &raw) != 0) return;",
            "    _meme_orig_termios = orig;",
            "    _meme_raw_mode_active = true;",
            "    if (!_meme_raw_atexit_registered) {",
            "        atexit(_meme_exit_raw_mode);",
            "        _meme_raw_atexit_registered = true;",
            "    }",
            "}",
            "",
        ])

    if gen.uses_terminal_size:
        terminal_helpers.extend([
            "static inline meme_opt_TerminalSize _meme_terminal_size(void) {",
            "    struct winsize ws;",
            "    int ok = 0;",
            "    memset(&ws, 0, sizeof(ws));",
            "    if (isatty(STDOUT_FILENO) && ioctl(STDOUT_FILENO, TIOCGWINSZ, &ws) == 0 && ws.ws_row > 0 && ws.ws_col > 0) {",
            "        ok = 1;",
            "    } else {",
            "        memset(&ws, 0, sizeof(ws));",
            "        if (isatty(STDIN_FILENO) && ioctl(STDIN_FILENO, TIOCGWINSZ, &ws) == 0 && ws.ws_row > 0 && ws.ws_col > 0) {",
            "            ok = 1;",
            "        }",
            "    }",
            "    if (!ok) return (meme_opt_TerminalSize){0};",
            "    TerminalSize* ts = (TerminalSize*)malloc(sizeof(TerminalSize));",
            "    if (!ts) { printf(\"Error: out of memory\\n\"); exit(1); }",
            "    ts->rows = (int64_t)ws.ws_row;",
            "    ts->cols = (int64_t)ws.ws_col;",
            "    return (meme_opt_TerminalSize){ .present = true, .value = ts };",
            "}",
            "",
        ])

    if gen.uses_file_stat:
        fs_size = _c_ident("size")
        fs_mtime = _c_ident("mtime")
        fs_ctime = _c_ident("ctime")
        fs_is_file = _c_ident("is_file")
        fs_is_dir = _c_ident("is_dir")
        fs_is_symlink = _c_ident("is_symlink")
        terminal_helpers.extend([
            "static inline meme_opt_FileStat _meme_file_stat(const char* path) {",
            "    const char* p = _meme_trim(path);",
            "    if (!p || p[0] == '\\0') return (meme_opt_FileStat){0};",
            "    struct stat st;",
            "    if (lstat(p, &st) != 0) return (meme_opt_FileStat){0};",
            "    FileStat* fs = (FileStat*)malloc(sizeof(FileStat));",
            "    if (!fs) { printf(\"Error: out of memory\\n\"); exit(1); }",
            f"    fs->{fs_size} = (int64_t)st.st_size;",
            f"    fs->{fs_mtime} = (int64_t)st.st_mtime;",
            f"    fs->{fs_ctime} = (int64_t)st.st_ctime;",
            f"    fs->{fs_is_file} = S_ISREG(st.st_mode);",
            f"    fs->{fs_is_dir} = S_ISDIR(st.st_mode);",
            f"    fs->{fs_is_symlink} = S_ISLNK(st.st_mode);",
            "    return (meme_opt_FileStat){ .present = true, .value = fs };",
            "}",
            "",
        ])

    if gen.uses_realpath or gen.uses_path_within:
        terminal_helpers.extend([
            "static inline meme_opt_String _meme_realpath(const char* path) {",
            "    const char* p = _meme_trim(path);",
            "    if (!p || p[0] == '\\0') return (meme_opt_String){0};",
            "    char* rp = realpath(p, NULL);",
            "    if (!rp) return (meme_opt_String){0};",
            "    return (meme_opt_String){ .present = true, .value = rp };",
            "}",
            "",
        ])

    if gen.uses_path_within:
        terminal_helpers.extend([
            "static inline bool _meme_path_within(const char* path, const char* root) {",
            "    meme_opt_String rp = _meme_realpath(path);",
            "    meme_opt_String rr = _meme_realpath(root);",
            "    bool ok = false;",
            "    if (rp.present && rr.present) {",
            "        if (strcmp(rp.value, rr.value) == 0) {",
            "            ok = true;",
            "        } else if (strcmp(rr.value, \"/\") == 0) {",
            "            ok = (rp.value[0] == '/');",
            "        } else {",
            "            size_t rlen = strlen(rr.value);",
            "            ok = (strncmp(rp.value, rr.value, rlen) == 0 && rp.value[rlen] == '/');",
            "        }",
            "    }",
            "    if (rp.present) free((void*)rp.value);",
            "    if (rr.present) free((void*)rr.value);",
            "    return ok;",
            "}",
            "",
        ])

    if gen.uses_monotonic_ms:
        terminal_helpers.extend([
            "static inline int64_t _meme_monotonic_ms(void) {",
            "    struct timespec ts;",
            "    if (clock_gettime(CLOCK_MONOTONIC, &ts) != 0) return 0;",
            "    return (int64_t)ts.tv_sec * 1000LL + (int64_t)(ts.tv_nsec / 1000000LL);",
            "}",
            "",
        ])

    if gen.uses_read_key:
        terminal_helpers.extend([
            "static inline int64_t _meme_now_ns(void) {",
            "    struct timespec ts;",
            "    if (clock_gettime(CLOCK_MONOTONIC, &ts) != 0) return 0;",
            "    return (int64_t)ts.tv_sec * 1000000000LL + (int64_t)ts.tv_nsec;",
            "}",
            "",
            "static inline int _meme_read_byte(bool has_timeout, int64_t timeout_ms, unsigned char* out) {",
            "    int64_t deadline_ns = 0;",
            "    if (has_timeout) {",
            "        if (timeout_ms < 0) timeout_ms = 0;",
            "        int64_t now_ns = _meme_now_ns();",
            "        if (timeout_ms > INT64_MAX / 1000000LL || (now_ns > 0 && timeout_ms > (INT64_MAX - now_ns) / 1000000LL)) {",
            "            deadline_ns = INT64_MAX;",
            "        } else {",
            "            deadline_ns = now_ns + timeout_ms * 1000000LL;",
            "        }",
            "    }",
            "    for (;;) {",
            "        int wait_ms = -1;",
            "        if (has_timeout) {",
            "            int64_t rem_ns = deadline_ns - _meme_now_ns();",
            "            if (rem_ns <= 0) {",
            "                wait_ms = 0;",
            "            } else {",
            "                int64_t rem_ms = rem_ns / 1000000LL + ((rem_ns % 1000000LL) != 0 ? 1LL : 0LL);",
            "                wait_ms = rem_ms > (int64_t)INT_MAX ? INT_MAX : (int)rem_ms;",
            "            }",
            "        }",
            "        struct pollfd pfd;",
            "        pfd.fd = STDIN_FILENO;",
            "        pfd.events = POLLIN;",
            "        pfd.revents = 0;",
            "        int pr = poll(&pfd, 1, wait_ms);",
            "        if (pr < 0) {",
            "            if (errno == EINTR) {",
            "                if (has_timeout && _meme_now_ns() >= deadline_ns) return 0;",
            "                continue;",
            "            }",
            "            return -1;",
            "        }",
            "        if (pr == 0) {",
            "            if (has_timeout && _meme_now_ns() < deadline_ns) continue;",
            "            return 0;",
            "        }",
            "        if ((pfd.revents & (POLLERR | POLLNVAL)) || ((pfd.revents & POLLHUP) && !(pfd.revents & POLLIN))) {",
            "            return -1;",
            "        }",
            "        unsigned char b = 0;",
            "        ssize_t n = read(STDIN_FILENO, &b, 1);",
            "        if (n == 1) {",
            "            *out = b;",
            "            return 1;",
            "        }",
            "        if (n == 0) return -1;",
            "        if (errno == EINTR || errno == EAGAIN || errno == EWOULDBLOCK) {",
            "            if (has_timeout && _meme_now_ns() >= deadline_ns) return 0;",
            "            continue;",
            "        }",
            "        return -1;",
            "    }",
            "}",
            "",
            "static inline meme_opt_String _meme_opt_str_lit(const char* s) {",
            "    return (meme_opt_String){ .present = true, .value = s };",
            "}",
            "",
            "static inline meme_opt_String _meme_opt_str_buf(const char* buf, size_t len) {",
            "    char* res = (char*)malloc(len + 1);",
            "    if (!res) { printf(\"Error: out of memory\\n\"); exit(1); }",
            "    memcpy(res, buf, len);",
            "    res[len] = '\\0';",
            "    return (meme_opt_String){ .present = true, .value = res };",
            "}",
            "",
            "static inline bool _meme_csi_eq(const unsigned char* seq, size_t len, const char* pat) {",
            "    size_t plen = strlen(pat);",
            "    return len == plen && memcmp(seq, pat, plen) == 0;",
            "}",
            "",
            "static inline meme_opt_String _meme_read_key(bool has_timeout, int64_t timeout_ms) {",
            "    unsigned char b0 = 0;",
            "    if (_meme_read_byte(has_timeout, timeout_ms, &b0) <= 0) {",
            "        return (meme_opt_String){0};",
            "    }",
            "    if (b0 == 0x0D || b0 == 0x0A) return _meme_opt_str_lit(\"enter\");",
            "    if (b0 == 0x09) return _meme_opt_str_lit(\"tab\");",
            "    if (b0 == 0x7F || b0 == 0x08) return _meme_opt_str_lit(\"backspace\");",
            "    if (b0 == 0x00) return _meme_opt_str_lit(\"ctrl+space\");",
            "    if (b0 >= 0x01 && b0 <= 0x1A) {",
            "        char buf[6];",
            "        memcpy(buf, \"ctrl+\", 5);",
            "        buf[5] = (char)(b0 + 0x60);",
            "        return _meme_opt_str_buf(buf, 6);",
            "    }",
            "    if (b0 == 0x1B) {",
            "        unsigned char b1 = 0;",
            f"        if (_meme_read_byte(true, {READ_KEY_ESC_TIMEOUT_MS}LL, &b1) <= 0) {{",
            "            return _meme_opt_str_lit(\"escape\");",
            "        }",
            "        if (b1 == 0x5B) {",
            f"            unsigned char seq[{READ_KEY_CSI_MAX_LEN}];",
            "            size_t slen = 0;",
            "            seq[slen++] = 0x5B;",
            f"            while (slen < {READ_KEY_CSI_MAX_LEN}) {{",
            "                unsigned char nb = 0;",
            f"                if (_meme_read_byte(true, {READ_KEY_ESC_TIMEOUT_MS}LL, &nb) <= 0) break;",
            "                seq[slen++] = nb;",
            "                if (nb >= 0x40 && nb <= 0x7E) break;",
            "            }",
            "            if (slen == 1) return _meme_opt_str_lit(\"alt+[\");",
            *[f'            if (_meme_csi_eq(seq, slen, "{seq}")) return _meme_opt_str_lit("{name}");' for seq, name in CSI_KEY_TABLE],
            "            return _meme_opt_str_lit(\"unknown\");",
            "        }",
            "        if (b1 == 0x4F) {",
            "            unsigned char b2 = 0;",
            f"            if (_meme_read_byte(true, {READ_KEY_ESC_TIMEOUT_MS}LL, &b2) <= 0) {{",
            "                return _meme_opt_str_lit(\"alt+O\");",
            "            }",
            *[f"            if (b2 == '{ch}') return _meme_opt_str_lit(\"{name}\");" for ch, name in SS3_KEY_TABLE],
            "            return _meme_opt_str_lit(\"unknown\");",
            "        }",
            "        if (b1 >= 0x20 && b1 <= 0x7E) {",
            "            char buf[5];",
            "            memcpy(buf, \"alt+\", 4);",
            "            buf[4] = (char)b1;",
            "            return _meme_opt_str_buf(buf, 5);",
            "        }",
            "        return _meme_opt_str_lit(\"unknown\");",
            "    }",
            "    if (b0 >= 0x20 && b0 <= 0x7E) {",
            "        char ch = (char)b0;",
            "        return _meme_opt_str_buf(&ch, 1);",
            "    }",
            "    if (b0 >= 0xC2 && b0 <= 0xF4) {",
            "        size_t need = (b0 <= 0xDF) ? 2 : ((b0 <= 0xEF) ? 3 : 4);",
            "        unsigned char ubuf[4];",
            "        ubuf[0] = b0;",
            "        for (size_t i = 1; i < need; ++i) {",
            "            unsigned char nb = 0;",
            "            if (_meme_read_byte(true, 25LL, &nb) <= 0 || (nb & 0xC0) != 0x80) {",
            "                return _meme_opt_str_lit(\"unknown\");",
            "            }",
            "            ubuf[i] = nb;",
            "        }",
            "        uint32_t cp = 0;",
            "        if (need == 2) {",
            "            cp = ((uint32_t)(ubuf[0] & 0x1F) << 6) | (uint32_t)(ubuf[1] & 0x3F);",
            "            if (cp < 0x80 || cp > 0x7FF) return _meme_opt_str_lit(\"unknown\");",
            "        } else if (need == 3) {",
            "            cp = ((uint32_t)(ubuf[0] & 0x0F) << 12) | ((uint32_t)(ubuf[1] & 0x3F) << 6) | (uint32_t)(ubuf[2] & 0x3F);",
            "            if (cp < 0x800 || cp > 0xFFFF || (cp >= 0xD800 && cp <= 0xDFFF)) return _meme_opt_str_lit(\"unknown\");",
            "        } else {",
            "            cp = ((uint32_t)(ubuf[0] & 0x07) << 18) | ((uint32_t)(ubuf[1] & 0x3F) << 12) | ((uint32_t)(ubuf[2] & 0x3F) << 6) | (uint32_t)(ubuf[3] & 0x3F);",
            "            if (cp < 0x10000 || cp > 0x10FFFF) return _meme_opt_str_lit(\"unknown\");",
            "        }",
            "        return _meme_opt_str_buf((const char*)ubuf, need);",
            "    }",
            "    return _meme_opt_str_lit(\"unknown\");",
            "}",
            "",
        ])

    if gen.uses_sleep_ms:
        terminal_helpers.extend([
            "static inline void _meme_sleep_ms(int64_t ms) {",
            "    if (ms <= 0) return;",
            "    struct timespec req;",
            "    struct timespec rem;",
            "    req.tv_sec = (time_t)(ms / 1000LL);",
            "    req.tv_nsec = (long)((ms % 1000LL) * 1000000LL);",
            "    while (nanosleep(&req, &rem) < 0 && errno == EINTR) {",
            "        req = rem;",
            "    }",
            "}",
            "",
        ])

    if gen.uses_math_helpers:
        terminal_helpers.extend([
            "static inline int64_t _meme_check_i64(double r, const char* name) {",
            "    if (!isfinite(r) || r < -9223372036854775808.0 || r >= 9223372036854775808.0) {",
            "        printf(\"Error: %s requires finite value in Int range\\n\", name);",
            "        exit(1);",
            "    }",
            "    return (int64_t)r;",
            "}",
            "static inline int64_t _meme_int_of(double x) { return _meme_check_i64(x, \"int of\"); }",
            "static inline int64_t _meme_floor(double x) { return _meme_check_i64(floor(x), \"floor\"); }",
            "static inline int64_t _meme_ceil(double x) { return _meme_check_i64(ceil(x), \"ceil\"); }",
            "static inline int64_t _meme_round(double x) { return _meme_check_i64(round(x), \"round\"); }",
            "static inline int64_t _meme_abs_int(int64_t x) {",
            "    if (x == INT64_MIN) { printf(\"Error: integer overflow in abs\\n\"); exit(1); }",
            "    return x < 0 ? -x : x;",
            "}",
            "static inline int64_t _meme_min_int(int64_t a, int64_t b) { return a < b ? a : b; }",
            "static inline int64_t _meme_max_int(int64_t a, int64_t b) { return a > b ? a : b; }",
            "static inline double _meme_min_float(double a, double b) {",
            "    if (isnan(a)) return a;",
            "    if (isnan(b)) return b;",
            "    if (a == 0.0 && b == 0.0) return signbit(a) ? a : b;",
            "    return a < b ? a : b;",
            "}",
            "static inline double _meme_max_float(double a, double b) {",
            "    if (isnan(a)) return a;",
            "    if (isnan(b)) return b;",
            "    if (a == 0.0 && b == 0.0) return signbit(a) ? b : a;",
            "    return a > b ? a : b;",
            "}",
            "static inline double _meme_abs_float(double x) { return fabs(x); }",
            "static inline double _meme_tanh(double x) { return tanh(x); }",
            "static inline double _meme_sin(double x) { return sin(x); }",
            "static inline double _meme_cos(double x) { return cos(x); }",
            "static inline double _meme_atan2(double y, double x) { return atan2(y, x); }",
            "static inline int64_t _meme_clamp_int(int64_t x, int64_t lo, int64_t hi) {",
            "    if (lo > hi) { printf(\"Error: clamp requires low <= high\\n\"); exit(1); }",
            "    if (x < lo) return lo;",
            "    if (x > hi) return hi;",
            "    return x;",
            "}",
            "static inline double _meme_clamp_float(double x, double lo, double hi) {",
            "    if (isnan(lo) || isnan(hi) || lo > hi) { printf(\"Error: clamp requires low <= high\\n\"); exit(1); }",
            "    if (x < lo) return lo;",
            "    if (x > hi) return hi;",
            "    return x;",
            "}",
            "static inline double _meme_sqrt(double x) {",
            "    if (isnan(x) || x < 0.0) { printf(\"Error: sqrt requires non-negative value\\n\"); exit(1); }",
            "    return sqrt(x);",
            "}",
            "static inline double _meme_log(double x) {",
            "    if (isnan(x) || x <= 0.0) { printf(\"Error: log requires positive value\\n\"); exit(1); }",
            "    return log(x);",
            "}",
            "static inline double _meme_pow(double a, double b) {",
            "    if (isnan(a) || isnan(b) || (a == 0.0 && b < 0.0) || (a < 0.0 && (isinf(b) || floor(b) != b))) {",
            "        printf(\"Error: pow domain or range error\\n\"); exit(1);",
            "    }",
            "    double r = pow(a, b);",
            "    if (!isfinite(r)) { printf(\"Error: pow domain or range error\\n\"); exit(1); }",
            "    return r;",
            "}",
            "static inline double _meme_exp(double x) {",
            "    if (isnan(x)) { printf(\"Error: exp overflow or domain error\\n\"); exit(1); }",
            "    double r = exp(x);",
            "    if (!isfinite(r)) { printf(\"Error: exp overflow or domain error\\n\"); exit(1); }",
            "    return r;",
            "}",
            "static inline double _meme_hypot(double a, double b) {",
            "    double r = hypot(a, b);",
            "    if (!isfinite(r)) { printf(\"Error: hypot overflow\\n\"); exit(1); }",
            "    return r;",
            "}",
            "",
        ])

    if gen.uses_run_command or gen.uses_run_interactive:
        headers[-1:-1] = [
            "#include <poll.h>",
            "#include <signal.h>",
            "#include <sys/wait.h>",
        ]
    elif gen.uses_read_key:
        headers[-1:-1] = [
            "#include <poll.h>",
        ]
    if gen.uses_raw_mode or gen.uses_terminal_size:
        headers[-1:-1] = [
            "#include <termios.h>",
            "#include <sys/ioctl.h>",
        ]

    csprng_helpers: list[str] = []
    if gen.uses_csprng:
        headers[-1:-1] = [
            "#if !defined(__APPLE__) && !defined(__FreeBSD__) && !defined(__OpenBSD__) && !defined(__NetBSD__)",
            "#include <sys/random.h>",
            "#endif",
        ]
        csprng_helpers = [
            "static inline void _meme_os_random_bytes(unsigned char* buf, size_t len) {",
            "#if defined(__APPLE__) || defined(__FreeBSD__) || defined(__OpenBSD__) || defined(__NetBSD__)",
            "    if (len > 0) arc4random_buf(buf, len);",
            "#else",
            "    size_t off = 0;",
            "    while (off < len) {",
            "        ssize_t n = getrandom(buf + off, len - off, 0);",
            "        if (n > 0) { off += (size_t)n; continue; }",
            "        if (n < 0 && errno == EINTR) continue;",
            "        if (n < 0 && errno == ENOSYS) {",
            "            int fd = open(\"/dev/urandom\", O_RDONLY | O_CLOEXEC);",
            "            if (fd < 0) { fprintf(stderr, \"Error: failed to read OS random bytes\\n\"); exit(1); }",
            "            while (off < len) {",
            "                ssize_t r = read(fd, buf + off, len - off);",
            "                if (r > 0) { off += (size_t)r; continue; }",
            "                if (r < 0 && errno == EINTR) continue;",
            "                close(fd);",
            "                fprintf(stderr, \"Error: failed to read OS random bytes\\n\");",
            "                exit(1);",
            "            }",
            "            close(fd);",
            "            return;",
            "        }",
            "        fprintf(stderr, \"Error: failed to read OS random bytes\\n\");",
            "        exit(1);",
            "    }",
            "#endif",
            "}",
            "static inline char* _meme_secure_random_hex(int64_t n_bytes) {",
            "    if (n_bytes < 0 || n_bytes > 1048576) {",
            "        fprintf(stderr, \"Error: secure random byte count out of range (0..1048576)\\n\");",
            "        exit(1);",
            "    }",
            "    if (n_bytes == 0) {",
            "        char* e = (char*)malloc(1);",
            "        if (!e) { printf(\"Error: out of memory\\n\"); exit(1); }",
            "        e[0] = '\\0';",
            "        return e;",
            "    }",
            "    size_t n = (size_t)n_bytes;",
            "    unsigned char* buf = (unsigned char*)malloc(n);",
            "    if (!buf) { printf(\"Error: out of memory\\n\"); exit(1); }",
            "    _meme_os_random_bytes(buf, n);",
            "    static const char kHex[] = \"0123456789abcdef\";",
            "    char* out = (char*)malloc(n * 2 + 1);",
            "    if (!out) { free(buf); printf(\"Error: out of memory\\n\"); exit(1); }",
            "    for (size_t i = 0; i < n; ++i) {",
            "        out[i * 2] = kHex[(buf[i] >> 4) & 0x0F];",
            "        out[i * 2 + 1] = kHex[buf[i] & 0x0F];",
            "    }",
            "    out[n * 2] = '\\0';",
            "    free(buf);",
            "    return out;",
            "}",
            "static inline uint64_t _meme_csprng_u64(void) {",
            "    unsigned char b[8];",
            "    _meme_os_random_bytes(b, 8);",
            "    uint64_t v = 0;",
            "    for (int i = 0; i < 8; ++i) v |= ((uint64_t)b[i]) << (i * 8);",
            "    return v;",
            "}",
            "static inline int64_t _meme_secure_random_int(int64_t lo, int64_t hi) {",
            "    if (hi < lo) {",
            "        fprintf(stderr, \"Error: secure random range invalid\\n\");",
            "        exit(1);",
            "    }",
            "    if (hi == lo) return lo;",
            "    uint64_t diff = (uint64_t)hi - (uint64_t)lo;",
            "    if (diff == UINT64_MAX) return (int64_t)_meme_csprng_u64();",
            "    uint64_t range = diff + 1ULL;",
            "    uint64_t threshold = (0ULL - range) % range;",
            "    for (;;) {",
            "        uint64_t r = _meme_csprng_u64();",
            "        if (r >= threshold) return (int64_t)((uint64_t)lo + (r % range));",
            "    }",
            "}",
            "static inline char* _meme_random_uuid(void) {",
            "    unsigned char b[16];",
            "    _meme_os_random_bytes(b, 16);",
            "    b[6] = (unsigned char)((b[6] & 0x0F) | 0x40);",
            "    b[8] = (unsigned char)((b[8] & 0x3F) | 0x80);",
            "    char* out = (char*)malloc(37);",
            "    if (!out) { printf(\"Error: out of memory\\n\"); exit(1); }",
            "    snprintf(out, 37, \"%02x%02x%02x%02x-%02x%02x-%02x%02x-%02x%02x-%02x%02x%02x%02x%02x%02x\",",
            "             b[0], b[1], b[2], b[3], b[4], b[5], b[6], b[7],",
            "             b[8], b[9], b[10], b[11], b[12], b[13], b[14], b[15]);",
            "    return out;",
            "}",
            "",
        ]

    bytes_core_helpers: list[str] = []
    if gen.uses_bytes:
        bytes_core_helpers = [
            "typedef struct { uint8_t* data; int64_t len; int64_t cap; int64_t* rc; } meme_bytes;",
            "static inline meme_bytes _meme_bytes_new(void) {",
            "    meme_bytes b; b.data = NULL; b.len = 0; b.cap = 0; b.rc = NULL; return b;",
            "}",
            "static inline meme_bytes _meme_bytes_copy(meme_bytes b) {",
            "    if (b.rc) { (*b.rc)++; }",
            "    return b;",
            "}",
            "static inline void _meme_bytes_detach(meme_bytes* b) {",
            "    if (b->rc && *b->rc > 1) {",
            "        (*b->rc)--;",
            "        int64_t ncap = b->len > 0 ? b->len : 4;",
            "        uint8_t* nd = (uint8_t*)malloc((size_t)ncap);",
            "        int64_t* nrc = (int64_t*)malloc(sizeof(int64_t));",
            "        if (!nd || !nrc) { printf(\"Error: out of memory\\n\"); exit(1); }",
            "        *nrc = 1;",
            "        if (b->len > 0 && b->data) memcpy(nd, b->data, (size_t)b->len);",
            "        b->data = nd; b->cap = ncap; b->rc = nrc;",
            "    }",
            "}",
            "static inline bool _meme_bytes_eq(meme_bytes a, meme_bytes b) {",
            "    if (a.len != b.len) return false;",
            "    if (a.len == 0) return true;",
            "    return memcmp(a.data, b.data, (size_t)a.len) == 0;",
            "}",
            "static inline meme_bytes _meme_bytes_of_size(int64_t n) {",
            "    if (n < 0 || n > 268435456LL) {",
            "        fprintf(stderr, \"Error: bytes size out of range (0..268435456)\\n\");",
            "        exit(1);",
            "    }",
            "    if (n == 0) return _meme_bytes_new();",
            "    meme_bytes b;",
            "    b.data = (uint8_t*)calloc((size_t)n, 1);",
            "    b.rc = (int64_t*)malloc(sizeof(int64_t));",
            "    if (!b.data || !b.rc) { printf(\"Error: out of memory\\n\"); exit(1); }",
            "    *b.rc = 1; b.len = n; b.cap = n;",
            "    return b;",
            "}",
            "static inline meme_bytes _meme_bytes_from_raw(const uint8_t* src, size_t n) {",
            "    if (n == 0) return _meme_bytes_new();",
            "    meme_bytes b;",
            "    b.data = (uint8_t*)malloc(n);",
            "    b.rc = (int64_t*)malloc(sizeof(int64_t));",
            "    if (!b.data || !b.rc) { printf(\"Error: out of memory\\n\"); exit(1); }",
            "    memcpy(b.data, src, n);",
            "    *b.rc = 1; b.len = (int64_t)n; b.cap = (int64_t)n;",
            "    return b;",
            "}",
            "static inline meme_bytes _meme_bytes_from_string(const char* s) {",
            "    if (!s) return _meme_bytes_new();",
            "    return _meme_bytes_from_raw((const uint8_t*)s, strlen(s));",
            "}",
            "static inline int64_t _meme_bytes_get(meme_bytes b, int64_t idx) {",
            "    if (idx < 0 || idx >= b.len) {",
            "        fprintf(stderr, \"Error: bytes index out of range\\n\");",
            "        exit(1);",
            "    }",
            "    return (int64_t)b.data[idx];",
            "}",
            "static inline void _meme_bytes_set(meme_bytes* b, int64_t idx, int64_t val) {",
            "    if (idx < 0 || idx >= b->len) {",
            "        fprintf(stderr, \"Error: bytes index out of range\\n\");",
            "        exit(1);",
            "    }",
            "    if (val < 0 || val > 255) {",
            "        fprintf(stderr, \"Error: byte value out of range (0..255)\\n\");",
            "        exit(1);",
            "    }",
            "    _meme_bytes_detach(b);",
            "    b->data[idx] = (uint8_t)val;",
            "}",
            "static inline meme_bytes _meme_bytes_slice(meme_bytes b, int64_t start, int64_t end) {",
            "    int64_t s = start < 0 ? 0 : (start > b.len ? b.len : start);",
            "    int64_t e = end < 0 ? 0 : (end > b.len ? b.len : end);",
            "    if (e <= s) return _meme_bytes_new();",
            "    return _meme_bytes_from_raw(b.data + s, (size_t)(e - s));",
            "}",
            "static inline const char* _meme_bytes_to_hex(meme_bytes b) {",
            "    static const char kHex[] = \"0123456789abcdef\";",
            "    char* out = (char*)malloc((size_t)b.len * 2 + 1);",
            "    if (!out) { printf(\"Error: out of memory\\n\"); exit(1); }",
            "    for (int64_t i = 0; i < b.len; ++i) {",
            "        out[i * 2] = kHex[(b.data[i] >> 4) & 0x0F];",
            "        out[i * 2 + 1] = kHex[b.data[i] & 0x0F];",
            "    }",
            "    out[b.len * 2] = '\\0';",
            "    return out;",
            "}",
            "static inline const char* _meme_fmt_bytes(meme_bytes b) {",
            "    char* buf = (char*)malloc(40);",
            "    if (!buf) { printf(\"Error: out of memory\\n\"); exit(1); }",
            "    snprintf(buf, 40, \"Bytes(%lld)\", (long long)b.len);",
            "    return buf;",
            "}",
            "static inline const char* _meme_sha256_bytes(meme_bytes b) {",
            "    return _meme_sha256_raw(b.len > 0 ? b.data : (const uint8_t*)\"\", (size_t)b.len);",
            "}",
            "",
        ]
        if gen.uses_base64:
            bytes_core_helpers.extend([
                "static inline const char* _meme_base64_encode(meme_bytes b) {",
                "    static const char kT[] = \"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/\";",
                "    size_t n = (size_t)b.len;",
                "    size_t out_len = ((n + 2) / 3) * 4;",
                "    char* out = (char*)malloc(out_len + 1);",
                "    if (!out) { printf(\"Error: out of memory\\n\"); exit(1); }",
                "    size_t w = 0;",
                "    for (size_t i = 0; i < n; i += 3) {",
                "        uint32_t a = b.data[i];",
                "        uint32_t b1 = (i + 1 < n) ? b.data[i + 1] : 0;",
                "        uint32_t c1 = (i + 2 < n) ? b.data[i + 2] : 0;",
                "        uint32_t tri = (a << 16) | (b1 << 8) | c1;",
                "        out[w++] = kT[(tri >> 18) & 63];",
                "        out[w++] = kT[(tri >> 12) & 63];",
                "        out[w++] = (i + 1 < n) ? kT[(tri >> 6) & 63] : '=';",
                "        out[w++] = (i + 2 < n) ? kT[tri & 63] : '=';",
                "    }",
                "    out[w] = '\\0';",
                "    return out;",
                "}",
                "",
            ])

    bytes_late_helpers: list[str] = []
    if gen.uses_sha256_file or gen.uses_read_file_bytes or gen.uses_read_file_bytes_chunk:
        bytes_late_helpers.extend([
            "static inline int _meme_open_readonly_nofollow(const char* p) {",
            "    if (!p || p[0] == '\\0' || p[strlen(p) - 1] == '/' || _meme_has_symlink_ancestor(p)) return -1;",
            "    int fd = open(p, O_RDONLY | O_NOFOLLOW | O_NONBLOCK | O_CLOEXEC);",
            "    if (fd < 0) return -1;",
            "    struct stat st;",
            "    if (fstat(fd, &st) != 0 || !S_ISREG(st.st_mode)) { close(fd); return -1; }",
            "    int fl = fcntl(fd, F_GETFL, 0);",
            "    if (fl >= 0) fcntl(fd, F_SETFL, fl & ~O_NONBLOCK);",
            "    return fd;",
            "}",
            "",
        ])
    if gen.uses_sha256_file:
        bytes_late_helpers.extend([
            "static inline meme_opt_String _meme_sha256_file(const char* path) {",
            "    const char* p = _meme_trim(path);",
            "    int fd = _meme_open_readonly_nofollow(p);",
            "    if (fd < 0) return (meme_opt_String){0};",
            "    _MemeSha256Ctx ctx; _meme_sha256_init(&ctx);",
            "    uint8_t buf[65536];",
            "    for (;;) {",
            "        ssize_t n = read(fd, buf, sizeof(buf));",
            "        if (n > 0) { _meme_sha256_update(&ctx, buf, (size_t)n); continue; }",
            "        if (n == 0) break;",
            "        if (errno == EINTR) continue;",
            "        close(fd); return (meme_opt_String){0};",
            "    }",
            "    close(fd);",
            "    return (meme_opt_String){ .present = true, .value = _meme_sha256_final(&ctx) };",
            "}",
            "",
        ])
    if gen.uses_bytes_from_list:
        bytes_late_helpers.extend([
            "static inline meme_bytes _meme_bytes_from_list(meme_list_Int xs) {",
            "    if (xs.len == 0) return _meme_bytes_new();",
            "    meme_bytes b = _meme_bytes_of_size(xs.len);",
            "    for (int64_t i = 0; i < xs.len; ++i) {",
            "        int64_t v = xs.data[i];",
            "        if (v < 0 || v > 255) {",
            "            fprintf(stderr, \"Error: byte value out of range (0..255)\\n\");",
            "            exit(1);",
            "        }",
            "        b.data[i] = (uint8_t)v;",
            "    }",
            "    return b;",
            "}",
            "",
        ])
    if gen.uses_string_from_bytes:
        bytes_late_helpers.extend([
            "static inline bool _meme_is_valid_utf8_no_nul(meme_bytes b) {",
            "    int64_t i = 0, n = b.len;",
            "    while (i < n) {",
            "        uint8_t c0 = b.data[i];",
            "        if (c0 == 0) return false;",
            "        if (c0 < 0x80) { ++i; continue; }",
            "        if (c0 >= 0xC2 && c0 <= 0xDF) {",
            "            if (i + 1 >= n || (b.data[i + 1] & 0xC0) != 0x80) return false;",
            "            i += 2; continue;",
            "        }",
            "        if (c0 >= 0xE0 && c0 <= 0xEF) {",
            "            if (i + 2 >= n) return false;",
            "            uint8_t c1 = b.data[i + 1], c2 = b.data[i + 2];",
            "            if ((c1 & 0xC0) != 0x80 || (c2 & 0xC0) != 0x80) return false;",
            "            if ((c0 == 0xE0 && c1 < 0xA0) || (c0 == 0xED && c1 >= 0xA0)) return false;",
            "            i += 3; continue;",
            "        }",
            "        if (c0 >= 0xF0 && c0 <= 0xF4) {",
            "            if (i + 3 >= n) return false;",
            "            uint8_t c1 = b.data[i + 1], c2 = b.data[i + 2], c3 = b.data[i + 3];",
            "            if ((c1 & 0xC0) != 0x80 || (c2 & 0xC0) != 0x80 || (c3 & 0xC0) != 0x80) return false;",
            "            if ((c0 == 0xF0 && c1 < 0x90) || (c0 == 0xF4 && c1 >= 0x90)) return false;",
            "            i += 4; continue;",
            "        }",
            "        return false;",
            "    }",
            "    return true;",
            "}",
            "static inline meme_opt_String _meme_string_from_bytes(meme_bytes b) {",
            "    if (!_meme_is_valid_utf8_no_nul(b)) return (meme_opt_String){0};",
            "    char* s = (char*)malloc((size_t)b.len + 1);",
            "    if (!s) { printf(\"Error: out of memory\\n\"); exit(1); }",
            "    if (b.len > 0) memcpy(s, b.data, (size_t)b.len);",
            "    s[b.len] = '\\0';",
            "    return (meme_opt_String){ .present = true, .value = s };",
            "}",
            "",
        ])
    if gen.uses_base64_decode:
        bytes_late_helpers.extend([
            "static inline int _meme_b64_val(unsigned char c) {",
            "    if (c >= 'A' && c <= 'Z') return (int)(c - 'A');",
            "    if (c >= 'a' && c <= 'z') return (int)(c - 'a' + 26);",
            "    if (c >= '0' && c <= '9') return (int)(c - '0' + 52);",
            "    if (c == '+') return 62;",
            "    if (c == '/') return 63;",
            "    return -1;",
            "}",
            "static inline meme_opt_Bytes _meme_base64_decode(const char* s) {",
            "    if (!s || s[0] == '\\0') return (meme_opt_Bytes){ .present = true, .value = _meme_bytes_new() };",
            "    size_t slen = strlen(s);",
            "    if (slen % 4 != 0) return (meme_opt_Bytes){0};",
            "    size_t cap = (slen / 4) * 3;",
            "    uint8_t* tmp = (uint8_t*)malloc(cap > 0 ? cap : 1);",
            "    if (!tmp) { printf(\"Error: out of memory\\n\"); exit(1); }",
            "    size_t w = 0;",
            "    for (size_t i = 0; i < slen; i += 4) {",
            "        unsigned char c0 = (unsigned char)s[i], c1 = (unsigned char)s[i+1], c2 = (unsigned char)s[i+2], c3 = (unsigned char)s[i+3];",
            "        int v0 = _meme_b64_val(c0), v1 = _meme_b64_val(c1);",
            "        if (v0 < 0 || v1 < 0) { free(tmp); return (meme_opt_Bytes){0}; }",
            "        if (c2 == '=') {",
            "            if (c3 != '=' || i + 4 != slen || (v1 & 0x0F) != 0) { free(tmp); return (meme_opt_Bytes){0}; }",
            "            tmp[w++] = (uint8_t)((v0 << 2) | (v1 >> 4));",
            "        } else if (c3 == '=') {",
            "            if (i + 4 != slen) { free(tmp); return (meme_opt_Bytes){0}; }",
            "            int v2 = _meme_b64_val(c2);",
            "            if (v2 < 0 || (v2 & 0x03) != 0) { free(tmp); return (meme_opt_Bytes){0}; }",
            "            tmp[w++] = (uint8_t)((v0 << 2) | (v1 >> 4));",
            "            tmp[w++] = (uint8_t)(((v1 & 0x0F) << 4) | (v2 >> 2));",
            "        } else {",
            "            int v2 = _meme_b64_val(c2), v3 = _meme_b64_val(c3);",
            "            if (v2 < 0 || v3 < 0) { free(tmp); return (meme_opt_Bytes){0}; }",
            "            tmp[w++] = (uint8_t)((v0 << 2) | (v1 >> 4));",
            "            tmp[w++] = (uint8_t)(((v1 & 0x0F) << 4) | (v2 >> 2));",
            "            tmp[w++] = (uint8_t)(((v2 & 0x03) << 6) | v3);",
            "        }",
            "    }",
            "    meme_bytes out = _meme_bytes_from_raw(tmp, w);",
            "    free(tmp);",
            "    return (meme_opt_Bytes){ .present = true, .value = out };",
            "}",
            "",
        ])
    if gen.uses_read_file_bytes:
        bytes_late_helpers.extend([
            "static inline meme_opt_Bytes _meme_read_file_bytes(const char* path) {",
            "    const char* p = _meme_trim(path);",
            "    int fd = _meme_open_readonly_nofollow(p);",
            "    if (path) free((void*)p);",
            "    if (fd < 0) return (meme_opt_Bytes){0};",
            "    struct stat st;",
            "    if (fstat(fd, &st) != 0 || st.st_size < 0 || st.st_size > 268435456LL) { close(fd); return (meme_opt_Bytes){0}; }",
            "    size_t cap = (st.st_size > 0) ? (size_t)st.st_size : 4096;",
            "    if (cap > 268435456u) cap = 268435456u;",
            "    uint8_t* buf = (uint8_t*)malloc(cap);",
            "    if (!buf) { close(fd); return (meme_opt_Bytes){0}; }",
            "    size_t got = 0;",
            "    for (;;) {",
            "        if (got == cap) {",
            "            if (cap >= 268435456u) {",
            "                uint8_t extra;",
            "                ssize_t ne = read(fd, &extra, 1);",
            "                if (ne == 0) break;",
            "                if (ne < 0 && errno == EINTR) continue;",
            "                free(buf); close(fd); return (meme_opt_Bytes){0};",
            "            }",
            "            size_t ncap = (cap <= 134217728u) ? cap * 2 : 268435456u;",
            "            uint8_t* nbuf = (uint8_t*)realloc(buf, ncap);",
            "            if (!nbuf) { free(buf); close(fd); return (meme_opt_Bytes){0}; }",
            "            buf = nbuf; cap = ncap;",
            "        }",
            "        size_t need = cap - got;",
            "        if (need > 65536u) need = 65536u;",
            "        ssize_t n = read(fd, buf + got, need);",
            "        if (n > 0) { got += (size_t)n; continue; }",
            "        if (n == 0) break;",
            "        if (errno == EINTR) continue;",
            "        free(buf); close(fd); return (meme_opt_Bytes){0};",
            "    }",
            "    close(fd);",
            "    if (got == 0) { free(buf); return (meme_opt_Bytes){ .present = true, .value = _meme_bytes_new() }; }",
            "    int64_t* rc = (int64_t*)malloc(sizeof(int64_t));",
            "    if (!rc) { free(buf); printf(\"Error: out of memory\\n\"); exit(1); }",
            "    *rc = 1;",
            "    meme_bytes out = { .data = buf, .len = (int64_t)got, .cap = (int64_t)cap, .rc = rc };",
            "    return (meme_opt_Bytes){ .present = true, .value = out };",
            "}",
            "",
        ])
    if gen.uses_read_file_bytes_chunk:
        bytes_late_helpers.extend([
            "static inline meme_opt_Bytes _meme_read_file_bytes_chunk(int64_t count, const char* path, int64_t offset) {",
            "    if (count < 0 || count > 268435456LL || offset < 0) return (meme_opt_Bytes){0};",
            "    const char* p = _meme_trim(path);",
            "    int fd = _meme_open_readonly_nofollow(p);",
            "    if (fd < 0) return (meme_opt_Bytes){0};",
            "    struct stat st;",
            "    if (fstat(fd, &st) != 0) { close(fd); return (meme_opt_Bytes){0}; }",
            "    if (count == 0 || offset >= (int64_t)st.st_size) { close(fd); return (meme_opt_Bytes){ .present = true, .value = _meme_bytes_new() }; }",
            "    int64_t rem = (int64_t)st.st_size - offset;",
            "    size_t want = (size_t)(count < rem ? count : rem);",
            "    uint8_t* buf = (uint8_t*)malloc(want);",
            "    if (!buf) { close(fd); return (meme_opt_Bytes){0}; }",
            "    size_t got = 0;",
            "    while (got < want) {",
            "        size_t need = (want - got) < 65536 ? (want - got) : 65536;",
            "        ssize_t n = pread(fd, buf + got, need, (off_t)(offset + (int64_t)got));",
            "        if (n > 0) { got += (size_t)n; continue; }",
            "        if (n == 0) break;",
            "        if (errno == EINTR) continue;",
            "        free(buf); close(fd); return (meme_opt_Bytes){0};",
            "    }",
            "    close(fd);",
            "    meme_bytes out = _meme_bytes_from_raw(buf, got);",
            "    free(buf);",
            "    return (meme_opt_Bytes){ .present = true, .value = out };",
            "}",
            "",
        ])
    if gen.uses_write_file_bytes:
        bytes_late_helpers.extend([
            "static inline void _meme_write_file_bytes(const char* path, meme_bytes data) {",
            "    const char* p = _meme_trim(path);",
            "    struct stat lst;",
            "    if (!p || p[0] == '\\0' || p[strlen(p) - 1] == '/' || _meme_has_symlink_ancestor(p) || (lstat(p, &lst) == 0 && (S_ISLNK(lst.st_mode) || !S_ISREG(lst.st_mode)))) {",
            "        printf(\"Error writing file: %s\\n\", path ? path : \"\");",
            "        exit(1);",
            "    }",
            "    const char* slash = strrchr(p, '/');",
            "    size_t dir_len = slash ? (size_t)(slash - p + 1) : 0;",
            "    char* tmp_path = (char*)malloc(dir_len + 32);",
            "    if (!tmp_path) { printf(\"Error writing file: %s\\n\", path ? path : \"\"); exit(1); }",
            "    if (dir_len > 0) memcpy(tmp_path, p, dir_len);",
            "    memcpy(tmp_path + dir_len, \".meme_tmp_XXXXXX\", 17);",
            "    int fd = mkstemp(tmp_path);",
            "    if (fd >= 0) {",
            "        mode_t _m = umask(0); umask(_m);",
            "        if (fchmod(fd, 0666 & ~_m) != 0) { close(fd); unlink(tmp_path); fd = -1; }",
            "    }",
            "    if (fd < 0) { free(tmp_path); printf(\"Error writing file: %s\\n\", path ? path : \"\"); exit(1); }",
            "    int64_t off = 0;",
            "    while (off < data.len) {",
            "        ssize_t n = write(fd, data.data + off, (size_t)(data.len - off));",
            "        if (n > 0) { off += (int64_t)n; continue; }",
            "        if (n < 0 && errno == EINTR) continue;",
            "        close(fd); unlink(tmp_path); free(tmp_path);",
            "        printf(\"Error writing file: %s\\n\", path ? path : \"\");",
            "        exit(1);",
            "    }",
            "    if (close(fd) != 0 || (lstat(p, &lst) == 0 && (S_ISLNK(lst.st_mode) || !S_ISREG(lst.st_mode))) || rename(tmp_path, p) != 0) {",
            "        unlink(tmp_path); free(tmp_path);",
            "        printf(\"Error writing file: %s\\n\", path ? path : \"\");",
            "        exit(1);",
            "    }",
            "    free(tmp_path);",
            "}",
            "",
        ])

    fbuf_core_helpers: list[str] = []
    if gen.uses_fbuf:
        fbuf_core_helpers = [
            "typedef struct { double* data; int64_t len; int64_t cap; int64_t* rc; } meme_float_buffer;",
            "static inline meme_float_buffer _meme_fbuf_new(void) {",
            "    meme_float_buffer fb; fb.data = NULL; fb.len = 0; fb.cap = 0; fb.rc = NULL; return fb;",
            "}",
            "static inline meme_float_buffer _meme_fbuf_copy(meme_float_buffer fb) {",
            "    if (fb.rc) { (*fb.rc)++; }",
            "    return fb;",
            "}",
            "static inline void _meme_fbuf_detach(meme_float_buffer* fb) {",
            "    if (fb->rc && *fb->rc > 1) {",
            "        (*fb->rc)--;",
            "        int64_t ncap = fb->len > 0 ? fb->len : 4;",
            "        double* nd = (double*)malloc((size_t)ncap * sizeof(double));",
            "        int64_t* nrc = (int64_t*)malloc(sizeof(int64_t));",
            "        if (!nd || !nrc) { printf(\"Error: out of memory\\n\"); exit(1); }",
            "        *nrc = 1;",
            "        if (fb->len > 0 && fb->data) memcpy(nd, fb->data, (size_t)fb->len * sizeof(double));",
            "        fb->data = nd; fb->cap = ncap; fb->rc = nrc;",
            "    }",
            "}",
            "static inline bool _meme_fbuf_eq(meme_float_buffer a, meme_float_buffer b) {",
            "    if (a.len != b.len) return false;",
            "    for (int64_t i = 0; i < a.len; ++i) { if (a.data[i] != b.data[i]) return false; }",
            "    return true;",
            "}",
            "static inline meme_float_buffer _meme_fbuf_of_size(int64_t n) {",
            "    if (n < 0 || n > 33554432LL) {",
            "        fprintf(stderr, \"Error: float buffer size out of range (0..33554432)\\n\");",
            "        exit(1);",
            "    }",
            "    if (n == 0) return _meme_fbuf_new();",
            "    meme_float_buffer fb;",
            "    fb.data = (double*)calloc((size_t)n, sizeof(double));",
            "    fb.rc = (int64_t*)malloc(sizeof(int64_t));",
            "    if (!fb.data || !fb.rc) { printf(\"Error: out of memory\\n\"); exit(1); }",
            "    *fb.rc = 1; fb.len = n; fb.cap = n;",
            "    return fb;",
            "}",
            "static inline meme_float_buffer _meme_fbuf_from_raw(const double* src, int64_t n) {",
            "    if (n <= 0) return _meme_fbuf_new();",
            "    meme_float_buffer fb;",
            "    fb.data = (double*)malloc((size_t)n * sizeof(double));",
            "    fb.rc = (int64_t*)malloc(sizeof(int64_t));",
            "    if (!fb.data || !fb.rc) { printf(\"Error: out of memory\\n\"); exit(1); }",
            "    memcpy(fb.data, src, (size_t)n * sizeof(double));",
            "    *fb.rc = 1; fb.len = n; fb.cap = n;",
            "    return fb;",
            "}",
            "static inline double _meme_fbuf_get(meme_float_buffer fb, int64_t idx) {",
            "    if (idx < 0 || idx >= fb.len) {",
            "        fprintf(stderr, \"Error: float buffer index out of range\\n\");",
            "        exit(1);",
            "    }",
            "    return fb.data[idx];",
            "}",
            "static inline void _meme_fbuf_set(meme_float_buffer* fb, int64_t idx, double val) {",
            "    if (idx < 0 || idx >= fb->len) {",
            "        fprintf(stderr, \"Error: float buffer index out of range\\n\");",
            "        exit(1);",
            "    }",
            "    _meme_fbuf_detach(fb);",
            "    fb->data[idx] = val;",
            "}",
            "static inline meme_float_buffer _meme_fbuf_slice(meme_float_buffer fb, int64_t start, int64_t end) {",
            "    int64_t s = start < 0 ? 0 : (start > fb.len ? fb.len : start);",
            "    int64_t e = end < 0 ? 0 : (end > fb.len ? fb.len : end);",
            "    if (e <= s) return _meme_fbuf_new();",
            "    return _meme_fbuf_from_raw(fb.data + s, e - s);",
            "}",
            "static inline void _meme_fbuf_fill(meme_float_buffer* fb, double val) {",
            "    if (fb->len == 0) return;",
            "    _meme_fbuf_detach(fb);",
            "    for (int64_t i = 0; i < fb->len; ++i) fb->data[i] = val;",
            "}",
            "static inline double _meme_fbuf_dot(meme_float_buffer a, meme_float_buffer b) {",
            "    if (a.len != b.len) {",
            "        fprintf(stderr, \"Error: float buffer length mismatch\\n\");",
            "        exit(1);",
            "    }",
            "    double acc = 0.0;",
            "    for (int64_t i = 0; i < a.len; ++i) acc += a.data[i] * b.data[i];",
            "    return acc;",
            "}",
            "static inline double _meme_fbuf_sum(meme_float_buffer fb) {",
            "    double acc = 0.0;",
            "    for (int64_t i = 0; i < fb.len; ++i) acc += fb.data[i];",
            "    return acc;",
            "}",
            "static inline const char* _meme_fmt_float_buffer(meme_float_buffer fb) {",
            "    char* buf = (char*)malloc(48);",
            "    if (!buf) { printf(\"Error: out of memory\\n\"); exit(1); }",
            "    snprintf(buf, 48, \"FloatBuffer(%lld)\", (long long)fb.len);",
            "    return buf;",
            "}",
            "",
        ]

    fbuf_late_helpers: list[str] = []
    if gen.uses_fbuf_from_list:
        fbuf_late_helpers.extend([
            "static inline meme_float_buffer _meme_fbuf_from_list(meme_list_Float xs) {",
            "    if (xs.len < 0 || xs.len > 33554432LL) {",
            "        fprintf(stderr, \"Error: float buffer size out of range (0..33554432)\\n\");",
            "        exit(1);",
            "    }",
            "    return _meme_fbuf_from_raw(xs.data, xs.len);",
            "}",
            "",
        ])
    if gen.uses_list_from_fbuf:
        fbuf_late_helpers.extend([
            "static inline meme_list_Float _meme_list_from_fbuf(meme_float_buffer fb) {",
            "    if (fb.len == 0) return _meme_list_Float_new();",
            "    return _meme_list_Float_create(fb.len, fb.data);",
            "}",
            "",
        ])
    if gen.uses_bytes_from_fbuf:
        fbuf_late_helpers.extend([
            "static inline meme_bytes _meme_bytes_from_fbuf(meme_float_buffer fb) {",
            "    if (fb.len < 0 || fb.len > 33554432LL) {",
            "        fprintf(stderr, \"Error: bytes size out of range (0..268435456)\\n\");",
            "        exit(1);",
            "    }",
            "    if (fb.len == 0) return _meme_bytes_new();",
            "    meme_bytes out = _meme_bytes_of_size(fb.len * 8);",
            "    for (int64_t i = 0; i < fb.len; ++i) {",
            "        uint64_t bits = 0; memcpy(&bits, &fb.data[i], 8);",
            "        for (int b = 0; b < 8; ++b) out.data[i * 8 + b] = (uint8_t)((bits >> (b * 8)) & 0xFFULL);",
            "    }",
            "    return out;",
            "}",
            "",
        ])
    if gen.uses_fbuf_from_bytes:
        fbuf_late_helpers.extend([
            "static inline meme_opt_FloatBuffer _meme_fbuf_from_bytes(meme_bytes b) {",
            "    if (b.len % 8 != 0) return (meme_opt_FloatBuffer){0};",
            "    int64_t n = b.len / 8;",
            "    if (n == 0) return (meme_opt_FloatBuffer){ .present = true, .value = _meme_fbuf_new() };",
            "    meme_float_buffer fb = _meme_fbuf_of_size(n);",
            "    for (int64_t i = 0; i < n; ++i) {",
            "        uint64_t bits = 0;",
            "        for (int j = 0; j < 8; ++j) bits |= ((uint64_t)b.data[i * 8 + j]) << (j * 8);",
            "        double v = 0.0; memcpy(&v, &bits, 8);",
            "        fb.data[i] = v;",
            "    }",
            "    return (meme_opt_FloatBuffer){ .present = true, .value = fb };",
            "}",
            "",
        ])

    out = (
        headers
        + record_fwd_decls
        + runtime_helpers
        + str_helpers
        + file_helpers
        + json_record_helpers
        + input_helpers
        + argv_helpers
        + random_helpers
        + csprng_helpers
        + bytes_core_helpers
        + fbuf_core_helpers
        + json_helpers
        + struct_decls
        + all_protos
        + json_readers
        + str_container_helpers
        + file_container_helpers
        + env_helpers
        + helper_bodies
        + record_readers
        + record_writers
        + opt_file_helpers
        + process_helpers
        + terminal_helpers
        + bytes_late_helpers
        + fbuf_late_helpers
        + fn_fwd_decls
        + fn_blocks
        + main_lines
    )
    return "\n".join(out)

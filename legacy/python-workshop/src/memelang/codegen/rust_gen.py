"""Deterministic standalone Rust (`rustc`) code generator for Memelang ProgramIR."""

from __future__ import annotations

import json

from memelang.codegen.base import (
    BaseGen,
    CSI_KEY_TABLE,
    READ_KEY_CSI_MAX_LEN,
    READ_KEY_ESC_TIMEOUT_MS,
    SS3_KEY_TABLE,
    _get_transitive_json_records,
    _map_types_of,
    _set_type_of,
    escape_str,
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
    EmptySetExpr,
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
    IsLowerExpr,
    IsTerminalExpr,
    IsUpperExpr,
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
    RenameFileStmt,
    RecordDefStmt,
    RecordFieldExpr,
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


_RUST_KEYWORDS = {
    "as", "async", "await", "break", "const", "continue", "crate", "dyn", "else",
    "enum", "extern", "false", "fn", "for", "if", "impl", "in", "let", "loop",
    "match", "mod", "move", "mut", "pub", "ref", "return", "self", "Self",
    "static", "struct", "super", "trait", "true", "type", "unsafe", "use",
    "where", "while", "abstract", "become", "box", "do", "final", "gen", "macro",
    "override", "priv", "try", "typeof", "unsized", "virtual", "yield", "main",
}


def _escape_rust_str(val: str) -> str:
    return escape_str(val, "rust")


def _rust_ident(name: str) -> str:
    validate_ident(name)
    return f"meme_{name}" if name in _RUST_KEYWORDS or name.startswith("_meme_") else name


def _is_record_name(name: str, records: set[str] | None = None) -> bool:
    if records is not None:
        return name in records
    return name not in ("Int", "Float", "Bool", "String", "Void") and not any(
        name.startswith(p) for p in ("List<", "Map<", "Set<", "Optional<")
    )


def _rust_type(meme_type: MemeType | str, records: set[str] | None = None) -> str:
    if meme_type.startswith("List<") and meme_type.endswith(">"):
        inner = meme_type[5:-1]
        return f"std::rc::Rc<Vec<{_rust_type(inner, records)}>>"
    if meme_type.startswith("Optional<") and meme_type.endswith(">"):
        inner = meme_type[9:-1]
        return f"Option<{_rust_type(inner, records)}>"
    map_t = _map_types_of(meme_type)
    if map_t is not None:
        return f"std::rc::Rc<_MemeMap<{_rust_type(map_t[0], records)}, {_rust_type(map_t[1], records)}>>"
    set_t = _set_type_of(meme_type)
    if set_t is not None:
        return f"std::rc::Rc<_MemeSet<{_rust_type(set_t, records)}>>"
    mapping = {
        "Int": "i64",
        "Float": "f64",
        "Bool": "bool",
        "String": "String",
        "Bytes": "_MemeBytes",
        "FloatBuffer": "_MemeFloatBuffer",
        "Void": "()",
    }
    if meme_type in mapping:
        return mapping[meme_type]
    return _rust_ident(meme_type)


class _RustGen(BaseGen):
    def __init__(self) -> None:
        self.uses_random = False
        self.uses_csprng = False
        self.uses_input = False
        self.uses_json_io = False
        self.uses_file_io = False
        self.uses_list_remove = False
        self.uses_argv = False
        self.uses_str_split = False
        self.uses_char_at = False
        self.uses_parse_int = False
        self.uses_parse_int_or_else = False
        self.uses_is_digit = False
        self.uses_is_letter = False
        self.uses_is_upper = False
        self.uses_is_lower = False
        self.uses_format_float = False
        self.uses_number_of = False
        self.uses_character_of = False
        self.uses_sha256 = False
        self.uses_bytes = False
        self.uses_base64 = False
        self.uses_fbuf = False
        self.uses_fbuf_bytes = False
        self.uses_sha256_file = False
        self.uses_json_list_opt = False
        self.uses_optional_helpers = False
        self.uses_json_records = False
        self.uses_json_write = False
        self.uses_run_command = False
        self.uses_run_interactive = False
        self.uses_current_dir = False
        self.uses_change_dir = False
        self.uses_set_env_var = False
        self.uses_read_line_opt = False
        self.uses_is_terminal = False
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
        self._match_counter = 0
        self.func_returns: dict[str, MemeType] = {}
        self.records: dict[str, dict[str, MemeType]] = {}

    def gen_expr(self, expr: IRExpr, scope: dict[str, MemeType]) -> str:
        if isinstance(expr, LiteralExpr):
            if expr.data_type == "Bool":
                return "true" if expr.value else "false"
            if expr.data_type == "Int":
                return f"{expr.value}_i64"
            if expr.data_type == "Float":
                s = repr(float(expr.value))  # type: ignore[arg-type]
                if "." not in s and "e" not in s and "E" not in s:
                    s += ".0"
                return f"{s}_f64"
            if expr.data_type == "String":
                return f"String::from({_escape_rust_str(str(expr.value))})"

        if isinstance(expr, ListLiteralExpr):
            el_rust = _rust_type(expr.element_type)
            if not expr.elements:
                return f"std::rc::Rc::new(Vec::<{el_rust}>::new())"
            inner = ", ".join(self.gen_expr(e, scope) for e in expr.elements)
            return f"std::rc::Rc::new(vec![{inner}])"

        if isinstance(expr, VarRefExpr):
            ident = _rust_ident(expr.name)
            t = scope.get(expr.name, "Int")
            if t == "String" or t == "Bytes" or t == "FloatBuffer" or t.startswith("List<") or t.startswith("Map<") or t.startswith("Set<") or t.startswith("Optional<") or t in self.records:
                return f"{ident}.clone()"
            return ident

        if isinstance(expr, RandomIntExpr):
            self.uses_random = True
            return f"_meme_rand_int({self.gen_expr(expr.min_val, scope)}, {self.gen_expr(expr.max_val, scope)})"

        if isinstance(expr, RandomListExpr):
            self.uses_random = True
            return (
                f"_meme_rand_list({self.gen_expr(expr.count, scope)}, "
                f"{self.gen_expr(expr.min_val, scope)}, {self.gen_expr(expr.max_val, scope)})"
            )

        if isinstance(expr, UnaryOpExpr):
            if expr.op == "not":
                return f"(!{self.gen_expr(expr.operand, scope)})"
            return f"(-{self.gen_expr(expr.operand, scope)})"

        if isinstance(expr, BinaryOpExpr):
            left = self.gen_expr(expr.left, scope)
            right = self.gen_expr(expr.right, scope)
            if expr.op == "+" and self.infer_type(expr.left, scope) == "String":
                return f"format!(\"{{}}{{}}\", {left}, {right})"
            op_map = {"and": "&&", "or": "||", "//": "/"}
            rust_op = op_map.get(expr.op, expr.op)
            return f"({left} {rust_op} {right})"

        if isinstance(expr, ListLengthExpr):
            return f"({self.gen_expr(expr.target, scope)}.len() as i64)"

        if isinstance(expr, ListIndexExpr):
            tgt_t = self.infer_type(expr.target, scope)
            if tgt_t == "Bytes":
                self.uses_bytes = True
                return f"_meme_bytes_get(&({self.gen_expr(expr.target, scope)}), {self.gen_expr(expr.index, scope)})"
            if tgt_t == "FloatBuffer":
                self.uses_fbuf = True
                return f"_meme_fbuf_get(&({self.gen_expr(expr.target, scope)}), {self.gen_expr(expr.index, scope)})"
            if tgt_t.startswith("Map<"):
                tgt = self.gen_expr(expr.target, scope)
                k = self.gen_expr(expr.index, scope)
                return f"{tgt}.get(&({k})).unwrap().clone()"
            t = self.infer_type(expr, scope)
            base = f"({self.gen_expr(expr.target, scope)})[({self.gen_expr(expr.index, scope)}) as usize]"
            if t == "String" or t == "Bytes" or t == "FloatBuffer" or t.startswith("List<") or t in self.records or t.startswith("Map<") or t.startswith("Set<") or t.startswith("Optional<"):
                return f"{base}.clone()"
            return base

        if isinstance(expr, CallExpr):
            args = ", ".join(self.gen_expr(a, scope) for a in expr.args)
            return f"{_rust_ident(expr.func_name)}({args})"

        if isinstance(expr, ReadInputExpr):
            self.uses_input = True
            raw = f"_meme_read_line({_escape_rust_str(expr.prompt)})"
            if expr.target_type == "Int":
                return f"{raw}.trim().parse::<i64>().unwrap_or(0)"
            if expr.target_type == "Float":
                return f"{raw}.trim().parse::<f64>().unwrap_or(0.0)"
            if expr.target_type == "Bool":
                return f"matches!({raw}.trim().to_lowercase().as_str(), \"true\" | \"1\" | \"yes\")"
            return raw

        if isinstance(expr, StrEndsWithExpr):
            tgt = self.gen_expr(expr.target, scope)
            suf = self.gen_expr(expr.suffix, scope)
            return f"({tgt}.trim().to_lowercase().ends_with(&({suf}.to_lowercase())))"

        if isinstance(expr, StrStartsWithExpr):
            tgt = self.gen_expr(expr.target, scope)
            pre = self.gen_expr(expr.prefix, scope)
            return f"({tgt}.starts_with(&({pre})))"

        if isinstance(expr, StrContainsExpr):
            tgt = self.gen_expr(expr.target, scope)
            sub = self.gen_expr(expr.substring, scope)
            return f"({tgt}.contains(&({sub})))"

        if isinstance(expr, StringReplaceExpr):
            tgt = self.gen_expr(expr.target, scope)
            old_s = self.gen_expr(expr.old, scope)
            new_s = self.gen_expr(expr.new, scope)
            return f"({tgt}.replace(&({old_s}), &({new_s})))"

        if isinstance(expr, StringUpperExpr):
            return f"({self.gen_expr(expr.target, scope)}.to_uppercase())"

        if isinstance(expr, StringLowerExpr):
            return f"({self.gen_expr(expr.target, scope)}.to_lowercase())"

        if isinstance(expr, StringTrimExpr):
            return f"({self.gen_expr(expr.target, scope)}.trim().to_string())"

        if isinstance(expr, StringSplitExpr):
            self.uses_str_split = True
            return f"_meme_str_split(&({self.gen_expr(expr.target, scope)}), &({self.gen_expr(expr.separator, scope)}))"

        if isinstance(expr, StringJoinExpr):
            return f"(({self.gen_expr(expr.items, scope)}).join(&({self.gen_expr(expr.separator, scope)})))"

        if isinstance(expr, StringIndexOfExpr):
            tgt = self.gen_expr(expr.target, scope)
            sub = self.gen_expr(expr.substring, scope)
            return (
                f"{{ let _s: &str = &({tgt}); "
                f"match _s.find(&({sub})) {{ Some(_b) => _s[.._b].chars().count() as i64, None => -1_i64 }} }}"
            )

        if isinstance(expr, StringCharAtExpr):
            self.uses_char_at = True
            return f"_meme_char_at(&({self.gen_expr(expr.target, scope)}), {self.gen_expr(expr.index, scope)})"

        if isinstance(expr, StringLengthExpr):
            tgt = self.gen_expr(expr.target, scope)
            return f"(({tgt}).chars().count() as i64)"

        if isinstance(expr, StringSliceExpr):
            tgt = self.gen_expr(expr.target, scope)
            start = self.gen_expr(expr.start, scope)
            end = self.gen_expr(expr.end, scope)
            return f"(({tgt}).chars().skip(({start}) as usize).take((({end}).saturating_sub({start})).max(0) as usize).collect::<String>())"

        if isinstance(expr, ParseIntExpr):
            self.uses_parse_int = True
            return f"_meme_parse_int(&({self.gen_expr(expr.target, scope)}))"

        if isinstance(expr, ParseIntOrDefaultExpr):
            self.uses_parse_int_or_else = True
            tgt = self.gen_expr(expr.target, scope)
            dflt = self.gen_expr(expr.default_val, scope)
            return f"_meme_parse_int_or_else(&({tgt}), || {dflt})"

        if isinstance(expr, IsDigitExpr):
            self.uses_is_digit = True
            tgt = self.gen_expr(expr.target, scope)
            return f"_meme_is_digit(&({tgt}))"

        if isinstance(expr, IsLetterExpr):
            self.uses_is_letter = True
            tgt = self.gen_expr(expr.target, scope)
            return f"_meme_is_letter(&({tgt}))"

        if isinstance(expr, IsUpperExpr):
            self.uses_is_upper = True
            tgt = self.gen_expr(expr.target, scope)
            return f"_meme_is_upper(&({tgt}))"

        if isinstance(expr, IsLowerExpr):
            self.uses_is_lower = True
            tgt = self.gen_expr(expr.target, scope)
            return f"_meme_is_lower(&({tgt}))"

        if isinstance(expr, FormatIntExpr):
            return f"({self.gen_expr(expr.target, scope)}).to_string()"

        if isinstance(expr, FormatFloatExpr):
            self.uses_format_float = True
            tgt = self.gen_expr(expr.target, scope)
            dec = self.gen_expr(expr.decimals, scope)
            return f"_meme_format_float({tgt}, {dec})"

        if isinstance(expr, FloatOfExpr):
            return f"({self.gen_expr(expr.target, scope)} as f64)"

        if isinstance(expr, IntOfExpr):
            self.uses_math_helpers = True
            return f"_meme_int_of({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, MathConstExpr):
            return "std::f64::consts::PI"

        if isinstance(expr, MathFuncExpr):
            fn = expr.func
            arg_codes = [self.gen_expr(a, scope) for a in expr.args]
            if fn == "abs":
                at = self.infer_type(expr.args[0], scope)
                if at == "Int":
                    self.uses_math_helpers = True
                    return f"_meme_abs_int({arg_codes[0]})"
                return f"({arg_codes[0]}).abs()"
            if fn in ("min", "max"):
                at = self.infer_type(expr.args[0], scope)
                if at == "Int":
                    return f"({arg_codes[0]}).{fn}({arg_codes[1]})"
                self.uses_math_helpers = True
                return f"_meme_{fn}_float({arg_codes[0]}, {arg_codes[1]})"
            if fn == "clamp":
                self.uses_math_helpers = True
                at = self.infer_type(expr.args[0], scope)
                suffix = "int" if at == "Int" else "float"
                return f"_meme_clamp_{suffix}({arg_codes[0]}, {arg_codes[1]}, {arg_codes[2]})"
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
                return f"({arg_codes[0]}).{fn}()"
            if fn == "atan2":
                return f"({arg_codes[0]}).atan2({arg_codes[1]})"
            raise ValueError(f"Unsupported math function: {fn}")

        if isinstance(expr, NumberOfExpr):
            self.uses_number_of = True
            tgt = self.gen_expr(expr.target, scope)
            return f"_meme_number_of(&({tgt}))"

        if isinstance(expr, CharacterOfExpr):
            self.uses_character_of = True
            tgt = self.gen_expr(expr.target, scope)
            return f"_meme_character_of({tgt})"

        if isinstance(expr, Sha256Expr):
            self.uses_sha256 = True
            tgt = self.gen_expr(expr.target, scope)
            if self.infer_type(expr.target, scope) == "Bytes":
                self.uses_bytes = True
                return f"_meme_sha256_bytes(&({tgt}))"
            return f"_meme_sha256(&({tgt}))"

        if isinstance(expr, CurrentEpochExpr):
            return "std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map(|d| d.as_secs() as i64).unwrap_or(0)"

        if isinstance(expr, EnvVarExpr):
            v = self.gen_expr(expr.var_name, scope)
            if expr.default_val is not None and not isinstance(expr.default_val, OptionalNoneExpr):
                d = self.gen_expr(expr.default_val, scope)
                return f"std::env::var(&({v})).unwrap_or_else(|_| {d})"
            return f"std::env::var(&({v})).ok()"

        if isinstance(expr, ReadJsonListExpr):
            if expr.element_type not in ("Int", "Float", "String", "Bool"):
                raise ValueError(f"Unsupported ReadJsonList element type: {expr.element_type!r}")
            self.uses_json_io = True
            if expr.default_val is not None:
                self.uses_json_list_opt = True
                call = f"_meme_read_json_list_{expr.element_type.lower()}_opt(&({self.gen_expr(expr.filepath, scope)}))"
                if not isinstance(expr.default_val, OptionalNoneExpr):
                    d = self.gen_expr(expr.default_val, scope)
                    return f"{call}.unwrap_or_else(|| {d})"
                return call
            return f"_meme_read_json_list_{expr.element_type.lower()}(&({self.gen_expr(expr.filepath, scope)}))"

        if isinstance(expr, ReadJsonRecordExpr):
            self.uses_json_records = True
            self.json_records_read.add(expr.record_name)
            p = self.gen_expr(expr.filepath, scope)
            call = f"_meme_read_json_record_{_rust_ident(expr.record_name)}(&({p}))"
            if expr.default_val is not None and not isinstance(expr.default_val, OptionalNoneExpr):
                d = self.gen_expr(expr.default_val, scope)
                return f"{call}.unwrap_or_else(|| {d})"
            return call

        if isinstance(expr, ReadJsonRecordsExpr):
            self.uses_json_records = True
            self.json_record_lists_read.add(expr.record_name)
            p = self.gen_expr(expr.filepath, scope)
            call = f"_meme_read_json_records_{_rust_ident(expr.record_name)}(&({p}))"
            if expr.default_val is not None and not isinstance(expr.default_val, OptionalNoneExpr):
                d = self.gen_expr(expr.default_val, scope)
                return f"{call}.unwrap_or_else(|| {d})"
            return call

        if isinstance(expr, FileExistsExpr):
            self.uses_file_io = True
            return f"_meme_file_exists(&({self.gen_expr(expr.filepath, scope)}))"

        if isinstance(expr, ReadFileStringExpr):
            self.uses_file_io = True
            if expr.default_val is not None:
                call = f"_meme_read_file_string_opt(&({self.gen_expr(expr.filepath, scope)}))"
                if not isinstance(expr.default_val, OptionalNoneExpr):
                    d = self.gen_expr(expr.default_val, scope)
                    return f"{call}.unwrap_or_else(|| {d})"
                return call
            return f"_meme_read_file_string(&({self.gen_expr(expr.filepath, scope)}))"

        if isinstance(expr, ReadFileLinesExpr):
            self.uses_file_io = True
            if expr.default_val is not None:
                call = f"_meme_read_file_lines_opt(&({self.gen_expr(expr.filepath, scope)}))"
                if not isinstance(expr.default_val, OptionalNoneExpr):
                    d = self.gen_expr(expr.default_val, scope)
                    return f"{call}.unwrap_or_else(|| {d})"
                return call
            return f"_meme_read_file_lines(&({self.gen_expr(expr.filepath, scope)}))"

        if isinstance(expr, ListFilesExpr):
            self.uses_file_io = True
            return f"_meme_list_files(&({self.gen_expr(expr.path, scope)}))"

        if isinstance(expr, ArgCountExpr):
            self.uses_argv = True
            return "(std::env::args().count() as i64)"

        if isinstance(expr, ArgAtExpr):
            self.uses_argv = True
            return f"_meme_arg_at({self.gen_expr(expr.index, scope)})"

        if isinstance(expr, RecordLiteralExpr):
            rec_def = self.records.get(expr.record_name, {})
            fields = []
            for f in expr.fields:
                f_t = rec_def.get(f.name, "")
                f_id = _rust_ident(f.name)
                if f_t.startswith("Optional<") and f_t.endswith(">") and _is_record_name(f_t[9:-1], set(self.records.keys())):
                    if isinstance(f.value, OptionalNoneExpr):
                        val_code = "None"
                    elif isinstance(f.value, OptionalWrapExpr):
                        val_code = f"Some(Box::new({self.gen_expr(f.value.value, scope)}))"
                    else:
                        val_code = f"({self.gen_expr(f.value, scope)}).map(Box::new)"
                else:
                    val_code = self.gen_expr(f.value, scope)
                fields.append(f"{f_id}: {val_code}")
            return f"{_rust_ident(expr.record_name)} {{ {', '.join(fields)} }}"

        if isinstance(expr, RecordFieldExpr):
            rec_t = self.infer_type(expr.target, scope)
            f_t = self.records.get(rec_t, {}).get(expr.field_name, "")
            tgt_expr = self.gen_expr(expr.target, scope)
            fld_id = _rust_ident(expr.field_name)
            if f_t.startswith("Optional<") and f_t.endswith(">") and _is_record_name(f_t[9:-1], set(self.records.keys())):
                return f"{tgt_expr}.{fld_id}.clone().map(|b| *b)"
            return f"{tgt_expr}.{fld_id}.clone()"

        if isinstance(expr, MapLiteralExpr):
            if not expr.entries:
                return f"std::rc::Rc::new(std::collections::HashMap::<{_rust_type(expr.key_type)}, {_rust_type(expr.value_type)}>::new())"
            inits = "; ".join(
                f"_m.insert({self.gen_expr(e.key, scope)}, {self.gen_expr(e.value, scope)})"
                for e in expr.entries
            )
            return f"std::rc::Rc::new({{ let mut _m = std::collections::HashMap::new(); {inits}; _m }})"

        if isinstance(expr, MapGetExpr):
            tgt = self.gen_expr(expr.target, scope)
            k = self.gen_expr(expr.key, scope)
            if expr.default_val is not None:
                def_val = self.gen_expr(expr.default_val, scope)
                return f"{tgt}.get(&({k})).cloned().unwrap_or({def_val})"
            return f"{tgt}.get(&({k})).unwrap().clone()"

        if isinstance(expr, MapHasKeyExpr):
            tgt = self.gen_expr(expr.target, scope)
            k = self.gen_expr(expr.key, scope)
            return f"{tgt}.contains_key(&({k}))"

        if isinstance(expr, OptionalNoneExpr):
            return "None"

        if isinstance(expr, OptionalWrapExpr):
            return f"Some({self.gen_expr(expr.value, scope)})"

        if isinstance(expr, OptionalIsNothingExpr):
            tgt = self.gen_expr(expr.target, scope)
            if expr.negated:
                return f"({tgt}.is_some())"
            return f"({tgt}.is_none())"

        if isinstance(expr, OptionalUnwrapExpr):
            self.uses_optional_helpers = True
            return f"_meme_unwrap({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, OptionalUnwrapOrDefaultExpr):
            tgt = self.gen_expr(expr.target, scope)
            dflt = self.gen_expr(expr.default_val, scope)
            return f"{tgt}.unwrap_or_else(|| {dflt})"

        if isinstance(expr, EmptySetExpr):
            return f"std::rc::Rc::new(_MemeSet::<{_rust_type(expr.element_type)}>::new())"

        if isinstance(expr, SetLiteralExpr):
            if not expr.elements:
                return f"std::rc::Rc::new(_MemeSet::<{_rust_type(expr.element_type)}>::new())"
            elems = ", ".join(self.gen_expr(e, scope) for e in expr.elements)
            return f"std::rc::Rc::new(_MemeSet::<{_rust_type(expr.element_type)}>::from_vec(vec![{elems}]))"

        if isinstance(expr, SetContainsExpr):
            return f"{self.gen_expr(expr.target, scope)}.contains(&({self.gen_expr(expr.value, scope)}))"

        if isinstance(expr, SetLengthExpr):
            return f"{self.gen_expr(expr.target, scope)}.len()"

        if isinstance(expr, RunCommandExpr):
            self.uses_run_command = True
            return f"_meme_run_command(&({self.gen_expr(expr.argv, scope)}))"

        if isinstance(expr, RunInteractiveExpr):
            self.uses_run_interactive = True
            return f"_meme_run_interactive(&({self.gen_expr(expr.argv, scope)}))"

        if isinstance(expr, CurrentDirExpr):
            self.uses_current_dir = True
            return "_meme_current_dir()"

        if isinstance(expr, TryChangeDirExpr):
            self.uses_change_dir = True
            return f"_meme_try_change_dir(&({self.gen_expr(expr.path, scope)}))"

        if isinstance(expr, ReadLineOptExpr):
            self.uses_read_line_opt = True
            call = f"_meme_read_line_opt({_escape_rust_str(expr.prompt)})"
            if expr.default_val is not None and not isinstance(expr.default_val, OptionalNoneExpr):
                d = self.gen_expr(expr.default_val, scope)
                return f"{call}.unwrap_or_else(|| {d})"
            return call

        if isinstance(expr, IsTerminalExpr):
            self.uses_is_terminal = True
            return "_meme_is_terminal()"

        if isinstance(expr, TerminalSizeExpr):
            self.uses_terminal_size = True
            return "_meme_terminal_size()"

        if isinstance(expr, FileStatExpr):
            self.uses_file_stat = True
            return f"_meme_file_stat(&({self.gen_expr(expr.filepath, scope)}))"

        if isinstance(expr, RealpathExpr):
            self.uses_realpath = True
            return f"_meme_realpath(&({self.gen_expr(expr.filepath, scope)}))"

        if isinstance(expr, PathWithinExpr):
            self.uses_realpath = True
            self.uses_path_within = True
            return f"_meme_path_within(&({self.gen_expr(expr.filepath, scope)}), &({self.gen_expr(expr.root, scope)}))"

        if isinstance(expr, MonotonicMsExpr):
            self.uses_monotonic_ms = True
            return "_meme_monotonic_ms()"

        if isinstance(expr, RandomFloatExpr):
            self.uses_random = True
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
            return "_MemeBytes(std::rc::Rc::new(Vec::new()))"

        if isinstance(expr, BytesOfSizeExpr):
            self.uses_bytes = True
            return f"_meme_bytes_of_size({self.gen_expr(expr.size, scope)})"

        if isinstance(expr, BytesFromStringExpr):
            self.uses_bytes = True
            return f"_MemeBytes(std::rc::Rc::new(({self.gen_expr(expr.target, scope)}).into_bytes()))"

        if isinstance(expr, BytesFromListExpr):
            self.uses_bytes = True
            return f"_meme_bytes_from_list(&({self.gen_expr(expr.target, scope)}))"

        if isinstance(expr, StringFromBytesExpr):
            self.uses_bytes = True
            return f"_meme_string_from_bytes(&({self.gen_expr(expr.target, scope)}))"

        if isinstance(expr, BytesToHexExpr):
            self.uses_bytes = True
            return f"_meme_bytes_to_hex(&({self.gen_expr(expr.target, scope)}))"

        if isinstance(expr, BytesLengthExpr):
            self.uses_bytes = True
            return f"(({self.gen_expr(expr.target, scope)}).0.len() as i64)"

        if isinstance(expr, BytesSliceExpr):
            self.uses_bytes = True
            return (
                f"_meme_bytes_slice(&({self.gen_expr(expr.target, scope)}), "
                f"{self.gen_expr(expr.start, scope)}, {self.gen_expr(expr.end, scope)})"
            )

        if isinstance(expr, Sha256FileExpr):
            self.uses_file_io = True
            self.uses_sha256 = True
            self.uses_sha256_file = True
            return f"_meme_sha256_file(&({self.gen_expr(expr.filepath, scope)}))"

        if isinstance(expr, ReadFileBytesExpr):
            self.uses_file_io = True
            self.uses_bytes = True
            return f"_meme_read_file_bytes(&({self.gen_expr(expr.filepath, scope)}))"

        if isinstance(expr, ReadFileBytesChunkExpr):
            self.uses_file_io = True
            self.uses_bytes = True
            return (
                f"_meme_read_file_bytes_chunk({self.gen_expr(expr.count, scope)}, "
                f"&({self.gen_expr(expr.filepath, scope)}), {self.gen_expr(expr.offset, scope)})"
            )

        if isinstance(expr, Base64EncodeExpr):
            self.uses_bytes = True
            self.uses_base64 = True
            return f"_meme_base64_encode(&({self.gen_expr(expr.target, scope)}))"

        if isinstance(expr, Base64DecodeExpr):
            self.uses_bytes = True
            self.uses_base64 = True
            return f"_meme_base64_decode(&({self.gen_expr(expr.target, scope)}))"

        if isinstance(expr, EmptyFloatBufferExpr):
            self.uses_fbuf = True
            return "_MemeFloatBuffer(std::rc::Rc::new(Vec::new()))"

        if isinstance(expr, FloatBufferOfSizeExpr):
            self.uses_fbuf = True
            return f"_meme_fbuf_of_size({self.gen_expr(expr.size, scope)})"

        if isinstance(expr, FloatBufferFromListExpr):
            self.uses_fbuf = True
            return f"_meme_fbuf_from_list(&({self.gen_expr(expr.target, scope)}))"

        if isinstance(expr, ListFromFloatBufferExpr):
            self.uses_fbuf = True
            return f"std::rc::Rc::new(({self.gen_expr(expr.target, scope)}).0.as_ref().clone())"

        if isinstance(expr, BytesFromFloatBufferExpr):
            self.uses_bytes = True
            self.uses_fbuf = True
            self.uses_fbuf_bytes = True
            return f"_meme_bytes_from_fbuf(&({self.gen_expr(expr.target, scope)}))"

        if isinstance(expr, FloatBufferFromBytesExpr):
            self.uses_bytes = True
            self.uses_fbuf = True
            self.uses_fbuf_bytes = True
            return f"_meme_fbuf_from_bytes(&({self.gen_expr(expr.target, scope)}))"

        if isinstance(expr, FloatBufferLengthExpr):
            self.uses_fbuf = True
            return f"(({self.gen_expr(expr.target, scope)}).0.len() as i64)"

        if isinstance(expr, FloatBufferSliceExpr):
            self.uses_fbuf = True
            return f"_meme_fbuf_slice(&({self.gen_expr(expr.target, scope)}), {self.gen_expr(expr.start, scope)}, {self.gen_expr(expr.end, scope)})"

        if isinstance(expr, FloatBufferDotExpr):
            self.uses_fbuf = True
            return f"_meme_fbuf_dot(&({self.gen_expr(expr.left, scope)}), &({self.gen_expr(expr.right, scope)}))"

        if isinstance(expr, FloatBufferSumExpr):
            self.uses_fbuf = True
            return f"_meme_fbuf_sum(&({self.gen_expr(expr.target, scope)}))"

        if isinstance(expr, ReadKeyExpr):
            self.uses_read_key = True
            if expr.timeout_ms is None:
                return "_meme_read_key(false, 0_i64)"
            return f"_meme_read_key(true, {self.gen_expr(expr.timeout_ms, scope)})"

        raise TypeError(f"Unsupported IRExpr: {type(expr)!r}")

    def _fmt_expr_for_print(self, expr: IRExpr, scope: dict[str, MemeType]) -> str:
        t = self.infer_type(expr, scope)
        code = self.gen_expr(expr, scope)
        if t.startswith("List<"):
            return f"_meme_fmt_slice(&({code}))"
        return f"({code}).meme_fmt()"

    def gen_stmt(
        self, stmt: IRStatement, scope: dict[str, MemeType], indent: int = 1
    ) -> list[str]:
        pad = "    " * indent

        if isinstance(stmt, VarDeclStmt):
            val_code = self.gen_expr(stmt.value, scope)
            scope[stmt.name] = stmt.var_type
            return [f"{pad}let mut {_rust_ident(stmt.name)}: {_rust_type(stmt.var_type)} = {val_code};"]

        if isinstance(stmt, AssignStmt):
            return [f"{pad}{_rust_ident(stmt.name)} = {self.gen_expr(stmt.value, scope)};"]

        if isinstance(stmt, CompoundAssignStmt):
            return [
                f"{pad}{_rust_ident(stmt.target)} {stmt.operator}= {self.gen_expr(stmt.value, scope)};"
            ]

        if isinstance(stmt, SortCollectionStmt):
            tgt = _rust_ident(stmt.target)
            if stmt.direction == "ascending":
                return [
                    f"{pad}std::rc::Rc::make_mut(&mut {tgt}).sort_by(|a, b| a.partial_cmp(b).unwrap_or(std::cmp::Ordering::Equal));"
                ]
            return [
                f"{pad}std::rc::Rc::make_mut(&mut {tgt}).sort_by(|a, b| b.partial_cmp(a).unwrap_or(std::cmp::Ordering::Equal));"
            ]

        if isinstance(stmt, ClampCollectionStmt):
            tgt = _rust_ident(stmt.target)
            lo = self.gen_expr(stmt.min_val, scope)
            hi = self.gen_expr(stmt.max_val, scope)
            return [
                f"{pad}let (_lo, _hi) = ({lo}, {hi});",
                f"{pad}for _x in std::rc::Rc::make_mut(&mut {tgt}).iter_mut() {{",
                f"{pad}    if *_x < _lo {{ *_x = _lo; }} else if *_x > _hi {{ *_x = _hi; }}",
                f"{pad}}}",
            ]

        if isinstance(stmt, FilterCollectionStmt):
            tgt = _rust_ident(stmt.target)
            iv = _rust_ident(stmt.item_var)
            sub = dict(scope)
            col_t = scope.get(stmt.target, "List<Int>")
            sub[stmt.item_var] = col_t[5:-1] if col_t.startswith("List<") else "Int"  # type: ignore[assignment]
            pred = self.gen_expr(stmt.predicate, sub)
            return [
                f"{pad}{tgt} = std::rc::Rc::new({tgt}.iter().filter(|_item_ref| {{",
                f"{pad}    let {iv} = (*_item_ref).clone();",
                f"{pad}    {pred}",
                f"{pad}}}).cloned().collect());",
            ]

        if isinstance(stmt, ListAppendStmt):
            return [f"{pad}std::rc::Rc::make_mut(&mut {_rust_ident(stmt.target)}).push({self.gen_expr(stmt.value, scope)});"]

        if isinstance(stmt, ListInsertStmt):
            return [
                f"{pad}std::rc::Rc::make_mut(&mut {_rust_ident(stmt.target)}).insert(({self.gen_expr(stmt.index, scope)}) as usize, {self.gen_expr(stmt.value, scope)});"
            ]

        if isinstance(stmt, ListSetIndexStmt):
            tgt = _rust_ident(stmt.target)
            idx = self.gen_expr(stmt.index, scope)
            val = self.gen_expr(stmt.value, scope)
            if scope.get(stmt.target) == "Bytes":
                self.uses_bytes = True
                return [f"{pad}_meme_bytes_set(&mut {tgt}, {idx}, {val});"]
            if scope.get(stmt.target) == "FloatBuffer":
                self.uses_fbuf = True
                return [f"{pad}_meme_fbuf_set(&mut {tgt}, {idx}, {val});"]
            if stmt.nested_index is not None:
                nidx = self.gen_expr(stmt.nested_index, scope)
                return [f"{pad}std::rc::Rc::make_mut(&mut std::rc::Rc::make_mut(&mut {tgt})[({idx}) as usize])[({nidx}) as usize] = {val};"]
            return [f"{pad}std::rc::Rc::make_mut(&mut {tgt})[({idx}) as usize] = {val};"]

        if isinstance(stmt, ListRemoveStmt):
            self.uses_list_remove = True
            tgt = _rust_ident(stmt.target)
            if stmt.index is not None:
                idx = self.gen_expr(stmt.index, scope)
                return [f"{pad}_meme_list_remove(std::rc::Rc::make_mut(&mut {tgt}), {idx});"]
            return [f"{pad}_meme_list_remove_last(std::rc::Rc::make_mut(&mut {tgt}));"]

        if isinstance(stmt, FailStmt):
            return [
                f"{pad}println!(\"{{}}\", {self._fmt_expr_for_print(stmt.message, scope)});",
                f"{pad}std::process::exit(1);",
            ]

        if isinstance(stmt, ExitStmt):
            return [
                f"{pad}std::process::exit((({self.gen_expr(stmt.code, scope)}) & 0xFF) as i32);"
            ]

        if isinstance(stmt, AssertStmt):
            cond = self.gen_expr(stmt.condition, scope)
            line = stmt.source_line if stmt.source_line is not None else 1
            src_text = stmt.source_text if getattr(stmt, "source_text", None) else format_expr(stmt.condition)
            escaped_src = _escape_rust_str(src_text)
            return [
                f"{pad}if !({cond}) {{",
                f"{pad}    eprintln!(\"ASSERT FAILED line {line}: {{}}\", {escaped_src});",
                f"{pad}    std::process::exit(1);",
                f"{pad}}}",
            ]

        if isinstance(stmt, (PrintStmt, PrintErrorStmt, PrintRawStmt)):
            is_raw = isinstance(stmt, PrintRawStmt)
            macro = "print!" if is_raw else ("eprintln!" if isinstance(stmt, PrintErrorStmt) else "println!")
            if is_raw and not stmt.expressions:
                return [f"{pad}{{ use std::io::Write; let _ = std::io::stdout().flush(); }}"]
            fmt_str = " ".join("{}" for _ in stmt.expressions)
            args = ", ".join(self._fmt_expr_for_print(e, scope) for e in stmt.expressions)
            call = f'{macro}("{fmt_str}", {args})'
            if is_raw:
                return [f"{pad}{{ use std::io::Write; {call}; let _ = std::io::stdout().flush(); }}"]
            return [f"{pad}{call};"]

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
            self.uses_random = True
            return [f"{pad}_meme_seed_random({self.gen_expr(stmt.seed, scope)});"]

        if isinstance(stmt, IfStmt):
            lines = [f"{pad}if {self.gen_expr(stmt.condition, scope)} {{"]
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
            lines = [f"{pad}{{"]
            if stmt.cases:
                lines.append(f"{pad}    let {m_var} = {self.gen_expr(stmt.target, scope)};")
                for i, case in enumerate(stmt.cases):
                    kw = "if" if i == 0 else "} else if"
                    lines.append(f"{pad}    {kw} {m_var} == {self.gen_expr(case.value, scope)} {{")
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
                lines.append(f"{pad}    let _ = {self.gen_expr(stmt.target, scope)};")
                def_scope = dict(scope)
                for ch in stmt.default_body:
                    lines.extend(self.gen_stmt(ch, def_scope, indent + 1))
            else:
                lines.append(f"{pad}    let _ = {self.gen_expr(stmt.target, scope)};")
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
            map_t = _map_types_of(col_t)
            col_ident = (
                _rust_ident(stmt.collection)
                if isinstance(col_expr, VarRefExpr)
                else f"({self.gen_expr(col_expr, scope)})"
            )
            item_ident = _rust_ident(stmt.item_var)
            set_t = _set_type_of(col_t)
            if map_t is not None:
                sub[stmt.item_var] = map_t[0]  # type: ignore[assignment]
                lines = [
                    f"{pad}{{",
                    f"{pad}    let _meme_col = {col_ident}.clone();",
                    f"{pad}    let mut _meme_keys: Vec<_> = _meme_col.keys().cloned().collect();",
                    f"{pad}    _meme_keys.sort();",
                ]
                if stmt.index_var is not None:
                    sub[stmt.index_var] = "Int"
                    idx_ident = _rust_ident(stmt.index_var)
                    lines.append(
                        f"{pad}    for (_meme_idx, mut {item_ident}) in _meme_keys.into_iter().enumerate() {{"
                    )
                    lines.append(f"{pad}        let mut {idx_ident}: i64 = _meme_idx as i64;")
                else:
                    lines.append(f"{pad}    for mut {item_ident} in _meme_keys.into_iter() {{")
                for ch in stmt.body:
                    lines.extend(self.gen_stmt(ch, sub, indent + 2))
                lines.append(f"{pad}    }}")
                lines.append(f"{pad}}}")
                return lines
            elif set_t is not None:
                sub[stmt.item_var] = set_t  # type: ignore[assignment]
                lines = [
                    f"{pad}{{",
                    f"{pad}    let _meme_col = {col_ident}.clone();",
                ]
                if stmt.index_var is not None:
                    sub[stmt.index_var] = "Int"
                    idx_ident = _rust_ident(stmt.index_var)
                    lines.append(
                        f"{pad}    for (_meme_idx, mut {item_ident}) in _meme_col.data.iter().cloned().enumerate() {{"
                    )
                    lines.append(f"{pad}        let mut {idx_ident}: i64 = _meme_idx as i64;")
                else:
                    lines.append(f"{pad}    for mut {item_ident} in _meme_col.data.iter().cloned() {{")
                for ch in stmt.body:
                    lines.extend(self.gen_stmt(ch, sub, indent + 2))
                lines.append(f"{pad}    }}")
                lines.append(f"{pad}}}")
                return lines
            else:
                sub[stmt.item_var] = col_t[5:-1] if col_t.startswith("List<") else "Int"  # type: ignore[assignment]
                lines = [
                    f"{pad}{{",
                    f"{pad}    let _meme_col = {col_ident}.clone();",
                ]
                if stmt.index_var is not None:
                    sub[stmt.index_var] = "Int"
                    idx_ident = _rust_ident(stmt.index_var)
                    lines.append(
                        f"{pad}    for (_meme_idx, mut {item_ident}) in _meme_col.iter().cloned().enumerate() {{"
                    )
                    lines.append(f"{pad}        let mut {idx_ident}: i64 = _meme_idx as i64;")
                else:
                    lines.append(f"{pad}    for mut {item_ident} in _meme_col.iter().cloned() {{")
                for ch in stmt.body:
                    lines.extend(self.gen_stmt(ch, sub, indent + 2))
                lines.append(f"{pad}    }}")
                lines.append(f"{pad}}}")
                return lines

        if isinstance(stmt, ForRangeStmt):
            sub = dict(scope)
            sub[stmt.loop_var] = "Int"
            s = self.gen_expr(stmt.start, scope)
            e = self.gen_expr(stmt.end, scope)
            lines = [f"{pad}for {_rust_ident(stmt.loop_var)} in ({s})..=({e}) {{"]
            for ch in stmt.body:
                lines.extend(self.gen_stmt(ch, sub, indent + 1))
            lines.append(f"{pad}}}")
            return lines

        if isinstance(stmt, WhileStmt):
            lines = [f"{pad}while {self.gen_expr(stmt.condition, scope)} {{"]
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
            return [f"{pad}return {self.gen_expr(stmt.value, scope)};"]

        if isinstance(stmt, RecordDefStmt):
            return []

        if isinstance(stmt, RecordSetFieldStmt):
            rec_t = scope.get(stmt.target, "")
            f_t = self.records.get(rec_t, {}).get(stmt.field_name, "")
            tgt = _rust_ident(stmt.target)
            fld = _rust_ident(stmt.field_name)
            if f_t.startswith("Optional<") and f_t.endswith(">") and _is_record_name(f_t[9:-1], set(self.records.keys())):
                if isinstance(stmt.value, OptionalNoneExpr):
                    val_code = "None"
                elif isinstance(stmt.value, OptionalWrapExpr):
                    val_code = f"Some(Box::new({self.gen_expr(stmt.value.value, scope)}))"
                else:
                    val_code = f"({self.gen_expr(stmt.value, scope)}).map(Box::new)"
            else:
                val_code = self.gen_expr(stmt.value, scope)
            return [
                f"{pad}{tgt}.{fld} = {val_code};"
            ]

        if isinstance(stmt, MapSetStmt):
            return [
                f"{pad}std::rc::Rc::make_mut(&mut {_rust_ident(stmt.target)}).insert({self.gen_expr(stmt.key, scope)}, {self.gen_expr(stmt.value, scope)});"
            ]

        if isinstance(stmt, SetAddStmt):
            tgt = _rust_ident(stmt.target)
            val = self.gen_expr(stmt.value, scope)
            return [f"{pad}std::rc::Rc::make_mut(&mut {tgt}).insert({val});"]

        if isinstance(stmt, SetRemoveStmt):
            tgt = _rust_ident(stmt.target)
            val = self.gen_expr(stmt.value, scope)
            return [f"{pad}std::rc::Rc::make_mut(&mut {tgt}).remove(&({val}));"]

        if isinstance(stmt, WriteFileStmt):
            self.uses_file_io = True
            return [
                f"{pad}_meme_write_file(&({self.gen_expr(stmt.filepath, scope)}), &({self.gen_expr(stmt.content, scope)}));"
            ]

        if isinstance(stmt, WriteFileBytesStmt):
            self.uses_file_io = True
            self.uses_bytes = True
            return [
                f"{pad}_meme_write_file_bytes(&({self.gen_expr(stmt.filepath, scope)}), &({self.gen_expr(stmt.data, scope)}));"
            ]

        if isinstance(stmt, FillFloatBufferStmt):
            self.uses_fbuf = True
            return [
                f"{pad}_meme_fbuf_fill(&mut {_rust_ident(stmt.target)}, {self.gen_expr(stmt.value, scope)});"
            ]

        if isinstance(stmt, WriteJsonStmt):
            self.uses_file_io = True
            self.uses_json_write = True
            self.uses_format_float = True
            tgt_t = self.infer_type(stmt.target, scope)
            fp = self.gen_expr(stmt.filepath, scope)
            tgt = self.gen_expr(stmt.target, scope)
            if tgt_t in self.records:
                self.json_records_write.add(tgt_t)
                return [f"{pad}_meme_write_file(&({fp}), &(_meme_serialize_json_record_{_rust_ident(tgt_t)}(&({tgt}))));"]
            elif tgt_t.startswith("List<") and tgt_t.endswith(">"):
                r_name = tgt_t[5:-1]
                self.json_records_write.add(r_name)
                return [f"{pad}_meme_write_file(&({fp}), &(_meme_serialize_json_records_{_rust_ident(r_name)}(&({tgt}))));"]

        if isinstance(stmt, AppendFileStmt):
            self.uses_file_io = True
            return [
                f"{pad}_meme_append_file(&({self.gen_expr(stmt.filepath, scope)}), &({self.gen_expr(stmt.content, scope)}));"
            ]

        if isinstance(stmt, CopyFileStmt):
            self.uses_file_io = True
            return [
                f"{pad}_meme_copy_file(&({self.gen_expr(stmt.src, scope)}), &({self.gen_expr(stmt.dst, scope)}));"
            ]

        if isinstance(stmt, MoveFileStmt):
            self.uses_file_io = True
            return [
                f"{pad}_meme_move_file(&({self.gen_expr(stmt.src, scope)}), &({self.gen_expr(stmt.dst, scope)}));"
            ]

        if isinstance(stmt, RenameFileStmt):
            self.uses_file_io = True
            return [
                f"{pad}_meme_rename_file(&({self.gen_expr(stmt.path, scope)}), &({self.gen_expr(stmt.new_name, scope)}));"
            ]

        if isinstance(stmt, DeleteFileStmt):
            self.uses_file_io = True
            return [
                f"{pad}_meme_delete_file(&({self.gen_expr(stmt.path, scope)}));"
            ]

        if isinstance(stmt, CreateDirectoryStmt):
            self.uses_file_io = True
            return [
                f"{pad}_meme_create_directory(&({self.gen_expr(stmt.path, scope)}));"
            ]

        if isinstance(stmt, ChangeDirStmt):
            self.uses_change_dir = True
            return [
                f"{pad}_meme_change_dir(&({self.gen_expr(stmt.path, scope)}));"
            ]

        if isinstance(stmt, SetEnvVarStmt):
            self.uses_set_env_var = True
            return [
                f"{pad}_meme_set_env_var(&({self.gen_expr(stmt.var_name, scope)}), &({self.gen_expr(stmt.value, scope)}));"
            ]

        if isinstance(stmt, ImportStmt):
            return []

        if isinstance(stmt, TestBlockStmt):
            return []

        if isinstance(stmt, CallStmt):
            args = ", ".join(self.gen_expr(a, scope) for a in stmt.args)
            return [f"{pad}{_rust_ident(stmt.func_name)}({args});"]

        raise TypeError(f"Unsupported statement inside block: {type(stmt)!r}")

    def gen_func(self, fn: FuncDefStmt) -> list[str]:
        self.func_returns[fn.name] = fn.return_type
        params = ", ".join(f"mut {_rust_ident(p.name)}: {_rust_type(p.param_type)}" for p in fn.params)
        ret = f" -> {_rust_type(fn.return_type)}" if fn.return_type != "Void" else ""
        fn_scope = {p.name: p.param_type for p in fn.params}
        lines = [f"fn {_rust_ident(fn.name)}({params}){ret} {{"]
        for ch in fn.body:
            lines.extend(self.gen_stmt(ch, fn_scope, indent=1))
        lines.append("}")
        return lines


_RUST_JSON_PARSER_HELPERS = [
    "#[derive(Clone, Debug, PartialEq)]",
    "enum _MemeJV {",
    "    Null,",
    "    Bool(bool),",
    "    Num(f64, bool, i64),",
    "    Str(String),",
    "    Arr(Vec<_MemeJV>),",
    "    Obj(Vec<(String, _MemeJV)>),",
    "}",
    "",
    "fn _meme_skip_ws(chars: &[char], idx: &mut usize) {",
    "    while *idx < chars.len() && chars[*idx].is_whitespace() {",
    "        *idx += 1;",
    "    }",
    "}",
    "",
    "fn _meme_parse_jv_str(chars: &[char], idx: &mut usize) -> Option<String> {",
    "    if *idx >= chars.len() || chars[*idx] != '\"' { return None; }",
    "    *idx += 1;",
    "    let mut out = String::new();",
    "    while *idx < chars.len() && chars[*idx] != '\"' {",
    "        if chars[*idx] == '\\\\' {",
    "            *idx += 1;",
    "            if *idx >= chars.len() { return None; }",
    "            let c = chars[*idx];",
    "            *idx += 1;",
    "            match c {",
    "                '\"' => out.push('\"'),",
    "                '\\\\' => out.push('\\\\'),",
    "                '/' => out.push('/'),",
    "                'b' => out.push('\\x08'),",
    "                'f' => out.push('\\x0c'),",
    "                'n' => out.push('\\n'),",
    "                'r' => out.push('\\r'),",
    "                't' => out.push('\\t'),",
    "                'u' => {",
    "                    if *idx + 4 > chars.len() { return None; }",
    "                    let hex_str: String = chars[*idx..*idx + 4].iter().collect();",
    "                    *idx += 4;",
    "                    let cp = u32::from_str_radix(&hex_str, 16).ok()?;",
    "                    let ch = char::from_u32(cp)?;",
    "                    out.push(ch);",
    "                }",
    "                _ => return None,",
    "            }",
    "        } else {",
    "            out.push(chars[*idx]);",
    "            *idx += 1;",
    "        }",
    "    }",
    "    if *idx >= chars.len() || chars[*idx] != '\"' { return None; }",
    "    *idx += 1;",
    "    Some(out)",
    "}",
    "",
    "fn _meme_parse_jv(chars: &[char], idx: &mut usize, depth: usize) -> Option<_MemeJV> {",
    "    if depth > 512 { return None; }",
    "    _meme_skip_ws(chars, idx);",
    "    if *idx >= chars.len() { return None; }",
    "    if chars[*idx..].starts_with(&['n', 'u', 'l', 'l']) {",
    "        *idx += 4; return Some(_MemeJV::Null);",
    "    }",
    "    if chars[*idx..].starts_with(&['t', 'r', 'u', 'e']) {",
    "        *idx += 4; return Some(_MemeJV::Bool(true));",
    "    }",
    "    if chars[*idx..].starts_with(&['f', 'a', 'l', 's', 'e']) {",
    "        *idx += 5; return Some(_MemeJV::Bool(false));",
    "    }",
    "    if chars[*idx] == '\"' {",
    "        let s = _meme_parse_jv_str(chars, idx)?;",
    "        return Some(_MemeJV::Str(s));",
    "    }",
    "    if chars[*idx] == '-' || chars[*idx].is_ascii_digit() {",
    "        let start = *idx;",
    "        let mut has_dot_or_exp = false;",
    "        if chars[*idx] == '-' { *idx += 1; }",
    "        while *idx < chars.len() && chars[*idx].is_ascii_digit() { *idx += 1; }",
    "        if *idx < chars.len() && chars[*idx] == '.' {",
    "            has_dot_or_exp = true; *idx += 1;",
    "            while *idx < chars.len() && chars[*idx].is_ascii_digit() { *idx += 1; }",
    "        }",
    "        if *idx < chars.len() && (chars[*idx] == 'e' || chars[*idx] == 'E') {",
    "            has_dot_or_exp = true; *idx += 1;",
    "            if *idx < chars.len() && (chars[*idx] == '+' || chars[*idx] == '-') { *idx += 1; }",
    "            while *idx < chars.len() && chars[*idx].is_ascii_digit() { *idx += 1; }",
    "        }",
    "        let num_str: String = chars[start..*idx].iter().collect();",
    "        let num: f64 = num_str.parse().ok()?;",
    "        let (is_int, ival) = if !has_dot_or_exp {",
    "            let iv: i64 = num_str.parse().ok()?;",
    "            (true, iv)",
    "        } else if num.is_finite() && num >= -9223372036854775808.0 && num < 9223372036854775808.0 && num == (num as i64 as f64) {",
    "            (true, num as i64)",
    "        } else {",
    "            (false, 0)",
    "        };",
    "        return Some(_MemeJV::Num(num, is_int, ival));",
    "    }",
    "    if chars[*idx] == '[' {",
    "        *idx += 1;",
    "        let mut arr = Vec::new();",
    "        _meme_skip_ws(chars, idx);",
    "        if *idx < chars.len() && chars[*idx] == ']' {",
    "            *idx += 1;",
    "            return Some(_MemeJV::Arr(arr));",
    "        }",
    "        while *idx < chars.len() {",
    "            let el = _meme_parse_jv(chars, idx, depth + 1)?;",
    "            arr.push(el);",
    "            _meme_skip_ws(chars, idx);",
    "            if *idx < chars.len() && chars[*idx] == ',' {",
    "                *idx += 1;",
    "                continue;",
    "            }",
    "            if *idx < chars.len() && chars[*idx] == ']' {",
    "                *idx += 1;",
    "                return Some(_MemeJV::Arr(arr));",
    "            }",
    "            return None;",
    "        }",
    "        return None;",
    "    }",
    "    if chars[*idx] == '{' {",
    "        *idx += 1;",
    "        let mut obj = Vec::new();",
    "        _meme_skip_ws(chars, idx);",
    "        if *idx < chars.len() && chars[*idx] == '}' {",
    "            *idx += 1;",
    "            return Some(_MemeJV::Obj(obj));",
    "        }",
    "        while *idx < chars.len() {",
    "            _meme_skip_ws(chars, idx);",
    "            let key = _meme_parse_jv_str(chars, idx)?;",
    "            _meme_skip_ws(chars, idx);",
    "            if *idx >= chars.len() || chars[*idx] != ':' { return None; }",
    "            *idx += 1;",
    "            let val = _meme_parse_jv(chars, idx, depth + 1)?;",
    "            obj.push((key, val));",
    "            _meme_skip_ws(chars, idx);",
    "            if *idx < chars.len() && chars[*idx] == ',' {",
    "                *idx += 1;",
    "                continue;",
    "            }",
    "            if *idx < chars.len() && chars[*idx] == '}' {",
    "                *idx += 1;",
    "                return Some(_MemeJV::Obj(obj));",
    "            }",
    "            return None;",
    "        }",
    "        return None;",
    "    }",
    "    None",
    "}",
    "",
    "fn _meme_find_field<'a>(obj: &'a _MemeJV, key: &str) -> Option<&'a _MemeJV> {",
    "    if let _MemeJV::Obj(fields) = obj {",
    "        for (k, v) in fields {",
    "            if k == key { return Some(v); }",
    "        }",
    "    }",
    "    None",
    "}",
    "",
    "fn _meme_read_json_file(path: &str) -> Option<_MemeJV> {",
    "    let resolved = _meme_resolve_path(path);",
    "    let raw = std::fs::read_to_string(resolved).ok()?;",
    "    let chars: Vec<char> = raw.chars().collect();",
    "    let mut idx = 0;",
    "    let jv = _meme_parse_jv(&chars, &mut idx, 0)?;",
    "    _meme_skip_ws(&chars, &mut idx);",
    "    if idx < chars.len() { return None; }",
    "    Some(jv)",
    "}",
    "",
]


def _rust_json_decode_val(jv_expr: str, ftype: str, records: set[str] | None = None) -> str:
    if ftype == "Int":
        return f"match {jv_expr} {{ _MemeJV::Num(_, is_int, ival) if *is_int => *ival, _ => return None }}"
    if ftype == "Float":
        return f"match {jv_expr} {{ _MemeJV::Num(num, _, _) => *num, _ => return None }}"
    if ftype == "String":
        return f"match {jv_expr} {{ _MemeJV::Str(s) => s.clone(), _ => return None }}"
    if ftype == "Bool":
        return f"match {jv_expr} {{ _MemeJV::Bool(b) => *b, _ => return None }}"
    if ftype.startswith("Optional<") and ftype.endswith(">"):
        inner = ftype[9:-1]
        inner_dec = _rust_json_decode_val("other", inner, records)
        if records and inner in records:
            wrap = f"Some(Box::new({inner_dec}))"
        else:
            wrap = f"Some({inner_dec})"
        return f"match {jv_expr} {{ _MemeJV::Null => None, other => {wrap} }}"
    if ftype.startswith("List<") and ftype.endswith(">"):
        el_t = ftype[5:-1]
        el_dec = _rust_json_decode_val("it", el_t, records)
        return f"if let _MemeJV::Arr(items) = {jv_expr} {{ let mut out = Vec::new(); for it in items {{ out.push({el_dec}); }} std::rc::Rc::new(out) }} else {{ return None; }}"
    if ftype.startswith("Set<") and ftype.endswith(">"):
        el_t = ftype[4:-1]
        el_dec = _rust_json_decode_val("it", el_t, records)
        return f"if let _MemeJV::Arr(items) = {jv_expr} {{ let mut out = _MemeSet::new(); for it in items {{ out.insert({el_dec}); }} std::rc::Rc::new(out) }} else {{ return None; }}"
    if ftype.startswith("Map<") and ftype.endswith(">"):
        mt = _map_types_of(ftype)
        assert mt is not None
        k_t, v_t = mt
        v_dec = _rust_json_decode_val("v_jv", v_t, records)
        if k_t == "Int":
            k_parse = "let k_val: i64 = k_str.parse().ok()?;"
        else:
            k_parse = "let k_val = k_str.clone();"
        return f"if let _MemeJV::Obj(pairs) = {jv_expr} {{ let mut out = std::collections::HashMap::new(); for (k_str, v_jv) in pairs {{ {k_parse} let v_val = {v_dec}; out.insert(k_val, v_val); }} std::rc::Rc::new(out) }} else {{ return None; }}"
    r_ident = _rust_ident(ftype)
    return f"_meme_parse_record_{r_ident}(&({jv_expr}))?"


def _rust_json_serialize_val(val_expr: str, ftype: str, is_ref: bool = False, records: set[str] | None = None) -> str:
    if ftype == "Int":
        return f"{val_expr}.to_string()"
    if ftype == "Float":
        deref = f"*{val_expr}" if is_ref else val_expr
        return f"_meme_format_json_float({deref})"
    if ftype == "String":
        ref = val_expr if is_ref else f"&{val_expr}"
        return f"_meme_escape_json_str({ref})"
    if ftype == "Bool":
        deref = f"*{val_expr}" if is_ref else val_expr
        return f'(if {deref} {{ "true" }} else {{ "false" }}).to_string()'
    if ftype.startswith("Optional<") and ftype.endswith(">"):
        inner = ftype[9:-1]
        inner_code = _rust_json_serialize_val("v", inner, is_ref=True, records=records)
        return f'(match &{val_expr} {{ None => "null".to_string(), Some(v) => {inner_code} }})'
    if ftype.startswith("List<") and ftype.endswith(">"):
        el_t = ftype[5:-1]
        el_code = _rust_json_serialize_val("_x", el_t, is_ref=True, records=records)
        return f'format!("[{{}}]", {val_expr}.iter().map(|_x| {el_code}).collect::<Vec<_>>().join(","))'
    if ftype.startswith("Set<") and ftype.endswith(">"):
        el_t = ftype[4:-1]
        el_code = _rust_json_serialize_val("_x", el_t, is_ref=True, records=records)
        return f'format!("[{{}}]", {val_expr}.data.iter().map(|_x| {el_code}).collect::<Vec<_>>().join(","))'
    if ftype.startswith("Map<") and ftype.endswith(">"):
        mt = _map_types_of(ftype)
        assert mt is not None
        k_t, v_t = mt
        v_code = _rust_json_serialize_val(f"{val_expr}.get(k).unwrap()", v_t, is_ref=True, records=records)
        return (
            f"{{ let mut keys: Vec<_> = {val_expr}.keys().cloned().collect();"
            f" keys.sort_by(|a, b| a.meme_cmp(b));"
            f' let parts: Vec<String> = keys.iter().map(|k| format!("{{}}:{{}}", _meme_escape_json_str(&k.to_string()), {v_code})).collect();'
            ' format!("{{{}}}", parts.join(",")) }'
        )
    r_ident = _rust_ident(ftype)
    ref = val_expr if is_ref else f"&{val_expr}"
    return f"_meme_serialize_json_record_{r_ident}({ref})"


def _emit_rust_json_record_reader(r_name: str, fields: dict[str, MemeType], records: set[str] | None = None) -> list[str]:
    ident = _rust_ident(r_name)
    lines = [
        f"fn _meme_parse_record_{ident}(jv: &_MemeJV) -> Option<{ident}> {{",
        "    if let _MemeJV::Obj(_) = jv {",
        f"        Some({ident} {{",
    ]
    for fname, ftype in fields.items():
        validate_ident(fname)
        fn_str = json.dumps(fname)
        f_ident = _rust_ident(fname)
        lines.append(f"            {f_ident}: {{")
        lines.append(f"                let f_val = _meme_find_field(jv, {fn_str});")
        if ftype.startswith("Optional<"):
            inner = ftype[9:-1]
            inner_dec = _rust_json_decode_val("val", inner, records)
            if records and inner in records:
                wrap = f"Some(Box::new({inner_dec}))"
            else:
                wrap = f"Some({inner_dec})"
            lines.extend([
                "                match f_val {",
                "                    None | Some(_MemeJV::Null) => None,",
                f"                    Some(val) => {wrap},",
                "                }",
            ])
        else:
            lines.append("                let f_val = f_val?;")
            lines.append(f"                {_rust_json_decode_val('f_val', ftype, records)}")
        lines.append("            },")

    lines.extend([
        "        })",
        "    } else {",
        "        None",
        "    }",
        "}",
        "",
        f"fn _meme_read_json_record_{ident}(path: &str) -> Option<{ident}> {{",
        "    let jv = _meme_read_json_file(path)?;",
        f"    _meme_parse_record_{ident}(&jv)",
        "}",
        "",
        f"fn _meme_read_json_records_{ident}(path: &str) -> Option<std::rc::Rc<Vec<{ident}>>> {{",
        "    let jv = _meme_read_json_file(path)?;",
        "    if let _MemeJV::Arr(items) = jv {",
        "        let mut out = Vec::new();",
        "        for item in items {",
        f"            out.push(_meme_parse_record_{ident}(&item)?);",
        "        }",
        "        Some(std::rc::Rc::new(out))",
        "    } else {",
        "        None",
        "    }",
        "}",
        "",
    ])
    return lines


def _emit_rust_json_record_writer(r_name: str, fields: dict[str, MemeType], records: set[str] | None = None) -> list[str]:
    ident = _rust_ident(r_name)
    lines = [
        f"fn _meme_serialize_json_record_{ident}(rec: &{ident}) -> String {{",
        "    let mut parts: Vec<String> = Vec::new();",
    ]
    for fname, ftype in fields.items():
        k_str = json.dumps(fname) + ":"
        f_ident = _rust_ident(fname)
        val_code = _rust_json_serialize_val(f"rec.{f_ident}", ftype, records=records)
        lines.append(f"    parts.push(format!(\"{{}}{{}}\", {json.dumps(k_str)}, {val_code}));")
    lines.extend([
        "    format!(\"{{{}}}\", parts.join(\",\"))",
        "}",
        "",
        f"fn _meme_serialize_json_records_{ident}(recs: &[{ident}]) -> String {{",
        f"    let parts: Vec<String> = recs.iter().map(_meme_serialize_json_record_{ident}).collect();",
        "    format!(\"[{}]\", parts.join(\",\"))",
        "}",
        "",
    ])
    return lines


def generate_rust(ir: ProgramIR) -> str:
    gen = _RustGen()
    records: list[RecordDefStmt] = []
    funcs: list[FuncDefStmt] = []
    test_blocks: list[TestBlockStmt] = []
    main_stmts: list[IRStatement] = []
    for stmt in [*used_builtin_records(ir), *ir.imported_definitions, *ir.statements]:
        if isinstance(stmt, RecordDefStmt):
            gen.records[stmt.name] = {f.name: f.field_type for f in stmt.fields}
            records.append(stmt)
        elif isinstance(stmt, FuncDefStmt):
            gen.func_returns[stmt.name] = stmt.return_type
            funcs.append(stmt)
        elif isinstance(stmt, ImportStmt):
            continue
        elif isinstance(stmt, TestBlockStmt):
            test_blocks.append(stmt)
        else:
            main_stmts.append(stmt)

    record_blocks: list[str] = []
    for r in records:
        r_name = _rust_ident(r.name)
        record_blocks.append("#[derive(Clone, Debug, PartialEq)]")
        record_blocks.append(f"struct {r_name} {{")
        for f in r.fields:
            if f.field_type.startswith("Optional<") and f.field_type.endswith(">"):
                inner = f.field_type[9:-1]
                if _is_record_name(inner, set(gen.records.keys())):
                    record_blocks.append(f"    {_rust_ident(f.name)}: Option<Box<{_rust_ident(inner)}>>,")
                else:
                    record_blocks.append(f"    {_rust_ident(f.name)}: {_rust_type(f.field_type)},")
            else:
                record_blocks.append(f"    {_rust_ident(f.name)}: {_rust_type(f.field_type)},")
        record_blocks.append("}")
        record_blocks.append(f"impl _MemeFmt for {r_name} {{")
        record_blocks.append("    fn meme_fmt(&self) -> String {")
        if not r.fields:
            record_blocks.append(f'        format!("{{}}()", {_escape_rust_str(r.name)})')
        else:
            f_fmts = ", ".join(
                f'format!("{{}}={{}}", {_escape_rust_str(f.name)}, self.{_rust_ident(f.name)}.meme_fmt())' for f in r.fields
            )
            record_blocks.append(f"        let _parts = vec![{f_fmts}];")
            record_blocks.append(f'        format!("{{}}({{}})", {_escape_rust_str(r.name)}, _parts.join(", "))')
        record_blocks.append("    }")
        record_blocks.append("}")
        record_blocks.append(f"impl _MemeOrd for {r_name} {{")
        record_blocks.append("    fn meme_cmp(&self, other: &Self) -> std::cmp::Ordering {")
        if not r.fields:
            record_blocks.append("        std::cmp::Ordering::Equal")
        else:
            for f in r.fields:
                f_id = _rust_ident(f.name)
                record_blocks.append(f"        match self.{f_id}.meme_cmp(&other.{f_id}) {{")
                record_blocks.append("            std::cmp::Ordering::Equal => {},")
                record_blocks.append("            ord => return ord,")
                record_blocks.append("        }")
            record_blocks.append("        std::cmp::Ordering::Equal")
        record_blocks.append("    }")
        record_blocks.append("}")
        record_blocks.append("")

    fn_blocks: list[str] = []
    for fn in funcs:
        fn_blocks.extend(gen.gen_func(fn))
        fn_blocks.append("")

    main_scope: dict[str, MemeType] = {}
    main_lines: list[str] = []
    if test_blocks:
        main_lines.append("    let _meme_args: Vec<String> = std::env::args().collect();")
        main_lines.append("    if _meme_args.len() > 2 && _meme_args[1] == \"--meme-test\" {")
        main_lines.append("        match _meme_args[2].as_str() {")
        for tb in test_blocks:
            main_lines.append(f"            {_escape_rust_str(tb.name)} => {{")
            tb_scope = dict(main_scope)
            for s in tb.body:
                main_lines.extend(gen.gen_stmt(s, tb_scope, indent=4))
            main_lines.append("                return;")
            main_lines.append("            }")
        main_lines.append("            unknown => {")
        main_lines.append("                eprintln!(\"Unknown test block: {}\", unknown);")
        main_lines.append("                std::process::exit(1);")
        main_lines.append("            }")
        main_lines.append("        }")
        main_lines.append("    }")
    for stmt in main_stmts:
        main_lines.extend(gen.gen_stmt(stmt, main_scope, indent=1))

    preamble: list[str] = [
        "#![allow(dead_code, non_snake_case, unused_mut, unused_parens, unused_variables)]",
        "",
        "type _MemeMap<K, V> = std::collections::HashMap<K, V>;",
        "",
        "trait _MemeFmt {",
        "    fn meme_fmt(&self) -> String;",
        "}",
        "#[derive(Clone, Debug, PartialEq, Eq)]",
        "struct _MemeBytes(std::rc::Rc<Vec<u8>>);",
        "impl _MemeFmt for _MemeBytes { fn meme_fmt(&self) -> String { format!(\"Bytes({})\", self.0.len()) } }",
        "impl _MemeOrd for _MemeBytes { fn meme_cmp(&self, other: &Self) -> std::cmp::Ordering { self.0.cmp(&other.0) } }",
        "#[derive(Clone, Debug, PartialEq)]",
        "struct _MemeFloatBuffer(std::rc::Rc<Vec<f64>>);",
        "impl _MemeFmt for _MemeFloatBuffer { fn meme_fmt(&self) -> String { format!(\"FloatBuffer({})\", self.0.len()) } }",
        "impl _MemeOrd for _MemeFloatBuffer { fn meme_cmp(&self, other: &Self) -> std::cmp::Ordering { for (a, b) in self.0.iter().zip(other.0.iter()) { let c = a.total_cmp(b); if c != std::cmp::Ordering::Equal { return c; } } self.0.len().cmp(&other.0.len()) } }",
        "impl _MemeFmt for i64 { fn meme_fmt(&self) -> String { format!(\"{}\", self) } }",
        "impl _MemeFmt for f64 {",
        "    fn meme_fmt(&self) -> String {",
        "        if self.is_finite() && self.trunc() == *self && *self >= -9007199254740992.0 && *self <= 9007199254740992.0 {",
        "            format!(\"{}\", *self as i64)",
        "        } else {",
        "            format!(\"{}\", self)",
        "        }",
        "    }",
        "}",
        "impl _MemeFmt for bool { fn meme_fmt(&self) -> String { format!(\"{}\", self) } }",
        "impl _MemeFmt for String { fn meme_fmt(&self) -> String { self.clone() } }",
        "impl<T: _MemeFmt> _MemeFmt for Vec<T> {",
        "    fn meme_fmt(&self) -> String {",
        "        let parts: Vec<String> = self.iter().map(|x| x.meme_fmt()).collect();",
        "        format!(\"[{}]\", parts.join(\", \"))",
        "    }",
        "}",
        "impl<K: _MemeFmt + std::cmp::Eq + std::hash::Hash, V: _MemeFmt> _MemeFmt for std::collections::HashMap<K, V> {",
        "    fn meme_fmt(&self) -> String {",
        "        let mut items: Vec<(String, String)> = self.iter().map(|(k, v)| (k.meme_fmt(), v.meme_fmt())).collect();",
        "        items.sort();",
        "        let parts: Vec<String> = items.into_iter().map(|(k, v)| format!(\"{}: {}\", k, v)).collect();",
        "        format!(\"{{{}}}\", parts.join(\", \"))",
        "    }",
        "}",
        "impl<T: _MemeFmt> _MemeFmt for Option<T> {",
        "    fn meme_fmt(&self) -> String {",
        "        match self {",
        "            Some(v) => v.meme_fmt(),",
        "            None => \"None\".to_string(),",
        "        }",
        "    }",
        "}",
        "impl<T: _MemeFmt> _MemeFmt for Box<T> {",
        "    fn meme_fmt(&self) -> String {",
        "        (**self).meme_fmt()",
        "    }",
        "}",
        "impl<T: _MemeFmt> _MemeFmt for std::rc::Rc<T> {",
        "    fn meme_fmt(&self) -> String {",
        "        (**self).meme_fmt()",
        "    }",
        "}",
        "fn _meme_fmt_slice<T: _MemeFmt>(items: &[T]) -> String {",
        "    let parts: Vec<String> = items.iter().map(|x| x.meme_fmt()).collect();",
        "    format!(\"[{}]\", parts.join(\", \"))",
        "}",
        "trait _MemeOrd {",
        "    fn meme_cmp(&self, other: &Self) -> std::cmp::Ordering;",
        "}",
        "impl _MemeOrd for i64 {",
        "    fn meme_cmp(&self, other: &Self) -> std::cmp::Ordering { self.cmp(other) }",
        "}",
        "impl _MemeOrd for f64 {",
        "    fn meme_cmp(&self, other: &Self) -> std::cmp::Ordering { self.total_cmp(other) }",
        "}",
        "impl _MemeOrd for bool {",
        "    fn meme_cmp(&self, other: &Self) -> std::cmp::Ordering { self.cmp(other) }",
        "}",
        "impl _MemeOrd for String {",
        "    fn meme_cmp(&self, other: &Self) -> std::cmp::Ordering { self.cmp(other) }",
        "}",
        "impl<T: _MemeOrd> _MemeOrd for Option<T> {",
        "    fn meme_cmp(&self, other: &Self) -> std::cmp::Ordering {",
        "        match (self, other) {",
        "            (None, None) => std::cmp::Ordering::Equal,",
        "            (None, Some(_)) => std::cmp::Ordering::Less,",
        "            (Some(_), None) => std::cmp::Ordering::Greater,",
        "            (Some(a), Some(b)) => a.meme_cmp(b),",
        "        }",
        "    }",
        "}",
        "impl<T: _MemeOrd> _MemeOrd for Box<T> {",
        "    fn meme_cmp(&self, other: &Self) -> std::cmp::Ordering {",
        "        (**self).meme_cmp(&**other)",
        "    }",
        "}",
        "impl<T: _MemeOrd> _MemeOrd for std::rc::Rc<T> {",
        "    fn meme_cmp(&self, other: &Self) -> std::cmp::Ordering {",
        "        (**self).meme_cmp(&**other)",
        "    }",
        "}",
        "impl<T: _MemeOrd> _MemeOrd for Vec<T> {",
        "    fn meme_cmp(&self, other: &Self) -> std::cmp::Ordering {",
        "        for (a, b) in self.iter().zip(other.iter()) {",
        "            let ord = a.meme_cmp(b);",
        "            if ord != std::cmp::Ordering::Equal { return ord; }",
        "        }",
        "        self.len().cmp(&other.len())",
        "    }",
        "}",
        "#[derive(Clone, Debug, PartialEq)]",
        "struct _MemeSet<T> {",
        "    data: Vec<T>,",
        "}",
        "impl<T: _MemeOrd + Clone> _MemeSet<T> {",
        "    fn new() -> Self { Self { data: Vec::new() } }",
        "    fn from_vec(items: Vec<T>) -> Self {",
        "        let mut s = Self::new();",
        "        for item in items { s.insert(item); }",
        "        s",
        "    }",
        "    fn insert(&mut self, val: T) {",
        "        match self.data.binary_search_by(|x| x.meme_cmp(&val)) {",
        "            Ok(_) => {},",
        "            Err(idx) => self.data.insert(idx, val),",
        "        }",
        "    }",
        "    fn remove(&mut self, val: &T) {",
        "        if let Ok(idx) = self.data.binary_search_by(|x| x.meme_cmp(val)) {",
        "            self.data.remove(idx);",
        "        }",
        "    }",
        "    fn contains(&self, val: &T) -> bool {",
        "        self.data.binary_search_by(|x| x.meme_cmp(val)).is_ok()",
        "    }",
        "    fn len(&self) -> i64 { self.data.len() as i64 }",
        "}",
        "impl<T: _MemeFmt> _MemeFmt for _MemeSet<T> {",
        "    fn meme_fmt(&self) -> String {",
        "        let parts: Vec<String> = self.data.iter().map(|x| x.meme_fmt()).collect();",
        "        format!(\"{{{}}}\", parts.join(\", \"))",
        "    }",
        "}",
        "impl<T: _MemeOrd> _MemeOrd for _MemeSet<T> {",
        "    fn meme_cmp(&self, other: &Self) -> std::cmp::Ordering {",
        "        for (a, b) in self.data.iter().zip(other.data.iter()) {",
        "            let ord = a.meme_cmp(b);",
        "            if ord != std::cmp::Ordering::Equal { return ord; }",
        "        }",
        "        self.data.len().cmp(&other.data.len())",
        "    }",
        "}",
        "impl<K: _MemeOrd + Clone + std::cmp::Eq + std::hash::Hash, V: _MemeOrd> _MemeOrd for std::collections::HashMap<K, V> {",
        "    fn meme_cmp(&self, other: &Self) -> std::cmp::Ordering {",
        "        let mut keys_a: Vec<&K> = self.keys().collect();",
        "        keys_a.sort_by(|a, b| a.meme_cmp(b));",
        "        let mut keys_b: Vec<&K> = other.keys().collect();",
        "        keys_b.sort_by(|a, b| a.meme_cmp(b));",
        "        for (ka, kb) in keys_a.iter().zip(keys_b.iter()) {",
        "            let k_ord = ka.meme_cmp(kb);",
        "            if k_ord != std::cmp::Ordering::Equal { return k_ord; }",
        "            let va = &self[*ka];",
        "            let vb = &other[*kb];",
        "            let v_ord = va.meme_cmp(vb);",
        "            if v_ord != std::cmp::Ordering::Equal { return v_ord; }",
        "        }",
        "        self.len().cmp(&other.len())",
        "    }",
        "}",
        "",
    ]

    if gen.uses_random:
        preamble.extend(
            [
                "static _MEME_RNG_STATE: std::sync::atomic::AtomicU64 = std::sync::atomic::AtomicU64::new(88172645463325252u64);",
                "",
                "fn _meme_seed_random(seed: i64) {",
                "    _MEME_RNG_STATE.store(seed as u64, std::sync::atomic::Ordering::Relaxed);",
                "}",
                "",
                "fn _meme_next_u64() -> u64 {",
                "    let s = _MEME_RNG_STATE.load(std::sync::atomic::Ordering::Relaxed).wrapping_add(0x9E3779B97F4A7C15u64);",
                "    _MEME_RNG_STATE.store(s, std::sync::atomic::Ordering::Relaxed);",
                "    let mut z = s;",
                "    z = (z ^ (z >> 30)).wrapping_mul(0xBF58476D1CE4E5B9u64);",
                "    z = (z ^ (z >> 27)).wrapping_mul(0x94D049BB133111EBu64);",
                "    z ^ (z >> 31)",
                "}",
                "",
                "fn _meme_rand_float() -> f64 {",
                "    ((_meme_next_u64() >> 11) as f64) * (1.0f64 / 9007199254740992.0f64)",
                "}",
                "",
                "fn _meme_nextafter(from: f64, to: f64) -> f64 {",
                "    if from.is_nan() || to.is_nan() { return f64::NAN; }",
                "    if from == to { return to; }",
                "    if from == 0.0 {",
                "        return if to > 0.0 { f64::from_bits(1) } else { f64::from_bits((1u64 << 63) | 1) };",
                "    }",
                "    let bits = from.to_bits();",
                "    if (to > from) == (from > 0.0) { f64::from_bits(bits + 1) } else { f64::from_bits(bits - 1) }",
                "}",
                "",
                "fn _meme_rand_float_range(lo: f64, hi: f64) -> f64 {",
                "    if !lo.is_finite() || !hi.is_finite() || lo > hi || !(hi - lo).is_finite() {",
                "        eprintln!(\"Error: random float range invalid\");",
                "        std::process::exit(1);",
                "    }",
                "    let r = _meme_rand_float();",
                "    if lo == hi { return lo; }",
                "    let mut v = lo + r * (hi - lo);",
                "    if v >= hi { v = _meme_nextafter(hi, lo); }",
                "    v",
                "}",
                "",
                "fn _meme_rand_int(lo: i64, hi: i64) -> i64 {",
                "    if hi < lo {",
                "        eprintln!(\"Error: random integer range invalid\");",
                "        std::process::exit(1);",
                "    }",
                "    if hi == lo { return lo; }",
                "    let diff = (hi as u64).wrapping_sub(lo as u64);",
                "    if diff == u64::MAX { return _meme_next_u64() as i64; }",
                "    let range = diff + 1;",
                "    let threshold = range.wrapping_neg() % range;",
                "    loop {",
                "        let r = _meme_next_u64();",
                "        if r >= threshold {",
                "            return (lo as u64).wrapping_add(r % range) as i64;",
                "        }",
                "    }",
                "}",
                "",
                "fn _meme_rand_list(count: i64, lo: i64, hi: i64) -> std::rc::Rc<Vec<i64>> {",
                "    let n = if count < 0 { 0 } else { count as usize };",
                "    std::rc::Rc::new((0..n).map(|_| _meme_rand_int(lo, hi)).collect())",
                "}",
                "",
            ]
        )

    if gen.uses_csprng:
        preamble.extend(
            [
                "fn _meme_os_random_bytes(buf: &mut [u8]) {",
                "    use std::io::Read;",
                "    let mut f = match std::fs::File::open(\"/dev/urandom\") {",
                "        Ok(f) => f,",
                "        Err(_) => {",
                "            eprintln!(\"Error: failed to read OS random bytes\");",
                "            std::process::exit(1);",
                "        }",
                "    };",
                "    if f.read_exact(buf).is_err() {",
                "        eprintln!(\"Error: failed to read OS random bytes\");",
                "        std::process::exit(1);",
                "    }",
                "}",
                "",
                "fn _meme_secure_random_hex(n_bytes: i64) -> String {",
                "    if n_bytes < 0 || n_bytes > 1048576 {",
                "        eprintln!(\"Error: secure random byte count out of range (0..1048576)\");",
                "        std::process::exit(1);",
                "    }",
                "    if n_bytes == 0 { return String::new(); }",
                "    let mut buf = vec![0u8; n_bytes as usize];",
                "    _meme_os_random_bytes(&mut buf);",
                "    const HEX: &[u8; 16] = b\"0123456789abcdef\";",
                "    let mut out = String::with_capacity(buf.len() * 2);",
                "    for b in buf {",
                "        out.push(HEX[(b >> 4) as usize] as char);",
                "        out.push(HEX[(b & 0x0f) as usize] as char);",
                "    }",
                "    out",
                "}",
                "",
                "fn _meme_secure_random_int(lo: i64, hi: i64) -> i64 {",
                "    if hi < lo {",
                "        eprintln!(\"Error: secure random range invalid\");",
                "        std::process::exit(1);",
                "    }",
                "    if hi == lo { return lo; }",
                "    let diff = (hi as u64).wrapping_sub(lo as u64);",
                "    let mut raw = [0u8; 8];",
                "    if diff == u64::MAX {",
                "        _meme_os_random_bytes(&mut raw);",
                "        return u64::from_le_bytes(raw) as i64;",
                "    }",
                "    let range = diff + 1;",
                "    let threshold = range.wrapping_neg() % range;",
                "    loop {",
                "        _meme_os_random_bytes(&mut raw);",
                "        let r = u64::from_le_bytes(raw);",
                "        if r >= threshold {",
                "            return (lo as u64).wrapping_add(r % range) as i64;",
                "        }",
                "    }",
                "}",
                "",
                "fn _meme_random_uuid() -> String {",
                "    let mut b = [0u8; 16];",
                "    _meme_os_random_bytes(&mut b);",
                "    b[6] = (b[6] & 0x0f) | 0x40;",
                "    b[8] = (b[8] & 0x3f) | 0x80;",
                "    format!(",
                "        \"{:02x}{:02x}{:02x}{:02x}-{:02x}{:02x}-{:02x}{:02x}-{:02x}{:02x}-{:02x}{:02x}{:02x}{:02x}{:02x}{:02x}\",",
                "        b[0], b[1], b[2], b[3], b[4], b[5], b[6], b[7],",
                "        b[8], b[9], b[10], b[11], b[12], b[13], b[14], b[15]",
                "    )",
                "}",
                "",
            ]
        )

    if gen.uses_argv:
        preamble.extend(
            [
                "fn _meme_arg_at(idx: i64) -> String {",
                "    if idx < 0 {",
                "        println!(\"Error: argument index {} out of range\", idx);",
                "        std::process::exit(1);",
                "    }",
                "    match std::env::args().nth(idx as usize) {",
                "        Some(s) => s,",
                "        None => {",
                "            println!(\"Error: argument index {} out of range\", idx);",
                "            std::process::exit(1);",
                "        }",
                "    }",
                "}",
                "",
            ]
        )

    if gen.uses_list_remove:
        preamble.extend(
            [
                "fn _meme_list_remove<T>(vec: &mut Vec<T>, idx: i64) {",
                "    if idx < 0 || (idx as usize) >= vec.len() {",
                "        println!(\"Error: list index out of range\");",
                "        std::process::exit(1);",
                "    }",
                "    vec.remove(idx as usize);",
                "}",
                "fn _meme_list_remove_last<T>(vec: &mut Vec<T>) {",
                "    if vec.is_empty() {",
                "        println!(\"Error: list index out of range\");",
                "        std::process::exit(1);",
                "    }",
                "    vec.pop();",
                "}",
                "",
            ]
        )

    if gen.uses_str_split:
        preamble.extend(
            [
                "fn _meme_str_split(s: &str, sep: &str) -> std::rc::Rc<Vec<String>> {",
                "    if sep.is_empty() {",
                "        println!(\"Error: empty separator in split\");",
                "        std::process::exit(1);",
                "    }",
                "    std::rc::Rc::new(s.split(sep).map(|p| p.to_string()).collect())",
                "}",
                "",
            ]
        )

    if gen.uses_char_at:
        preamble.extend(
            [
                "fn _meme_char_at(s: &str, idx: i64) -> String {",
                "    if idx >= 0 {",
                "        if let Some(ch) = s.chars().nth(idx as usize) {",
                "            return ch.to_string();",
                "        }",
                "    }",
                "    println!(\"Error: string index {} out of range\", idx);",
                "    std::process::exit(1);",
                "}",
                "",
            ]
        )

    if gen.uses_number_of:
        preamble.extend(
            [
                "fn _meme_number_of(s: &str) -> i64 {",
                "    if s.is_empty() {",
                "        println!(\"Error: empty string in number of\");",
                "        std::process::exit(1);",
                "    }",
                "    s.chars().next().unwrap() as u32 as i64",
                "}",
                "",
            ]
        )

    if gen.uses_character_of:
        preamble.extend(
            [
                "fn _meme_character_of(cp: i64) -> String {",
                "    if cp < 0 || cp > 0x10FFFF || (0xD800..=0xDFFF).contains(&cp) {",
                "        println!(\"Error: invalid codepoint {}\", cp);",
                "        std::process::exit(1);",
                "    }",
                "    match char::from_u32(cp as u32) {",
                "        Some(c) => c.to_string(),",
                "        None => {",
                "            println!(\"Error: invalid codepoint {}\", cp);",
                "            std::process::exit(1);",
                "        }",
                "    }",
                "}",
                "",
            ]
        )

    if gen.uses_sha256:
        preamble.extend(
            [
                "struct _MemeSha256Ctx {",
                "    h: [u32; 8],",
                "    k: [u32; 64],",
                "    buf: [u8; 64],",
                "    buf_len: usize,",
                "    bit_len: u64,",
                "}",
                "impl _MemeSha256Ctx {",
                "    fn new() -> Self {",
                "        let mut primes = Vec::new();",
                "        let mut cand = 2u64;",
                "        while primes.len() < 64 {",
                "            let mut is_p = true;",
                "            for &p in &primes {",
                "                if cand % p == 0 { is_p = false; break; }",
                "                if p * p > cand { break; }",
                "            }",
                "            if is_p { primes.push(cand); }",
                "            cand += 1;",
                "        }",
                "        let mut h = [0u32; 8];",
                "        for i in 0..8 {",
                "            let f = (primes[i] as f64).sqrt();",
                "            h[i] = ((f - f.floor()) * 4294967296.0) as u32;",
                "        }",
                "        let mut k = [0u32; 64];",
                "        for i in 0..64 {",
                "            let f = (primes[i] as f64).cbrt();",
                "            k[i] = ((f - f.floor()) * 4294967296.0) as u32;",
                "        }",
                "        Self { h, k, buf: [0u8; 64], buf_len: 0, bit_len: 0 }",
                "    }",
                "    fn compress(&mut self, block: &[u8]) {",
                "        let mut w = [0u32; 64];",
                "        for i in 0..16 {",
                "            w[i] = u32::from_be_bytes([block[4*i], block[4*i+1], block[4*i+2], block[4*i+3]]);",
                "        }",
                "        for i in 16..64 {",
                "            let s0 = w[i - 15].rotate_right(7) ^ w[i - 15].rotate_right(18) ^ (w[i - 15] >> 3);",
                "            let s1 = w[i - 2].rotate_right(17) ^ w[i - 2].rotate_right(19) ^ (w[i - 2] >> 10);",
                "            w[i] = w[i - 16].wrapping_add(s0).wrapping_add(w[i - 7]).wrapping_add(s1);",
                "        }",
                "        let mut a = self.h[0]; let mut b = self.h[1]; let mut c = self.h[2]; let mut d = self.h[3];",
                "        let mut e = self.h[4]; let mut f = self.h[5]; let mut g = self.h[6]; let mut hh = self.h[7];",
                "        for i in 0..64 {",
                "            let s1 = e.rotate_right(6) ^ e.rotate_right(11) ^ e.rotate_right(25);",
                "            let ch = (e & f) ^ ((!e) & g);",
                "            let t1 = hh.wrapping_add(s1).wrapping_add(ch).wrapping_add(self.k[i]).wrapping_add(w[i]);",
                "            let s0 = a.rotate_right(2) ^ a.rotate_right(13) ^ a.rotate_right(22);",
                "            let maj = (a & b) ^ (a & c) ^ (b & c);",
                "            let t2 = s0.wrapping_add(maj);",
                "            hh = g; g = f; f = e; e = d.wrapping_add(t1);",
                "            d = c; c = b; b = a; a = t1.wrapping_add(t2);",
                "        }",
                "        self.h[0] = self.h[0].wrapping_add(a); self.h[1] = self.h[1].wrapping_add(b);",
                "        self.h[2] = self.h[2].wrapping_add(c); self.h[3] = self.h[3].wrapping_add(d);",
                "        self.h[4] = self.h[4].wrapping_add(e); self.h[5] = self.h[5].wrapping_add(f);",
                "        self.h[6] = self.h[6].wrapping_add(g); self.h[7] = self.h[7].wrapping_add(hh);",
                "    }",
                "    fn update(&mut self, data: &[u8]) {",
                "        self.bit_len = self.bit_len.wrapping_add((data.len() as u64).wrapping_mul(8));",
                "        let mut pos = 0usize;",
                "        while pos < data.len() {",
                "            let take = std::cmp::min(64 - self.buf_len, data.len() - pos);",
                "            self.buf[self.buf_len..self.buf_len + take].copy_from_slice(&data[pos..pos + take]);",
                "            self.buf_len += take;",
                "            pos += take;",
                "            if self.buf_len == 64 {",
                "                let block = self.buf;",
                "                self.compress(&block);",
                "                self.buf_len = 0;",
                "            }",
                "        }",
                "    }",
                "    fn finalize(mut self) -> String {",
                "        let bl = self.bit_len;",
                "        self.buf[self.buf_len] = 0x80;",
                "        self.buf_len += 1;",
                "        if self.buf_len > 56 {",
                "            for i in self.buf_len..64 { self.buf[i] = 0; }",
                "            let block = self.buf;",
                "            self.compress(&block);",
                "            self.buf_len = 0;",
                "        }",
                "        for i in self.buf_len..56 { self.buf[i] = 0; }",
                "        self.buf[56..64].copy_from_slice(&bl.to_be_bytes());",
                "        let block = self.buf;",
                "        self.compress(&block);",
                "        let mut res = String::with_capacity(64);",
                "        for val in self.h {",
                "            use std::fmt::Write;",
                "            write!(&mut res, \"{:08x}\", val).unwrap();",
                "        }",
                "        res",
                "    }",
                "}",
                "fn _meme_sha256(s: &str) -> String {",
                "    let mut ctx = _MemeSha256Ctx::new();",
                "    ctx.update(s.as_bytes());",
                "    ctx.finalize()",
                "}",
                "",
            ]
        )

    if gen.uses_sha256 and gen.uses_bytes:
        preamble.extend(
            [
                "fn _meme_sha256_bytes(b: &_MemeBytes) -> String {",
                "    let mut ctx = _MemeSha256Ctx::new();",
                "    ctx.update(&b.0);",
                "    ctx.finalize()",
                "}",
                "",
            ]
        )

    if gen.uses_fbuf:
        preamble.extend(
            [
                "fn _meme_fbuf_of_size(n: i64) -> _MemeFloatBuffer {",
                "    if n < 0 || n > 33554432 {",
                "        eprintln!(\"Error: float buffer size out of range (0..33554432)\");",
                "        std::process::exit(1);",
                "    }",
                "    _MemeFloatBuffer(std::rc::Rc::new(vec![0.0_f64; n as usize]))",
                "}",
                "fn _meme_fbuf_from_list(xs: &std::rc::Rc<Vec<f64>>) -> _MemeFloatBuffer {",
                "    _MemeFloatBuffer(std::rc::Rc::new(xs.as_ref().clone()))",
                "}",
                "fn _meme_fbuf_get(fb: &_MemeFloatBuffer, idx: i64) -> f64 {",
                "    if idx < 0 || (idx as usize) >= fb.0.len() {",
                "        eprintln!(\"Error: float buffer index out of range\");",
                "        std::process::exit(1);",
                "    }",
                "    fb.0[idx as usize]",
                "}",
                "fn _meme_fbuf_set(fb: &mut _MemeFloatBuffer, idx: i64, val: f64) {",
                "    if idx < 0 || (idx as usize) >= fb.0.len() {",
                "        eprintln!(\"Error: float buffer index out of range\");",
                "        std::process::exit(1);",
                "    }",
                "    std::rc::Rc::make_mut(&mut fb.0)[idx as usize] = val;",
                "}",
                "fn _meme_fbuf_slice(fb: &_MemeFloatBuffer, start: i64, end: i64) -> _MemeFloatBuffer {",
                "    let n = fb.0.len() as i64;",
                "    let s = start.clamp(0, n) as usize;",
                "    let e = end.clamp(0, n) as usize;",
                "    if e <= s { return _MemeFloatBuffer(std::rc::Rc::new(Vec::new())); }",
                "    _MemeFloatBuffer(std::rc::Rc::new(fb.0[s..e].to_vec()))",
                "}",
                "fn _meme_fbuf_fill(fb: &mut _MemeFloatBuffer, val: f64) {",
                "    for x in std::rc::Rc::make_mut(&mut fb.0).iter_mut() { *x = val; }",
                "}",
                "fn _meme_fbuf_dot(a: &_MemeFloatBuffer, b: &_MemeFloatBuffer) -> f64 {",
                "    if a.0.len() != b.0.len() {",
                "        eprintln!(\"Error: float buffer length mismatch\");",
                "        std::process::exit(1);",
                "    }",
                "    let mut acc = 0.0_f64;",
                "    for i in 0..a.0.len() { acc += a.0[i] * b.0[i]; }",
                "    acc",
                "}",
                "fn _meme_fbuf_sum(fb: &_MemeFloatBuffer) -> f64 {",
                "    let mut acc = 0.0_f64;",
                "    for &v in fb.0.iter() { acc += v; }",
                "    acc",
                "}",
                "",
            ]
        )
    if gen.uses_fbuf_bytes:
        preamble.extend(
            [
                "fn _meme_bytes_from_fbuf(fb: &_MemeFloatBuffer) -> _MemeBytes {",
                "    let mut out = Vec::with_capacity(fb.0.len() * 8);",
                "    for &v in fb.0.iter() { out.extend_from_slice(&v.to_le_bytes()); }",
                "    _MemeBytes(std::rc::Rc::new(out))",
                "}",
                "fn _meme_fbuf_from_bytes(b: &_MemeBytes) -> Option<_MemeFloatBuffer> {",
                "    if b.0.len() % 8 != 0 { return None; }",
                "    let mut out = Vec::with_capacity(b.0.len() / 8);",
                "    for chunk in b.0.chunks_exact(8) {",
                "        let mut arr = [0u8; 8];",
                "        arr.copy_from_slice(chunk);",
                "        out.push(f64::from_le_bytes(arr));",
                "    }",
                "    Some(_MemeFloatBuffer(std::rc::Rc::new(out)))",
                "}",
                "",
            ]
        )

    if gen.uses_bytes:
        preamble.extend(
            [
                "fn _meme_bytes_of_size(n: i64) -> _MemeBytes {",
                "    if n < 0 || n > 268435456 {",
                "        eprintln!(\"Error: bytes size out of range (0..268435456)\");",
                "        std::process::exit(1);",
                "    }",
                "    _MemeBytes(std::rc::Rc::new(vec![0u8; n as usize]))",
                "}",
                "fn _meme_bytes_from_list(xs: &std::rc::Rc<Vec<i64>>) -> _MemeBytes {",
                "    let mut out = Vec::with_capacity(xs.len());",
                "    for &v in xs.iter() {",
                "        if v < 0 || v > 255 {",
                "            eprintln!(\"Error: byte value out of range (0..255)\");",
                "            std::process::exit(1);",
                "        }",
                "        out.push(v as u8);",
                "    }",
                "    _MemeBytes(std::rc::Rc::new(out))",
                "}",
                "fn _meme_bytes_get(b: &_MemeBytes, idx: i64) -> i64 {",
                "    if idx < 0 || (idx as usize) >= b.0.len() {",
                "        eprintln!(\"Error: bytes index out of range\");",
                "        std::process::exit(1);",
                "    }",
                "    b.0[idx as usize] as i64",
                "}",
                "fn _meme_bytes_set(b: &mut _MemeBytes, idx: i64, val: i64) {",
                "    if idx < 0 || (idx as usize) >= b.0.len() {",
                "        eprintln!(\"Error: bytes index out of range\");",
                "        std::process::exit(1);",
                "    }",
                "    if val < 0 || val > 255 {",
                "        eprintln!(\"Error: byte value out of range (0..255)\");",
                "        std::process::exit(1);",
                "    }",
                "    std::rc::Rc::make_mut(&mut b.0)[idx as usize] = val as u8;",
                "}",
                "fn _meme_bytes_slice(b: &_MemeBytes, start: i64, end: i64) -> _MemeBytes {",
                "    let n = b.0.len() as i64;",
                "    let s = start.clamp(0, n) as usize;",
                "    let e = end.clamp(0, n) as usize;",
                "    if e <= s { return _MemeBytes(std::rc::Rc::new(Vec::new())); }",
                "    _MemeBytes(std::rc::Rc::new(b.0[s..e].to_vec()))",
                "}",
                "fn _meme_bytes_to_hex(b: &_MemeBytes) -> String {",
                "    const HEX: &[u8; 16] = b\"0123456789abcdef\";",
                "    let mut out = String::with_capacity(b.0.len() * 2);",
                "    for &byte in b.0.iter() {",
                "        out.push(HEX[(byte >> 4) as usize] as char);",
                "        out.push(HEX[(byte & 0x0F) as usize] as char);",
                "    }",
                "    out",
                "}",
                "fn _meme_string_from_bytes(b: &_MemeBytes) -> Option<String> {",
                "    if b.0.contains(&0u8) { return None; }",
                "    std::str::from_utf8(&b.0).ok().map(|s| s.to_string())",
                "}",
                "",
            ]
        )

    if gen.uses_base64:
        preamble.extend(
            [
                "fn _meme_base64_encode(b: &_MemeBytes) -> String {",
                "    const T: &[u8; 64] = b\"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/\";",
                "    let d = &b.0;",
                "    let mut out = String::with_capacity((d.len() + 2) / 3 * 4);",
                "    let mut i = 0usize;",
                "    while i < d.len() {",
                "        let a = d[i] as u32;",
                "        let b1 = if i + 1 < d.len() { d[i + 1] as u32 } else { 0 };",
                "        let c1 = if i + 2 < d.len() { d[i + 2] as u32 } else { 0 };",
                "        let tri = (a << 16) | (b1 << 8) | c1;",
                "        out.push(T[((tri >> 18) & 63) as usize] as char);",
                "        out.push(T[((tri >> 12) & 63) as usize] as char);",
                "        out.push(if i + 1 < d.len() { T[((tri >> 6) & 63) as usize] as char } else { '=' });",
                "        out.push(if i + 2 < d.len() { T[(tri & 63) as usize] as char } else { '=' });",
                "        i += 3;",
                "    }",
                "    out",
                "}",
                "fn _meme_b64_val(c: u8) -> i32 {",
                "    match c {",
                "        b'A'..=b'Z' => (c - b'A') as i32,",
                "        b'a'..=b'z' => (c - b'a') as i32 + 26,",
                "        b'0'..=b'9' => (c - b'0') as i32 + 52,",
                "        b'+' => 62,",
                "        b'/' => 63,",
                "        _ => -1,",
                "    }",
                "}",
                "fn _meme_base64_decode(s: &str) -> Option<_MemeBytes> {",
                "    let raw = s.as_bytes();",
                "    if raw.is_empty() { return Some(_MemeBytes(std::rc::Rc::new(Vec::new()))); }",
                "    if raw.len() % 4 != 0 { return None; }",
                "    let mut out = Vec::with_capacity(raw.len() / 4 * 3);",
                "    let mut i = 0usize;",
                "    while i < raw.len() {",
                "        let c0 = raw[i]; let c1 = raw[i + 1]; let c2 = raw[i + 2]; let c3 = raw[i + 3];",
                "        let v0 = _meme_b64_val(c0); let v1 = _meme_b64_val(c1);",
                "        if v0 < 0 || v1 < 0 { return None; }",
                "        if c2 == b'=' {",
                "            if c3 != b'=' || i + 4 != raw.len() { return None; }",
                "            if (v1 & 0x0F) != 0 { return None; }",
                "            out.push(((v0 << 2) | (v1 >> 4)) as u8);",
                "        } else if c3 == b'=' {",
                "            if i + 4 != raw.len() { return None; }",
                "            let v2 = _meme_b64_val(c2);",
                "            if v2 < 0 || (v2 & 0x03) != 0 { return None; }",
                "            out.push(((v0 << 2) | (v1 >> 4)) as u8);",
                "            out.push((((v1 & 0x0F) << 4) | (v2 >> 2)) as u8);",
                "        } else {",
                "            let v2 = _meme_b64_val(c2); let v3 = _meme_b64_val(c3);",
                "            if v2 < 0 || v3 < 0 { return None; }",
                "            out.push(((v0 << 2) | (v1 >> 4)) as u8);",
                "            out.push((((v1 & 0x0F) << 4) | (v2 >> 2)) as u8);",
                "            out.push((((v2 & 0x03) << 6) | v3) as u8);",
                "        }",
                "        i += 4;",
                "    }",
                "    Some(_MemeBytes(std::rc::Rc::new(out)))",
                "}",
                "",
            ]
        )

    if gen.uses_parse_int:
        preamble.extend(
            [
                "fn _meme_parse_int(s: &str) -> i64 {",
                "    let ts = s.trim();",
                "    match ts.parse::<i64>() {",
                "        Ok(v) => v,",
                "        Err(_) => {",
                "            println!(\"Error parsing integer: {}\", s);",
                "            std::process::exit(1);",
                "        }",
                "    }",
                "}",
                "",
            ]
        )

    if gen.uses_parse_int_or_else:
        preamble.extend(
            [
                "fn _meme_parse_int_or_else<F: FnOnce() -> i64>(s: &str, default_fn: F) -> i64 {",
                "    let ts = s.trim();",
                "    match ts.parse::<i64>() {",
                "        Ok(v) => v,",
                "        Err(_) => default_fn(),",
                "    }",
                "}",
                "",
            ]
        )

    if gen.uses_is_digit:
        preamble.extend(
            [
                "fn _meme_is_digit(s: &str) -> bool {",
                "    s.len() == 1 && s.as_bytes()[0] >= b'0' && s.as_bytes()[0] <= b'9'",
                "}",
                "",
            ]
        )

    if gen.uses_is_letter:
        preamble.extend(
            [
                "fn _meme_is_letter(s: &str) -> bool {",
                "    s.len() == 1 && ((s.as_bytes()[0] >= b'A' && s.as_bytes()[0] <= b'Z') || (s.as_bytes()[0] >= b'a' && s.as_bytes()[0] <= b'z'))",
                "}",
                "",
            ]
        )

    if gen.uses_is_upper:
        preamble.extend(
            [
                "fn _meme_is_upper(s: &str) -> bool {",
                "    s.len() == 1 && s.as_bytes()[0] >= b'A' && s.as_bytes()[0] <= b'Z'",
                "}",
                "",
            ]
        )

    if gen.uses_is_lower:
        preamble.extend(
            [
                "fn _meme_is_lower(s: &str) -> bool {",
                "    s.len() == 1 && s.as_bytes()[0] >= b'a' && s.as_bytes()[0] <= b'z'",
                "}",
                "",
            ]
        )

    if gen.uses_format_float:
        preamble.extend(
            [
                "fn _meme_format_float(v: f64, n: i64) -> String {",
                "    let mut neg = v < 0.0;",
                "    let mag = v.abs();",
                "    if n == 0 {",
                "        let r = (mag + 0.5).floor();",
                "        if r == 0.0 { neg = false; }",
                "        return if neg { format!(\"-{:.0}\", r) } else { format!(\"{:.0}\", r) };",
                "    }",
                "    let factor = 10.0_f64.powi(n as i32);",
                "    let rounded_total = (mag * factor + 0.5).floor();",
                "    let int_part = (rounded_total / factor).floor();",
                "    let frac_part = (rounded_total - int_part * factor + 0.5) as u64;",
                "    if int_part == 0.0 && frac_part == 0 { neg = false; }",
                "    let s = format!(\"{:.0}.{:0>width$}\", int_part, frac_part, width = n as usize);",
                "    if neg { format!(\"-{}\", s) } else { s }",
                "}",
                "",
            ]
        )

    if gen.uses_read_line_opt or gen.uses_input:
        preamble.extend(
            [
                "fn _meme_read_line_opt(prompt: &str) -> Option<String> {",
                "    use std::io::Write;",
                "    let quiet = std::env::var(\"MEME_QUIET_PROMPTS\")",
                "        .map(|v| matches!(v.trim().to_ascii_lowercase().as_str(), \"1\" | \"true\" | \"yes\"))",
                "        .unwrap_or(false);",
                "    if !prompt.is_empty() && !quiet {",
                "        print!(\"{}\", prompt);",
                "        let _ = std::io::stdout().flush();",
                "    }",
                "    let mut buf: Vec<u8> = Vec::new();",
                "    #[cfg(unix)]",
                "    {",
                "        use std::io::Read;",
                "        use std::os::unix::io::FromRawFd;",
                "        let mut f = std::mem::ManuallyDrop::new(unsafe { std::fs::File::from_raw_fd(0) });",
                "        let mut b = [0_u8; 1];",
                "        loop {",
                "            match f.read(&mut b) {",
                "                Ok(0) => break,",
                "                Ok(_) => {",
                "                    buf.push(b[0]);",
                "                    if b[0] == b'\\n' {",
                "                        break;",
                "                    }",
                "                }",
                "                Err(e) if e.kind() == std::io::ErrorKind::Interrupted => continue,",
                "                Err(_) => break,",
                "            }",
                "        }",
                "    }",
                "    #[cfg(not(unix))]",
                "    {",
                "        let mut line = String::new();",
                "        let n = std::io::stdin().read_line(&mut line).unwrap_or(0);",
                "        if n == 0 {",
                "            return None;",
                "        }",
                "        buf.extend_from_slice(line.as_bytes());",
                "    }",
                "    if buf.is_empty() {",
                "        return None;",
                "    }",
                "    if buf.last() == Some(&b'\\n') {",
                "        buf.pop();",
                "    }",
                "    if buf.last() == Some(&b'\\r') {",
                "        buf.pop();",
                "    }",
                "    Some(String::from_utf8_lossy(&buf).into_owned())",
                "}",
                "",
            ]
        )

    if gen.uses_input:
        preamble.extend(
            [
                "fn _meme_read_line(prompt: &str) -> String {",
                "    _meme_read_line_opt(prompt).unwrap_or_default()",
                "}",
                "",
            ]
        )

    if gen.uses_json_io or gen.uses_file_io or gen.uses_json_records:
        preamble.extend(
            [
                "fn _meme_resolve_path(path: &str) -> std::path::PathBuf {",
                "    let p = std::path::Path::new(path.trim());",
                "    if p.exists() || p.is_absolute() {",
                "        return p.to_path_buf();",
                "    }",
                "    if let Ok(sd) = std::env::var(\"MEME_SOURCE_DIR\") {",
                "        let sdt = sd.trim();",
                "        if !sdt.is_empty() {",
                "            let cand = std::path::Path::new(sdt).join(p);",
                "            if cand.exists() {",
                "                return cand;",
                "            }",
                "        }",
                "    }",
                "    p.to_path_buf()",
                "}",
                "",
            ]
        )

    if gen.uses_json_records or gen.uses_json_list_opt:
        preamble.extend(_RUST_JSON_PARSER_HELPERS)

    if gen.uses_sha256_file:
        preamble.extend(
            [
                "fn _meme_sha256_file(path: &str) -> Option<String> {",
                "    use std::io::Read;",
                "    let p = path.trim();",
                "    let mut f = _meme_open_readonly_nofollow(p)?;",
                "    let mut ctx = _MemeSha256Ctx::new();",
                "    let mut buf = [0u8; 65536];",
                "    loop {",
                "        match f.read(&mut buf) {",
                "            Ok(0) => break,",
                "            Ok(n) => ctx.update(&buf[..n]),",
                "            Err(e) if e.kind() == std::io::ErrorKind::Interrupted => continue,",
                "            Err(e) if e.kind() == std::io::ErrorKind::WouldBlock => { std::thread::yield_now(); continue; }",
                "            Err(_) => return None,",
                "        }",
                "    }",
                "    Some(ctx.finalize())",
                "}",
                "",
            ]
        )

    if gen.uses_file_io:
        preamble.extend(
            [
                "fn _meme_file_exists(path: &str) -> bool {",
                "    _meme_resolve_path(path).is_file()",
                "}",
                "",
                "fn _meme_read_file_string(path: &str) -> String {",
                "    let resolved = _meme_resolve_path(path);",
                "    if !resolved.is_file() {",
                "        println!(\"Error reading file: {}\", path);",
                "        std::process::exit(1);",
                "    }",
                "    match std::fs::read_to_string(&resolved) {",
                "        Ok(s) => s,",
                "        Err(_) => {",
                "            println!(\"Error reading file: {}\", path);",
                "            std::process::exit(1);",
                "        }",
                "    }",
                "}",
                "",
                "fn _meme_read_file_lines(path: &str) -> std::rc::Rc<Vec<String>> {",
                "    let raw = _meme_read_file_string(path);",
                "    if raw.is_empty() {",
                "        return std::rc::Rc::new(Vec::new());",
                "    }",
                "    let s = if raw.ends_with('\\n') {",
                "        &raw[..raw.len() - 1]",
                "    } else {",
                "        &raw[..]",
                "    };",
                "    std::rc::Rc::new(s.split('\\n').map(|line| line.to_string()).collect())",
                "}",
                "",
                "fn _meme_read_file_string_opt(path: &str) -> Option<String> {",
                "    let resolved = _meme_resolve_path(path);",
                "    if !resolved.is_file() {",
                "        return None;",
                "    }",
                "    std::fs::read_to_string(&resolved).ok()",
                "}",
                "",
                "fn _meme_read_file_lines_opt(path: &str) -> Option<std::rc::Rc<Vec<String>>> {",
                "    let raw = _meme_read_file_string_opt(path)?;",
                "    if raw.is_empty() {",
                "        return Some(std::rc::Rc::new(Vec::new()));",
                "    }",
                "    let s = if raw.ends_with('\\n') {",
                "        &raw[..raw.len() - 1]",
                "    } else {",
                "        &raw[..]",
                "    };",
                "    Some(std::rc::Rc::new(s.split('\\n').map(|line| line.to_string()).collect()))",
                "}",
                "",
                "fn _meme_has_symlink_ancestor(p: &str) -> bool {",
                "    let bytes = p.as_bytes();",
                "    for i in 1..bytes.len() {",
                "        if bytes[i] == b'/' && bytes[i - 1] != b'/' {",
                "            if let Ok(meta) = std::fs::symlink_metadata(&p[..i]) {",
                "                if meta.file_type().is_symlink() {",
                "                    return true;",
                "                }",
                "            }",
                "        }",
                "    }",
                "    false",
                "}",
                "",
                "fn _meme_is_exdev(err: &std::io::Error) -> bool {",
                "    #[cfg(unix)]",
                "    {",
                "        return err.raw_os_error() == Some(18);",
                "    }",
                "    #[cfg(not(unix))]",
                "    {",
                "        let _ = err;",
                "        true",
                "    }",
                "}",
                "",
                "static _MEME_TMP_SEQ: std::sync::atomic::AtomicU64 = std::sync::atomic::AtomicU64::new(0);",
                "fn _meme_write_file(path: &str, content: &str) {",
                "    use std::io::Write;",
                "    let p = path.trim();",
                "    let (tmp_path, mut f) = match _meme_open_temp_atomic(p) {",
                "        Some(pair) => pair,",
                "        None => {",
                "            println!(\"Error writing file: {}\", path);",
                "            std::process::exit(1);",
                "        }",
                "    };",
                "    if f.write_all(content.as_bytes()).is_err() || f.sync_data().is_err() {",
                "        drop(f);",
                "        let _ = std::fs::remove_file(&tmp_path);",
                "        println!(\"Error writing file: {}\", path);",
                "        std::process::exit(1);",
                "    }",
                "    drop(f);",
                "    if !_meme_finish_temp_replace(p, &tmp_path) {",
                "        println!(\"Error writing file: {}\", path);",
                "        std::process::exit(1);",
                "    }",
                "}",
                "",
                "fn _meme_apply_nofollow(opts: &mut std::fs::OpenOptions) {",
                "    #[cfg(unix)]",
                "    {",
                "        use std::os::unix::fs::OpenOptionsExt;",
                "        #[cfg(all(target_os = \"linux\", any(target_arch = \"aarch64\", target_arch = \"arm\", target_arch = \"powerpc\", target_arch = \"powerpc64\")))]",
                "        const FLAG: i32 = 0x8000;",
                "        #[cfg(all(target_os = \"linux\", not(any(target_arch = \"aarch64\", target_arch = \"arm\", target_arch = \"powerpc\", target_arch = \"powerpc64\"))))]",
                "        const FLAG: i32 = 0x20000;",
                "        #[cfg(any(target_os = \"macos\", target_os = \"freebsd\", target_os = \"openbsd\", target_os = \"netbsd\"))]",
                "        const FLAG: i32 = 0x0100;",
                "        #[cfg(not(any(target_os = \"linux\", target_os = \"macos\", target_os = \"freebsd\", target_os = \"openbsd\", target_os = \"netbsd\")))]",
                "        const FLAG: i32 = 0;",
                "        if FLAG != 0 {",
                "            opts.custom_flags(FLAG);",
                "        }",
                "    }",
                "}",
                "",
                "fn _meme_rand_hex_token(seq: u64) -> String {",
                "    use std::io::Read;",
                "    let mut bytes = [0u8; 8];",
                "    if let Ok(mut f) = std::fs::File::open(\"/dev/urandom\") {",
                "        if f.read_exact(&mut bytes).is_ok() {",
                "            return format!(\"{:016x}\", u64::from_ne_bytes(bytes));",
                "        }",
                "    }",
                "    let ns = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map(|d| d.as_nanos() as u64).unwrap_or(0);",
                "    let v = ns ^ (std::process::id() as u64).wrapping_mul(0x9e3779b97f4a7c15) ^ seq;",
                "    format!(\"{:016x}\", v)",
                "}",
                "",
                "fn _meme_open_temp_atomic(p: &str) -> Option<(std::path::PathBuf, std::fs::File)> {",
                "    if p.is_empty() || p.ends_with('/') || p.as_bytes().contains(&0) || _meme_has_symlink_ancestor(p) {",
                "        return None;",
                "    }",
                "    if let Ok(meta) = std::fs::symlink_metadata(p) {",
                "        if meta.file_type().is_symlink() || !meta.file_type().is_file() {",
                "            return None;",
                "        }",
                "    }",
                "    let target = std::path::Path::new(p);",
                "    let dir = match target.parent() {",
                "        Some(d) if !d.as_os_str().is_empty() => d,",
                "        _ => std::path::Path::new(\".\"),",
                "    };",
                "    for _ in 0..32 {",
                "        let seq = _MEME_TMP_SEQ.fetch_add(1, std::sync::atomic::Ordering::Relaxed) + 1;",
                "        let cand = dir.join(format!(\".meme_tmp_{}\", _meme_rand_hex_token(seq)));",
                "        let mut opts = std::fs::OpenOptions::new();",
                "        opts.write(true).create_new(true);",
                "        #[cfg(unix)]",
                "        {",
                "            use std::os::unix::fs::OpenOptionsExt;",
                "            opts.mode(0o644);",
                "        }",
                "        _meme_apply_nofollow(&mut opts);",
                "        match opts.open(&cand) {",
                "            Ok(f) => return Some((cand, f)),",
                "            Err(e) if e.kind() == std::io::ErrorKind::AlreadyExists => continue,",
                "            Err(_) => break,",
                "        }",
                "    }",
                "    None",
                "}",
                "",
                "fn _meme_finish_temp_replace(p: &str, tmp_path: &std::path::Path) -> bool {",
                "    if let Ok(meta) = std::fs::symlink_metadata(p) {",
                "        if meta.file_type().is_symlink() || !meta.file_type().is_file() {",
                "            let _ = std::fs::remove_file(tmp_path);",
                "            return false;",
                "        }",
                "    }",
                "    if std::fs::rename(tmp_path, p).is_err() {",
                "        let _ = std::fs::remove_file(tmp_path);",
                "        return false;",
                "    }",
                "    true",
                "}",
                "",
                "fn _meme_safe_copy_bytes(rsrc: &std::path::Path, dst: &str) -> bool {",
                "    let p = dst.trim();",
                "    let mut fin = match std::fs::File::open(rsrc) {",
                "        Ok(f) => f,",
                "        Err(_) => return false,",
                "    };",
                "    let (tmp_path, mut fout) = match _meme_open_temp_atomic(p) {",
                "        Some(pair) => pair,",
                "        None => return false,",
                "    };",
                "    if std::io::copy(&mut fin, &mut fout).is_err() {",
                "        drop(fout);",
                "        let _ = std::fs::remove_file(&tmp_path);",
                "        return false;",
                "    }",
                "    drop(fout);",
                "    _meme_finish_temp_replace(p, &tmp_path)",
                "}",
                "",
                "fn _meme_append_file(path: &str, content: &str) {",
                "    use std::io::Write;",
                "    let p = path.trim();",
                "    if p.is_empty() || p.ends_with('/') || p.as_bytes().contains(&0) || _meme_has_symlink_ancestor(p) {",
                "        println!(\"Error writing file: {}\", path);",
                "        std::process::exit(1);",
                "    }",
                "    if let Ok(meta) = std::fs::symlink_metadata(p) {",
                "        if meta.file_type().is_symlink() || !meta.file_type().is_file() {",
                "            println!(\"Error writing file: {}\", path);",
                "            std::process::exit(1);",
                "        }",
                "    }",
                "    let mut opts = std::fs::OpenOptions::new();",
                "    opts.create(true).append(true);",
                "    _meme_apply_nofollow(&mut opts);",
                "    match opts.open(p) {",
                "        Ok(mut f) => {",
                "            if !f.metadata().map(|m| m.file_type().is_file()).unwrap_or(false) || f.write_all(content.as_bytes()).is_err() {",
                "                println!(\"Error writing file: {}\", path);",
                "                std::process::exit(1);",
                "            }",
                "        }",
                "        Err(_) => {",
                "            println!(\"Error writing file: {}\", path);",
                "            std::process::exit(1);",
                "        }",
                "    }",
                "}",
                "",
                "fn _meme_copy_file(src: &str, dst: &str) {",
                "    let rsrc = _meme_resolve_path(src);",
                "    if !rsrc.is_file() || !_meme_safe_copy_bytes(&rsrc, dst) {",
                "        println!(\"Error copying file: {}\", src);",
                "        std::process::exit(1);",
                "    }",
                "}",
                "",
                "fn _meme_move_file(src: &str, dst: &str) {",
                "    let rsrc_str = src.trim();",
                "    if rsrc_str.is_empty() || rsrc_str.ends_with('/') || rsrc_str.as_bytes().contains(&0) || _meme_has_symlink_ancestor(rsrc_str) {",
                "        println!(\"Error moving file: {}\", src);",
                "        std::process::exit(1);",
                "    }",
                "    let rsrc = std::path::PathBuf::from(rsrc_str);",
                "    match std::fs::symlink_metadata(&rsrc) {",
                "        Ok(m) if !m.file_type().is_symlink() && m.file_type().is_file() => {},",
                "        _ => {",
                "            println!(\"Error moving file: {}\", src);",
                "            std::process::exit(1);",
                "        }",
                "    }",
                "    let target = dst.trim();",
                "    if target.is_empty() || target.ends_with('/') || target.as_bytes().contains(&0) || _meme_has_symlink_ancestor(target) {",
                "        println!(\"Error moving file: {}\", src);",
                "        std::process::exit(1);",
                "    }",
                "    if let Ok(meta) = std::fs::symlink_metadata(target) {",
                "        if meta.file_type().is_symlink() || !meta.file_type().is_file() {",
                "            println!(\"Error moving file: {}\", src);",
                "            std::process::exit(1);",
                "        }",
                "    }",
                "    if let Err(err) = std::fs::rename(&rsrc, target) {",
                "        if !_meme_is_exdev(&err) || !_meme_safe_copy_bytes(&rsrc, target) || std::fs::remove_file(&rsrc).is_err() {",
                "            println!(\"Error moving file: {}\", src);",
                "            std::process::exit(1);",
                "        }",
                "    }",
                "}",
                "",
                "fn _meme_rename_file(path: &str, new_name: &str) {",
                "    let p_str = path.trim();",
                "    if p_str.is_empty() || p_str.ends_with('/') || p_str.as_bytes().contains(&0) || _meme_has_symlink_ancestor(p_str) {",
                "        println!(\"Error renaming file: {}\", path);",
                "        std::process::exit(1);",
                "    }",
                "    let rsrc = std::path::PathBuf::from(p_str);",
                "    match std::fs::symlink_metadata(&rsrc) {",
                "        Ok(m) if !m.file_type().is_symlink() && m.file_type().is_file() => {},",
                "        _ => {",
                "            println!(\"Error renaming file: {}\", path);",
                "            std::process::exit(1);",
                "        }",
                "    }",
                "    let nn = new_name.trim();",
                "    if nn.is_empty() || nn == \".\" || nn == \"..\" || nn.contains('/') || nn.contains('\\\\') || nn.as_bytes().contains(&0) {",
                "        println!(\"Error renaming file: {}\", path);",
                "        std::process::exit(1);",
                "    }",
                "    let target_str = match p_str.rfind('/') {",
                "        Some(pos) => format!(\"{}{}\", &p_str[..=pos], nn),",
                "        None => nn.to_string(),",
                "    };",
                "    if target_str.is_empty() {",
                "        println!(\"Error renaming file: {}\", path);",
                "        std::process::exit(1);",
                "    }",
                "    let target = std::path::PathBuf::from(&target_str);",
                "    if let Ok(meta) = std::fs::symlink_metadata(&target) {",
                "        if meta.file_type().is_symlink() || !meta.file_type().is_file() {",
                "            println!(\"Error renaming file: {}\", path);",
                "            std::process::exit(1);",
                "        }",
                "    }",
                "    if let Err(err) = std::fs::rename(&rsrc, &target) {",
                "        if !_meme_is_exdev(&err) || !_meme_safe_copy_bytes(&rsrc, &target_str) || std::fs::remove_file(&rsrc).is_err() {",
                "            println!(\"Error renaming file: {}\", path);",
                "            std::process::exit(1);",
                "        }",
                "    }",
                "}",
                "",
            ]
        )
        if gen.uses_sha256_file or gen.uses_bytes:
            preamble.extend(
                [
                    "fn _meme_open_readonly_nofollow(p: &str) -> Option<std::fs::File> {",
                    "    if p.is_empty() || p.ends_with('/') || p.as_bytes().contains(&0) || _meme_has_symlink_ancestor(p) {",
                    "        return None;",
                    "    }",
                    "    let meta = std::fs::symlink_metadata(p).ok()?;",
                    "    if meta.file_type().is_symlink() || !meta.file_type().is_file() {",
                    "        return None;",
                    "    }",
                    "    #[cfg(unix)]",
                    "    let f = {",
                    "        use std::os::unix::fs::OpenOptionsExt;",
                    "        #[cfg(any(target_os = \"macos\", target_os = \"freebsd\", target_os = \"openbsd\", target_os = \"netbsd\", target_os = \"dragonfly\"))]",
                    "        const MEME_O_OPEN_FLAGS: i32 = 0x0100 | 0x0004;",
                    "        #[cfg(all(target_os = \"linux\", any(target_arch = \"aarch64\", target_arch = \"arm\", target_arch = \"powerpc\", target_arch = \"powerpc64\")))]",
                    "        const MEME_O_OPEN_FLAGS: i32 = 0o100000 | 0o4000;",
                    "        #[cfg(all(target_os = \"linux\", not(any(target_arch = \"aarch64\", target_arch = \"arm\", target_arch = \"powerpc\", target_arch = \"powerpc64\"))))]",
                    "        const MEME_O_OPEN_FLAGS: i32 = 0o400000 | 0o4000;",
                    "        #[cfg(not(any(target_os = \"linux\", target_os = \"macos\", target_os = \"freebsd\", target_os = \"openbsd\", target_os = \"netbsd\", target_os = \"dragonfly\")))]",
                    "        const MEME_O_OPEN_FLAGS: i32 = 0;",
                    "        std::fs::OpenOptions::new().read(true).custom_flags(MEME_O_OPEN_FLAGS).open(p).ok()?",
                    "    };",
                    "    #[cfg(not(unix))]",
                    "    let f = std::fs::File::open(p).ok()?;",
                    "    if !f.metadata().ok()?.file_type().is_file() {",
                    "        return None;",
                    "    }",
                    "    Some(f)",
                    "}",
                    "",
                ]
            )
        if gen.uses_bytes:
            preamble.extend(
                [
                    "fn _meme_read_file_bytes(path: &str) -> Option<_MemeBytes> {",
                    "    use std::io::Read;",
                    "    let p = path.trim();",
                    "    let mut f = _meme_open_readonly_nofollow(p)?;",
                    "    let sz = f.metadata().ok()?.len();",
                    "    if sz > 268435456 { return None; }",
                    "    let mut out = Vec::with_capacity(sz as usize);",
                    "    let mut buf = [0u8; 65536];",
                    "    loop {",
                    "        match f.read(&mut buf) {",
                    "            Ok(0) => break,",
                    "            Ok(n) => {",
                    "                if (out.len() as u64) + (n as u64) > 268435456 { return None; }",
                    "                out.extend_from_slice(&buf[..n]);",
                    "            }",
                    "            Err(e) if e.kind() == std::io::ErrorKind::Interrupted => continue,",
                    "            Err(e) if e.kind() == std::io::ErrorKind::WouldBlock => { std::thread::yield_now(); continue; }",
                    "            Err(_) => return None,",
                    "        }",
                    "    }",
                    "    Some(_MemeBytes(std::rc::Rc::new(out)))",
                    "}",
                    "",
                    "fn _meme_read_file_bytes_chunk(count: i64, path: &str, offset: i64) -> Option<_MemeBytes> {",
                    "    use std::io::{Read, Seek, SeekFrom};",
                    "    if count < 0 || count > 268435456 || offset < 0 { return None; }",
                    "    let p = path.trim();",
                    "    let mut f = _meme_open_readonly_nofollow(p)?;",
                    "    let sz = f.metadata().ok()?.len();",
                    "    if count == 0 || (offset as u64) >= sz {",
                    "        return Some(_MemeBytes(std::rc::Rc::new(Vec::new())));",
                    "    }",
                    "    f.seek(SeekFrom::Start(offset as u64)).ok()?;",
                    "    let want = std::cmp::min(count as u64, sz - (offset as u64)) as usize;",
                    "    let mut out = Vec::with_capacity(want);",
                    "    let mut buf = [0u8; 65536];",
                    "    while out.len() < want {",
                    "        let need = std::cmp::min(buf.len(), want - out.len());",
                    "        match f.read(&mut buf[..need]) {",
                    "            Ok(0) => break,",
                    "            Ok(n) => out.extend_from_slice(&buf[..n]),",
                    "            Err(e) if e.kind() == std::io::ErrorKind::Interrupted => continue,",
                    "            Err(e) if e.kind() == std::io::ErrorKind::WouldBlock => { std::thread::yield_now(); continue; }",
                    "            Err(_) => return None,",
                    "        }",
                    "    }",
                    "    Some(_MemeBytes(std::rc::Rc::new(out)))",
                    "}",
                    "",
                    "fn _meme_write_file_bytes(path: &str, data: &_MemeBytes) {",
                    "    use std::io::Write;",
                    "    let p = path.trim();",
                    "    let (tmp_path, mut f) = match _meme_open_temp_atomic(p) {",
                    "        Some(pair) => pair,",
                    "        None => {",
                    "            println!(\"Error writing file: {}\", path);",
                    "            std::process::exit(1);",
                    "        }",
                    "    };",
                    "    if f.write_all(&data.0).is_err() {",
                    "        let _ = std::fs::remove_file(&tmp_path);",
                    "        println!(\"Error writing file: {}\", path);",
                    "        std::process::exit(1);",
                    "    }",
                    "    drop(f);",
                    "    if !_meme_finish_temp_replace(p, &tmp_path) {",
                    "        println!(\"Error writing file: {}\", path);",
                    "        std::process::exit(1);",
                    "    }",
                    "}",
                    "",
                ]
            )
        preamble.extend(
            [
                "fn _meme_delete_file(path: &str) {",
                "    let p = path.trim();",
                "    if p.is_empty() || p.ends_with('/') || p.as_bytes().contains(&0) || _meme_has_symlink_ancestor(p) {",
                "        println!(\"Error deleting file: {}\", path);",
                "        std::process::exit(1);",
                "    }",
                "    match std::fs::symlink_metadata(p) {",
                "        Ok(meta) if !meta.file_type().is_symlink() && meta.file_type().is_file() => {},",
                "        _ => {",
                "            println!(\"Error deleting file: {}\", path);",
                "            std::process::exit(1);",
                "        }",
                "    }",
                "    if std::fs::remove_file(p).is_err() {",
                "        println!(\"Error deleting file: {}\", path);",
                "        std::process::exit(1);",
                "    }",
                "}",
                "",
                "fn _meme_ensure_dir_seg(seg: &str) -> bool {",
                "    match std::fs::create_dir(seg) {",
                "        Ok(()) => true,",
                "        Err(e) if e.kind() == std::io::ErrorKind::AlreadyExists => {",
                "            match std::fs::symlink_metadata(seg) {",
                "                Ok(m) => !m.file_type().is_symlink() && m.file_type().is_dir(),",
                "                Err(_) => false,",
                "            }",
                "        }",
                "        Err(_) => false,",
                "    }",
                "}",
                "",
                "fn _meme_create_directory(path: &str) {",
                "    let p = path.trim();",
                "    if p.is_empty() {",
                "        return;",
                "    }",
                "    if p.as_bytes().contains(&0) || _meme_has_symlink_ancestor(p) {",
                "        println!(\"Error creating directory: {}\", path);",
                "        std::process::exit(1);",
                "    }",
                "    let trimmed = p.trim_end_matches('/');",
                "    let target = if trimmed.is_empty() { \"/\" } else { trimmed };",
                "    let bytes = target.as_bytes();",
                "    for i in 1..bytes.len() {",
                "        if bytes[i] == b'/' && bytes[i - 1] != b'/' {",
                "            if !_meme_ensure_dir_seg(&target[..i]) {",
                "                println!(\"Error creating directory: {}\", path);",
                "                std::process::exit(1);",
                "            }",
                "        }",
                "    }",
                "    if !_meme_ensure_dir_seg(target) {",
                "        println!(\"Error creating directory: {}\", path);",
                "        std::process::exit(1);",
                "    }",
                "}",
                "",
                "fn _meme_list_files(path: &str) -> std::rc::Rc<Vec<String>> {",
                "    let rpath = _meme_resolve_path(path);",
                "    if !rpath.is_dir() {",
                "        println!(\"Error listing directory: {}\", path);",
                "        std::process::exit(1);",
                "    }",
                "    match std::fs::read_dir(&rpath) {",
                "        Ok(entries) => {",
                "            let mut res: Vec<String> = entries",
                "                .filter_map(|e| e.ok())",
                "                .map(|e| e.file_name().to_string_lossy().into_owned())",
                "                .collect();",
                "            res.sort();",
                "            std::rc::Rc::new(res)",
                "        }",
                "        Err(_) => {",
                "            println!(\"Error listing directory: {}\", path);",
                "            std::process::exit(1);",
                "        }",
                "    }",
                "}",
                "",
            ]
        )

    if gen.uses_json_io:
        preamble.extend(
            [
                "#[derive(Debug)]",
                "enum _MemeJsonTok {",
                "    Str(String),",
                "    Bool(bool),",
                "    Num(String),",
                "}",
                "",
                "fn _meme_json_fail(msg: &str) -> ! {",
                "    eprintln!(\"Error reading JSON file: {}\", msg);",
                "    std::process::exit(1);",
                "}",
                "",
                "fn _meme_parse_json_tokens(path: &str) -> Vec<_MemeJsonTok> {",
                "    let resolved = _meme_resolve_path(path);",
                "    let raw = match std::fs::read_to_string(&resolved) {",
                "        Ok(s) => s,",
                "        Err(e) => _meme_json_fail(&e.to_string()),",
                "    };",
                "    let chars: Vec<char> = raw.chars().collect();",
                "    let n = chars.len();",
                "    let mut i = 0;",
                "    while i < n && chars[i].is_whitespace() { i += 1; }",
                "    if i >= n || chars[i] != '[' {",
                "        _meme_json_fail(\"expected JSON array\");",
                "    }",
                "    i += 1;",
                "    while i < n && chars[i].is_whitespace() { i += 1; }",
                "    let mut out = Vec::new();",
                "    if i < n && chars[i] == ']' {",
                "        i += 1;",
                "        while i < n && chars[i].is_whitespace() { i += 1; }",
                "        if i != n { _meme_json_fail(\"trailing data after JSON array\"); }",
                "        return out;",
                "    }",
                "    loop {",
                "        while i < n && chars[i].is_whitespace() { i += 1; }",
                "        if i >= n { _meme_json_fail(\"unterminated JSON array\"); }",
                "        let ch = chars[i];",
                "        if ch == '\"' {",
                "            i += 1;",
                "            let mut s = String::new();",
                "            while i < n && chars[i] != '\"' {",
                "                if chars[i] == '\\\\' {",
                "                    i += 1;",
                "                    if i >= n { _meme_json_fail(\"unterminated string escape\"); }",
                "                    match chars[i] {",
                "                        '\"' => s.push('\"'),",
                "                        '\\\\' => s.push('\\\\'),",
                "                        '/' => s.push('/'),",
                "                        'b' => s.push('\\u{0008}'),",
                "                        'f' => s.push('\\u{000C}'),",
                "                        'n' => s.push('\\n'),",
                "                        'r' => s.push('\\r'),",
                "                        't' => s.push('\\t'),",
                "                        'u' => {",
                "                            if i + 4 >= n { _meme_json_fail(\"invalid unicode escape\"); }",
                "                            let hex: String = chars[i + 1..=i + 4].iter().collect();",
                "                            let code = u32::from_str_radix(&hex, 16).unwrap_or_else(|_| _meme_json_fail(\"invalid unicode escape\"));",
                "                            let c = std::char::from_u32(code).unwrap_or_else(|| _meme_json_fail(\"invalid unicode scalar\"));",
                "                            s.push(c);",
                "                            i += 4;",
                "                        }",
                "                        _ => _meme_json_fail(\"invalid escape sequence\"),",
                "                    }",
                "                } else {",
                "                    s.push(chars[i]);",
                "                }",
                "                i += 1;",
                "            }",
                "            if i >= n || chars[i] != '\"' { _meme_json_fail(\"unterminated string literal\"); }",
                "            i += 1;",
                "            out.push(_MemeJsonTok::Str(s));",
                "        } else {",
                "            let start = i;",
                "            while i < n && !chars[i].is_whitespace() && chars[i] != ',' && chars[i] != ']' {",
                "                if chars[i] == '[' || chars[i] == '{' || chars[i] == '}' || chars[i] == '\"' {",
                "                    _meme_json_fail(\"unexpected nested or malformed token\");",
                "                }",
                "                i += 1;",
                "            }",
                "            if i == start { _meme_json_fail(\"expected element\"); }",
                "            let tok: String = chars[start..i].iter().collect();",
                "            if tok == \"true\" {",
                "                out.push(_MemeJsonTok::Bool(true));",
                "            } else if tok == \"false\" {",
                "                out.push(_MemeJsonTok::Bool(false));",
                "            } else if tok == \"null\" {",
                "                _meme_json_fail(\"JSON null is not allowed\");",
                "            } else {",
                "                out.push(_MemeJsonTok::Num(tok));",
                "            }",
                "        }",
                "        while i < n && chars[i].is_whitespace() { i += 1; }",
                "        if i < n && chars[i] == ',' {",
                "            i += 1;",
                "            continue;",
                "        } else if i < n && chars[i] == ']' {",
                "            i += 1;",
                "            break;",
                "        } else {",
                "            _meme_json_fail(\"expected `,` or `]`\");",
                "        }",
                "    }",
                "    while i < n && chars[i].is_whitespace() { i += 1; }",
                "    if i != n { _meme_json_fail(\"trailing data after JSON array\"); }",
                "    out",
                "}",
                "",
                "fn _meme_read_json_list_int(path: &str) -> std::rc::Rc<Vec<i64>> {",
                "    let mut out = Vec::new();",
                "    for tok in _meme_parse_json_tokens(path) {",
                "        match tok {",
                "            _MemeJsonTok::Num(s) => match s.parse::<i64>() {",
                "                Ok(v) => out.push(v),",
                "                Err(_) => _meme_json_fail(&format!(\"expected Int, got `{}`\", s)),",
                "            },",
                "            _ => _meme_json_fail(\"expected Int element\"),",
                "        }",
                "    }",
                "    std::rc::Rc::new(out)",
                "}",
                "",
                "fn _meme_read_json_list_float(path: &str) -> std::rc::Rc<Vec<f64>> {",
                "    let mut out = Vec::new();",
                "    for tok in _meme_parse_json_tokens(path) {",
                "        match tok {",
                "            _MemeJsonTok::Num(s) => match s.parse::<f64>() {",
                "                Ok(v) if v.is_finite() => out.push(v),",
                "                _ => _meme_json_fail(&format!(\"expected Float, got `{}`\", s)),",
                "            },",
                "            _ => _meme_json_fail(\"expected Float element\"),",
                "        }",
                "    }",
                "    std::rc::Rc::new(out)",
                "}",
                "",
                "fn _meme_read_json_list_string(path: &str) -> std::rc::Rc<Vec<String>> {",
                "    let mut out = Vec::new();",
                "    for tok in _meme_parse_json_tokens(path) {",
                "        match tok {",
                "            _MemeJsonTok::Str(s) => out.push(s),",
                "            _ => _meme_json_fail(\"expected String element\"),",
                "        }",
                "    }",
                "    std::rc::Rc::new(out)",
                "}",
                "",
                "fn _meme_read_json_list_bool(path: &str) -> std::rc::Rc<Vec<bool>> {",
                "    let mut out = Vec::new();",
                "    for tok in _meme_parse_json_tokens(path) {",
                "        match tok {",
                "            _MemeJsonTok::Bool(b) => out.push(b),",
                "            _ => _meme_json_fail(\"expected Bool element\"),",
                "        }",
                "    }",
                "    std::rc::Rc::new(out)",
                "}",
                "",
            ]
        )

    if gen.uses_optional_helpers:
        preamble.extend(
            [
                "fn _meme_unwrap<T>(opt: Option<T>) -> T {",
                "    match opt {",
                "        Some(v) => v,",
                "        None => {",
                "            println!(\"Unwrap failed: Optional value is nothing\");",
                "            std::process::exit(1);",
                "        }",
                "    }",
                "}",
                "",
            ]
        )

    if gen.uses_json_list_opt:
        preamble.extend(
            [
                "fn _meme_read_json_list_int_opt(path: &str) -> Option<std::rc::Rc<Vec<i64>>> {",
                "    let jv = _meme_read_json_file(path)?;",
                "    if let _MemeJV::Arr(items) = jv {",
                "        let mut out = Vec::new();",
                "        for item in items {",
                "            if let _MemeJV::Num(_, true, i) = item {",
                "                out.push(i);",
                "            } else {",
                "                return None;",
                "            }",
                "        }",
                "        Some(std::rc::Rc::new(out))",
                "    } else {",
                "        None",
                "    }",
                "}",
                "",
                "fn _meme_read_json_list_float_opt(path: &str) -> Option<std::rc::Rc<Vec<f64>>> {",
                "    let jv = _meme_read_json_file(path)?;",
                "    if let _MemeJV::Arr(items) = jv {",
                "        let mut out = Vec::new();",
                "        for item in items {",
                "            if let _MemeJV::Num(f, _, _) = item {",
                "                out.push(f);",
                "            } else {",
                "                return None;",
                "            }",
                "        }",
                "        Some(std::rc::Rc::new(out))",
                "    } else {",
                "        None",
                "    }",
                "}",
                "",
                "fn _meme_read_json_list_string_opt(path: &str) -> Option<std::rc::Rc<Vec<String>>> {",
                "    let jv = _meme_read_json_file(path)?;",
                "    if let _MemeJV::Arr(items) = jv {",
                "        let mut out = Vec::new();",
                "        for item in items {",
                "            if let _MemeJV::Str(s) = item {",
                "                out.push(s);",
                "            } else {",
                "                return None;",
                "            }",
                "        }",
                "        Some(std::rc::Rc::new(out))",
                "    } else {",
                "        None",
                "    }",
                "}",
                "",
                "fn _meme_read_json_list_bool_opt(path: &str) -> Option<std::rc::Rc<Vec<bool>>> {",
                "    let jv = _meme_read_json_file(path)?;",
                "    if let _MemeJV::Arr(items) = jv {",
                "        let mut out = Vec::new();",
                "        for item in items {",
                "            if let _MemeJV::Bool(b) = item {",
                "                out.push(b);",
                "            } else {",
                "                return None;",
                "            }",
                "        }",
                "        Some(std::rc::Rc::new(out))",
                "    } else {",
                "        None",
                "    }",
                "}",
                "",
            ]
        )

    if gen.uses_json_records:
        all_read = _get_transitive_json_records(gen.json_records_read | gen.json_record_lists_read, gen.records)
        for r_name in sorted(all_read):
            r_fields = gen.records.get(r_name, {})
            record_blocks.extend(_emit_rust_json_record_reader(r_name, r_fields, set(gen.records.keys())))

    if gen.uses_json_write:
        gen.uses_format_float = True
        preamble.extend([
            "fn _meme_format_json_float(v: f64) -> String {",
            "    let mut s = _meme_format_float(v, 6);",
            "    if s.contains('.') {",
            "        while s.ends_with('0') {",
            "            s.pop();",
            "        }",
            "        if s.ends_with('.') {",
            "            s.push('0');",
            "        }",
            "    }",
            "    s",
            "}",
            "",
            "fn _meme_escape_json_str(s: &str) -> String {",
            "    let mut out = String::from(\"\\\"\");",
            "    for b in s.bytes() {",
            "        match b {",
            "            b'\"' => out.push_str(\"\\\\\\\"\"),",
            "            b'\\\\' => out.push_str(\"\\\\\\\\\"),",
            "            b'\\n' => out.push_str(\"\\\\n\"),",
            "            b'\\r' => out.push_str(\"\\\\r\"),",
            "            b'\\t' => out.push_str(\"\\\\t\"),",
            "            0..=0x1f => {",
            "                out.push_str(&format!(\"\\\\u{:04x}\", b));",
            "            }",
            "            _ => out.push(b as char),",
            "        }",
            "    }",
            "    out.push('\"');",
            "    out",
            "}",
            "",
        ])
        all_write = _get_transitive_json_records(gen.json_records_write, gen.records)
        for r_name in sorted(all_write):
            r_fields = gen.records.get(r_name, {})
            record_blocks.extend(_emit_rust_json_record_writer(r_name, r_fields, set(gen.records.keys())))

    process_helpers: list[str] = []
    if gen.uses_run_command or gen.uses_run_interactive:
        process_helpers.extend([
            "fn _meme_valid_argv(argv: &[String]) -> bool {",
            "    !argv.is_empty() && !argv[0].is_empty() && !argv.iter().any(|s| s.as_bytes().contains(&0))",
            "}",
            "",
            "fn _meme_exit_status_code(status: std::process::ExitStatus) -> i64 {",
            "    #[cfg(unix)]",
            "    {",
            "        use std::os::unix::process::ExitStatusExt;",
            "        if let Some(c) = status.code() {",
            "            return c as i64;",
            "        }",
            "        if let Some(sig) = status.signal() {",
            "            return 128_i64 + (sig as i64);",
            "        }",
            "    }",
            "    status.code().map(|c| c as i64).unwrap_or(1)",
            "}",
            "",
        ])

    if gen.uses_run_command:
        process_helpers.extend([
            "fn _meme_run_command(argv: &[String]) -> Option<ProcessResult> {",
            "    if !_meme_valid_argv(argv) {",
            "        return None;",
            "    }",
            "    let out = std::process::Command::new(&argv[0])",
            "        .args(&argv[1..])",
            "        .stdin(std::process::Stdio::null())",
            "        .output()",
            "        .ok()?;",
            "    Some(ProcessResult {",
            "        exit_code: _meme_exit_status_code(out.status),",
            "        stdout: String::from_utf8_lossy(&out.stdout).into_owned(),",
            "        stderr: String::from_utf8_lossy(&out.stderr).into_owned(),",
            "    })",
            "}",
            "",
        ])

    if gen.uses_run_interactive:
        process_helpers.extend([
            "fn _meme_run_interactive(argv: &[String]) -> Option<i64> {",
            "    if !_meme_valid_argv(argv) {",
            "        return None;",
            "    }",
            "    use std::io::Write;",
            "    let _ = std::io::stdout().flush();",
            "    let _ = std::io::stderr().flush();",
            "    let status = std::process::Command::new(&argv[0])",
            "        .args(&argv[1..])",
            "        .stdin(std::process::Stdio::inherit())",
            "        .stdout(std::process::Stdio::inherit())",
            "        .stderr(std::process::Stdio::inherit())",
            "        .status()",
            "        .ok()?;",
            "    Some(_meme_exit_status_code(status))",
            "}",
            "",
        ])

    if gen.uses_current_dir:
        process_helpers.extend([
            "fn _meme_current_dir() -> String {",
            "    match std::env::current_dir() {",
            "        Ok(p) => p.to_string_lossy().into_owned(),",
            "        Err(_) => {",
            "            println!(\"Error getting current directory\");",
            "            std::process::exit(1);",
            "        }",
            "    }",
            "}",
            "",
        ])

    if gen.uses_change_dir:
        process_helpers.extend([
            "fn _meme_try_change_dir(path: &str) -> bool {",
            "    let p = path.trim();",
            "    if p.is_empty() || p.as_bytes().contains(&0) {",
            "        return false;",
            "    }",
            "    std::env::set_current_dir(p).is_ok()",
            "}",
            "",
            "fn _meme_change_dir(path: &str) {",
            "    if !_meme_try_change_dir(path) {",
            "        println!(\"Error changing directory: {}\", path);",
            "        std::process::exit(1);",
            "    }",
            "}",
            "",
        ])

    if gen.uses_set_env_var:
        process_helpers.extend([
            "fn _meme_set_env_var(name: &str, val: &str) {",
            "    if name.is_empty() || name.contains('=') || name.as_bytes().contains(&0) || val.as_bytes().contains(&0) {",
            "        println!(\"Error setting environment variable: {}\", name);",
            "        std::process::exit(1);",
            "    }",
            "    std::env::set_var(name, val);",
            "}",
            "",
        ])

    terminal_helpers: list[str] = []
    need_isatty = gen.uses_is_terminal or gen.uses_raw_mode or gen.uses_terminal_size
    if gen.uses_raw_mode:
        terminal_helpers.extend([
            "#[cfg(target_os = \"linux\")]",
            "type _MemeTcflag = u32;",
            "#[cfg(target_os = \"macos\")]",
            "type _MemeTcflag = u64;",
            "",
            "#[cfg(target_os = \"linux\")]",
            "const _MEME_NCCS: usize = 32;",
            "#[cfg(target_os = \"macos\")]",
            "const _MEME_NCCS: usize = 20;",
            "",
            "#[cfg(target_os = \"linux\")]",
            "#[repr(C)]",
            "#[derive(Clone, Copy)]",
            "struct _MemeTermios {",
            "    c_iflag: _MemeTcflag,",
            "    c_oflag: _MemeTcflag,",
            "    c_cflag: _MemeTcflag,",
            "    c_lflag: _MemeTcflag,",
            "    c_line: u8,",
            "    c_cc: [u8; _MEME_NCCS],",
            "    c_ispeed: u32,",
            "    c_ospeed: u32,",
            "}",
            "",
            "#[cfg(target_os = \"macos\")]",
            "#[repr(C)]",
            "#[derive(Clone, Copy)]",
            "struct _MemeTermios {",
            "    c_iflag: _MemeTcflag,",
            "    c_oflag: _MemeTcflag,",
            "    c_cflag: _MemeTcflag,",
            "    c_lflag: _MemeTcflag,",
            "    c_cc: [u8; _MEME_NCCS],",
            "    c_ispeed: u64,",
            "    c_ospeed: u64,",
            "}",
            "",
            "#[cfg(target_os = \"linux\")]",
            "const _MEME_BRKINT: _MemeTcflag = 0x0002;",
            "#[cfg(target_os = \"linux\")]",
            "const _MEME_ICRNL: _MemeTcflag = 0x0100;",
            "#[cfg(target_os = \"linux\")]",
            "const _MEME_INPCK: _MemeTcflag = 0x0010;",
            "#[cfg(target_os = \"linux\")]",
            "const _MEME_ISTRIP: _MemeTcflag = 0x0020;",
            "#[cfg(target_os = \"linux\")]",
            "const _MEME_IXON: _MemeTcflag = 0x0400;",
            "#[cfg(target_os = \"linux\")]",
            "const _MEME_CS8: _MemeTcflag = 0x0030;",
            "#[cfg(target_os = \"linux\")]",
            "const _MEME_ECHO: _MemeTcflag = 0x0008;",
            "#[cfg(target_os = \"linux\")]",
            "const _MEME_ICANON: _MemeTcflag = 0x0002;",
            "#[cfg(target_os = \"linux\")]",
            "const _MEME_IEXTEN: _MemeTcflag = 0x8000;",
            "#[cfg(target_os = \"linux\")]",
            "const _MEME_ISIG: _MemeTcflag = 0x0001;",
            "#[cfg(target_os = \"linux\")]",
            "const _MEME_VMIN: usize = 6;",
            "#[cfg(target_os = \"linux\")]",
            "const _MEME_VTIME: usize = 5;",
            "#[cfg(target_os = \"linux\")]",
            "const _MEME_TCSAFLUSH: i32 = 2;",
            "",
            "#[cfg(target_os = \"macos\")]",
            "const _MEME_BRKINT: _MemeTcflag = 0x0002;",
            "#[cfg(target_os = \"macos\")]",
            "const _MEME_ICRNL: _MemeTcflag = 0x0100;",
            "#[cfg(target_os = \"macos\")]",
            "const _MEME_INPCK: _MemeTcflag = 0x0010;",
            "#[cfg(target_os = \"macos\")]",
            "const _MEME_ISTRIP: _MemeTcflag = 0x0020;",
            "#[cfg(target_os = \"macos\")]",
            "const _MEME_IXON: _MemeTcflag = 0x0200;",
            "#[cfg(target_os = \"macos\")]",
            "const _MEME_CS8: _MemeTcflag = 0x0300;",
            "#[cfg(target_os = \"macos\")]",
            "const _MEME_ECHO: _MemeTcflag = 0x0008;",
            "#[cfg(target_os = \"macos\")]",
            "const _MEME_ICANON: _MemeTcflag = 0x0100;",
            "#[cfg(target_os = \"macos\")]",
            "const _MEME_IEXTEN: _MemeTcflag = 0x0400;",
            "#[cfg(target_os = \"macos\")]",
            "const _MEME_ISIG: _MemeTcflag = 0x0080;",
            "#[cfg(target_os = \"macos\")]",
            "const _MEME_VMIN: usize = 16;",
            "#[cfg(target_os = \"macos\")]",
            "const _MEME_VTIME: usize = 17;",
            "#[cfg(target_os = \"macos\")]",
            "const _MEME_TCSAFLUSH: i32 = 2;",
            "",
        ])
    if gen.uses_terminal_size:
        terminal_helpers.extend([
            "#[cfg(target_os = \"linux\")]",
            "const _MEME_TIOCGWINSZ: usize = 0x5413;",
            "#[cfg(target_os = \"macos\")]",
            "const _MEME_TIOCGWINSZ: usize = 0x40087468;",
            "",
            "#[repr(C)]",
            "struct _MemeWinsize {",
            "    ws_row: u16,",
            "    ws_col: u16,",
            "    ws_xpixel: u16,",
            "    ws_ypixel: u16,",
            "}",
            "",
        ])
    if gen.uses_read_key:
        terminal_helpers.extend([
            "#[cfg(target_os = \"linux\")]",
            "type _MemeNfds = u64;",
            "#[cfg(target_os = \"macos\")]",
            "type _MemeNfds = u32;",
            "",
            "#[repr(C)]",
            "struct _MemePollFd {",
            "    fd: i32,",
            "    events: i16,",
            "    revents: i16,",
            "}",
            "",
            "const _MEME_POLLIN: i16 = 0x0001;",
            "const _MEME_POLLERR: i16 = 0x0008;",
            "const _MEME_POLLHUP: i16 = 0x0010;",
            "const _MEME_POLLNVAL: i16 = 0x0020;",
            "",
        ])
    if need_isatty or gen.uses_read_key:
        terminal_helpers.append("extern \"C\" {")
        if need_isatty:
            terminal_helpers.append("    #[link_name = \"isatty\"] fn _meme_isatty(fd: i32) -> i32;")
        if gen.uses_terminal_size:
            terminal_helpers.append("    #[link_name = \"ioctl\"] fn _meme_ioctl(fd: i32, request: usize, ...) -> i32;")
        if gen.uses_raw_mode:
            terminal_helpers.append("    #[link_name = \"tcgetattr\"] fn _meme_tcgetattr(fd: i32, termios_p: *mut _MemeTermios) -> i32;")
            terminal_helpers.append("    #[link_name = \"tcsetattr\"] fn _meme_tcsetattr(fd: i32, optional_actions: i32, termios_p: *const _MemeTermios) -> i32;")
            terminal_helpers.append("    #[link_name = \"atexit\"] fn _meme_atexit(cb: extern \"C\" fn()) -> i32;")
        if gen.uses_read_key:
            terminal_helpers.append("    #[link_name = \"poll\"] fn _meme_poll(fds: *mut _MemePollFd, nfds: _MemeNfds, timeout: i32) -> i32;")
            terminal_helpers.append("    #[link_name = \"read\"] fn _meme_fd_read(fd: i32, buf: *mut std::ffi::c_void, count: usize) -> isize;")
        terminal_helpers.extend(["}", ""])

    if gen.uses_is_terminal:
        terminal_helpers.extend([
            "fn _meme_is_terminal() -> bool {",
            "    unsafe { _meme_isatty(0) != 0 && _meme_isatty(1) != 0 }",
            "}",
            "",
        ])

    if gen.uses_raw_mode:
        terminal_helpers.extend([
            "static _MEME_RAW_STATE: std::sync::Mutex<Option<_MemeTermios>> = std::sync::Mutex::new(None);",
            "static _MEME_RAW_ATEXIT: std::sync::atomic::AtomicBool = std::sync::atomic::AtomicBool::new(false);",
            "",
            "extern \"C\" fn _meme_exit_raw_mode() {",
            "    let saved = _MEME_RAW_STATE.lock().unwrap_or_else(|e| e.into_inner()).take();",
            "    if let Some(orig) = saved {",
            "        unsafe {",
            "            if _meme_isatty(0) != 0 {",
            "                let _ = _meme_tcsetattr(0, _MEME_TCSAFLUSH, &orig);",
            "            }",
            "        }",
            "    }",
            "}",
            "",
            "fn _meme_enter_raw_mode() {",
            "    let mut guard = _MEME_RAW_STATE.lock().unwrap_or_else(|e| e.into_inner());",
            "    if guard.is_some() {",
            "        return;",
            "    }",
            "    unsafe {",
            "        if _meme_isatty(0) == 0 {",
            "            return;",
            "        }",
            "        let mut orig: _MemeTermios = std::mem::zeroed();",
            "        if _meme_tcgetattr(0, &mut orig) != 0 {",
            "            return;",
            "        }",
            "        let mut raw = orig;",
            "        raw.c_iflag &= !(_MEME_BRKINT | _MEME_ICRNL | _MEME_INPCK | _MEME_ISTRIP | _MEME_IXON);",
            "        raw.c_cflag |= _MEME_CS8;",
            "        raw.c_lflag &= !(_MEME_ECHO | _MEME_ICANON | _MEME_IEXTEN | _MEME_ISIG);",
            "        raw.c_cc[_MEME_VMIN] = 1;",
            "        raw.c_cc[_MEME_VTIME] = 0;",
            "        if _meme_tcsetattr(0, _MEME_TCSAFLUSH, &raw) != 0 {",
            "            return;",
            "        }",
            "        *guard = Some(orig);",
            "        if !_MEME_RAW_ATEXIT.swap(true, std::sync::atomic::Ordering::SeqCst) {",
            "            let _ = _meme_atexit(_meme_exit_raw_mode);",
            "        }",
            "    }",
            "}",
            "",
        ])

    if gen.uses_terminal_size:
        ts_rows = _rust_ident("rows")
        ts_cols = _rust_ident("cols")
        terminal_helpers.extend([
            "fn _meme_terminal_size() -> Option<TerminalSize> {",
            "    let mut ws = _MemeWinsize { ws_row: 0, ws_col: 0, ws_xpixel: 0, ws_ypixel: 0 };",
            "    let ok = unsafe {",
            "        if _meme_isatty(1) != 0 && _meme_ioctl(1, _MEME_TIOCGWINSZ, &mut ws as *mut _MemeWinsize) == 0 && ws.ws_row > 0 && ws.ws_col > 0 {",
            "            true",
            "        } else {",
            "            ws = _MemeWinsize { ws_row: 0, ws_col: 0, ws_xpixel: 0, ws_ypixel: 0 };",
            "            _meme_isatty(0) != 0 && _meme_ioctl(0, _MEME_TIOCGWINSZ, &mut ws as *mut _MemeWinsize) == 0 && ws.ws_row > 0 && ws.ws_col > 0",
            "        }",
            "    };",
            "    if !ok {",
            "        return None;",
            "    }",
            "    Some(TerminalSize {",
            f"        {ts_rows}: ws.ws_row as i64,",
            f"        {ts_cols}: ws.ws_col as i64,",
            "    })",
            "}",
            "",
        ])

    if gen.uses_file_stat:
        fs_size = _rust_ident("size")
        fs_mtime = _rust_ident("mtime")
        fs_ctime = _rust_ident("ctime")
        fs_is_file = _rust_ident("is_file")
        fs_is_dir = _rust_ident("is_dir")
        fs_is_symlink = _rust_ident("is_symlink")
        terminal_helpers.extend([
            "fn _meme_file_stat(path: &str) -> Option<FileStat> {",
            "    use std::os::unix::fs::MetadataExt;",
            "    let p = path.trim();",
            "    if p.is_empty() || p.contains('\\0') {",
            "        return None;",
            "    }",
            "    let meta = std::fs::symlink_metadata(p).ok()?;",
            "    let ft = meta.file_type();",
            "    Some(FileStat {",
            f"        {fs_size}: meta.size() as i64,",
            f"        {fs_mtime}: meta.mtime(),",
            f"        {fs_ctime}: meta.ctime(),",
            f"        {fs_is_file}: ft.is_file(),",
            f"        {fs_is_dir}: ft.is_dir(),",
            f"        {fs_is_symlink}: ft.is_symlink(),",
            "    })",
            "}",
            "",
        ])

    if gen.uses_realpath or gen.uses_path_within:
        terminal_helpers.extend([
            "fn _meme_realpath(path: &str) -> Option<String> {",
            "    let p = path.trim();",
            "    if p.is_empty() || p.contains('\\0') {",
            "        return None;",
            "    }",
            "    std::fs::canonicalize(p).ok().and_then(|pb| pb.to_str().map(|s| s.to_string()))",
            "}",
            "",
        ])

    if gen.uses_path_within:
        terminal_helpers.extend([
            "fn _meme_path_within(path: &str, root: &str) -> bool {",
            "    let (Some(rp), Some(rr)) = (_meme_realpath(path), _meme_realpath(root)) else {",
            "        return false;",
            "    };",
            "    if rp == rr {",
            "        return true;",
            "    }",
            '    if rr == "/" {',
            "        return rp.starts_with('/');",
            "    }",
            "    rp.len() > rr.len() && rp.starts_with(&rr) && rp.as_bytes()[rr.len()] == b'/'",
            "}",
            "",
        ])

    if gen.uses_monotonic_ms:
        terminal_helpers.extend([
            "fn _meme_monotonic_ms() -> i64 {",
            "    static _MEME_MONO_ORIGIN: std::sync::OnceLock<std::time::Instant> = std::sync::OnceLock::new();",
            "    _MEME_MONO_ORIGIN.get_or_init(std::time::Instant::now).elapsed().as_millis() as i64",
            "}",
            "",
        ])

    if gen.uses_read_key:
        terminal_helpers.extend([
            "fn _meme_read_byte(has_timeout: bool, timeout_ms: i64) -> Option<u8> {",
            "    let deadline = if has_timeout {",
            "        let clamped = if timeout_ms < 0 { 0_u64 } else { timeout_ms as u64 };",
            "        std::time::Instant::now().checked_add(std::time::Duration::from_millis(clamped))",
            "    } else {",
            "        None",
            "    };",
            "    loop {",
            "        let wait_ms: i32 = if !has_timeout {",
            "            -1",
            "        } else if let Some(dl) = deadline {",
            "            let now = std::time::Instant::now();",
            "            if now >= dl {",
            "                0",
            "            } else {",
            "                let rem_ns = dl.duration_since(now).as_nanos();",
            "                let rem_ms = rem_ns / 1_000_000 + if rem_ns % 1_000_000 != 0 { 1 } else { 0 };",
            "                if rem_ms > i32::MAX as u128 { i32::MAX } else { rem_ms as i32 }",
            "            }",
            "        } else {",
            "            i32::MAX",
            "        };",
            "        let mut pfd = _MemePollFd { fd: 0, events: _MEME_POLLIN, revents: 0 };",
            "        let pr = unsafe { _meme_poll(&mut pfd, 1, wait_ms) };",
            "        if pr < 0 {",
            "            if std::io::Error::last_os_error().kind() == std::io::ErrorKind::Interrupted {",
            "                if let Some(dl) = deadline {",
            "                    if std::time::Instant::now() >= dl {",
            "                        return None;",
            "                    }",
            "                }",
            "                continue;",
            "            }",
            "            return None;",
            "        }",
            "        if pr == 0 {",
            "            if has_timeout {",
            "                match deadline {",
            "                    Some(dl) if std::time::Instant::now() < dl => continue,",
            "                    None => continue,",
            "                    _ => {}",
            "                }",
            "            }",
            "            return None;",
            "        }",
            "        if (pfd.revents & (_MEME_POLLERR | _MEME_POLLNVAL)) != 0 || ((pfd.revents & _MEME_POLLHUP) != 0 && (pfd.revents & _MEME_POLLIN) == 0) {",
            "            return None;",
            "        }",
            "        let mut b: u8 = 0;",
            "        let n = unsafe { _meme_fd_read(0, &mut b as *mut u8 as *mut std::ffi::c_void, 1) };",
            "        if n == 1 {",
            "            return Some(b);",
            "        }",
            "        if n == 0 {",
            "            return None;",
            "        }",
            "        let kind = std::io::Error::last_os_error().kind();",
            "        if kind == std::io::ErrorKind::Interrupted || kind == std::io::ErrorKind::WouldBlock {",
            "            if let Some(dl) = deadline {",
            "                if std::time::Instant::now() >= dl {",
            "                    return None;",
            "                }",
            "            }",
            "            continue;",
            "        }",
            "        return None;",
            "    }",
            "}",
            "",
            "fn _meme_read_key(has_timeout: bool, timeout_ms: i64) -> Option<String> {",
            "    let b0 = _meme_read_byte(has_timeout, timeout_ms)?;",
            "    if b0 == 0x0D || b0 == 0x0A { return Some(String::from(\"enter\")); }",
            "    if b0 == 0x09 { return Some(String::from(\"tab\")); }",
            "    if b0 == 0x7F || b0 == 0x08 { return Some(String::from(\"backspace\")); }",
            "    if b0 == 0x00 { return Some(String::from(\"ctrl+space\")); }",
            "    if (0x01..=0x1A).contains(&b0) {",
            "        let mut s = String::with_capacity(6);",
            "        s.push_str(\"ctrl+\");",
            "        s.push((b0 + 0x60) as char);",
            "        return Some(s);",
            "    }",
            "    if b0 == 0x1B {",
            "        let b1 = match _meme_read_byte(true, 25) {",
            "            Some(b) => b,",
            "            None => return Some(String::from(\"escape\")),",
            "        };",
            "        if b1 == 0x5B {",
            "            let mut seq = [0_u8; 16];",
            "            let mut slen: usize = 0;",
            "            seq[slen] = 0x5B;",
            "            slen += 1;",
            "            while slen < 16 {",
            "                let nb = match _meme_read_byte(true, 25) {",
            "                    Some(b) => b,",
            "                    None => break,",
            "                };",
            "                seq[slen] = nb;",
            "                slen += 1;",
            "                if (0x40..=0x7E).contains(&nb) {",
            "                    break;",
            "                }",
            "            }",
            "            if slen == 1 {",
            "                return Some(String::from(\"alt+[\"));",
            "            }",
            "            let name = match &seq[..slen] {",
            *[f'                b"{seq}" => "{name}",' for seq, name in CSI_KEY_TABLE],
            "                _ => \"unknown\",",
            "            };",
            "            return Some(String::from(name));",
            "        }",
            "        if b1 == 0x4F {",
            f"            let b2 = match _meme_read_byte(true, {READ_KEY_ESC_TIMEOUT_MS}) {{",
            "                Some(b) => b,",
            "                None => return Some(String::from(\"alt+O\")),",
            "            };",
            "            let name = match b2 {",
            *[f"                b'{ch}' => \"{name}\"," for ch, name in SS3_KEY_TABLE],
            "                _ => \"unknown\",",
            "            };",
            "            return Some(String::from(name));",
            "        }",
            "        if (0x20..=0x7E).contains(&b1) {",
            "            let mut s = String::with_capacity(5);",
            "            s.push_str(\"alt+\");",
            "            s.push(b1 as char);",
            "            return Some(s);",
            "        }",
            "        return Some(String::from(\"unknown\"));",
            "    }",
            "    if (0x20..=0x7E).contains(&b0) {",
            "        return Some((b0 as char).to_string());",
            "    }",
            "    if (0xC2..=0xF4).contains(&b0) {",
            "        let need: usize = if b0 <= 0xDF { 2 } else if b0 <= 0xEF { 3 } else { 4 };",
            "        let mut ubuf = [0_u8; 4];",
            "        ubuf[0] = b0;",
            "        for i in 1..need {",
            "            let nb = match _meme_read_byte(true, 25) {",
            "                Some(b) if (b & 0xC0) == 0x80 => b,",
            "                _ => return Some(String::from(\"unknown\")),",
            "            };",
            "            ubuf[i] = nb;",
            "        }",
            "        return match std::str::from_utf8(&ubuf[..need]) {",
            "            Ok(s) => Some(s.to_string()),",
            "            Err(_) => Some(String::from(\"unknown\")),",
            "        };",
            "    }",
            "    Some(String::from(\"unknown\"))",
            "}",
            "",
        ])

    if gen.uses_sleep_ms:
        terminal_helpers.extend([
            "fn _meme_sleep_ms(ms: i64) {",
            "    if ms <= 0 {",
            "        return;",
            "    }",
            "    std::thread::sleep(std::time::Duration::from_millis(ms as u64));",
            "}",
            "",
        ])

    if gen.uses_math_helpers:
        terminal_helpers.extend([
            "fn _meme_check_i64(r: f64, name: &str) -> i64 {",
            "    if !r.is_finite() || r < -9223372036854775808.0 || r >= 9223372036854775808.0 {",
            "        println!(\"Error: {} requires finite value in Int range\", name);",
            "        std::process::exit(1);",
            "    }",
            "    r as i64",
            "}",
            "fn _meme_int_of(x: f64) -> i64 { _meme_check_i64(x, \"int of\") }",
            "fn _meme_floor(x: f64) -> i64 { _meme_check_i64(x.floor(), \"floor\") }",
            "fn _meme_ceil(x: f64) -> i64 { _meme_check_i64(x.ceil(), \"ceil\") }",
            "fn _meme_round(x: f64) -> i64 { _meme_check_i64(x.round(), \"round\") }",
            "fn _meme_abs_int(x: i64) -> i64 {",
            "    if x == i64::MIN { println!(\"Error: integer overflow in abs\"); std::process::exit(1); }",
            "    x.abs()",
            "}",
            "fn _meme_min_float(a: f64, b: f64) -> f64 {",
            "    if a.is_nan() { return a; }",
            "    if b.is_nan() { return b; }",
            "    if a == 0.0 && b == 0.0 { return if a.is_sign_negative() { a } else { b }; }",
            "    if a < b { a } else { b }",
            "}",
            "fn _meme_max_float(a: f64, b: f64) -> f64 {",
            "    if a.is_nan() { return a; }",
            "    if b.is_nan() { return b; }",
            "    if a == 0.0 && b == 0.0 { return if a.is_sign_negative() { b } else { a }; }",
            "    if a > b { a } else { b }",
            "}",
            "fn _meme_clamp_int(x: i64, lo: i64, hi: i64) -> i64 {",
            "    if lo > hi { println!(\"Error: clamp requires low <= high\"); std::process::exit(1); }",
            "    if x < lo { lo } else if x > hi { hi } else { x }",
            "}",
            "fn _meme_clamp_float(x: f64, lo: f64, hi: f64) -> f64 {",
            "    if lo.is_nan() || hi.is_nan() || lo > hi { println!(\"Error: clamp requires low <= high\"); std::process::exit(1); }",
            "    if x < lo { lo } else if x > hi { hi } else { x }",
            "}",
            "fn _meme_sqrt(x: f64) -> f64 {",
            "    if x.is_nan() || x < 0.0 { println!(\"Error: sqrt requires non-negative value\"); std::process::exit(1); }",
            "    x.sqrt()",
            "}",
            "fn _meme_log(x: f64) -> f64 {",
            "    if x.is_nan() || x <= 0.0 { println!(\"Error: log requires positive value\"); std::process::exit(1); }",
            "    x.ln()",
            "}",
            "fn _meme_pow(a: f64, b: f64) -> f64 {",
            "    if a.is_nan() || b.is_nan() || (a == 0.0 && b < 0.0) || (a < 0.0 && (b.is_infinite() || b.floor() != b)) {",
            "        println!(\"Error: pow domain or range error\"); std::process::exit(1);",
            "    }",
            "    let r = a.powf(b);",
            "    if !r.is_finite() { println!(\"Error: pow domain or range error\"); std::process::exit(1); }",
            "    r",
            "}",
            "fn _meme_exp(x: f64) -> f64 {",
            "    if x.is_nan() { println!(\"Error: exp overflow or domain error\"); std::process::exit(1); }",
            "    let r = x.exp();",
            "    if !r.is_finite() { println!(\"Error: exp overflow or domain error\"); std::process::exit(1); }",
            "    r",
            "}",
            "fn _meme_hypot(a: f64, b: f64) -> f64 {",
            "    let r = a.hypot(b);",
            "    if !r.is_finite() { println!(\"Error: hypot overflow\"); std::process::exit(1); }",
            "    r",
            "}",
            "",
        ])

    out = preamble + record_blocks + process_helpers + terminal_helpers + fn_blocks + ["fn main() {"] + main_lines + ["}", ""]
    return "\n".join(out)

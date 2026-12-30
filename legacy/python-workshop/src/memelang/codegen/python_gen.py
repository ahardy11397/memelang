"""Deterministic Python 3 code generator for Memelang ProgramIR."""

from __future__ import annotations

import json
import keyword

from memelang.codegen.base import (
    BaseGen,
    CSI_KEY_TABLE,
    READ_KEY_CSI_MAX_LEN,
    READ_KEY_ESC_TIMEOUT_MS,
    SS3_KEY_TABLE,
    _get_transitive_json_records,
    _map_types_of,
    _set_type_of,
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


def _py_ident(name: str) -> str:
    validate_ident(name)
    return f"meme_{name}" if keyword.iskeyword(name) or name.startswith("_meme_") or name == "main" else name


class _PyGen(BaseGen):
    def __init__(self) -> None:
        self.uses_random = False
        self.uses_csprng = False
        self.uses_bytes = False
        self.uses_base64 = False
        self.uses_fbuf = False
        self.uses_fbuf_bytes = False
        self.uses_sha256_file = False
        self.uses_math = False
        self.uses_json_io = False
        self.uses_file_io = False
        self.uses_list_remove = False
        self.uses_parse_int_or_else = False
        self.uses_is_digit = False
        self.uses_is_letter = False
        self.uses_is_upper = False
        self.uses_is_lower = False
        self.uses_format_float = False
        self.uses_number_of = False
        self.uses_character_of = False
        self.uses_sha256 = False
        self.uses_time = False
        self.uses_env = False
        self.uses_argv = False
        self.uses_assert = False
        self.uses_stderr = False
        self.uses_input = False
        self.uses_input_helpers = False
        self.uses_str_split = False
        self.uses_char_at = False
        self.uses_dataclass = False
        self.uses_optional_helpers = False
        self.uses_json_records = False
        self.uses_json_write = False
        self.uses_run_command = False
        self.uses_run_interactive = False
        self.uses_current_dir = False
        self.uses_change_dir = False
        self.uses_set_env_var = False
        self.uses_read_line_opt = False
        self.uses_raw_mode = False
        self.uses_is_terminal = False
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
        self.symbols: dict[str, MemeType] = {}
        self.func_returns: dict[str, MemeType] = {}
        self.records: dict[str, dict[str, MemeType]] = {}

    def _emit_opt_or_else(
        self, call: str, default_val: IRExpr | None, scope: dict[str, MemeType]
    ) -> str:
        if default_val is not None and not isinstance(default_val, OptionalNoneExpr):
            self.uses_optional_helpers = True
            d = self.gen_expr(default_val, scope)
            return f"_meme_unwrap_or_else({call}, lambda: {d})"
        return call

    def _copy_bytes_expr(
        self, expr: IRExpr, scope: dict[str, MemeType], expected_type: str | None = None
    ) -> str:
        code = self.gen_expr(expr, scope)
        if (expected_type == "Bytes" or self.infer_type(expr, scope) == "Bytes") and not isinstance(
            expr, (EmptyBytesExpr, BytesOfSizeExpr, BytesFromStringExpr, BytesFromListExpr, BytesSliceExpr, BytesFromFloatBufferExpr)
        ):
            return f"_meme_builtins.bytearray({code})"
        if (expected_type == "FloatBuffer" or self.infer_type(expr, scope) == "FloatBuffer") and not isinstance(
            expr, (EmptyFloatBufferExpr, FloatBufferOfSizeExpr, FloatBufferFromListExpr, FloatBufferSliceExpr)
        ):
            self.uses_fbuf = True
            return f"_meme_array.array('d', {code})"
        return code

    def gen_expr(self, expr: IRExpr, scope: dict[str, MemeType]) -> str:
        if isinstance(expr, LiteralExpr):
            if expr.data_type == "Bool":
                return "True" if expr.value else "False"
            return repr(expr.value)

        if isinstance(expr, ListLiteralExpr):
            inner = ", ".join(self._copy_bytes_expr(e, scope, expr.element_type) for e in expr.elements)
            return f"[{inner}]"

        if isinstance(expr, VarRefExpr):
            return _py_ident(expr.name)

        if isinstance(expr, RandomIntExpr):
            self.uses_random = True
            return f"_meme_rand_int({self.gen_expr(expr.min_val, scope)}, {self.gen_expr(expr.max_val, scope)})"

        if isinstance(expr, RandomListExpr):
            self.uses_random = True
            c = self.gen_expr(expr.count, scope)
            lo = self.gen_expr(expr.min_val, scope)
            hi = self.gen_expr(expr.max_val, scope)
            return f"[_meme_rand_int({lo}, {hi}) for _ in _meme_builtins.range({c})]"

        if isinstance(expr, UnaryOpExpr):
            if expr.op == "not":
                return f"(not {self.gen_expr(expr.operand, scope)})"
            return f"(-{self.gen_expr(expr.operand, scope)})"

        if isinstance(expr, BinaryOpExpr):
            left = self.gen_expr(expr.left, scope)
            right = self.gen_expr(expr.right, scope)
            left_t = self.infer_type(expr.left, scope)
            if expr.op in ("/", "//") and left_t == "Int":
                self.uses_math = True
                return f"_meme_int_div({left}, {right})"
            if expr.op == "%" and left_t == "Int":
                self.uses_math = True
                return f"_meme_int_mod({left}, {right})"
            if expr.op == "%" and left_t == "Float":
                self.uses_math = True
                return f"_meme_math.fmod({left}, {right})"
            return f"({left} {expr.op} {right})"

        if isinstance(expr, ListLengthExpr):
            return f"_meme_builtins.len({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, ListIndexExpr):
            if self.infer_type(expr.target, scope) == "Bytes":
                self.uses_bytes = True
                return f"_meme_bytes_get({self.gen_expr(expr.target, scope)}, {self.gen_expr(expr.index, scope)})"
            if self.infer_type(expr.target, scope) == "FloatBuffer":
                self.uses_fbuf = True
                return f"_meme_fbuf_get({self.gen_expr(expr.target, scope)}, {self.gen_expr(expr.index, scope)})"
            return f"{self.gen_expr(expr.target, scope)}[{self.gen_expr(expr.index, scope)}]"

        if isinstance(expr, CallExpr):
            args = ", ".join(self._copy_bytes_expr(a, scope) for a in expr.args)
            return f"{_py_ident(expr.func_name)}({args})"

        if isinstance(expr, ReadInputExpr):
            self.uses_input = True
            raw = f"_meme_read_line({repr(expr.prompt)})"
            if expr.target_type == "Int":
                self.uses_input_helpers = True
                return f"_meme_parse_int({raw})"
            if expr.target_type == "Float":
                self.uses_input_helpers = True
                return f"_meme_parse_float({raw})"
            if expr.target_type == "Bool":
                return f"({raw}.strip().lower() in ('true', '1', 'yes'))"
            return raw

        if isinstance(expr, StrEndsWithExpr):
            tgt = self.gen_expr(expr.target, scope)
            suf = self.gen_expr(expr.suffix, scope)
            return f"({tgt}.strip().lower().endswith({suf}.lower()))"

        if isinstance(expr, StrStartsWithExpr):
            tgt = self.gen_expr(expr.target, scope)
            pre = self.gen_expr(expr.prefix, scope)
            return f"({tgt}.startswith({pre}))"

        if isinstance(expr, StrContainsExpr):
            tgt = self.gen_expr(expr.target, scope)
            sub = self.gen_expr(expr.substring, scope)
            return f"({sub} in {tgt})"

        if isinstance(expr, StringReplaceExpr):
            tgt = self.gen_expr(expr.target, scope)
            old_s = self.gen_expr(expr.old, scope)
            new_s = self.gen_expr(expr.new, scope)
            return f"{tgt}.replace({old_s}, {new_s})"

        if isinstance(expr, StringUpperExpr):
            return f"{self.gen_expr(expr.target, scope)}.upper()"

        if isinstance(expr, StringLowerExpr):
            return f"{self.gen_expr(expr.target, scope)}.lower()"

        if isinstance(expr, StringTrimExpr):
            return f"{self.gen_expr(expr.target, scope)}.strip()"

        if isinstance(expr, Sha256Expr):
            self.uses_sha256 = True
            tgt_code = self.gen_expr(expr.target, scope)
            if self.infer_type(expr.target, scope) == "Bytes":
                return f"_meme_hashlib.sha256({tgt_code}).hexdigest()"
            return f"_meme_hashlib.sha256(({tgt_code}).encode('utf-8')).hexdigest()"

        if isinstance(expr, StringSplitExpr):
            self.uses_str_split = True
            return f"_meme_str_split({self.gen_expr(expr.target, scope)}, {self.gen_expr(expr.separator, scope)})"

        if isinstance(expr, StringJoinExpr):
            return f"({self.gen_expr(expr.separator, scope)}).join({self.gen_expr(expr.items, scope)})"

        if isinstance(expr, StringIndexOfExpr):
            return f"{self.gen_expr(expr.target, scope)}.find({self.gen_expr(expr.substring, scope)})"

        if isinstance(expr, StringCharAtExpr):
            self.uses_char_at = True
            return f"_meme_char_at({self.gen_expr(expr.target, scope)}, {self.gen_expr(expr.index, scope)})"

        if isinstance(expr, StringLengthExpr):
            return f"_meme_builtins.len({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, StringSliceExpr):
            tgt = self.gen_expr(expr.target, scope)
            s = self.gen_expr(expr.start, scope)
            e = self.gen_expr(expr.end, scope)
            return f"{tgt}[_meme_builtins.int({s}):_meme_builtins.int({e})]"

        if isinstance(expr, ParseIntExpr):
            self.uses_input_helpers = True
            return f"_meme_parse_int({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, ParseIntOrDefaultExpr):
            self.uses_parse_int_or_else = True
            tgt = self.gen_expr(expr.target, scope)
            dflt = self.gen_expr(expr.default_val, scope)
            return f"_meme_parse_int_or_else({tgt}, lambda: {dflt})"

        if isinstance(expr, IsDigitExpr):
            self.uses_is_digit = True
            return f"_meme_is_digit({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, IsLetterExpr):
            self.uses_is_letter = True
            return f"_meme_is_letter({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, IsUpperExpr):
            self.uses_is_upper = True
            return f"_meme_is_upper({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, IsLowerExpr):
            self.uses_is_lower = True
            return f"_meme_is_lower({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, FormatIntExpr):
            return f"_meme_builtins.str({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, FormatFloatExpr):
            self.uses_format_float = True
            self.uses_math = True
            return f"_meme_format_float({self.gen_expr(expr.target, scope)}, {self.gen_expr(expr.decimals, scope)})"

        if isinstance(expr, FloatOfExpr):
            return f"_meme_builtins.float({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, IntOfExpr):
            self.uses_math = True
            self.uses_math_helpers = True
            return f"_meme_int_of({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, MathConstExpr):
            self.uses_math = True
            return "_meme_math.pi"

        if isinstance(expr, MathFuncExpr):
            self.uses_math = True
            fn = expr.func
            arg_codes = [self.gen_expr(a, scope) for a in expr.args]
            if fn == "abs":
                at = self.infer_type(expr.args[0], scope)
                if at == "Int":
                    self.uses_math_helpers = True
                    return f"_meme_abs_int({arg_codes[0]})"
                return f"_meme_builtins.abs({arg_codes[0]})"
            if fn in ("min", "max"):
                at = self.infer_type(expr.args[0], scope)
                if at == "Int":
                    return f"_meme_builtins.{fn}({arg_codes[0]}, {arg_codes[1]})"
                self.uses_math_helpers = True
                return f"_meme_{fn}_float({arg_codes[0]}, {arg_codes[1]})"
            if fn == "clamp":
                self.uses_math_helpers = True
                at = self.infer_type(expr.args[0], scope)
                helper = "_meme_clamp_int" if at == "Int" else "_meme_clamp_float"
                return f"{helper}({arg_codes[0]}, {arg_codes[1]}, {arg_codes[2]})"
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
                return f"_meme_math.{fn}({arg_codes[0]})"
            if fn == "atan2":
                return f"_meme_math.atan2({arg_codes[0]}, {arg_codes[1]})"
            raise ValueError(f"Unsupported math function: {fn}")

        if isinstance(expr, NumberOfExpr):
            self.uses_number_of = True
            return f"_meme_number_of({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, CharacterOfExpr):
            self.uses_character_of = True
            return f"_meme_character_of({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, CurrentEpochExpr):
            self.uses_time = True
            return "_meme_builtins.int(_meme_time.time())"

        if isinstance(expr, EnvVarExpr):
            self.uses_env = True
            v = self.gen_expr(expr.var_name, scope)
            return self._emit_opt_or_else(f"_meme_os.environ.get({v})", expr.default_val, scope)

        if isinstance(expr, ReadJsonListExpr):
            if expr.element_type not in ("Int", "Float", "String", "Bool"):
                raise ValueError(f"Unsupported ReadJsonList element type: {expr.element_type!r}")
            self.uses_json_io = True
            if expr.default_val is not None:
                call = f"_meme_read_json_list_opt({self.gen_expr(expr.filepath, scope)}, {repr(expr.element_type)})"
                return self._emit_opt_or_else(call, expr.default_val, scope)
            return f"_meme_read_json_list({self.gen_expr(expr.filepath, scope)}, {repr(expr.element_type)})"

        if isinstance(expr, ReadJsonRecordExpr):
            self.uses_json_records = True
            self.json_records_read.add(expr.record_name)
            p = self.gen_expr(expr.filepath, scope)
            call = f"_meme_read_json_record_{_py_ident(expr.record_name)}({p})"
            return self._emit_opt_or_else(call, expr.default_val, scope)

        if isinstance(expr, ReadJsonRecordsExpr):
            self.uses_json_records = True
            self.json_record_lists_read.add(expr.record_name)
            p = self.gen_expr(expr.filepath, scope)
            call = f"_meme_read_json_records_{_py_ident(expr.record_name)}({p})"
            return self._emit_opt_or_else(call, expr.default_val, scope)

        if isinstance(expr, FileExistsExpr):
            self.uses_file_io = True
            return f"_meme_file_exists({self.gen_expr(expr.filepath, scope)})"

        if isinstance(expr, ReadFileStringExpr):
            self.uses_file_io = True
            if expr.default_val is not None:
                call = f"_meme_read_file_string_opt({self.gen_expr(expr.filepath, scope)})"
                return self._emit_opt_or_else(call, expr.default_val, scope)
            return f"_meme_read_file_string({self.gen_expr(expr.filepath, scope)})"

        if isinstance(expr, ReadFileLinesExpr):
            self.uses_file_io = True
            if expr.default_val is not None:
                call = f"_meme_read_file_lines_opt({self.gen_expr(expr.filepath, scope)})"
                return self._emit_opt_or_else(call, expr.default_val, scope)
            return f"_meme_read_file_lines({self.gen_expr(expr.filepath, scope)})"

        if isinstance(expr, ListFilesExpr):
            self.uses_file_io = True
            return f"_meme_list_files({self.gen_expr(expr.path, scope)})"

        if isinstance(expr, ArgCountExpr):
            self.uses_argv = True
            return "_meme_builtins.len(_meme_sys.argv)"

        if isinstance(expr, ArgAtExpr):
            self.uses_argv = True
            return f"_meme_arg_at({self.gen_expr(expr.index, scope)})"

        if isinstance(expr, RecordLiteralExpr):
            r_schema = self.records.get(expr.record_name, {})
            fields_code = ", ".join(
                f"{_py_ident(f.name)}={self._copy_bytes_expr(f.value, scope, r_schema.get(f.name))}"
                for f in expr.fields
            )
            return f"{_py_ident(expr.record_name)}({fields_code})"

        if isinstance(expr, RecordFieldExpr):
            return f"{self.gen_expr(expr.target, scope)}.{_py_ident(expr.field_name)}"

        if isinstance(expr, MapLiteralExpr):
            if not expr.entries:
                return "{}"
            entries_code = ", ".join(
                f"{self.gen_expr(e.key, scope)}: {self._copy_bytes_expr(e.value, scope, expr.value_type)}"
                for e in expr.entries
            )
            return f"{{{entries_code}}}"

        if isinstance(expr, MapGetExpr):
            tgt = self.gen_expr(expr.target, scope)
            k = self.gen_expr(expr.key, scope)
            if expr.default_val is not None:
                def_val = self.gen_expr(expr.default_val, scope)
                return f"({tgt}.get({k}, {def_val}))"
            return f"{tgt}[{k}]"

        if isinstance(expr, MapHasKeyExpr):
            k = self.gen_expr(expr.key, scope)
            tgt = self.gen_expr(expr.target, scope)
            return f"({k} in {tgt})"

        if isinstance(expr, OptionalNoneExpr):
            return "None"

        if isinstance(expr, OptionalWrapExpr):
            return self._copy_bytes_expr(expr.value, scope)

        if isinstance(expr, OptionalIsNothingExpr):
            tgt = self.gen_expr(expr.target, scope)
            if expr.negated:
                return f"({tgt} is not None)"
            return f"({tgt} is None)"

        if isinstance(expr, OptionalUnwrapExpr):
            self.uses_optional_helpers = True
            return f"_meme_unwrap({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, OptionalUnwrapOrDefaultExpr):
            self.uses_optional_helpers = True
            tgt = self.gen_expr(expr.target, scope)
            dflt = self.gen_expr(expr.default_val, scope)
            return f"_meme_unwrap_or_else({tgt}, lambda: {dflt})"

        if isinstance(expr, EmptySetExpr):
            return "_meme_builtins.set()"

        if isinstance(expr, SetLiteralExpr):
            if not expr.elements:
                return "_meme_builtins.set()"
            elems = ", ".join(self.gen_expr(e, scope) for e in expr.elements)
            return f"_meme_builtins.set([{elems}])"

        if isinstance(expr, SetContainsExpr):
            return f"({self.gen_expr(expr.value, scope)} in {self.gen_expr(expr.target, scope)})"

        if isinstance(expr, SetLengthExpr):
            return f"_meme_builtins.len({self.gen_expr(expr.target, scope)})"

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
            call = f"_meme_read_line_opt({repr(expr.prompt)})"
            return self._emit_opt_or_else(call, expr.default_val, scope)

        if isinstance(expr, IsTerminalExpr):
            self.uses_is_terminal = True
            return "_meme_is_terminal()"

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
            return "_meme_builtins.bytearray()"

        if isinstance(expr, BytesOfSizeExpr):
            self.uses_bytes = True
            return f"_meme_bytes_of_size({self.gen_expr(expr.size, scope)})"

        if isinstance(expr, BytesFromStringExpr):
            self.uses_bytes = True
            return f"_meme_builtins.bytearray(({self.gen_expr(expr.target, scope)}).encode('utf-8'))"

        if isinstance(expr, BytesFromListExpr):
            self.uses_bytes = True
            return f"_meme_bytes_from_list({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, StringFromBytesExpr):
            self.uses_bytes = True
            return f"_meme_string_from_bytes({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, BytesToHexExpr):
            self.uses_bytes = True
            return f"({self.gen_expr(expr.target, scope)}).hex()"

        if isinstance(expr, BytesLengthExpr):
            self.uses_bytes = True
            return f"_meme_builtins.len({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, BytesSliceExpr):
            self.uses_bytes = True
            return f"_meme_bytes_slice({self.gen_expr(expr.target, scope)}, {self.gen_expr(expr.start, scope)}, {self.gen_expr(expr.end, scope)})"

        if isinstance(expr, Sha256FileExpr):
            self.uses_file_io = True
            self.uses_sha256 = True
            self.uses_sha256_file = True
            return f"_meme_sha256_file({self.gen_expr(expr.filepath, scope)})"

        if isinstance(expr, ReadFileBytesExpr):
            self.uses_file_io = True
            self.uses_bytes = True
            return f"_meme_read_file_bytes({self.gen_expr(expr.filepath, scope)})"

        if isinstance(expr, ReadFileBytesChunkExpr):
            self.uses_file_io = True
            self.uses_bytes = True
            return (
                f"_meme_read_file_bytes_chunk({self.gen_expr(expr.count, scope)}, "
                f"{self.gen_expr(expr.filepath, scope)}, {self.gen_expr(expr.offset, scope)})"
            )

        if isinstance(expr, Base64EncodeExpr):
            self.uses_bytes = True
            self.uses_base64 = True
            return f"_meme_base64_encode({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, Base64DecodeExpr):
            self.uses_bytes = True
            self.uses_base64 = True
            return f"_meme_base64_decode({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, EmptyFloatBufferExpr):
            self.uses_fbuf = True
            return "_meme_array.array('d')"

        if isinstance(expr, FloatBufferOfSizeExpr):
            self.uses_fbuf = True
            return f"_meme_fbuf_of_size({self.gen_expr(expr.size, scope)})"

        if isinstance(expr, FloatBufferFromListExpr):
            self.uses_fbuf = True
            return f"_meme_fbuf_from_list({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, ListFromFloatBufferExpr):
            self.uses_fbuf = True
            return f"_meme_builtins.list({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, BytesFromFloatBufferExpr):
            self.uses_bytes = True
            self.uses_fbuf = True
            self.uses_fbuf_bytes = True
            return f"_meme_bytes_from_fbuf({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, FloatBufferFromBytesExpr):
            self.uses_bytes = True
            self.uses_fbuf = True
            self.uses_fbuf_bytes = True
            return f"_meme_fbuf_from_bytes({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, FloatBufferLengthExpr):
            self.uses_fbuf = True
            return f"_meme_builtins.len({self.gen_expr(expr.target, scope)})"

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
                return "_meme_read_key(None)"
            return f"_meme_read_key({self.gen_expr(expr.timeout_ms, scope)})"

        raise TypeError(f"Unsupported IRExpr: {type(expr)!r}")

    def gen_stmt(
        self, stmt: IRStatement, scope: dict[str, MemeType], indent: int = 0
    ) -> list[str]:
        pad = "    " * indent

        if isinstance(stmt, VarDeclStmt):
            val_code = self.gen_expr(stmt.value, scope)
            if isinstance(stmt.value, VarRefExpr) and stmt.var_type.startswith("List<"):
                val_code = f"_meme_builtins.list({val_code})"
            elif stmt.var_type == "Bytes" and not isinstance(stmt.value, (EmptyBytesExpr, BytesOfSizeExpr, BytesFromStringExpr, BytesFromListExpr, BytesSliceExpr, BytesFromFloatBufferExpr)):
                val_code = f"_meme_builtins.bytearray({val_code})"
            elif stmt.var_type == "FloatBuffer" and not isinstance(stmt.value, (EmptyFloatBufferExpr, FloatBufferOfSizeExpr, FloatBufferFromListExpr, FloatBufferSliceExpr)):
                self.uses_fbuf = True
                val_code = f"_meme_array.array('d', {val_code})"
            scope[stmt.name] = stmt.var_type
            return [f"{pad}{_py_ident(stmt.name)} = {val_code}"]

        if isinstance(stmt, AssignStmt):
            val_code = self.gen_expr(stmt.value, scope)
            if isinstance(stmt.value, VarRefExpr) and scope.get(stmt.name, "").startswith("List<"):
                val_code = f"_meme_builtins.list({val_code})"
            elif scope.get(stmt.name) == "Bytes" and not isinstance(stmt.value, (EmptyBytesExpr, BytesOfSizeExpr, BytesFromStringExpr, BytesFromListExpr, BytesSliceExpr, BytesFromFloatBufferExpr)):
                val_code = f"_meme_builtins.bytearray({val_code})"
            elif scope.get(stmt.name) == "FloatBuffer" and not isinstance(stmt.value, (EmptyFloatBufferExpr, FloatBufferOfSizeExpr, FloatBufferFromListExpr, FloatBufferSliceExpr)):
                self.uses_fbuf = True
                val_code = f"_meme_array.array('d', {val_code})"
            return [f"{pad}{_py_ident(stmt.name)} = {val_code}"]

        if isinstance(stmt, CompoundAssignStmt):
            tgt = _py_ident(stmt.target)
            val_code = self.gen_expr(stmt.value, scope)
            if stmt.operator == "/" and scope.get(stmt.target, "Int") == "Int":
                self.uses_math = True
                return [f"{pad}{tgt} = _meme_int_div({tgt}, {val_code})"]
            return [f"{pad}{tgt} = ({tgt} {stmt.operator} {val_code})"]

        if isinstance(stmt, SortCollectionStmt):
            rev = "True" if stmt.direction == "descending" else "False"
            return [f"{pad}{_py_ident(stmt.target)}.sort(reverse={rev})"]

        if isinstance(stmt, ClampCollectionStmt):
            tgt = _py_ident(stmt.target)
            lo = self.gen_expr(stmt.min_val, scope)
            hi = self.gen_expr(stmt.max_val, scope)
            return [
                f"{pad}{tgt} = [_meme_builtins.min(_meme_builtins.max(_x, {lo}), {hi}) for _x in {tgt}]"
            ]

        if isinstance(stmt, FilterCollectionStmt):
            tgt = _py_ident(stmt.target)
            iv = _py_ident(stmt.item_var)
            sub = dict(scope)
            col_t = scope.get(stmt.target, "List<Int>")
            sub[stmt.item_var] = col_t[5:-1] if col_t.startswith("List<") else "Int"  # type: ignore[assignment]
            pred = self.gen_expr(stmt.predicate, sub)
            return [
                f"{pad}{tgt} = [{iv} for {iv} in {tgt} if {pred}]"
            ]

        if isinstance(stmt, ListAppendStmt):
            tgt_t = scope.get(stmt.target, "")
            el_t = tgt_t[5:-1] if tgt_t.startswith("List<") else None
            return [f"{pad}{_py_ident(stmt.target)}.append({self._copy_bytes_expr(stmt.value, scope, el_t)})"]

        if isinstance(stmt, ListInsertStmt):
            tgt_t = scope.get(stmt.target, "")
            el_t = tgt_t[5:-1] if tgt_t.startswith("List<") else None
            return [
                f"{pad}{_py_ident(stmt.target)}.insert({self.gen_expr(stmt.index, scope)}, {self._copy_bytes_expr(stmt.value, scope, el_t)})"
            ]

        if isinstance(stmt, ListSetIndexStmt):
            tgt = _py_ident(stmt.target)
            idx = self.gen_expr(stmt.index, scope)
            tgt_t = scope.get(stmt.target, "")
            if tgt_t == "Bytes":
                val = self.gen_expr(stmt.value, scope)
                self.uses_bytes = True
                return [f"{pad}_meme_bytes_set({tgt}, {idx}, {val})"]
            if tgt_t == "FloatBuffer":
                val = self.gen_expr(stmt.value, scope)
                self.uses_fbuf = True
                return [f"{pad}_meme_fbuf_set({tgt}, {idx}, {val})"]
            el_t = tgt_t[5:-1] if tgt_t.startswith("List<") else None
            val = self._copy_bytes_expr(stmt.value, scope, el_t)
            if stmt.nested_index is not None:
                nidx = self.gen_expr(stmt.nested_index, scope)
                return [f"{pad}{tgt}[_meme_builtins.int({idx})][_meme_builtins.int({nidx})] = {val}"]
            return [f"{pad}{tgt}[_meme_builtins.int({idx})] = {val}"]

        if isinstance(stmt, ListRemoveStmt):
            self.uses_list_remove = True
            tgt = _py_ident(stmt.target)
            if stmt.index is not None:
                idx = self.gen_expr(stmt.index, scope)
                return [f"{pad}_meme_list_remove({tgt}, {idx})"]
            return [f"{pad}_meme_list_remove_last({tgt})"]

        if isinstance(stmt, FailStmt):
            return [
                f"{pad}_meme_builtins.print(_meme_fmt({self.gen_expr(stmt.message, scope)}))",
                f"{pad}raise _meme_builtins.SystemExit(1)",
            ]

        if isinstance(stmt, ExitStmt):
            return [
                f"{pad}raise _meme_builtins.SystemExit(_meme_builtins.int({self.gen_expr(stmt.code, scope)}) & 0xFF)"
            ]

        if isinstance(stmt, AssertStmt):
            self.uses_assert = True
            cond = self.gen_expr(stmt.condition, scope)
            line = stmt.source_line if stmt.source_line is not None else 1
            src_text = stmt.source_text if getattr(stmt, "source_text", None) else format_expr(stmt.condition)
            escaped_src = json.dumps(src_text)
            return [
                f"{pad}if not ({cond}):",
                f'{pad}    _meme_sys.stderr.write("ASSERT FAILED line " + _meme_builtins.str({line}) + ": " + {escaped_src} + "\\n")',
                f"{pad}    raise _meme_builtins.SystemExit(1)",
            ]

        if isinstance(stmt, PrintStmt):
            parts = ", ".join(f"_meme_fmt({self.gen_expr(e, scope)})" for e in stmt.expressions)
            return [f"{pad}_meme_builtins.print({parts})"]

        if isinstance(stmt, PrintErrorStmt):
            self.uses_stderr = True
            parts = ", ".join(f"_meme_fmt({self.gen_expr(e, scope)})" for e in stmt.expressions)
            return [f"{pad}_meme_builtins.print({parts}, file=_meme_sys.stderr)"]

        if isinstance(stmt, PrintRawStmt):
            parts = ", ".join(f"_meme_fmt({self.gen_expr(e, scope)})" for e in stmt.expressions)
            return [f"{pad}_meme_builtins.print({parts}, end='', flush=True)"]

        if isinstance(stmt, EnterRawModeStmt):
            self.uses_raw_mode = True
            return [f"{pad}_meme_enter_raw_mode()"]

        if isinstance(stmt, ExitRawModeStmt):
            self.uses_raw_mode = True
            return [f"{pad}_meme_exit_raw_mode()"]

        if isinstance(stmt, SleepMsStmt):
            self.uses_sleep_ms = True
            return [f"{pad}_meme_sleep_ms({self.gen_expr(stmt.duration_ms, scope)})"]

        if isinstance(stmt, SeedRandomStmt):
            self.uses_random = True
            return [f"{pad}_meme_seed_random({self.gen_expr(stmt.seed, scope)})"]

        if isinstance(stmt, IfStmt):
            lines = [f"{pad}if {self.gen_expr(stmt.condition, scope)}:"]
            then_scope = dict(scope)
            if stmt.then_body:
                for ch in stmt.then_body:
                    lines.extend(self.gen_stmt(ch, then_scope, indent + 1))
            else:
                lines.append(f"{pad}    pass")
            if stmt.else_body:
                lines.append(f"{pad}else:")
                else_scope = dict(scope)
                for ch in stmt.else_body:
                    lines.extend(self.gen_stmt(ch, else_scope, indent + 1))
            return lines

        if isinstance(stmt, SwitchStmt):
            self._match_counter += 1
            m_var = f"_meme_m{self._match_counter}"
            lines = [f"{pad}{m_var} = {self.gen_expr(stmt.target, scope)}"]
            if stmt.cases:
                for i, case in enumerate(stmt.cases):
                    kw = "if" if i == 0 else "elif"
                    lines.append(f"{pad}{kw} {m_var} == {self.gen_expr(case.value, scope)}:")
                    case_scope = dict(scope)
                    if case.body:
                        for ch in case.body:
                            lines.extend(self.gen_stmt(ch, case_scope, indent + 1))
                    else:
                        lines.append(f"{pad}    pass")
                if stmt.default_body:
                    lines.append(f"{pad}else:")
                    def_scope = dict(scope)
                    for ch in stmt.default_body:
                        lines.extend(self.gen_stmt(ch, def_scope, indent + 1))
            elif stmt.default_body:
                def_scope = dict(scope)
                for ch in stmt.default_body:
                    lines.extend(self.gen_stmt(ch, def_scope, indent))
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
            set_t = _set_type_of(col_t)
            col_py = (
                _py_ident(stmt.collection)
                if isinstance(col_expr, VarRefExpr)
                else f"({self.gen_expr(col_expr, scope)})"
            )
            if map_t is not None:
                sub[stmt.item_var] = map_t[0]  # type: ignore[assignment]
                iter_expr = f"_meme_builtins.sorted({col_py}.keys())"
            elif set_t is not None:
                sub[stmt.item_var] = set_t  # type: ignore[assignment]
                iter_expr = f"_meme_builtins.sorted({col_py})"
            else:
                sub[stmt.item_var] = col_t[5:-1] if col_t.startswith("List<") else "Int"  # type: ignore[assignment]
                iter_expr = f"({col_py})[:]"
            if stmt.index_var is not None:
                sub[stmt.index_var] = "Int"
                lines = [
                    f"{pad}for {_py_ident(stmt.index_var)}, {_py_ident(stmt.item_var)} in _meme_builtins.enumerate({iter_expr}):"
                ]
            else:
                lines = [f"{pad}for {_py_ident(stmt.item_var)} in {iter_expr}:"]
            item_t = sub[stmt.item_var]
            has_copy = False
            if map_t is None and set_t is None:
                item_id = _py_ident(stmt.item_var)
                if item_t == "FloatBuffer":
                    self.uses_fbuf = True
                    lines.append(f"{pad}    {item_id} = _meme_array.array('d', {item_id})")
                    has_copy = True
                elif item_t == "Bytes":
                    lines.append(f"{pad}    {item_id} = _meme_builtins.bytearray({item_id})")
                    has_copy = True
            if stmt.body:
                for ch in stmt.body:
                    lines.extend(self.gen_stmt(ch, sub, indent + 1))
            elif not has_copy:
                lines.append(f"{pad}    pass")
            return lines

        if isinstance(stmt, ForRangeStmt):
            sub = dict(scope)
            sub[stmt.loop_var] = "Int"
            start_s = self.gen_expr(stmt.start, scope)
            end_s = self.gen_expr(stmt.end, scope)
            lines = [f"{pad}for {_py_ident(stmt.loop_var)} in _meme_builtins.range({start_s}, ({end_s}) + 1):"]
            if stmt.body:
                for ch in stmt.body:
                    lines.extend(self.gen_stmt(ch, sub, indent + 1))
            else:
                lines.append(f"{pad}    pass")
            return lines

        if isinstance(stmt, WhileStmt):
            lines = [f"{pad}while {self.gen_expr(stmt.condition, scope)}:"]
            sub = dict(scope)
            if stmt.body:
                for ch in stmt.body:
                    lines.extend(self.gen_stmt(ch, sub, indent + 1))
            else:
                lines.append(f"{pad}    pass")
            return lines

        if isinstance(stmt, BreakStmt):
            return [f"{pad}break"]

        if isinstance(stmt, ContinueStmt):
            return [f"{pad}continue"]

        if isinstance(stmt, FuncDefStmt):
            self.func_returns[stmt.name] = stmt.return_type
            params = ", ".join(_py_ident(p.name) for p in stmt.params)
            fn_scope = dict(scope)
            for p in stmt.params:
                fn_scope[p.name] = p.param_type
            lines = [f"{pad}def {_py_ident(stmt.name)}({params}):"]
            for p in stmt.params:
                p_id = _py_ident(p.name)
                if p.param_type.startswith("List<"):
                    lines.append(f"{pad}    {p_id} = _meme_builtins.list({p_id})")
                elif p.param_type.startswith("Set<"):
                    lines.append(f"{pad}    {p_id} = _meme_builtins.set({p_id})")
                elif p.param_type.startswith("Map<"):
                    lines.append(f"{pad}    {p_id} = _meme_builtins.dict({p_id})")
                elif p.param_type == "Bytes":
                    lines.append(f"{pad}    {p_id} = _meme_builtins.bytearray({p_id})")
                elif p.param_type == "FloatBuffer":
                    self.uses_fbuf = True
                    lines.append(f"{pad}    {p_id} = _meme_array.array('d', {p_id})")
            if stmt.body:
                for ch in stmt.body:
                    lines.extend(self.gen_stmt(ch, fn_scope, indent + 1))
            else:
                lines.append(f"{pad}    pass")
            return lines

        if isinstance(stmt, ReturnStmt):
            if stmt.value is None:
                return [f"{pad}return"]
            return [f"{pad}return {self.gen_expr(stmt.value, scope)}"]

        if isinstance(stmt, RecordDefStmt):
            validate_ident(stmt.name)
            self.uses_dataclass = True
            self.records[stmt.name] = {f.name: f.field_type for f in stmt.fields}
            lines = [f"{pad}@_meme_dataclass(unsafe_hash=True, order=True)", f"{pad}class {_py_ident(stmt.name)}:"]
            if not stmt.fields:
                lines.append(f"{pad}    pass")
            else:
                for f in stmt.fields:
                    lines.append(f"{pad}    {_py_ident(f.name)}: object = None")
            return lines

        if isinstance(stmt, RecordSetFieldStmt):
            r_type = scope.get(stmt.target, "")
            f_type = self.records.get(r_type, {}).get(stmt.field_name)
            return [
                f"{pad}{_py_ident(stmt.target)}.{_py_ident(stmt.field_name)} = {self._copy_bytes_expr(stmt.value, scope, f_type)}"
            ]

        if isinstance(stmt, MapSetStmt):
            tgt_t = scope.get(stmt.target, "")
            v_t = tgt_t.split(",", 1)[1].strip()[:-1] if tgt_t.startswith("Map<") and "," in tgt_t else None
            return [
                f"{pad}{_py_ident(stmt.target)}[{self.gen_expr(stmt.key, scope)}] = {self._copy_bytes_expr(stmt.value, scope, v_t)}"
            ]

        if isinstance(stmt, SetAddStmt):
            return [
                f"{pad}{_py_ident(stmt.target)}.add({self.gen_expr(stmt.value, scope)})"
            ]

        if isinstance(stmt, SetRemoveStmt):
            return [
                f"{pad}{_py_ident(stmt.target)}.discard({self.gen_expr(stmt.value, scope)})"
            ]

        if isinstance(stmt, WriteFileStmt):
            self.uses_file_io = True
            return [
                f"{pad}_meme_write_file({self.gen_expr(stmt.filepath, scope)}, {self.gen_expr(stmt.content, scope)})"
            ]

        if isinstance(stmt, WriteFileBytesStmt):
            self.uses_file_io = True
            self.uses_bytes = True
            return [
                f"{pad}_meme_write_file_bytes({self.gen_expr(stmt.filepath, scope)}, {self.gen_expr(stmt.data, scope)})"
            ]

        if isinstance(stmt, FillFloatBufferStmt):
            self.uses_fbuf = True
            return [
                f"{pad}_meme_fbuf_fill({_py_ident(stmt.target)}, {self.gen_expr(stmt.value, scope)})"
            ]

        if isinstance(stmt, WriteJsonStmt):
            self.uses_file_io = True
            self.uses_json_write = True
            self.uses_format_float = True
            self.uses_math = True
            tgt_t = self.infer_type(stmt.target, scope)
            fp = self.gen_expr(stmt.filepath, scope)
            tgt = self.gen_expr(stmt.target, scope)
            if tgt_t in self.records:
                self.json_records_write.add(tgt_t)
                return [f"{pad}_meme_write_file({fp}, _meme_serialize_json_record_{_py_ident(tgt_t)}({tgt}))"]
            elif tgt_t.startswith("List<") and tgt_t.endswith(">"):
                r_name = tgt_t[5:-1]
                self.json_records_write.add(r_name)
                return [f"{pad}_meme_write_file({fp}, _meme_serialize_json_records_{_py_ident(r_name)}({tgt}))"]
            else:
                raise ValueError(f"Unsupported WriteJson target type: {tgt_t!r}")

        if isinstance(stmt, AppendFileStmt):
            self.uses_file_io = True
            return [
                f"{pad}_meme_append_file({self.gen_expr(stmt.filepath, scope)}, {self.gen_expr(stmt.content, scope)})"
            ]

        if isinstance(stmt, CopyFileStmt):
            self.uses_file_io = True
            return [
                f"{pad}_meme_copy_file({self.gen_expr(stmt.src, scope)}, {self.gen_expr(stmt.dst, scope)})"
            ]

        if isinstance(stmt, MoveFileStmt):
            self.uses_file_io = True
            return [
                f"{pad}_meme_move_file({self.gen_expr(stmt.src, scope)}, {self.gen_expr(stmt.dst, scope)})"
            ]

        if isinstance(stmt, RenameFileStmt):
            self.uses_file_io = True
            return [
                f"{pad}_meme_rename_file({self.gen_expr(stmt.path, scope)}, {self.gen_expr(stmt.new_name, scope)})"
            ]

        if isinstance(stmt, DeleteFileStmt):
            self.uses_file_io = True
            return [
                f"{pad}_meme_delete_file({self.gen_expr(stmt.path, scope)})"
            ]

        if isinstance(stmt, CreateDirectoryStmt):
            self.uses_file_io = True
            return [
                f"{pad}_meme_create_directory({self.gen_expr(stmt.path, scope)})"
            ]

        if isinstance(stmt, ChangeDirStmt):
            self.uses_change_dir = True
            return [
                f"{pad}_meme_change_dir({self.gen_expr(stmt.path, scope)})"
            ]

        if isinstance(stmt, SetEnvVarStmt):
            self.uses_set_env_var = True
            return [
                f"{pad}_meme_set_env_var({self.gen_expr(stmt.var_name, scope)}, {self.gen_expr(stmt.value, scope)})"
            ]

        if isinstance(stmt, ImportStmt):
            return []

        if isinstance(stmt, TestBlockStmt):
            return []

        if isinstance(stmt, CallStmt):
            args = ", ".join(self._copy_bytes_expr(a, scope) for a in stmt.args)
            return [f"{pad}{_py_ident(stmt.func_name)}({args})"]

        raise TypeError(f"Unsupported IRStatement: {type(stmt)!r}")


def _py_json_decode_val(val_var: str, ftype: str, indent: str) -> tuple[str, list[str]]:
    if ftype == "Int":
        return val_var, [
            f"{indent}if type({val_var}) is not int or isinstance({val_var}, bool): return None"
        ]
    if ftype == "Float":
        return f"float({val_var})", [
            f"{indent}if isinstance({val_var}, bool) or not isinstance({val_var}, (int, float)): return None"
        ]
    if ftype == "String":
        return val_var, [
            f"{indent}if not isinstance({val_var}, str): return None"
        ]
    if ftype == "Bool":
        return val_var, [
            f"{indent}if not isinstance({val_var}, bool): return None"
        ]
    if ftype.startswith("Optional<") and ftype.endswith(">"):
        inner = ftype[9:-1]
        temp_opt = f"_opt_{abs(hash(ftype + val_var)) % 1000000}"
        inner_expr, inner_code = _py_json_decode_val(val_var, inner, indent + "    ")
        code = [
            f"{indent}if {val_var} is None:",
            f"{indent}    {temp_opt} = None",
            f"{indent}else:",
            *inner_code,
            f"{indent}    {temp_opt} = {inner_expr}",
        ]
        return temp_opt, code
    if ftype.startswith("List<") and ftype.endswith(">"):
        el_t = ftype[5:-1]
        temp_list = f"_l_{abs(hash(ftype + val_var)) % 1000000}"
        temp_it = f"_it_{abs(hash(ftype + val_var)) % 1000000}"
        el_expr, el_code = _py_json_decode_val(temp_it, el_t, indent + "    ")
        code = [
            f"{indent}if not isinstance({val_var}, list): return None",
            f"{indent}{temp_list} = []",
            f"{indent}for {temp_it} in {val_var}:",
            *el_code,
            f"{indent}    {temp_list}.append({el_expr})",
        ]
        return temp_list, code
    if ftype.startswith("Set<") and ftype.endswith(">"):
        el_t = ftype[4:-1]
        temp_set = f"_s_{abs(hash(ftype + val_var)) % 1000000}"
        temp_it = f"_it_{abs(hash(ftype + val_var)) % 1000000}"
        el_expr, el_code = _py_json_decode_val(temp_it, el_t, indent + "    ")
        code = [
            f"{indent}if not _meme_builtins.isinstance({val_var}, _meme_builtins.list): return None",
            f"{indent}{temp_set} = _meme_builtins.set()",
            f"{indent}for {temp_it} in {val_var}:",
            *el_code,
            f"{indent}    {temp_set}.add({el_expr})",
        ]
        return temp_set, code
    if ftype.startswith("Map<") and ftype.endswith(">"):
        mt = _map_types_of(ftype)
        assert mt is not None
        k_t, v_t = mt
        temp_map = f"_m_{abs(hash(ftype + val_var)) % 1000000}"
        temp_k = f"_k_{abs(hash(ftype + val_var)) % 1000000}"
        temp_v = f"_v_{abs(hash(ftype + val_var)) % 1000000}"
        v_expr, v_code = _py_json_decode_val(temp_v, v_t, indent + "    ")
        code = [
            f"{indent}if not isinstance({val_var}, dict): return None",
            f"{indent}{temp_map} = {{}}",
            f"{indent}for {temp_k}, {temp_v} in {val_var}.items():",
        ]
        if k_t == "Int":
            code.extend([
                f"{indent}    try:",
                f"{indent}        _parsed_k = int({temp_k})",
                f"{indent}    except Exception:",
                f"{indent}        return None",
            ])
            key_access = "_parsed_k"
        else:
            code.append(f"{indent}    _parsed_k = {temp_k}")
            key_access = "_parsed_k"
        code.extend(v_code)
        code.append(f"{indent}    {temp_map}[{key_access}] = {v_expr}")
        return temp_map, code
    r_ident = _py_ident(ftype)
    temp_rec = f"_rec_{abs(hash(ftype + val_var)) % 1000000}"
    code = [
        f"{indent}{temp_rec} = _meme_parse_record_{r_ident}({val_var})",
        f"{indent}if {temp_rec} is None: return None",
    ]
    return temp_rec, code


def _py_json_serialize_val(val_expr: str, ftype: str) -> str:
    if ftype == "Int":
        return f"_meme_builtins.str({val_expr})"
    if ftype == "Float":
        return f"_meme_format_json_float({val_expr})"
    if ftype == "String":
        return f"_meme_escape_json_str({val_expr})"
    if ftype == "Bool":
        return f"('true' if {val_expr} else 'false')"
    if ftype.startswith("Optional<") and ftype.endswith(">"):
        inner = ftype[9:-1]
        inner_code = _py_json_serialize_val(val_expr, inner)
        return f"('null' if {val_expr} is None else {inner_code})"
    if ftype.startswith("List<") and ftype.endswith(">"):
        el_t = ftype[5:-1]
        el_code = _py_json_serialize_val("_x", el_t)
        return f"'[' + ','.join({el_code} for _x in {val_expr}) + ']'"
    if ftype.startswith("Set<") and ftype.endswith(">"):
        el_t = ftype[4:-1]
        el_code = _py_json_serialize_val("_x", el_t)
        return f"'[' + ','.join({el_code} for _x in _meme_builtins.sorted({val_expr})) + ']'"
    if ftype.startswith("Map<") and ftype.endswith(">"):
        mt = _map_types_of(ftype)
        assert mt is not None
        k_t, v_t = mt
        k_str = f"_meme_escape_json_str(_meme_builtins.str(_k))"
        v_str = _py_json_serialize_val(f"{val_expr}[_k]", v_t)
        return f"'{{' + ','.join({k_str} + ':' + {v_str} for _k in _meme_builtins.sorted({val_expr}.keys())) + '}}'"
    r_ident = _py_ident(ftype)
    return f"_meme_serialize_json_record_{r_ident}({val_expr})"


def _emit_py_json_record_reader(r_name: str, fields: dict[str, MemeType]) -> list[str]:
    r_ident = _py_ident(r_name)
    lines = [
        f"def _meme_parse_record_{r_ident}(_d):",
        "    if not _meme_builtins.isinstance(_d, _meme_builtins.dict):",
        "        return None",
        "    _kwargs = {}",
    ]
    for fname, ftype in fields.items():
        fn_str = json.dumps(fname)
        fn_kwarg = json.dumps(_py_ident(fname))
        lines.append(f"    if {fn_str} not in _d:")
        if ftype.startswith("Optional<"):
            lines.append(f"        _kwargs[{fn_kwarg}] = None")
        else:
            lines.append("        return None")
        lines.append("    else:")
        lines.append(f"        _v = _d[{fn_str}]")
        dec_expr, dec_code = _py_json_decode_val("_v", ftype, "        ")
        lines.extend(dec_code)
        lines.append(f"        _kwargs[{fn_kwarg}] = {dec_expr}")

    lines.append(f"    return {r_ident}(**_kwargs)")
    lines.append("")
    lines.extend([
        f"def _meme_read_json_record_{r_ident}(_path):",
        "    try:",
        f"        with _meme_builtins.open(_meme_resolve_path(_path), 'r', encoding='utf-8') as _f:",
        "            _data = _meme_json.load(_f)",
        f"        return _meme_parse_record_{r_ident}(_data)",
        "    except _meme_builtins.Exception:",
        "        return None",
        "",
        f"def _meme_read_json_records_{r_ident}(_path):",
        "    try:",
        f"        with _meme_builtins.open(_meme_resolve_path(_path), 'r', encoding='utf-8') as _f:",
        "            _data = _meme_json.load(_f)",
        "        if not _meme_builtins.isinstance(_data, _meme_builtins.list):",
        "            return None",
        "        _out = []",
        "        for _item in _data:",
        f"            _rec = _meme_parse_record_{r_ident}(_item)",
        "            if _rec is None:",
        "                return None",
        "            _out.append(_rec)",
        "        return _out",
        "    except _meme_builtins.Exception:",
        "        return None",
        "",
    ])
    return lines


def _emit_py_json_record_writer(r_name: str, fields: dict[str, MemeType]) -> list[str]:
    r_ident = _py_ident(r_name)
    lines = [
        f"def _meme_serialize_json_record_{r_ident}(rec):",
        "    parts = []",
    ]
    for fname, ftype in fields.items():
        k_prefix = json.dumps(fname) + ":"
        val_code = _py_json_serialize_val(f"rec.{_py_ident(fname)}", ftype)
        lines.append(f"    parts.append({json.dumps(k_prefix)} + {val_code})")
    lines.extend([
        "    return '{' + ','.join(parts) + '}'",
        "",
        f"def _meme_serialize_json_records_{r_ident}(recs):",
        f"    return '[' + ','.join(_meme_serialize_json_record_{r_ident}(r) for r in recs) + ']'",
        "",
    ])
    return lines


def generate_python(ir: ProgramIR) -> str:
    gen = _PyGen()
    all_stmts = [*used_builtin_records(ir), *ir.imported_definitions, *ir.statements]
    for stmt in all_stmts:
        if isinstance(stmt, RecordDefStmt):
            gen.records[stmt.name] = {f.name: f.field_type for f in stmt.fields}
            gen.uses_dataclass = True
        elif isinstance(stmt, FuncDefStmt):
            gen.func_returns[stmt.name] = stmt.return_type

    record_lines: list[str] = []
    func_lines: list[str] = []
    stmt_lines: list[str] = []
    test_blocks: list[TestBlockStmt] = []
    for stmt in all_stmts:
        if isinstance(stmt, TestBlockStmt):
            test_blocks.append(stmt)

    for stmt in all_stmts:
        if isinstance(stmt, RecordDefStmt):
            record_lines.extend(gen.gen_stmt(stmt, gen.symbols, indent=0))
            record_lines.append("")
        elif isinstance(stmt, FuncDefStmt):
            func_lines.extend(gen.gen_stmt(stmt, gen.symbols, indent=1))
        elif isinstance(stmt, (ImportStmt, TestBlockStmt)):
            continue
        else:
            stmt_lines.extend(gen.gen_stmt(stmt, gen.symbols, indent=1))

    test_block_lines: list[str] = []
    if test_blocks:
        gen.uses_assert = True
        test_block_lines.append("    if _meme_builtins.len(_meme_sys.argv) > 2 and _meme_sys.argv[1] == '--meme-test':")
        test_block_lines.append("        _target_test = _meme_sys.argv[2]")
        for tb in test_blocks:
            test_block_lines.append(f"        if _target_test == {json.dumps(tb.name)}:")
            tb_scope = dict(gen.symbols)
            for s in tb.body:
                test_block_lines.extend(gen.gen_stmt(s, tb_scope, indent=3))
            test_block_lines.append("            return")
        test_block_lines.append("        _meme_sys.stderr.write(f'Unknown test block: {_target_test}\\n')")
        test_block_lines.append("        raise _meme_builtins.SystemExit(1)")

    if gen.uses_json_records:
        gen.uses_json_io = True
        all_read = _get_transitive_json_records(gen.json_records_read | gen.json_record_lists_read, gen.records)
        for r_name in sorted(all_read):
            r_fields = gen.records.get(r_name, {})
            record_lines.extend(_emit_py_json_record_reader(r_name, r_fields))

    if gen.uses_json_write:
        gen.uses_format_float = True
        record_lines.extend([
            "def _meme_format_json_float(v: float) -> str:",
            "    s = _meme_format_float(v, 6)",
            "    if '.' in s:",
            "        s = s.rstrip('0')",
            "        if s.endswith('.'):",
            "            s += '0'",
            "    return s",
            "",
            "def _meme_escape_json_str(s: str) -> str:",
            "    out = ['\"']",
            "    for ch in s:",
            "        if ch == '\"': out.append('\\\\\"')",
            "        elif ch == '\\\\': out.append('\\\\\\\\')",
            "        elif ch == '\\n': out.append('\\\\n')",
            "        elif ch == '\\r': out.append('\\\\r')",
            "        elif ch == '\\t': out.append('\\\\t')",
            "        elif ord(ch) < 0x20: out.append(f'\\\\u{ord(ch):04x}')",
            "        else: out.append(ch)",
            "    out.append('\"')",
            "    return ''.join(out)",
            "",
        ])
        all_write = _get_transitive_json_records(gen.json_records_write, gen.records)
        for r_name in sorted(all_write):
            r_fields = gen.records.get(r_name, {})
            record_lines.extend(_emit_py_json_record_writer(r_name, r_fields))

    body_lines: list[str] = []
    body_lines.extend(func_lines)
    body_lines.extend(test_block_lines)
    body_lines.extend(stmt_lines)
    if not body_lines:
        body_lines.append("    pass")

    header: list[str] = ["import builtins as _meme_builtins"]
    if gen.uses_dataclass:
        header.append("from dataclasses import dataclass as _meme_dataclass")
    if gen.uses_json_io:
        header.append("import json as _meme_json")
    if gen.uses_json_io or gen.uses_file_io or gen.uses_input or gen.uses_env or gen.uses_current_dir or gen.uses_change_dir or gen.uses_set_env_var or gen.uses_read_line_opt or gen.uses_run_interactive or gen.uses_raw_mode or gen.uses_is_terminal or gen.uses_terminal_size or gen.uses_read_key or gen.uses_file_stat or gen.uses_realpath:
        header.append("import os as _meme_os")
    if gen.uses_json_io or gen.uses_file_io or gen.uses_argv or gen.uses_assert or gen.uses_stderr or gen.uses_read_line_opt or gen.uses_input or gen.uses_run_interactive or gen.uses_random or gen.uses_csprng or gen.uses_bytes or gen.uses_fbuf:
        header.append("import sys as _meme_sys")
    if gen.uses_fbuf:
        header.append("import array as _meme_array")
    if gen.uses_run_command or gen.uses_run_interactive:
        header.append("import subprocess as _meme_subprocess")
    if gen.uses_run_interactive:
        header.append("import signal as _meme_signal")
    if gen.uses_file_io:
        header.append("import shutil as _meme_shutil")
        header.append("import stat as _meme_stat")
        header.append("import errno as _meme_errno")
        header.append("import tempfile as _meme_tempfile")
    elif gen.uses_file_stat:
        header.append("import stat as _meme_stat")
    if gen.uses_math:
        header.append("import math as _meme_math")
    if gen.uses_random:
        header.append("import math as _meme_rand_math")
    if gen.uses_csprng:
        header.append("import secrets as _meme_secrets")
    if gen.uses_time or gen.uses_read_key or gen.uses_sleep_ms or gen.uses_monotonic_ms:
        header.append("import time as _meme_time")
    if gen.uses_raw_mode or gen.uses_terminal_size:
        header.append("import termios as _meme_termios")
    if gen.uses_raw_mode:
        header.append("import atexit as _meme_atexit")
    if gen.uses_terminal_size:
        header.append("import fcntl as _meme_fcntl")
        header.append("import struct as _meme_struct")
    if gen.uses_read_key:
        header.append("import select as _meme_select")
        header.append("import errno as _meme_errno")
    if gen.uses_sha256:
        header.append("import hashlib as _meme_hashlib")

    if gen.uses_base64:
        header.append("import base64 as _meme_base64")
    header.append("")

    if gen.uses_argv:
        header.extend(
            [
                "def _meme_arg_at(idx: int) -> str:",
                "    _i = _meme_builtins.int(idx)",
                "    if _i < 0 or _i >= _meme_builtins.len(_meme_sys.argv):",
                "        _meme_builtins.print(f'Error: argument index {_i} out of range')",
                "        raise _meme_builtins.SystemExit(1)",
                "    return _meme_sys.argv[_i]",
                "",
            ]
        )

    if gen.uses_list_remove:
        header.extend(
            [
                "def _meme_list_remove(lst: list, idx: int) -> None:",
                "    _i = _meme_builtins.int(idx)",
                "    if _i < 0 or _i >= _meme_builtins.len(lst):",
                "        _meme_builtins.print('Error: list index out of range')",
                "        raise _meme_builtins.SystemExit(1)",
                "    lst.pop(_i)",
                "",
                "def _meme_list_remove_last(lst: list) -> None:",
                "    if not lst:",
                "        _meme_builtins.print('Error: list index out of range')",
                "        raise _meme_builtins.SystemExit(1)",
                "    lst.pop()",
                "",
            ]
        )

    if gen.uses_str_split:
        header.extend(
            [
                "def _meme_str_split(s: str, sep: str) -> list[str]:",
                "    if sep == '':",
                "        _meme_builtins.print('Error: empty separator in split')",
                "        raise _meme_builtins.SystemExit(1)",
                "    return s.split(sep)",
                "",
            ]
        )

    if gen.uses_char_at:
        header.extend(
            [
                "def _meme_char_at(s: str, idx: int) -> str:",
                "    _i = _meme_builtins.int(idx)",
                "    if _i < 0 or _i >= _meme_builtins.len(s):",
                "        _meme_builtins.print(f'Error: string index {_i} out of range')",
                "        raise _meme_builtins.SystemExit(1)",
                "    return s[_i]",
                "",
            ]
        )

    if gen.uses_number_of:
        header.extend(
            [
                "def _meme_number_of(s: str) -> int:",
                "    if _meme_builtins.len(s) == 0:",
                "        _meme_builtins.print('Error: empty string in number of')",
                "        raise _meme_builtins.SystemExit(1)",
                "    return _meme_builtins.ord(s[0])",
                "",
            ]
        )

    if gen.uses_character_of:
        header.extend(
            [
                "def _meme_character_of(cp: int) -> str:",
                "    _cp = _meme_builtins.int(cp)",
                "    if _cp < 0 or _cp > 0x10FFFF or (0xD800 <= _cp <= 0xDFFF):",
                "        _meme_builtins.print(f'Error: invalid codepoint {_cp}')",
                "        raise _meme_builtins.SystemExit(1)",
                "    return _meme_builtins.chr(_cp)",
                "",
            ]
        )

    if gen.uses_read_line_opt or gen.uses_input:
        header.extend(
            [
                "def _meme_read_line_opt(prompt: str = ''):",
                "    if prompt and _meme_sys.stdout is not None and _meme_os.environ.get('MEME_QUIET_PROMPTS', '').strip().lower() not in ('1', 'true', 'yes'):",
                "        _meme_sys.stdout.write(prompt)",
                "        _meme_sys.stdout.flush()",
                "    if _meme_sys.stdin is None:",
                "        _fd = 0",
                "    else:",
                "        try:",
                "            _fd = _meme_sys.stdin.fileno()",
                "        except _meme_builtins.Exception:",
                "            _fd = None",
                "    if _fd is not None:",
                "        _buf = _meme_builtins.bytearray()",
                "        while True:",
                "            try:",
                "                _chunk = _meme_os.read(_fd, 1)",
                "            except _meme_builtins.OSError as _e:",
                "                import errno as _meme_errno",
                "                if _e.errno == _meme_errno.EINTR:",
                "                    continue",
                "                break",
                "            if not _chunk:",
                "                break",
                "            _buf.extend(_chunk)",
                "            if _chunk == b'\\n':",
                "                break",
                "        if _meme_builtins.len(_buf) == 0:",
                "            return None",
                "        if _buf.endswith(b'\\n'):",
                "            del _buf[-1]",
                "        if _buf.endswith(b'\\r'):",
                "            del _buf[-1]",
                "        return _buf.decode('utf-8', 'replace')",
                "    if _meme_sys.stdin is None:",
                "        return None",
                "    _line = _meme_sys.stdin.readline()",
                "    if _line == '':",
                "        return None",
                "    if _line.endswith('\\n'):",
                "        _line = _line[:-1]",
                "    if _line.endswith('\\r'):",
                "        _line = _line[:-1]",
                "    return _line",
                "",
            ]
        )

    if gen.uses_input:
        header.extend(
            [
                "def _meme_read_line(prompt: str = '') -> str:",
                "    _res = _meme_read_line_opt(prompt)",
                "    return '' if _res is None else _res",
                "",
            ]
        )

    if gen.uses_run_command:
        header.extend(
            [
                "def _meme_run_command(argv):",
                "    if not argv or not argv[0]:",
                "        return None",
                "    for _a in argv:",
                "        if '\\x00' in _a:",
                "            return None",
                "    try:",
                "        _res = _meme_subprocess.run(argv, shell=False, stdin=_meme_subprocess.DEVNULL, capture_output=True)",
                "    except (_meme_builtins.OSError, _meme_builtins.ValueError):",
                "        return None",
                "    _rc = _res.returncode",
                "    if _rc < 0:",
                "        _rc = 128 + (-_rc)",
                "    return ProcessResult(",
                "        exit_code=_rc,",
                "        stdout=_res.stdout.decode('utf-8', 'replace'),",
                "        stderr=_res.stderr.decode('utf-8', 'replace'),",
                "    )",
                "",
            ]
        )

    if gen.uses_run_interactive:
        header.extend(
            [
                "def _meme_run_interactive(argv):",
                "    if not argv or not argv[0]:",
                "        return None",
                "    for _a in argv:",
                "        if '\\x00' in _a:",
                "            return None",
                "    if _meme_sys.stdout is not None:",
                "        _meme_sys.stdout.flush()",
                "    if _meme_sys.stderr is not None:",
                "        _meme_sys.stderr.flush()",
                "    _old_int = None",
                "    _old_quit = None",
                "    _sig_installed = False",
                "    _preexec = None",
                "    try:",
                "        try:",
                "            _old_int = _meme_signal.signal(_meme_signal.SIGINT, _meme_signal.SIG_IGN)",
                "            if _meme_builtins.hasattr(_meme_signal, 'SIGQUIT'):",
                "                _old_quit = _meme_signal.signal(_meme_signal.SIGQUIT, _meme_signal.SIG_IGN)",
                "            _sig_installed = True",
                "            def _restore_sigs():",
                "                _meme_signal.signal(_meme_signal.SIGINT, _old_int if _old_int is not None else _meme_signal.SIG_DFL)",
                "                if _meme_builtins.hasattr(_meme_signal, 'SIGQUIT'):",
                "                    _meme_signal.signal(_meme_signal.SIGQUIT, _old_quit if _old_quit is not None else _meme_signal.SIG_DFL)",
                "            if _meme_os.name == 'posix':",
                "                _preexec = _restore_sigs",
                "        except (_meme_builtins.ValueError, _meme_builtins.AttributeError):",
                "            pass",
                "        _res = _meme_subprocess.run(argv, shell=False, preexec_fn=_preexec)",
                "    except (_meme_builtins.OSError, _meme_builtins.ValueError):",
                "        return None",
                "    finally:",
                "        if _sig_installed:",
                "            try:",
                "                _meme_signal.signal(_meme_signal.SIGINT, _old_int)",
                "                if _meme_builtins.hasattr(_meme_signal, 'SIGQUIT'):",
                "                    _meme_signal.signal(_meme_signal.SIGQUIT, _old_quit)",
                "            except (_meme_builtins.ValueError, _meme_builtins.AttributeError):",
                "                pass",
                "    _rc = _res.returncode",
                "    if _rc < 0:",
                "        _rc = 128 + (-_rc)",
                "    return _rc",
                "",
            ]
        )

    if gen.uses_current_dir:
        header.extend(
            [
                "def _meme_current_dir() -> str:",
                "    try:",
                "        return _meme_os.getcwd()",
                "    except _meme_builtins.Exception:",
                "        _meme_builtins.print('Error getting current directory')",
                "        raise _meme_builtins.SystemExit(1)",
                "",
            ]
        )

    if gen.uses_change_dir:
        header.extend(
            [
                "def _meme_try_change_dir(path: str) -> bool:",
                "    _p = path.strip()",
                "    if not _p or '\\x00' in _p:",
                "        return False",
                "    try:",
                "        _meme_os.chdir(_p)",
                "        return True",
                "    except _meme_builtins.Exception:",
                "        return False",
                "",
                "def _meme_change_dir(path: str) -> None:",
                "    if not _meme_try_change_dir(path):",
                "        _meme_builtins.print(f'Error changing directory: {path}')",
                "        raise _meme_builtins.SystemExit(1)",
                "",
            ]
        )

    if gen.uses_set_env_var:
        header.extend(
            [
                "def _meme_set_env_var(name: str, value: str) -> None:",
                "    if not name or '=' in name or '\\x00' in name or '\\x00' in value:",
                "        _meme_builtins.print(f'Error setting environment variable: {name}')",
                "        raise _meme_builtins.SystemExit(1)",
                "    try:",
                "        _meme_os.environ[name] = value",
                "    except _meme_builtins.Exception:",
                "        _meme_builtins.print(f'Error setting environment variable: {name}')",
                "        raise _meme_builtins.SystemExit(1)",
                "",
            ]
        )

    if gen.uses_json_io or gen.uses_file_io:
        header.extend(
            [
                "def _meme_resolve_path(path: str) -> str:",
                "    _p = path.strip()",
                "    if _meme_os.path.exists(_p) or _meme_os.path.isabs(_p):",
                "        return _p",
                "    _sd = _meme_os.environ.get('MEME_SOURCE_DIR', '').strip()",
                "    if _sd:",
                "        _cand = _meme_os.path.join(_sd, _p)",
                "        if _meme_os.path.exists(_cand):",
                "            return _cand",
                "    return _p",
                "",
            ]
        )

    if gen.uses_file_io:
        header.extend(
            [
                "def _meme_file_exists(path: str) -> bool:",
                "    return _meme_os.path.isfile(_meme_resolve_path(path))",
                "",
                "def _meme_read_file_string(path: str) -> str:",
                "    _rp = _meme_resolve_path(path)",
                "    if not _meme_os.path.isfile(_rp):",
                "        _meme_builtins.print(f'Error reading file: {path}')",
                "        raise _meme_builtins.SystemExit(1)",
                "    try:",
                "        with _meme_builtins.open(_rp, 'r', encoding='utf-8', newline='') as _f:",
                "            return _f.read()",
                "    except _meme_builtins.Exception:",
                "        _meme_builtins.print(f'Error reading file: {path}')",
                "        raise _meme_builtins.SystemExit(1)",
                "",
                "def _meme_read_file_lines(path: str) -> list[str]:",
                "    raw = _meme_read_file_string(path)",
                "    if not raw:",
                "        return []",
                "    if raw.endswith('\\n'):",
                "        raw = raw[:-1]",
                "    return raw.split('\\n')",
                "",
                "def _meme_read_file_string_opt(path: str):",
                "    _rp = _meme_resolve_path(path)",
                "    if not _meme_os.path.isfile(_rp):",
                "        return None",
                "    try:",
                "        with _meme_builtins.open(_rp, 'r', encoding='utf-8', newline='') as _f:",
                "            return _f.read()",
                "    except _meme_builtins.Exception:",
                "        return None",
                "",
                "def _meme_read_file_lines_opt(path: str):",
                "    raw = _meme_read_file_string_opt(path)",
                "    if raw is None:",
                "        return None",
                "    if not raw:",
                "        return []",
                "    if raw.endswith('\\n'):",
                "        raw = raw[:-1]",
                "    return raw.split('\\n')",
                "",
                "def _meme_has_symlink_ancestor(p: str) -> bool:",
                "    if not p:",
                "        return False",
                "    _n = _meme_builtins.len(p)",
                "    for _i in _meme_builtins.range(1, _n):",
                "        if p[_i] == '/' and p[_i - 1] != '/':",
                "            if _meme_os.path.islink(p[:_i]):",
                "                return True",
                "    return False",
                "",
                "def _meme_write_file(path: str, content: str) -> None:",
                "    _p = path.strip()",
                "    if not _p or _p.endswith('/') or _meme_has_symlink_ancestor(_p) or _meme_os.path.islink(_p) or (_meme_os.path.exists(_p) and not _meme_os.path.isfile(_p)):",
                "        _meme_builtins.print(f'Error writing file: {path}')",
                "        raise _meme_builtins.SystemExit(1)",
                "    _dir = _meme_os.path.dirname(_p) or '.'",
                "    _tmp = None",
                "    _fd = None",
                "    try:",
                "        _fd, _tmp = _meme_tempfile.mkstemp(prefix='.meme_tmp_', dir=_dir)",
                "        if _meme_builtins.hasattr(_meme_os, 'fchmod'):",
                "            _um = _meme_os.umask(0)",
                "            _meme_os.umask(_um)",
                "            _meme_os.fchmod(_fd, 0o666 & ~_um)",
                "        with _meme_builtins.open(_fd, 'w', encoding='utf-8') as _f:",
                "            _fd = None",
                "            _f.write(content)",
                "        if _meme_os.path.islink(_p) or (_meme_os.path.exists(_p) and not _meme_os.path.isfile(_p)):",
                "            raise _meme_builtins.OSError('symlink target')",
                "        _meme_os.replace(_tmp, _p)",
                "        _tmp = None",
                "    except _meme_builtins.Exception:",
                "        if _fd is not None:",
                "            try: _meme_os.close(_fd)",
                "            except _meme_builtins.Exception: pass",
                "        if _tmp is not None:",
                "            try: _meme_os.unlink(_tmp)",
                "            except _meme_builtins.Exception: pass",
                "        _meme_builtins.print(f'Error writing file: {path}')",
                "        raise _meme_builtins.SystemExit(1)",
                "",
                "def _meme_append_file(path: str, content: str) -> None:",
                "    _p = path.strip()",
                "    if not _p or _p.endswith('/') or _meme_has_symlink_ancestor(_p) or _meme_os.path.islink(_p) or (_meme_os.path.exists(_p) and not _meme_os.path.isfile(_p)):",
                "        _meme_builtins.print(f'Error writing file: {path}')",
                "        raise _meme_builtins.SystemExit(1)",
                "    _fd = None",
                "    try:",
                "        _flags = _meme_os.O_WRONLY | _meme_os.O_CREAT | _meme_os.O_APPEND | _meme_os.O_NOFOLLOW",
                "        if _meme_builtins.hasattr(_meme_os, 'O_NONBLOCK'):",
                "            _flags |= _meme_os.O_NONBLOCK",
                "        _fd = _meme_os.open(_p, _flags, 0o644)",
                "        if not _meme_stat.S_ISREG(_meme_os.fstat(_fd).st_mode):",
                "            raise _meme_builtins.OSError('not regular file')",
                "        if _meme_builtins.hasattr(_meme_os, 'set_blocking'):",
                "            _meme_os.set_blocking(_fd, True)",
                "        with _meme_builtins.open(_fd, 'a', encoding='utf-8') as _f:",
                "            _fd = None",
                "            _f.write(content)",
                "    except _meme_builtins.Exception:",
                "        if _fd is not None:",
                "            try: _meme_os.close(_fd)",
                "            except _meme_builtins.Exception: pass",
                "        _meme_builtins.print(f'Error writing file: {path}')",
                "        raise _meme_builtins.SystemExit(1)",
                "",
                "def _meme_safe_copy_bytes(_sp: str, dst_path: str) -> None:",
                "    _p = dst_path.strip()",
                "    if not _p or _p.endswith('/') or _meme_has_symlink_ancestor(_p) or _meme_os.path.islink(_p) or (_meme_os.path.exists(_p) and not _meme_os.path.isfile(_p)):",
                "        raise _meme_builtins.OSError('invalid destination')",
                "    _dir = _meme_os.path.dirname(_p) or '.'",
                "    _tmp = None",
                "    _fd = None",
                "    _rfd = None",
                "    try:",
                "        _rflags = _meme_os.O_RDONLY",
                "        if _meme_builtins.hasattr(_meme_os, 'O_NONBLOCK'):",
                "            _rflags |= _meme_os.O_NONBLOCK",
                "        _rfd = _meme_os.open(_sp, _rflags)",
                "        if not _meme_stat.S_ISREG(_meme_os.fstat(_rfd).st_mode):",
                "            raise _meme_builtins.OSError('source not regular file')",
                "        if _meme_builtins.hasattr(_meme_os, 'set_blocking'):",
                "            _meme_os.set_blocking(_rfd, True)",
                "        _fd, _tmp = _meme_tempfile.mkstemp(prefix='.meme_tmp_', dir=_dir)",
                "        if _meme_builtins.hasattr(_meme_os, 'fchmod'):",
                "            _um = _meme_os.umask(0)",
                "            _meme_os.umask(_um)",
                "            _meme_os.fchmod(_fd, 0o666 & ~_um)",
                "        with _meme_builtins.open(_rfd, 'rb') as _fin, _meme_builtins.open(_fd, 'wb') as _fout:",
                "            _rfd = None",
                "            _fd = None",
                "            _meme_shutil.copyfileobj(_fin, _fout)",
                "        if _meme_os.path.islink(_p) or (_meme_os.path.exists(_p) and not _meme_os.path.isfile(_p)):",
                "            raise _meme_builtins.OSError('symlink destination')",
                "        _meme_os.replace(_tmp, _p)",
                "        _tmp = None",
                "    except _meme_builtins.Exception:",
                "        if _rfd is not None:",
                "            try: _meme_os.close(_rfd)",
                "            except _meme_builtins.Exception: pass",
                "        if _fd is not None:",
                "            try: _meme_os.close(_fd)",
                "            except _meme_builtins.Exception: pass",
                "        if _tmp is not None:",
                "            try: _meme_os.unlink(_tmp)",
                "            except _meme_builtins.Exception: pass",
                "        raise",
                "",
                "def _meme_copy_file(src: str, dst: str) -> None:",
                "    _sp = _meme_resolve_path(src)",
                "    if not _meme_os.path.isfile(_sp):",
                "        _meme_builtins.print(f'Error copying file: {src}')",
                "        raise _meme_builtins.SystemExit(1)",
                "    try:",
                "        _meme_safe_copy_bytes(_sp, dst)",
                "    except _meme_builtins.Exception:",
                "        _meme_builtins.print(f'Error copying file: {src}')",
                "        raise _meme_builtins.SystemExit(1)",
                "",
                "def _meme_move_file(src: str, dst: str) -> None:",
                "    _sp = src.strip()",
                "    if not _sp or _sp.endswith('/') or _meme_has_symlink_ancestor(_sp) or _meme_os.path.islink(_sp) or not _meme_os.path.isfile(_sp):",
                "        _meme_builtins.print(f'Error moving file: {src}')",
                "        raise _meme_builtins.SystemExit(1)",
                "    try:",
                "        _target = dst.strip()",
                "        if not _target or _target.endswith('/') or _meme_has_symlink_ancestor(_target) or _meme_os.path.islink(_target) or (_meme_os.path.exists(_target) and not _meme_os.path.isfile(_target)):",
                "            raise _meme_builtins.OSError('invalid destination')",
                "        try:",
                "            _meme_os.replace(_sp, _target)",
                "        except _meme_builtins.OSError as _e:",
                "            if _e.errno != _meme_errno.EXDEV:",
                "                raise",
                "            _meme_safe_copy_bytes(_sp, _target)",
                "            _meme_os.unlink(_sp)",
                "    except _meme_builtins.Exception:",
                "        _meme_builtins.print(f'Error moving file: {src}')",
                "        raise _meme_builtins.SystemExit(1)",
                "",
                "def _meme_rename_file(path: str, new_name: str) -> None:",
                "    _sp = path.strip()",
                "    if not _sp or _sp.endswith('/') or _meme_has_symlink_ancestor(_sp) or _meme_os.path.islink(_sp) or not _meme_os.path.isfile(_sp):",
                "        _meme_builtins.print(f'Error renaming file: {path}')",
                "        raise _meme_builtins.SystemExit(1)",
                "    try:",
                "        _dir = _meme_os.path.dirname(_sp)",
                "        _nn = new_name.strip()",
                "        if not _nn or _nn in ('.', '..') or '/' in _nn or '\\\\' in _nn:",
                "            raise _meme_builtins.OSError('invalid new name')",
                "        _target = _meme_os.path.join(_dir, _nn) if _dir else _nn",
                "        if _meme_os.path.abspath(_sp) == _meme_os.path.abspath(_target):",
                "            return",
                "        if not _target or _meme_os.path.islink(_target) or (_meme_os.path.exists(_target) and not _meme_os.path.isfile(_target)):",
                "            raise _meme_builtins.OSError('invalid destination')",
                "        try:",
                "            _meme_os.replace(_sp, _target)",
                "        except _meme_builtins.OSError as _e:",
                "            if _e.errno != _meme_errno.EXDEV:",
                "                raise",
                "            _meme_safe_copy_bytes(_sp, _target)",
                "            _meme_os.unlink(_sp)",
                "    except _meme_builtins.Exception:",
                "        _meme_builtins.print(f'Error renaming file: {path}')",
                "        raise _meme_builtins.SystemExit(1)",
                "",
                "def _meme_delete_file(path: str) -> None:",
                "    _p = path.strip()",
                "    if not _p or _p.endswith('/') or _meme_has_symlink_ancestor(_p) or _meme_os.path.islink(_p):",
                "        _meme_builtins.print(f'Error deleting file: {path}')",
                "        raise _meme_builtins.SystemExit(1)",
                "    try:",
                "        if not _meme_stat.S_ISREG(_meme_os.lstat(_p).st_mode):",
                "            raise _meme_builtins.OSError('not regular file')",
                "        _meme_os.unlink(_p)",
                "    except _meme_builtins.Exception:",
                "        _meme_builtins.print(f'Error deleting file: {path}')",
                "        raise _meme_builtins.SystemExit(1)",
                "",
                "def _meme_create_directory(path: str) -> None:",
                "    _p = path.strip()",
                "    if not _p:",
                "        return",
                "    try:",
                "        _trimmed = _p.rstrip('/') or _p",
                "        if _meme_has_symlink_ancestor(_p) or _meme_os.path.islink(_trimmed):",
                "            raise _meme_builtins.OSError('symlink in path')",
                "        _meme_os.makedirs(_p, mode=0o755, exist_ok=True)",
                "        if _meme_os.path.islink(_trimmed) or not _meme_os.path.isdir(_p):",
                "            raise _meme_builtins.OSError('not directory')",
                "    except _meme_builtins.Exception:",
                "        _meme_builtins.print(f'Error creating directory: {path}')",
                "        raise _meme_builtins.SystemExit(1)",
                "",
                "def _meme_list_files(path: str) -> list[str]:",
                "    _rp = _meme_resolve_path(path)",
                "    if not _meme_os.path.isdir(_rp):",
                "        _meme_builtins.print(f'Error listing directory: {path}')",
                "        raise _meme_builtins.SystemExit(1)",
                "    try:",
                "        entries = _meme_os.listdir(_rp)",
                "        return _meme_builtins.sorted(entries)",
                "    except _meme_builtins.Exception:",
                "        _meme_builtins.print(f'Error listing directory: {path}')",
                "        raise _meme_builtins.SystemExit(1)",
                "",
            ]
        )

    if gen.uses_json_io:
        header.extend(
            [
                "def _meme_read_json_list(path: str, elem_type: str = 'Float'):",
                "    try:",
                "        _rp = _meme_resolve_path(path)",
                "        if not _meme_os.path.isfile(_rp):",
                "            raise _meme_builtins.OSError('not a regular file')",
                "        with _meme_builtins.open(_rp, 'r', encoding='utf-8') as _f:",
                "            _data = _meme_json.load(_f)",
                "        if not _meme_builtins.isinstance(_data, _meme_builtins.list):",
                "            raise _meme_builtins.ValueError('Expected JSON list')",
                "        _out = []",
                "        for _x in _data:",
                "            if _x is None:",
                "                raise _meme_builtins.ValueError('JSON null is not allowed')",
                "            if elem_type == 'Int':",
                "                if _meme_builtins.isinstance(_x, _meme_builtins.bool) or not _meme_builtins.isinstance(_x, _meme_builtins.int):",
                "                    raise _meme_builtins.ValueError(f'Expected Int element, got {_x!r}')",
                "                _out.append(_meme_builtins.int(_x))",
                "            elif elem_type == 'Float':",
                "                if _meme_builtins.isinstance(_x, _meme_builtins.bool) or not _meme_builtins.isinstance(_x, (_meme_builtins.int, _meme_builtins.float)):",
                "                    raise _meme_builtins.ValueError(f'Expected Float element, got {_x!r}')",
                "                _out.append(_meme_builtins.float(_x))",
                "            elif elem_type == 'String':",
                "                if not _meme_builtins.isinstance(_x, _meme_builtins.str):",
                "                    raise _meme_builtins.ValueError(f'Expected String element, got {_x!r}')",
                "                _out.append(_x)",
                "            elif elem_type == 'Bool':",
                "                if not _meme_builtins.isinstance(_x, _meme_builtins.bool):",
                "                    raise _meme_builtins.ValueError(f'Expected Bool element, got {_x!r}')",
                "                _out.append(_x)",
                "            else:",
                "                raise _meme_builtins.ValueError(f'Unsupported element type: {elem_type}')",
                "        return _out",
                "    except _meme_builtins.Exception as _e:",
                "        _meme_builtins.print(f'Error reading JSON file: {_e}', file=_meme_sys.stderr)",
                "        raise _meme_builtins.SystemExit(1)",
                "",
                "def _meme_read_json_list_opt(path: str, elem_type: str = 'Float'):",
                "    _rp = _meme_resolve_path(path)",
                "    if not _meme_os.path.isfile(_rp):",
                "        return None",
                "    try:",
                "        with _meme_builtins.open(_rp, 'r', encoding='utf-8') as _f:",
                "            _data = _meme_json.load(_f)",
                "        if not _meme_builtins.isinstance(_data, _meme_builtins.list):",
                "            return None",
                "        _out = []",
                "        for _x in _data:",
                "            if _x is None:",
                "                return None",
                "            if elem_type == 'Int':",
                "                if _meme_builtins.isinstance(_x, _meme_builtins.bool) or not _meme_builtins.isinstance(_x, _meme_builtins.int):",
                "                    return None",
                "                _out.append(_meme_builtins.int(_x))",
                "            elif elem_type == 'Float':",
                "                if _meme_builtins.isinstance(_x, _meme_builtins.bool) or not _meme_builtins.isinstance(_x, (_meme_builtins.int, _meme_builtins.float)):",
                "                    return None",
                "                _out.append(_meme_builtins.float(_x))",
                "            elif elem_type == 'String':",
                "                if not _meme_builtins.isinstance(_x, _meme_builtins.str):",
                "                    return None",
                "                _out.append(_x)",
                "            elif elem_type == 'Bool':",
                "                if not _meme_builtins.isinstance(_x, _meme_builtins.bool):",
                "                    return None",
                "                _out.append(_x)",
                "            else:",
                "                return None",
                "        return _out",
                "    except _meme_builtins.Exception:",
                "        return None",
                "",
            ]
        )

    if gen.uses_math:
        header.extend(
            [
                "def _meme_int_div(a: int, b: int) -> int:",
                "    return -((-a) // b) if (a < 0) ^ (b < 0) else a // b",
                "",
                "def _meme_int_mod(a: int, b: int) -> int:",
                "    return a - _meme_int_div(a, b) * b",
                "",
            ]
        )

    if gen.uses_input_helpers:
        header.extend(
            [
                "def _meme_parse_int(s: str) -> int:",
                "    ts = s.strip()",
                "    try:",
                "        v = _meme_builtins.int(ts)",
                "        if v < -9223372036854775808 or v > 9223372036854775807:",
                "            raise _meme_builtins.ValueError",
                "        return v",
                "    except _meme_builtins.ValueError:",
                "        _meme_builtins.print(f'Error parsing integer: {s}')",
                "        raise _meme_builtins.SystemExit(1)",
                "",
                "def _meme_parse_float(s: str) -> float:",
                "    try:",
                "        return _meme_builtins.float(s.strip())",
                "    except _meme_builtins.ValueError:",
                "        return 0.0",
                "",
            ]
        )

    if gen.uses_random:
        header.extend(
            [
                "_MEME_RNG_STATE = 88172645463325252",
                "_MEME_U64_MASK = 0xFFFFFFFFFFFFFFFF",
                "def _meme_seed_random(seed: int) -> None:",
                "    global _MEME_RNG_STATE",
                "    _MEME_RNG_STATE = _meme_builtins.int(seed) & _MEME_U64_MASK",
                "def _meme_rand64() -> int:",
                "    global _MEME_RNG_STATE",
                "    _MEME_RNG_STATE = (_MEME_RNG_STATE + 0x9E3779B97F4A7C15) & _MEME_U64_MASK",
                "    _z = _MEME_RNG_STATE",
                "    _z = ((_z ^ (_z >> 30)) * 0xBF58476D1CE4E5B9) & _MEME_U64_MASK",
                "    _z = ((_z ^ (_z >> 27)) * 0x94D049BB133111EB) & _MEME_U64_MASK",
                "    return (_z ^ (_z >> 31)) & _MEME_U64_MASK",
                "def _meme_rand_float() -> float:",
                "    return (_meme_rand64() >> 11) * (1.0 / 9007199254740992.0)",
                "def _meme_rand_float_range(lo: float, hi: float) -> float:",
                "    _lo = _meme_builtins.float(lo)",
                "    _hi = _meme_builtins.float(hi)",
                "    if not _meme_rand_math.isfinite(_lo) or not _meme_rand_math.isfinite(_hi) or _lo > _hi or not _meme_rand_math.isfinite(_hi - _lo):",
                "        _meme_builtins.print('Error: random float range invalid', file=_meme_sys.stderr)",
                "        _meme_sys.exit(1)",
                "    _r = _meme_rand_float()",
                "    if _lo == _hi:",
                "        return _lo",
                "    _v = _lo + _r * (_hi - _lo)",
                "    if _v >= _hi:",
                "        _v = _meme_rand_math.nextafter(_hi, _lo)",
                "    return _v",
                "def _meme_rand_int(lo: int, hi: int) -> int:",
                "    _lo = _meme_builtins.int(lo)",
                "    _hi = _meme_builtins.int(hi)",
                "    if _hi < _lo:",
                "        _meme_builtins.print('Error: random integer range invalid', file=_meme_sys.stderr)",
                "        _meme_sys.exit(1)",
                "    if _hi == _lo:",
                "        return _lo",
                "    _diff = ((_hi & _MEME_U64_MASK) - (_lo & _MEME_U64_MASK)) & _MEME_U64_MASK",
                "    if _diff == _MEME_U64_MASK:",
                "        _r = _meme_rand64()",
                "        return _r - 0x10000000000000000 if _r >= 0x8000000000000000 else _r",
                "    _rng = _diff + 1",
                "    _thr = (0x10000000000000000 - _rng) % _rng",
                "    while True:",
                "        _r = _meme_rand64()",
                "        if _r >= _thr:",
                "            return _lo + (_r % _rng)",
                "",
            ]
        )

    if gen.uses_csprng:
        header.extend(
            [
                "def _meme_secure_random_hex(n_bytes: int) -> str:",
                "    _n = _meme_builtins.int(n_bytes)",
                "    if _n < 0 or _n > 1048576:",
                "        _meme_builtins.print('Error: secure random byte count out of range (0..1048576)', file=_meme_sys.stderr)",
                "        _meme_sys.exit(1)",
                "    if _n == 0:",
                "        return ''",
                "    return _meme_secrets.token_hex(_n)",
                "def _meme_secure_random_int(lo: int, hi: int) -> int:",
                "    _lo = _meme_builtins.int(lo)",
                "    _hi = _meme_builtins.int(hi)",
                "    if _hi < _lo:",
                "        _meme_builtins.print('Error: secure random range invalid', file=_meme_sys.stderr)",
                "        _meme_sys.exit(1)",
                "    if _hi == _lo:",
                "        return _lo",
                "    _mask = 0xFFFFFFFFFFFFFFFF",
                "    _diff = ((_hi & _mask) - (_lo & _mask)) & _mask",
                "    if _diff == _mask:",
                "        _r = _meme_builtins.int.from_bytes(_meme_secrets.token_bytes(8), 'little')",
                "        return _r - 0x10000000000000000 if _r >= 0x8000000000000000 else _r",
                "    _rng = _diff + 1",
                "    _thr = (0x10000000000000000 - _rng) % _rng",
                "    while True:",
                "        _r = _meme_builtins.int.from_bytes(_meme_secrets.token_bytes(8), 'little')",
                "        if _r >= _thr:",
                "            return _lo + (_r % _rng)",
                "def _meme_random_uuid() -> str:",
                "    _b = _meme_builtins.bytearray(_meme_secrets.token_bytes(16))",
                "    _b[6] = (_b[6] & 0x0F) | 0x40",
                "    _b[8] = (_b[8] & 0x3F) | 0x80",
                "    _h = _b.hex()",
                "    return f'{_h[0:8]}-{_h[8:12]}-{_h[12:16]}-{_h[16:20]}-{_h[20:32]}'",
                "",
            ]
        )

    if gen.uses_optional_helpers:
        header.extend(
            [
                "def _meme_unwrap(opt):",
                "    if opt is None:",
                "        _meme_builtins.print('Unwrap failed: Optional value is nothing')",
                "        raise _meme_builtins.SystemExit(1)",
                "    return opt",
                "",
                "def _meme_unwrap_or_else(opt, default_fn):",
                "    if opt is None:",
                "        return default_fn()",
                "    return opt",
                "",
            ]
        )

    if gen.uses_parse_int_or_else:
        header.extend(
            [
                "def _meme_parse_int_or_else(s: str, default_fn) -> int:",
                "    ts = s.strip()",
                "    try:",
                "        v = _meme_builtins.int(ts)",
                "        if v < -9223372036854775808 or v > 9223372036854775807:",
                "            return default_fn()",
                "        return v",
                "    except _meme_builtins.ValueError:",
                "        return default_fn()",
                "",
            ]
        )

    if gen.uses_is_digit:
        header.extend(
            [
                "def _meme_is_digit(s: str) -> bool:",
                "    return _meme_builtins.len(s) == 1 and '0' <= s <= '9'",
                "",
            ]
        )

    if gen.uses_is_letter:
        header.extend(
            [
                "def _meme_is_letter(s: str) -> bool:",
                "    return _meme_builtins.len(s) == 1 and (('A' <= s <= 'Z') or ('a' <= s <= 'z'))",
                "",
            ]
        )

    if gen.uses_is_upper:
        header.extend(
            [
                "def _meme_is_upper(s: str) -> bool:",
                "    return _meme_builtins.len(s) == 1 and 'A' <= s <= 'Z'",
                "",
            ]
        )

    if gen.uses_is_lower:
        header.extend(
            [
                "def _meme_is_lower(s: str) -> bool:",
                "    return _meme_builtins.len(s) == 1 and 'a' <= s <= 'z'",
                "",
            ]
        )

    if gen.uses_format_float:
        header.extend(
            [
                "def _meme_format_float(v: float, n: int) -> str:",
                "    neg = (v < 0.0)",
                "    mag = _meme_builtins.abs(v)",
                "    if n == 0:",
                "        r = _meme_math.floor(mag + 0.5)",
                "        if r == 0.0:",
                "            neg = False",
                "        s = f'{_meme_builtins.int(r)}'",
                "        return f'-{s}' if neg else s",
                "    factor = 10.0 ** n",
                "    rounded_total = _meme_math.floor(mag * factor + 0.5)",
                "    int_part = _meme_math.floor(rounded_total / factor)",
                "    frac_part = _meme_builtins.int(rounded_total - int_part * factor + 0.5)",
                "    if int_part == 0.0 and frac_part == 0:",
                "        neg = False",
                "    s = f'{_meme_builtins.int(int_part)}.{frac_part:0{n}d}'",
                "    return f'-{s}' if neg else s",
                "",
            ]
        )

    if gen.uses_bytes:
        header.extend(
            [
                "_MEME_BYTES_MAX = 268435456",
                "def _meme_bytes_of_size(n: int) -> bytearray:",
                "    _n = _meme_builtins.int(n)",
                "    if _n < 0 or _n > _MEME_BYTES_MAX:",
                "        _meme_builtins.print('Error: bytes size out of range (0..268435456)', file=_meme_sys.stderr)",
                "        _meme_sys.exit(1)",
                "    return _meme_builtins.bytearray(_n)",
                "def _meme_bytes_from_list(xs) -> bytearray:",
                "    _out = _meme_builtins.bytearray(_meme_builtins.len(xs))",
                "    for _i, _v in _meme_builtins.enumerate(xs):",
                "        _iv = _meme_builtins.int(_v)",
                "        if _iv < 0 or _iv > 255:",
                "            _meme_builtins.print('Error: byte value out of range (0..255)', file=_meme_sys.stderr)",
                "            _meme_sys.exit(1)",
                "        _out[_i] = _iv",
                "    return _out",
                "def _meme_bytes_get(b: bytearray, idx: int) -> int:",
                "    _i = _meme_builtins.int(idx)",
                "    if _i < 0 or _i >= _meme_builtins.len(b):",
                "        _meme_builtins.print('Error: bytes index out of range', file=_meme_sys.stderr)",
                "        _meme_sys.exit(1)",
                "    return b[_i]",
                "def _meme_bytes_set(b: bytearray, idx: int, val: int) -> None:",
                "    _i = _meme_builtins.int(idx)",
                "    if _i < 0 or _i >= _meme_builtins.len(b):",
                "        _meme_builtins.print('Error: bytes index out of range', file=_meme_sys.stderr)",
                "        _meme_sys.exit(1)",
                "    _v = _meme_builtins.int(val)",
                "    if _v < 0 or _v > 255:",
                "        _meme_builtins.print('Error: byte value out of range (0..255)', file=_meme_sys.stderr)",
                "        _meme_sys.exit(1)",
                "    b[_i] = _v",
                "def _meme_bytes_slice(b: bytearray, start: int, end: int) -> bytearray:",
                "    _n = _meme_builtins.len(b)",
                "    _s = _meme_builtins.int(start)",
                "    _e = _meme_builtins.int(end)",
                "    if _s < 0: _s = 0",
                "    if _s > _n: _s = _n",
                "    if _e < 0: _e = 0",
                "    if _e > _n: _e = _n",
                "    if _e <= _s: return _meme_builtins.bytearray()",
                "    return _meme_builtins.bytearray(b[_s:_e])",
                "def _meme_string_from_bytes(b: bytearray):",
                "    if 0 in b:",
                "        return None",
                "    try:",
                "        return b.decode('utf-8', errors='strict')",
                "    except _meme_builtins.UnicodeDecodeError:",
                "        return None",
                "",
            ]
        )

    if gen.uses_fbuf:
        header.extend(
            [
                "_MEME_FBUF_MAX = 33554432",
                "def _meme_fbuf_of_size(n: int):",
                "    _n = _meme_builtins.int(n)",
                "    if _n < 0 or _n > _MEME_FBUF_MAX:",
                "        _meme_builtins.print('Error: float buffer size out of range (0..33554432)', file=_meme_sys.stderr)",
                "        _meme_sys.exit(1)",
                "    return _meme_array.array('d', [0.0]) * _n",
                "def _meme_fbuf_from_list(xs):",
                "    return _meme_array.array('d', (_meme_builtins.float(_v) for _v in xs))",
                "def _meme_fbuf_get(fb, idx: int) -> float:",
                "    _i = _meme_builtins.int(idx)",
                "    if _i < 0 or _i >= _meme_builtins.len(fb):",
                "        _meme_builtins.print('Error: float buffer index out of range', file=_meme_sys.stderr)",
                "        _meme_sys.exit(1)",
                "    return _meme_builtins.float(fb[_i])",
                "def _meme_fbuf_set(fb, idx: int, val: float) -> None:",
                "    _i = _meme_builtins.int(idx)",
                "    if _i < 0 or _i >= _meme_builtins.len(fb):",
                "        _meme_builtins.print('Error: float buffer index out of range', file=_meme_sys.stderr)",
                "        _meme_sys.exit(1)",
                "    fb[_i] = _meme_builtins.float(val)",
                "def _meme_fbuf_slice(fb, start: int, end: int):",
                "    _n = _meme_builtins.len(fb)",
                "    _s = _meme_builtins.int(start)",
                "    _e = _meme_builtins.int(end)",
                "    if _s < 0: _s = 0",
                "    if _s > _n: _s = _n",
                "    if _e < 0: _e = 0",
                "    if _e > _n: _e = _n",
                "    if _e <= _s: return _meme_array.array('d')",
                "    return _meme_array.array('d', fb[_s:_e])",
                "def _meme_fbuf_fill(fb, val: float) -> None:",
                "    _v = _meme_builtins.float(val)",
                "    for _i in _meme_builtins.range(_meme_builtins.len(fb)):",
                "        fb[_i] = _v",
                "def _meme_fbuf_dot(a, b) -> float:",
                "    if _meme_builtins.len(a) != _meme_builtins.len(b):",
                "        _meme_builtins.print('Error: float buffer length mismatch', file=_meme_sys.stderr)",
                "        _meme_sys.exit(1)",
                "    _acc = 0.0",
                "    for _i in _meme_builtins.range(_meme_builtins.len(a)):",
                "        _acc += a[_i] * b[_i]",
                "    return _acc",
                "def _meme_fbuf_sum(fb) -> float:",
                "    _acc = 0.0",
                "    for _v in fb:",
                "        _acc += _v",
                "    return _acc",
                "",
            ]
        )
    if gen.uses_fbuf_bytes:
        header.extend(
            [
                "def _meme_bytes_from_fbuf(fb) -> bytearray:",
                "    if _meme_builtins.len(fb) == 0:",
                "        return _meme_builtins.bytearray()",
                "    _c = _meme_array.array('d', fb)",
                "    if _meme_sys.byteorder != 'little':",
                "        _c.byteswap()",
                "    return _meme_builtins.bytearray(_c.tobytes())",
                "def _meme_fbuf_from_bytes(b: bytearray):",
                "    if _meme_builtins.len(b) % 8 != 0:",
                "        return None",
                "    _out = _meme_array.array('d')",
                "    if _meme_builtins.len(b) > 0:",
                "        _out.frombytes(b)",
                "        if _meme_sys.byteorder != 'little':",
                "            _out.byteswap()",
                "    return _out",
                "",
            ]
        )

    if gen.uses_base64:
        header.extend(
            [
                "def _meme_base64_encode(b: bytearray) -> str:",
                "    return _meme_base64.b64encode(b).decode('ascii')",
                "def _meme_base64_decode(s: str):",
                "    if s == '':",
                "        return _meme_builtins.bytearray()",
                "    if _meme_builtins.len(s) % 4 != 0:",
                "        return None",
                "    try:",
                "        _raw = s.encode('ascii')",
                "        _dec = _meme_base64.b64decode(_raw, validate=True)",
                "        if _meme_base64.b64encode(_dec) != _raw:",
                "            return None",
                "        return _meme_builtins.bytearray(_dec)",
                "    except _meme_builtins.Exception:",
                "        return None",
                "",
            ]
        )

    if gen.uses_sha256_file:
        header.extend(
            [
                "def _meme_sha256_file(path: str):",
                "    _p = path.strip()",
                "    if not _p or _p.endswith('/') or '\\x00' in _p or _meme_has_symlink_ancestor(_p):",
                "        return None",
                "    _fd = None",
                "    try:",
                "        _flags = _meme_os.O_RDONLY",
                "        if _meme_builtins.hasattr(_meme_os, 'O_NOFOLLOW'):",
                "            _flags |= _meme_os.O_NOFOLLOW",
                "        if _meme_builtins.hasattr(_meme_os, 'O_NONBLOCK'):",
                "            _flags |= _meme_os.O_NONBLOCK",
                "        _fd = _meme_os.open(_p, _flags)",
                "        if not _meme_stat.S_ISREG(_meme_os.fstat(_fd).st_mode):",
                "            return None",
                "        if _meme_builtins.hasattr(_meme_os, 'set_blocking'):",
                "            _meme_os.set_blocking(_fd, True)",
                "        _h = _meme_hashlib.sha256()",
                "        while True:",
                "            try:",
                "                _chunk = _meme_os.read(_fd, 65536)",
                "            except _meme_builtins.OSError as _e:",
                "                if _e.errno == _meme_errno.EINTR:",
                "                    continue",
                "                return None",
                "            if not _chunk:",
                "                break",
                "            _h.update(_chunk)",
                "        return _h.hexdigest()",
                "    except _meme_builtins.Exception:",
                "        return None",
                "    finally:",
                "        if _fd is not None:",
                "            try: _meme_os.close(_fd)",
                "            except _meme_builtins.Exception: pass",
                "",
            ]
        )

    if gen.uses_bytes and gen.uses_file_io:
        header.extend(
            [
                "def _meme_read_file_bytes(path: str):",
                "    _p = path.strip()",
                "    if not _p or _p.endswith('/') or '\\x00' in _p or _meme_has_symlink_ancestor(_p):",
                "        return None",
                "    _fd = None",
                "    try:",
                "        _flags = _meme_os.O_RDONLY",
                "        if _meme_builtins.hasattr(_meme_os, 'O_NOFOLLOW'):",
                "            _flags |= _meme_os.O_NOFOLLOW",
                "        if _meme_builtins.hasattr(_meme_os, 'O_NONBLOCK'):",
                "            _flags |= _meme_os.O_NONBLOCK",
                "        _fd = _meme_os.open(_p, _flags)",
                "        _st = _meme_os.fstat(_fd)",
                "        if not _meme_stat.S_ISREG(_st.st_mode) or _st.st_size < 0 or _st.st_size > 268435456:",
                "            return None",
                "        if _meme_builtins.hasattr(_meme_os, 'set_blocking'):",
                "            _meme_os.set_blocking(_fd, True)",
                "        _out = _meme_builtins.bytearray()",
                "        while True:",
                "            try:",
                "                _chunk = _meme_os.read(_fd, 65536)",
                "            except _meme_builtins.OSError as _e:",
                "                if _e.errno == _meme_errno.EINTR:",
                "                    continue",
                "                return None",
                "            if not _chunk:",
                "                break",
                "            if _meme_builtins.len(_out) + _meme_builtins.len(_chunk) > 268435456:",
                "                return None",
                "            _out.extend(_chunk)",
                "        return _out",
                "    except _meme_builtins.Exception:",
                "        return None",
                "    finally:",
                "        if _fd is not None:",
                "            try: _meme_os.close(_fd)",
                "            except _meme_builtins.Exception: pass",
                "def _meme_read_file_bytes_chunk(count: int, path: str, offset: int):",
                "    _cnt = _meme_builtins.int(count)",
                "    _off = _meme_builtins.int(offset)",
                "    if _cnt < 0 or _cnt > 268435456 or _off < 0:",
                "        return None",
                "    _p = path.strip()",
                "    if not _p or _p.endswith('/') or '\\x00' in _p or _meme_has_symlink_ancestor(_p):",
                "        return None",
                "    _fd = None",
                "    try:",
                "        _flags = _meme_os.O_RDONLY",
                "        if _meme_builtins.hasattr(_meme_os, 'O_NOFOLLOW'):",
                "            _flags |= _meme_os.O_NOFOLLOW",
                "        if _meme_builtins.hasattr(_meme_os, 'O_NONBLOCK'):",
                "            _flags |= _meme_os.O_NONBLOCK",
                "        _fd = _meme_os.open(_p, _flags)",
                "        _st = _meme_os.fstat(_fd)",
                "        if not _meme_stat.S_ISREG(_st.st_mode):",
                "            return None",
                "        if _meme_builtins.hasattr(_meme_os, 'set_blocking'):",
                "            _meme_os.set_blocking(_fd, True)",
                "        if _cnt == 0 or _off >= _st.st_size:",
                "            return _meme_builtins.bytearray()",
                "        _want = _meme_builtins.min(_cnt, _st.st_size - _off)",
                "        _out = _meme_builtins.bytearray()",
                "        _pos = _off",
                "        while _meme_builtins.len(_out) < _want:",
                "            _need = _meme_builtins.min(65536, _want - _meme_builtins.len(_out))",
                "            try:",
                "                _chunk = _meme_os.pread(_fd, _need, _pos)",
                "            except _meme_builtins.OSError as _e:",
                "                if _e.errno == _meme_errno.EINTR:",
                "                    continue",
                "                return None",
                "            if not _chunk:",
                "                break",
                "            _out.extend(_chunk)",
                "            _pos += _meme_builtins.len(_chunk)",
                "        return _out",
                "    except _meme_builtins.Exception:",
                "        return None",
                "    finally:",
                "        if _fd is not None:",
                "            try: _meme_os.close(_fd)",
                "            except _meme_builtins.Exception: pass",
                "def _meme_write_file_bytes(path: str, data: bytearray) -> None:",
                "    _p = path.strip()",
                "    if not _p or _p.endswith('/') or '\\x00' in _p or _meme_has_symlink_ancestor(_p) or _meme_os.path.islink(_p) or (_meme_os.path.exists(_p) and not _meme_os.path.isfile(_p)):",
                "        _meme_builtins.print(f'Error writing file: {path}')",
                "        raise _meme_builtins.SystemExit(1)",
                "    _dir = _meme_os.path.dirname(_p) or '.'",
                "    _tmp = None",
                "    _fd = None",
                "    try:",
                "        _fd, _tmp = _meme_tempfile.mkstemp(prefix='.meme_tmp_', dir=_dir)",
                "        if _meme_builtins.hasattr(_meme_os, 'fchmod'):",
                "            _um = _meme_os.umask(0)",
                "            _meme_os.umask(_um)",
                "            _meme_os.fchmod(_fd, 0o666 & ~_um)",
                "        _mv = _meme_builtins.memoryview(data)",
                "        _written = 0",
                "        _total = _meme_builtins.len(data)",
                "        while _written < _total:",
                "            try:",
                "                _nw = _meme_os.write(_fd, _mv[_written:])",
                "            except _meme_builtins.OSError as _e:",
                "                if _e.errno == _meme_errno.EINTR:",
                "                    continue",
                "                raise",
                "            if _nw <= 0:",
                "                raise _meme_builtins.OSError('short write')",
                "            _written += _nw",
                "        _meme_os.close(_fd)",
                "        _fd = None",
                "        if _meme_os.path.islink(_p) or (_meme_os.path.exists(_p) and not _meme_os.path.isfile(_p)):",
                "            raise _meme_builtins.OSError('symlink destination')",
                "        _meme_os.replace(_tmp, _p)",
                "        _tmp = None",
                "    except _meme_builtins.Exception:",
                "        if _fd is not None:",
                "            try: _meme_os.close(_fd)",
                "            except _meme_builtins.Exception: pass",
                "        if _tmp is not None:",
                "            try: _meme_os.unlink(_tmp)",
                "            except _meme_builtins.Exception: pass",
                "        _meme_builtins.print(f'Error writing file: {path}')",
                "        raise _meme_builtins.SystemExit(1)",
                "",
            ]
        )

    header.extend(
        [
            "def _meme_fmt(val):",
            "    if _meme_builtins.isinstance(val, _meme_builtins.bool):",
            "        return 'true' if val else 'false'",
            "    if _meme_builtins.isinstance(val, _meme_builtins.bytearray):",
            "        return f'Bytes({_meme_builtins.len(val)})'",
        ]
    )
    if gen.uses_fbuf:
        header.extend(
            [
                "    if _meme_builtins.isinstance(val, _meme_array.array):",
                "        return f'FloatBuffer({_meme_builtins.len(val)})'",
            ]
        )
    header.extend(
        [
            "    if _meme_builtins.isinstance(val, _meme_builtins.float) and val.is_integer():",
            "        return _meme_builtins.str(_meme_builtins.int(val))",
            "    if _meme_builtins.isinstance(val, _meme_builtins.list):",
            "        return '[' + ', '.join(_meme_fmt(x) for x in val) + ']'",
            "    if _meme_builtins.isinstance(val, _meme_builtins.dict):",
            "        _items = _meme_builtins.sorted((_meme_fmt(k), _meme_fmt(v)) for k, v in val.items())",
            "        return '{' + ', '.join(f'{k}: {v}' for k, v in _items) + '}'",
            "    if _meme_builtins.isinstance(val, _meme_builtins.set):",
            "        return '{' + ', '.join(_meme_fmt(x) for x in _meme_builtins.sorted(val)) + '}'",
            "    if _meme_builtins.hasattr(val, '__dataclass_fields__'):",
            "        _fields = [f'{k}={_meme_fmt(_meme_builtins.getattr(val, k))}' for k in val.__dataclass_fields__]",
            "        return f'{val.__class__.__name__}({', '.join(_fields)})'",
            "    return _meme_builtins.str(val)",
            "",
        ]
    )
    if record_lines:
        header.extend(record_lines)
    if gen.uses_raw_mode:
        header.extend(
            [
                "_meme_raw_mode_active = False",
                "_meme_orig_termios = None",
                "_meme_raw_atexit_registered = False",
                "",
                "def _meme_exit_raw_mode() -> None:",
                "    global _meme_raw_mode_active",
                "    if not _meme_raw_mode_active:",
                "        return",
                "    _meme_raw_mode_active = False",
                "    if _meme_orig_termios is not None:",
                "        try:",
                "            if _meme_os.isatty(0):",
                "                _meme_termios.tcsetattr(0, _meme_termios.TCSAFLUSH, _meme_orig_termios)",
                "        except (_meme_builtins.OSError, _meme_termios.error):",
                "            pass",
                "",
                "def _meme_enter_raw_mode() -> None:",
                "    global _meme_raw_mode_active, _meme_orig_termios, _meme_raw_atexit_registered",
                "    if _meme_raw_mode_active:",
                "        return",
                "    if not _meme_os.isatty(0):",
                "        return",
                "    try:",
                "        _orig = _meme_termios.tcgetattr(0)",
                "        _raw = [_orig[0], _orig[1], _orig[2], _orig[3], _orig[4], _orig[5], _meme_builtins.list(_orig[6])]",
                "        _raw[0] &= ~(_meme_termios.BRKINT | _meme_termios.ICRNL | _meme_termios.INPCK | _meme_termios.ISTRIP | _meme_termios.IXON)",
                "        _raw[2] |= _meme_termios.CS8",
                "        _raw[3] &= ~(_meme_termios.ECHO | _meme_termios.ICANON | _meme_termios.IEXTEN | _meme_termios.ISIG)",
                "        _raw[6][_meme_termios.VMIN] = 1",
                "        _raw[6][_meme_termios.VTIME] = 0",
                "        _meme_termios.tcsetattr(0, _meme_termios.TCSAFLUSH, _raw)",
                "        _meme_orig_termios = _orig",
                "        _meme_raw_mode_active = True",
                "        if not _meme_raw_atexit_registered:",
                "            _meme_atexit.register(_meme_exit_raw_mode)",
                "            _meme_raw_atexit_registered = True",
                "    except (_meme_builtins.OSError, _meme_termios.error):",
                "        pass",
                "",
            ]
        )
    if gen.uses_is_terminal:
        header.extend(
            [
                "def _meme_is_terminal() -> bool:",
                "    try:",
                "        return _meme_os.isatty(0) and _meme_os.isatty(1)",
                "    except _meme_builtins.OSError:",
                "        return False",
                "",
            ]
        )
    if gen.uses_terminal_size:
        header.extend(
            [
                "def _meme_terminal_size():",
                "    for _fd in (1, 0):",
                "        try:",
                "            if not _meme_os.isatty(_fd):",
                "                continue",
                "            _buf = _meme_fcntl.ioctl(_fd, _meme_termios.TIOCGWINSZ, b'\\x00' * 8)",
                "            _rows, _cols, _, _ = _meme_struct.unpack('HHHH', _buf)",
                "            if _rows > 0 and _cols > 0:",
                "                return TerminalSize(rows=_rows, cols=_cols)",
                "        except _meme_builtins.OSError:",
                "            continue",
                "    return None",
                "",
            ]
        )
    if gen.uses_file_stat:
        header.extend(
            [
                "def _meme_file_stat(path: str):",
                "    _p = path.strip()",
                "    if not _p or '\\x00' in _p:",
                "        return None",
                "    try:",
                "        _st = _meme_os.lstat(_p)",
                "    except _meme_builtins.OSError:",
                "        return None",
                "    return FileStat(",
                "        size=_meme_builtins.int(_st.st_size),",
                "        mtime=_meme_builtins.int(_st.st_mtime_ns // 1000000000),",
                "        ctime=_meme_builtins.int(_st.st_ctime_ns // 1000000000),",
                "        is_file=_meme_stat.S_ISREG(_st.st_mode),",
                "        is_dir=_meme_stat.S_ISDIR(_st.st_mode),",
                "        is_symlink=_meme_stat.S_ISLNK(_st.st_mode),",
                "    )",
                "",
            ]
        )
    if gen.uses_realpath or gen.uses_path_within:
        header.extend(
            [
                "def _meme_realpath(path: str):",
                "    _p = path.strip()",
                "    if not _p or '\\x00' in _p:",
                "        return None",
                "    try:",
                "        return _meme_os.path.realpath(_p, strict=True)",
                "    except _meme_builtins.OSError:",
                "        return None",
                "",
            ]
        )
    if gen.uses_path_within:
        header.extend(
            [
                "def _meme_path_within(path: str, root: str) -> bool:",
                "    _rp = _meme_realpath(path)",
                "    _rr = _meme_realpath(root)",
                "    if _rp is None or _rr is None:",
                "        return False",
                "    if _rp == _rr:",
                "        return True",
                "    if _rr == '/':",
                "        return _rp.startswith('/')",
                "    return _rp.startswith(_rr + '/')",
                "",
            ]
        )
    if gen.uses_monotonic_ms:
        header.extend(
            [
                "def _meme_monotonic_ms() -> int:",
                "    return _meme_builtins.int(_meme_time.monotonic_ns() // 1000000)",
                "",
            ]
        )
    if gen.uses_read_key:
        csi_py = ", ".join(f"b'{seq}': '{name}'" for seq, name in CSI_KEY_TABLE)
        ss3_py = ", ".join(f"{ord(ch)}: '{name}'" for ch, name in SS3_KEY_TABLE)
        header.extend(
            [
                f"_MEME_CSI_KEYS = {{ {csi_py} }}",
                f"_MEME_SS3_KEYS = {{ {ss3_py} }}",
                "",
                "def _meme_read_byte(timeout_ms):",
                "    if timeout_ms is None:",
                "        _has_to = False",
                "        _deadline = 0.0",
                "    else:",
                "        _has_to = True",
                "        _ms = _meme_builtins.int(timeout_ms)",
                "        if _ms < 0:",
                "            _ms = 0",
                "        if _ms > 9223372036854:",
                "            _has_to = False",
                "            _deadline = 0.0",
                "        else:",
                "            _deadline = _meme_time.monotonic() + (_ms / 1000.0)",
                "    _poller = _meme_select.poll() if _meme_builtins.hasattr(_meme_select, 'poll') else None",
                "    if _poller is not None:",
                "        try:",
                "            _poller.register(0, _meme_select.POLLIN)",
                "        except (_meme_builtins.OSError, _meme_builtins.ValueError):",
                "            return None",
                "    while True:",
                "        if _has_to:",
                "            _rem = _deadline - _meme_time.monotonic()",
                "            _wait_s = 0.0 if _rem <= 0.0 else _rem",
                "        else:",
                "            _wait_s = None",
                "        try:",
                "            if _poller is not None:",
                "                _wait_ms = -1 if _wait_s is None else (2147483647 if _wait_s >= 2147483.647 else _meme_builtins.min(2147483647, _meme_builtins.int(_wait_s * 1000.0 + 0.999999)))",
                "                _evs = _poller.poll(_wait_ms)",
                "                if not _evs:",
                "                    if _has_to and _meme_time.monotonic() < _deadline:",
                "                        continue",
                "                    return None",
                "                _ev = _evs[0][1]",
                "                if (_ev & (_meme_select.POLLERR | _meme_select.POLLNVAL)) or ((_ev & _meme_select.POLLHUP) and not (_ev & _meme_select.POLLIN)):",
                "                    return None",
                "            else:",
                "                _sel_s = None if _wait_s is None else _meme_builtins.min(_wait_s, 2147483.647)",
                "                _r, _, _ = _meme_select.select([0], [], [], _sel_s)",
                "                if not _r:",
                "                    if _has_to and _meme_time.monotonic() < _deadline:",
                "                        continue",
                "                    return None",
                "            _ch = _meme_os.read(0, 1)",
                "        except _meme_builtins.OSError as _e:",
                "            if _e.errno in (_meme_errno.EINTR, _meme_errno.EAGAIN, _meme_errno.EWOULDBLOCK):",
                "                if _has_to and _meme_time.monotonic() >= _deadline:",
                "                    return None",
                "                continue",
                "            return None",
                "        except _meme_builtins.ValueError:",
                "            return None",
                "        if not _ch:",
                "            return None",
                "        return _ch[0]",
                "",
                "def _meme_read_key(timeout_ms):",
                "    _b0 = _meme_read_byte(timeout_ms)",
                "    if _b0 is None:",
                "        return None",
                "    if _b0 in (0x0D, 0x0A):",
                "        return 'enter'",
                "    if _b0 == 0x09:",
                "        return 'tab'",
                "    if _b0 in (0x7F, 0x08):",
                "        return 'backspace'",
                "    if _b0 == 0x00:",
                "        return 'ctrl+space'",
                "    if 0x01 <= _b0 <= 0x1A:",
                "        return 'ctrl+' + _meme_builtins.chr(_b0 + 0x60)",
                "    if _b0 == 0x1B:",
                f"        _b1 = _meme_read_byte({READ_KEY_ESC_TIMEOUT_MS})",
                "        if _b1 is None:",
                "            return 'escape'",
                "        if _b1 == 0x5B:",
                "            _seq = _meme_builtins.bytearray([0x5B])",
                f"            while _meme_builtins.len(_seq) < {READ_KEY_CSI_MAX_LEN}:",
                f"                _nb = _meme_read_byte({READ_KEY_ESC_TIMEOUT_MS})",
                "                if _nb is None:",
                "                    break",
                "                _seq.append(_nb)",
                "                if 0x40 <= _nb <= 0x7E:",
                "                    break",
                "            if _meme_builtins.len(_seq) == 1:",
                "                return 'alt+['",
                "            return _MEME_CSI_KEYS.get(_meme_builtins.bytes(_seq), 'unknown')",
                "        if _b1 == 0x4F:",
                f"            _b2 = _meme_read_byte({READ_KEY_ESC_TIMEOUT_MS})",
                "            if _b2 is None:",
                "                return 'alt+O'",
                "            return _MEME_SS3_KEYS.get(_b2, 'unknown')",
                "        if 0x20 <= _b1 <= 0x7E:",
                "            return 'alt+' + _meme_builtins.chr(_b1)",
                "        return 'unknown'",
                "    if 0x20 <= _b0 <= 0x7E:",
                "        return _meme_builtins.chr(_b0)",
                "    if 0xC2 <= _b0 <= 0xF4:",
                "        if _b0 <= 0xDF:",
                "            _need = 2",
                "        elif _b0 <= 0xEF:",
                "            _need = 3",
                "        else:",
                "            _need = 4",
                "        _bs = _meme_builtins.bytearray([_b0])",
                "        for _ in _meme_builtins.range(_need - 1):",
                f"            _nb = _meme_read_byte({READ_KEY_ESC_TIMEOUT_MS})",
                "            if _nb is None or (_nb & 0xC0) != 0x80:",
                "                return 'unknown'",
                "            _bs.append(_nb)",
                "        if _need == 2:",
                "            _cp = ((_bs[0] & 0x1F) << 6) | (_bs[1] & 0x3F)",
                "            if _cp < 0x80 or _cp > 0x7FF:",
                "                return 'unknown'",
                "        elif _need == 3:",
                "            _cp = ((_bs[0] & 0x0F) << 12) | ((_bs[1] & 0x3F) << 6) | (_bs[2] & 0x3F)",
                "            if _cp < 0x800 or _cp > 0xFFFF or (0xD800 <= _cp <= 0xDFFF):",
                "                return 'unknown'",
                "        else:",
                "            _cp = ((_bs[0] & 0x07) << 18) | ((_bs[1] & 0x3F) << 12) | ((_bs[2] & 0x3F) << 6) | (_bs[3] & 0x3F)",
                "            if _cp < 0x10000 or _cp > 0x10FFFF:",
                "                return 'unknown'",
                "        return _bs.decode('utf-8')",
                "    return 'unknown'",
                "",
            ]
        )
    if gen.uses_sleep_ms:
        header.extend(
            [
                "def _meme_sleep_ms(ms: int) -> None:",
                "    _rem = _meme_builtins.int(ms)",
                "    while _rem > 0:",
                "        _chunk = 86400000 if _rem > 86400000 else _rem",
                "        _meme_time.sleep(_chunk / 1000.0)",
                "        _rem -= _chunk",
                "",
            ]
        )
    if gen.uses_math_helpers:
        header.extend(
            [
                "def _meme_check_i64(r: float, name: str) -> int:",
                "    if not _meme_math.isfinite(r) or r < -9223372036854775808.0 or r >= 9223372036854775808.0:",
                "        _meme_builtins.print(f'Error: {name} requires finite value in Int range')",
                "        raise _meme_builtins.SystemExit(1)",
                "    return _meme_builtins.int(r)",
                "",
                "def _meme_int_of(x: float) -> int:",
                "    return _meme_check_i64(x, 'int of')",
                "",
                "def _meme_floor(x: float) -> int:",
                "    if not _meme_math.isfinite(x) or x < -9223372036854775808.0 or x >= 9223372036854775808.0:",
                "        _meme_builtins.print('Error: floor requires finite value in Int range')",
                "        raise _meme_builtins.SystemExit(1)",
                "    return _meme_check_i64(_meme_builtins.float(_meme_math.floor(x)), 'floor')",
                "",
                "def _meme_ceil(x: float) -> int:",
                "    if not _meme_math.isfinite(x) or x < -9223372036854775808.0 or x >= 9223372036854775808.0:",
                "        _meme_builtins.print('Error: ceil requires finite value in Int range')",
                "        raise _meme_builtins.SystemExit(1)",
                "    return _meme_check_i64(_meme_builtins.float(_meme_math.ceil(x)), 'ceil')",
                "",
                "def _meme_round(x: float) -> int:",
                "    if not _meme_math.isfinite(x) or x < -9223372036854775808.0 or x >= 9223372036854775808.0:",
                "        _meme_builtins.print('Error: round requires finite value in Int range')",
                "        raise _meme_builtins.SystemExit(1)",
                "    _ax = _meme_builtins.abs(x)",
                "    _f = _meme_builtins.float(_meme_math.floor(_ax))",
                "    _r = _f + 1.0 if (_ax - _f) >= 0.5 else _f",
                "    if x < 0.0:",
                "        _r = -_r",
                "    return _meme_check_i64(_r, 'round')",
                "",
                "def _meme_abs_int(x: int) -> int:",
                "    if x == -9223372036854775808:",
                "        _meme_builtins.print('Error: integer overflow in abs')",
                "        raise _meme_builtins.SystemExit(1)",
                "    return -x if x < 0 else x",
                "",
                "def _meme_min_float(a: float, b: float) -> float:",
                "    if _meme_math.isnan(a):",
                "        return a",
                "    if _meme_math.isnan(b):",
                "        return b",
                "    if a == 0.0 and b == 0.0:",
                "        return a if _meme_math.copysign(1.0, a) < 0.0 else b",
                "    return a if a < b else b",
                "",
                "def _meme_max_float(a: float, b: float) -> float:",
                "    if _meme_math.isnan(a):",
                "        return a",
                "    if _meme_math.isnan(b):",
                "        return b",
                "    if a == 0.0 and b == 0.0:",
                "        return b if _meme_math.copysign(1.0, a) < 0.0 else a",
                "    return a if a > b else b",
                "",
                "def _meme_clamp_int(x: int, lo: int, hi: int) -> int:",
                "    if lo > hi:",
                "        _meme_builtins.print('Error: clamp requires low <= high')",
                "        raise _meme_builtins.SystemExit(1)",
                "    if x < lo:",
                "        return lo",
                "    if x > hi:",
                "        return hi",
                "    return x",
                "",
                "def _meme_clamp_float(x: float, lo: float, hi: float) -> float:",
                "    if _meme_math.isnan(lo) or _meme_math.isnan(hi) or lo > hi:",
                "        _meme_builtins.print('Error: clamp requires low <= high')",
                "        raise _meme_builtins.SystemExit(1)",
                "    if x < lo:",
                "        return lo",
                "    if x > hi:",
                "        return hi",
                "    return x",
                "",
                "def _meme_sqrt(x: float) -> float:",
                "    if _meme_math.isnan(x) or x < 0.0:",
                "        _meme_builtins.print('Error: sqrt requires non-negative value')",
                "        raise _meme_builtins.SystemExit(1)",
                "    return _meme_math.sqrt(x)",
                "",
                "def _meme_log(x: float) -> float:",
                "    if _meme_math.isnan(x) or x <= 0.0:",
                "        _meme_builtins.print('Error: log requires positive value')",
                "        raise _meme_builtins.SystemExit(1)",
                "    return _meme_math.log(x)",
                "",
                "def _meme_pow(a: float, b: float) -> float:",
                "    if _meme_math.isnan(a) or _meme_math.isnan(b) or (a == 0.0 and b < 0.0) or (a < 0.0 and (_meme_math.isinf(b) or _meme_math.floor(b) != b)):",
                "        _meme_builtins.print('Error: pow domain or range error')",
                "        raise _meme_builtins.SystemExit(1)",
                "    try:",
                "        _r = _meme_math.pow(a, b)",
                "    except (_meme_builtins.OverflowError, _meme_builtins.ValueError):",
                "        _meme_builtins.print('Error: pow domain or range error')",
                "        raise _meme_builtins.SystemExit(1)",
                "    if not _meme_math.isfinite(_r):",
                "        _meme_builtins.print('Error: pow domain or range error')",
                "        raise _meme_builtins.SystemExit(1)",
                "    return _r",
                "",
                "def _meme_exp(x: float) -> float:",
                "    if _meme_math.isnan(x):",
                "        _meme_builtins.print('Error: exp overflow or domain error')",
                "        raise _meme_builtins.SystemExit(1)",
                "    try:",
                "        _r = _meme_math.exp(x)",
                "    except _meme_builtins.OverflowError:",
                "        _meme_builtins.print('Error: exp overflow or domain error')",
                "        raise _meme_builtins.SystemExit(1)",
                "    if not _meme_math.isfinite(_r):",
                "        _meme_builtins.print('Error: exp overflow or domain error')",
                "        raise _meme_builtins.SystemExit(1)",
                "    return _r",
                "",
                "def _meme_hypot(a: float, b: float) -> float:",
                "    _r = _meme_math.hypot(a, b)",
                "    if not _meme_math.isfinite(_r):",
                "        _meme_builtins.print('Error: hypot overflow')",
                "        raise _meme_builtins.SystemExit(1)",
                "    return _r",
                "",
            ]
        )
    header.append("def main() -> None:")
    header.extend(body_lines)
    header.extend(["", 'if __name__ == "__main__":', "    main()", ""])
    return "\n".join(header)

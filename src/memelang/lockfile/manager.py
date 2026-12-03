"""Lockfile (`build.lock`) persistence, SHA-256 caching, and zero-LLM ambiguity resolution."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
import re
import tempfile
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from memelang.analyzer.verifier import (
    StaticVerificationError,
    VerificationOutcome,
    verify_program,
    verify_synthesis,
)
from memelang.ir.canonical import to_canonical_meme
from memelang.ir.schema import (
    AmbiguityCandidate,
    AmbiguityDiagnostic,
    ProgramIR,
    SynthesisItem,
    SynthesisResult,
)


class LockfileResolutionError(Exception):
    """Raised when `--resolve` specifies an unknown statement ID or invalid candidate option."""


class LockEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_sha256: str
    provider: str
    resolutions: dict[str, int] = Field(default_factory=dict)
    pending_ambiguities: list[AmbiguityDiagnostic] = Field(default_factory=list)
    draft_items: list[SynthesisItem] = Field(default_factory=list)
    canonical_meme: str | None = None
    ir: ProgramIR | None = None
    module_files: dict[str, str] = Field(default_factory=dict)


class LockFileDocument(BaseModel):
    model_config = ConfigDict(extra="forbid")

    lockfile_version: Literal[1] = 1
    entries: dict[str, LockEntry] = Field(default_factory=dict)


class LockfileManager:
    def __init__(self, lockfile_path: Path) -> None:
        self.lockfile_path = Path(lockfile_path)

    @staticmethod
    def compute_source_hash(source_text: str) -> str:
        normalized = source_text.replace("\r\n", "\n").replace("\r", "\n").rstrip("\n")
        lines = normalized.split("\n")
        top_lines: list[str] = []
        test_blocks: dict[str, list[list[str]]] = {}
        curr_test: str | None = None
        has_tests = False

        for raw_line in lines:
            m = re.match(r"^test\s+([a-z_][a-z0-9_]*)\s*:", raw_line)
            if m:
                has_tests = True
                curr_test = m.group(1)
                test_blocks.setdefault(curr_test, []).append([raw_line])
                continue

            if curr_test is not None:
                if raw_line.startswith((" ", "\t")) or not raw_line.strip():
                    test_blocks[curr_test][-1].append(raw_line)
                    continue
                else:
                    curr_test = None

            top_lines.append(raw_line)

        if has_tests:
            reconstructed_parts = ["\n".join(top_lines).rstrip("\n")]
            for name in sorted(test_blocks.keys()):
                for block_lines in test_blocks[name]:
                    block_content = "\n".join(block_lines).rstrip("\n")
                    reconstructed_parts.append(block_content)
            normalized = "\n\n".join(p for p in reconstructed_parts if p).rstrip("\n")

        return hashlib.sha256(normalized.encode("utf-8")).hexdigest()

    def _load_doc(self) -> LockFileDocument:
        if self.lockfile_path.is_symlink():
            raise LockfileResolutionError(
                f"Refusing to access symlinked lockfile `{self.lockfile_path}`"
            )
        if not self.lockfile_path.exists():
            return LockFileDocument()
        try:
            raw = self.lockfile_path.read_text(encoding="utf-8")
            return LockFileDocument.model_validate_json(raw)
        except (ValidationError, OSError, ValueError) as exc:
            raise LockfileResolutionError(
                f"Corrupt or incompatible lockfile `{self.lockfile_path}`: {exc}"
            ) from exc

    @staticmethod
    def lockfile_candidates(
        source_path: Path | str,
        extra_candidates: list[Path] | None = None,
    ) -> list[Path]:
        """Canonical lockfile candidate order for a `.meme` source file.

        Order (strictest first): the sibling `<source>.lock`, the
        `<source dir>/build.lock`, the cwd `build.lock`, then any extra
        candidates in the given order. Duplicates are removed, keeping
        the first occurrence.
        """
        source_path = Path(source_path)
        candidates = [
            Path(str(source_path) + ".lock"),
            source_path.parent / "build.lock",
            Path.cwd() / "build.lock",
            *(extra_candidates or []),
        ]
        seen: set[Path] = set()
        ordered: list[Path] = []
        for cand in candidates:
            if cand is not None and cand not in seen:
                seen.add(cand)
                ordered.append(cand)
        return ordered

    @classmethod
    def find_lock(
        cls,
        source_path: Path | str,
        extra_candidates: list[Path] | None = None,
    ) -> Path | None:
        """First existing lockfile for a `.meme` source, per the canonical
        candidate order (see :meth:`lockfile_candidates`)."""
        for cand in cls.lockfile_candidates(source_path, extra_candidates):
            if cand.is_file():
                return cand
        return None

    def is_stale(self, source_key: str, source_text: str) -> bool:
        """Whether the cached lock entry for `source_key` is missing, stale,
        or no longer verifiable.

        Mirrors the `meme test` staleness contract: an entry whose source
        hash or module files changed is stale, as is an entry that fails
        `get_cached_program`; when no entry exists for the key, a
        same-named entry with a different hash counts as stale. Any error
        reading the lockfile counts as stale.
        """
        try:
            current_hash = self.compute_source_hash(source_text)
            entry = self.get_entry(source_key)
            if entry is not None:
                if entry.source_sha256 != current_hash or not self._check_module_files(
                    entry, source_key
                ):
                    return True
                return self.get_cached_program(source_key, source_text) is None
            doc = self._load_doc()
            source_name = Path(source_key).name
            for k, v in doc.entries.items():
                if Path(k).name == source_name and v.source_sha256 != current_hash:
                    return True
            return False
        except Exception:
            return True

    def _save_doc(self, doc: LockFileDocument) -> None:
        if self.lockfile_path.is_symlink():
            raise LockfileResolutionError(
                f"Refusing to access symlinked lockfile `{self.lockfile_path}`"
            )
        self.lockfile_path.parent.mkdir(parents=True, exist_ok=True)
        payload = doc.model_dump_json(indent=2) + "\n"
        tmp_path: str | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=self.lockfile_path.parent,
                prefix=".meme_lock_",
                suffix=".tmp",
                delete=False,
            ) as tmp:
                tmp_path = tmp.name
                tmp.write(payload)
            os.replace(tmp_path, self.lockfile_path)
            tmp_path = None
        finally:
            if tmp_path is not None:
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass

    def get_entry(self, source_key: str) -> LockEntry | None:
        doc = self._load_doc()
        if source_key in doc.entries:
            return doc.entries[source_key]
        source_p = Path(source_key)
        try:
            cand_abs = source_p.resolve().as_posix()
            if cand_abs in doc.entries:
                return doc.entries[cand_abs]
        except Exception:
            pass
        for k, v in doc.entries.items():
            try:
                if Path(k).resolve() == source_p.resolve():
                    return v
            except Exception:
                pass
        return None

    def _resolve_source_path(self, source_key: str) -> Path:
        source_path = Path(source_key)
        if not source_path.is_absolute():
            cand1 = (self.lockfile_path.parent / source_key).resolve()
            cand2 = (Path.cwd() / source_key).resolve()
            source_path = cand1 if cand1.exists() else cand2
        return source_path

    def _check_module_files(self, entry: LockEntry, source_key: str) -> bool:
        mod_files = entry.module_files or (entry.ir.module_files if entry.ir else {})
        if not mod_files:
            return True
        source_path = self._resolve_source_path(source_key)
        source_dir = source_path.parent if (source_path.is_file() or source_path.suffix == ".meme") else source_path
        for rel_path, expected_hash in mod_files.items():
            if (
                not rel_path
                or "\x00" in rel_path
                or Path(rel_path).is_absolute()
                or not rel_path.endswith(".meme")
            ):
                return False
            mod_path: Path | None = None
            for base_dir in (
                source_dir,
                Path.cwd(),
                self.lockfile_path.parent,
            ):
                cur = base_dir
                for part in Path(rel_path).parts:
                    cur = cur / part
                    if cur.is_symlink():
                        return False
                if cur.exists():
                    if not cur.is_file():
                        return False
                    mod_path = cur.resolve()
                    break
            if mod_path is None:
                return False
            try:
                mod_text = mod_path.read_text(encoding="utf-8")
                if self.compute_source_hash(mod_text) != expected_hash:
                    return False
            except (OSError, UnicodeDecodeError):
                return False
        return True

    def has_matching_draft(self, source_key: str, source_text: str) -> bool:
        entry = self.get_entry(source_key)
        if entry is None:
            return False
        if entry.source_sha256 != self.compute_source_hash(source_text):
            return False
        if not self._check_module_files(entry, source_key):
            return False
        return bool(entry.draft_items)

    def get_cached_program(
        self,
        source_key: str,
        source_text: str,
        requested_resolutions: dict[int, int] | None = None,
    ) -> ProgramIR | None:
        entry = self.get_entry(source_key)
        if entry is None:
            return None
        if entry.source_sha256 != self.compute_source_hash(source_text):
            return None
        if entry.pending_ambiguities or entry.ir is None:
            return None
        if not self._check_module_files(entry, source_key):
            return None
        if requested_resolutions:
            req_str = {str(k): v for k, v in requested_resolutions.items()}
            merged = dict(entry.resolutions)
            merged.update(req_str)
            if merged != entry.resolutions:
                return None
        try:
            source_path = self._resolve_source_path(source_key)
            verify_program(entry.ir, source_path=source_path)
        except StaticVerificationError:
            return None
        return entry.ir

    @staticmethod
    def _splice_resolutions(
        draft_items: list[SynthesisItem],
        resolutions: dict[int, int],
    ) -> list[SynthesisItem]:
        diag_by_id: dict[int, AmbiguityDiagnostic] = {
            item.statement_id: item
            for item in draft_items
            if isinstance(item, AmbiguityDiagnostic)
        }
        if not diag_by_id and resolutions:
            raise LockfileResolutionError(
                "No ambiguous statements exist in this program to resolve."
            )

        valid_ids_str = ", ".join(str(k) for k in sorted(diag_by_id.keys()))
        chosen_candidates: dict[int, AmbiguityCandidate] = {}
        for stmt_id, opt in resolutions.items():
            if stmt_id not in diag_by_id:
                raise LockfileResolutionError(
                    f"Unknown ambiguity statement ID `{stmt_id}`. Valid statement IDs: {valid_ids_str}"
                )
            diag = diag_by_id[stmt_id]
            cand_map = {c.option: c for c in diag.candidates}
            if opt not in cand_map:
                valid_opts = ", ".join(str(o) for o in sorted(cand_map.keys()))
                raise LockfileResolutionError(
                    f"Invalid option `{opt}` for statement {stmt_id}. Valid options: {valid_opts}"
                )
            chosen_candidates[stmt_id] = cand_map[opt]

        # If any chosen candidate replaces the whole program, apply it while preserving any other unresolved ambiguities
        for stmt_id in sorted(chosen_candidates.keys()):
            cand = chosen_candidates[stmt_id]
            if cand.replaces_whole_program:
                remaining_unresolved: list[SynthesisItem] = [
                    item
                    for item in draft_items
                    if isinstance(item, AmbiguityDiagnostic)
                    and item.statement_id not in chosen_candidates
                ]
                return list(cand.replacement_ir) + remaining_unresolved

        spliced: list[SynthesisItem] = []
        for item in draft_items:
            if isinstance(item, AmbiguityDiagnostic) and item.statement_id in chosen_candidates:
                spliced.extend(chosen_candidates[item.statement_id].replacement_ir)
            else:
                spliced.append(item)
        return spliced

    def record_outcome(
        self,
        source_key: str,
        source_text: str,
        provider_name: str,
        synthesis: SynthesisResult,
        outcome: VerificationOutcome,
        requested_resolutions: dict[int, int] | None = None,
    ) -> VerificationOutcome:
        doc = self._load_doc()
        sha = self.compute_source_hash(source_text)
        draft_items = list(outcome.normalized_items) if outcome.normalized_items else list(synthesis.items)

        applied_res: dict[str, int] = {}
        active_outcome = outcome

        source_path = self._resolve_source_path(source_key)

        if requested_resolutions:
            spliced_items = self._splice_resolutions(draft_items, requested_resolutions)
            active_outcome = verify_synthesis(
                SynthesisResult(items=spliced_items),
                detect_implicit_ambiguities=False,
                source_path=source_path,
            )
            applied_res = {str(k): v for k, v in requested_resolutions.items()}

        canonical = (
            to_canonical_meme(active_outcome.program)
            if active_outcome.program is not None
            else None
        )

        mod_files = dict(active_outcome.program.module_files) if active_outcome.program is not None else {}

        doc.entries[source_key] = LockEntry(
            source_sha256=sha,
            provider=provider_name,
            resolutions=applied_res,
            pending_ambiguities=list(active_outcome.ambiguities),
            draft_items=draft_items,
            canonical_meme=canonical,
            ir=active_outcome.program,
            module_files=mod_files,
        )
        self._save_doc(doc)
        return active_outcome

    def apply_resolutions(
        self,
        source_key: str,
        source_text: str,
        resolutions: dict[int, int],
    ) -> VerificationOutcome:
        doc = self._load_doc()
        entry = doc.entries.get(source_key)
        sha = self.compute_source_hash(source_text)
        if entry is None or entry.source_sha256 != sha:
            raise LockfileResolutionError(
                f"No matching lockfile entry found for `{source_key}`; run compilation first."
            )

        merged_res: dict[int, int] = {int(k): v for k, v in entry.resolutions.items()}
        merged_res.update(resolutions)

        source_path = self._resolve_source_path(source_key)
        spliced_items = self._splice_resolutions(entry.draft_items, merged_res)
        new_outcome = verify_synthesis(
            SynthesisResult(items=spliced_items),
            detect_implicit_ambiguities=False,
            source_path=source_path,
        )

        entry.resolutions = {str(k): v for k, v in sorted(merged_res.items())}
        entry.pending_ambiguities = list(new_outcome.ambiguities)
        entry.ir = new_outcome.program
        entry.module_files = dict(new_outcome.program.module_files) if new_outcome.program is not None else {}
        entry.canonical_meme = (
            to_canonical_meme(new_outcome.program) if new_outcome.program is not None else None
        )
        doc.entries[source_key] = entry
        self._save_doc(doc)
        return new_outcome

import re
from pathlib import Path

from memelang.analyzer.verifier import verify_synthesis
from memelang.llm.heuristic import HeuristicProvider

REPO_ROOT = Path(__file__).resolve().parents[3]
FENCE_RE = re.compile(
    r"(?:<!--\s*meme:([^\n>]+?)\s*-->\s*\n)?```meme\n(.*?)\n```",
    flags=re.DOTALL,
)


def test_public_docs_snippets_heuristic_parse(tmp_path: Path):
    doc_names = [
        "language-tour.md",
        "language-reference.md",
        "standard-library.md",
        "cookbook.md",
    ]
    provider = HeuristicProvider()
    verified_count = 0

    for name in doc_names:
        doc_path = REPO_ROOT / "docs" / name
        content = doc_path.read_text(encoding="utf-8")
        doc_dir = tmp_path / doc_path.stem
        doc_dir.mkdir(parents=True, exist_ok=True)

        for idx, m in enumerate(FENCE_RE.finditer(content), start=1):
            directive = (m.group(1) or "").strip()
            code = m.group(2)

            if directive == "fragment":
                continue

            if directive.startswith("module="):
                mod_name = directive.split("=", 1)[1].strip()
                mod_path = doc_dir / mod_name
                mod_path.write_text(code + "\n", encoding="utf-8")
                res = provider.synthesize(code, source_path=str(mod_path))
                outcome = verify_synthesis(res, source_path=mod_path)
                assert outcome.program is not None, (
                    f"{name} module {mod_name} failed verification"
                )
                verified_count += 1
                continue

            if directive.startswith("skip-native"):
                continue

            snippet_path = doc_dir / f"snippet_{idx}.meme"
            snippet_path.write_text(code + "\n", encoding="utf-8")
            res = provider.synthesize(code, source_path=str(snippet_path))
            outcome = verify_synthesis(res, source_path=snippet_path)
            assert outcome.program is not None, (
                f"{name} block #{idx} failed verification"
            )
            verified_count += 1

    assert verified_count >= 25, f"Expected >= 25 verified snippets, got {verified_count}"


def test_quick_start_tutorial_snippets_heuristic_parse(tmp_path: Path):
    quick_start_path = REPO_ROOT / "docs" / "quick-start.md"
    content = quick_start_path.read_text(encoding="utf-8")

    # Check simple_math module snippet
    m_math = re.search(r"```meme\n(# simple_math\.meme.*?)\n```", content, flags=re.DOTALL)
    assert m_math is not None
    math_src = m_math.group(1)
    math_file = tmp_path / "simple_math.meme"
    math_file.write_text(math_src, encoding="utf-8")

    provider = HeuristicProvider()
    res_math = provider.synthesize(math_src, source_path=str(math_file))
    outcome_math = verify_synthesis(res_math, source_path=math_file)
    assert outcome_math.program is not None

    # Check tutorial.meme main app snippet
    m_app = re.search(r"```meme\n(# tutorial\.meme.*?)\n```", content, flags=re.DOTALL)
    assert m_app is not None
    app_src = m_app.group(1)
    app_file = tmp_path / "tutorial.meme"
    app_file.write_text(app_src, encoding="utf-8")
    res_app = provider.synthesize(app_src, source_path=str(app_file))
    outcome_app = verify_synthesis(res_app, source_path=app_file)
    assert outcome_app.program is not None

    # Check Step 6 assert snippet (standalone program importing simple_math)
    m_assert = re.search(r"### Step 6:.*?```meme\n(.*?)\n```", content, flags=re.DOTALL)
    assert m_assert is not None
    assert_src = m_assert.group(1)
    assert_file = tmp_path / "tutorial_assert.meme"
    assert_file.write_text(assert_src + "\n", encoding="utf-8")
    res_assert = provider.synthesize(assert_src, source_path=str(assert_file))
    outcome_assert = verify_synthesis(res_assert, source_path=assert_file)
    assert outcome_assert.program is not None

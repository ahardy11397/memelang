import re
from pathlib import Path
import pytest

from memelang.analyzer.verifier import verify_synthesis
from memelang.llm.heuristic import HeuristicProvider

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_writing_guide_beta_feature_snippets_heuristic_parse():
    guide_path = REPO_ROOT / "docs" / "WRITING_GUIDE.md"
    content = guide_path.read_text(encoding="utf-8")

    # Extract sections 11e through 11l
    # Each section contains a ```meme ... ``` code block
    pattern = r"## (11[e-l]\.[^\n]+)\n+.*?```meme\n(.*?)\n```"
    matches = re.findall(pattern, content, flags=re.DOTALL)
    assert len(matches) == 8, f"Expected 8 beta feature sections (11e-11l), found {len(matches)}: {[m[0] for m in matches]}"

    provider = HeuristicProvider()
    for section_title, snippet in matches:
        res = provider.synthesize(snippet)
        outcome = verify_synthesis(res)
        assert outcome.program is not None, f"Snippet in {section_title} failed verification"


def test_tutorial_snippets_heuristic_parse(tmp_path: Path):
    tutorial_path = REPO_ROOT / "docs" / "TUTORIAL.md"
    content = tutorial_path.read_text(encoding="utf-8")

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

    # Check Step 6 assert snippet appended to tutorial.meme
    m_assert = re.search(r"## Step 6:.*?```meme\n(.*?)\n```", content, flags=re.DOTALL)
    assert m_assert is not None
    checked_src = app_src.rstrip() + "\n" + m_assert.group(1) + "\n"
    checked_file = tmp_path / "tutorial_checked.meme"
    checked_file.write_text(checked_src, encoding="utf-8")
    res_checked = provider.synthesize(checked_src, source_path=str(checked_file))
    outcome_checked = verify_synthesis(res_checked, source_path=checked_file)
    assert outcome_checked.program is not None

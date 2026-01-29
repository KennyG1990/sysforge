from pathlib import Path

from pdfctx.retrieve.questions import load_questions


def test_md_questions_line_ends_with_q(tmp_path: Path) -> None:
    p = tmp_path / "questions.md"
    p.write_text(
        """---\ndefaults:\n  top_k: 30\nper_question:\n  2:\n    context_lines: 9\n---\n\n# Title\n\n- What is X?\nNot a question\nWhat is Y?\n\n""",
        encoding="utf-8",
    )
    q = load_questions(p)
    assert q["questions"] == ["What is X?", "What is Y?"]
    assert q["defaults"]["top_k"] == 30
    assert q["per_question"][2]["context_lines"] == 9


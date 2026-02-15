from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml


def _strip_md_prefix(s: str) -> str:
    s = s.strip()
    s = re.sub(r"^\s*([-*+]\s+)", "", s)
    s = re.sub(r"^\s*\d+\.\s+", "", s)
    return s.strip()


def load_questions(path: Path) -> dict:
    """Load questions.

    For .md: extract non-empty lines ending with '?', ignore others.
    Supports YAML frontmatter with defaults + per_question overrides.
    """
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines()

    # YAML frontmatter
    defaults: dict[str, Any] = {}
    per_question: dict[int, dict[str, Any]] = {}

    i = 0
    while i < len(lines) and not lines[i].strip():
        i += 1
    if i < len(lines) and lines[i].strip() == "---":
        j = i + 1
        while j < len(lines) and lines[j].strip() != "---":
            j += 1
        if j < len(lines) and lines[j].strip() == "---":
            front = "\n".join(lines[i + 1 : j])
            try:
                y = yaml.safe_load(front) or {}
                defaults = (y.get("defaults") or {}) if isinstance(y, dict) else {}
                pq = (y.get("per_question") or {}) if isinstance(y, dict) else {}
                if isinstance(pq, dict):
                    for k, v in pq.items():
                        try:
                            idx = int(k)
                        except Exception:
                            continue
                        if isinstance(v, dict):
                            per_question[idx] = v
            except Exception:
                # Ignore YAML errors; treat as plain markdown
                defaults = {}
                per_question = {}
            # Remove the frontmatter region for question scanning
            lines = lines[j + 1 :]

    questions = []
    for ln in lines:
        s = ln.strip()
        if not s:
            continue
        if s.endswith("?"):
            questions.append(_strip_md_prefix(s))

    # Normalize per-question overrides
    # - allow `query` override to separate retrieval query from displayed question
    for _idx, ov in list(per_question.items()):
        if not isinstance(ov, dict):
            per_question.pop(_idx, None)
            continue
        qv = ov.get("query")
        if qv is not None and not isinstance(qv, str):
            ov.pop("query", None)

    return {"questions": questions, "defaults": defaults, "per_question": per_question}

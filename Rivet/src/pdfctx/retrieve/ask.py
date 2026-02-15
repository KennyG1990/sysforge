from __future__ import annotations

from dataclasses import asdict
from typing import Any

from pdfctx.config import AskDefaults
from pdfctx.index.db import Db
from pdfctx.retrieve.lexical import retrieve_hits
from pdfctx.retrieve.windows import build_windows
from pdfctx.extract.regex_fields import extract_fields


def answer_questions(
    *, db: Db, questions: dict, defaults: AskDefaults, debug: bool
) -> list[dict[str, Any]]:
    qs: list[str] = questions.get("questions") or []
    yaml_defaults: dict[str, Any] = questions.get("defaults") or {}
    per_question: dict[int, dict[str, Any]] = questions.get("per_question") or {}

    out: list[dict[str, Any]] = []
    for idx, q in enumerate(qs, start=1):
        q_override = per_question.get(idx, {}).get("query")
        q_retrieval = (
            q_override if isinstance(q_override, str) and q_override.strip() else q
        )
        eff_top_k = int(
            per_question.get(idx, {}).get(
                "top_k", yaml_defaults.get("top_k", defaults.top_k)
            )
        )
        eff_context_lines = int(
            per_question.get(idx, {}).get(
                "context_lines",
                yaml_defaults.get("context_lines", defaults.context_lines),
            )
        )
        eff_evidence_k = int(
            per_question.get(idx, {}).get(
                "evidence_k", yaml_defaults.get("evidence_k", defaults.evidence_k)
            )
        )

        hits = retrieve_hits(
            db=db,
            query=q_retrieval,
            top_k=eff_top_k,
            prefer_tags=defaults.prefer_tags,
            only_tags=defaults.only_tags,
            debug=debug,
        )
        windows = build_windows(
            db=db,
            hits=hits,
            context_lines=eff_context_lines,
            evidence_k=eff_evidence_k,
            query=q_retrieval,
            debug=debug,
        )
        primary = windows[0] if windows else None
        fields = extract_fields(primary) if primary else []

        out.append(
            {
                "question_raw": q,
                "question_query": q_retrieval,
                "effective": {
                    "top_k": eff_top_k,
                    "context_lines": eff_context_lines,
                    "evidence_k": eff_evidence_k,
                },
                "primary_excerpt": primary,
                "supporting_excerpts": windows[1:] if len(windows) > 1 else [],
                "fields": fields,
                "warnings": [] if windows else ["no_evidence_found"],
                **({"debug": {"hits": hits}} if debug else {}),
            }
        )

    return out

from __future__ import annotations

from typing import Any

from pdfctx.index.db import Db
from pdfctx.retrieve.lexical import retrieve_hits
from pdfctx.retrieve.windows import build_windows


def google_style_search(
    *,
    db: Db,
    query: str,
    top_k: int,
    snippet_k: int,
    context_lines: int,
    prefer_tags: tuple[str, ...],
    only_tags: tuple[str, ...],
    debug: bool,
) -> dict[str, Any]:
    """Return a Google/LMNotebook-like list of ranked snippets.

    This is not Q&A; it’s *browsing*: a ranked list of evidence windows.
    """

    hits = retrieve_hits(
        db=db,
        query=query,
        top_k=top_k,
        prefer_tags=prefer_tags,
        only_tags=only_tags,
        debug=debug,
    )
    windows = build_windows(
        db=db,
        hits=hits,
        context_lines=context_lines,
        evidence_k=snippet_k,
        query=query,
        debug=debug,
    )
    return {
        "query": query,
        "effective": {
            "top_k": int(top_k),
            "snippet_k": int(snippet_k),
            "context_lines": int(context_lines),
            "prefer_tags": list(prefer_tags),
            "only_tags": list(only_tags),
        },
        "snippets": windows,
        "warnings": [] if windows else ["no_results"],
    }

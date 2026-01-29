from __future__ import annotations

import re
from typing import Any

from pdfctx.index.db import Db


def _fts_query(q: str) -> str:
    # Broad recall: OR over tokens. Deterministic.
    toks = re.findall(r"[\w']+", q.lower())
    toks = [t for t in toks if len(t) >= 2]
    if not toks:
        return ""  # will return nothing
    return " OR ".join(toks)


def retrieve_hits(*, db: Db, query: str, top_k: int, prefer_tags: tuple[str, ...], only_tags: tuple[str, ...], debug: bool) -> list[dict[str, Any]]:
    fts = _fts_query(query)
    if not fts:
        return []

    # Optional tag filtering
    tag_filter_join = ""
    tag_filter_where = ""
    params: list[Any] = []

    if only_tags:
        tag_filter_join = "JOIN document_tags dt_filter ON dt_filter.doc_id = l.doc_id"
        tag_filter_where = "AND dt_filter.tag IN (%s)" % ",".join(["?"] * len(only_tags))
        params.extend(list(only_tags))

    sql = (
        "SELECT l.line_pk, l.doc_id, l.page_number, l.slide_number, l.line_index, l.source, l.text, "
        "bm25(lines_fts) AS bm25 "
        "FROM lines_fts JOIN lines l ON l.line_pk = lines_fts.rowid "
        f"{tag_filter_join} "
        "WHERE lines_fts MATCH ? "
        f"{tag_filter_where} "
        "ORDER BY bm25 ASC, l.doc_id ASC, COALESCE(l.page_number, 0) ASC, COALESCE(l.slide_number, 0) ASC, l.line_index ASC "
        "LIMIT ?"
    )
    params = [*params]  # copy
    params.insert(0, fts)
    params.append(int(top_k))

    rows = db.execute(sql, tuple(params)).fetchall()

    # Apply deterministic tag boost (review preference)
    prefer_set = set(prefer_tags)
    doc_tags: dict[str, set[str]] = {}
    if prefer_set:
        for r in rows:
            did = r["doc_id"]
            if did in doc_tags:
                continue
            trows = db.execute("SELECT tag FROM document_tags WHERE doc_id=?", (did,)).fetchall()
            doc_tags[did] = {tr["tag"] for tr in trows}

    hits = []
    for r in rows:
        did = r["doc_id"]
        tags = sorted(doc_tags.get(did, set()))
        bm25 = float(r["bm25"]) if r["bm25"] is not None else 9999.0
        score = -bm25
        if prefer_set and (prefer_set.intersection(doc_tags.get(did, set()))):
            score += 0.25
        hits.append(
            {
                "line_pk": int(r["line_pk"]),
                "doc_id": did,
                "page_number": r["page_number"],
                "slide_number": r["slide_number"],
                "line_index": int(r["line_index"]),
                "source": r["source"],
                "text": r["text"],
                "bm25": bm25,
                "score": score,
                "doc_tags": tags,
            }
        )

    hits.sort(key=lambda h: (-h["score"], h["doc_id"], h.get("page_number") or 0, h.get("slide_number") or 0, h["line_index"]))
    return hits


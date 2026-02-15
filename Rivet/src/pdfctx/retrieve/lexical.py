from __future__ import annotations

import re
from typing import Any

from pdfctx.index.db import Db
from pdfctx.retrieve.intent import intent_flags


_STOPWORDS = {
    # Question words / auxiliaries
    "what",
    "why",
    "how",
    "when",
    "where",
    "who",
    "which",
    "can",
    "could",
    "would",
    "should",
    "may",
    "might",
    "must",
    "is",
    "are",
    "was",
    "were",
    "be",
    "been",
    "being",
    "do",
    "does",
    "did",
    "to",
    "for",
    "of",
    "in",
    "on",
    "at",
    "by",
    "from",
    "with",
    "without",
    "as",
    "it",
    "its",
    "we",
    "you",
    "they",
    "their",
    "there",
    "this",
    "that",
    "these",
    "those",
    "a",
    "an",
    "the",
    "and",
    "or",
    "but",
    "if",
    "then",
    "than",
    "also",
    "only",
    "not",
    "no",
    "yes",
    "up",
    "down",
    "into",
    "over",
    "under",
    "again",
    "once",
    "here",
    "about",
    "above",
    "below",
    "between",
    "during",
    "before",
    "after",
    "more",
    "most",
    "some",
    "such",
    "any",
    "all",
    "many",
    "much",
    "each",
    "few",
    "other",
    "same",
}


def tokenize_query(q: str) -> list[str]:
    toks = re.findall(r"[\w']+", (q or "").lower())
    toks = [t for t in toks if len(t) >= 2 and t not in _STOPWORDS and not t.isdigit()]
    if not toks:
        return []

    # De-dup while preserving order
    seen: set[str] = set()
    uniq: list[str] = []
    for t in toks:
        if t not in seen:
            seen.add(t)
            uniq.append(t)
    return uniq


def _fts_candidates(q: str) -> list[tuple[str, list[str]]]:
    """Return one or more candidate FTS queries (most-specific first).

    We try an AND query over a few high-signal terms first. If it returns no hits,
    we fall back to an OR query for recall.
    """

    toks = tokenize_query(q)
    if not toks:
        return []

    # High-signal terms = longer tokens (more specific). Limit count to keep AND feasible.
    and_terms = sorted(toks, key=lambda s: (-len(s), s))[:4]
    or_terms = toks[:12]

    cands: list[tuple[str, list[str]]] = []
    if len(and_terms) >= 2:
        cands.append((" AND ".join(and_terms), and_terms))
    cands.append((" OR ".join(or_terms), or_terms))
    return cands


def _looks_like_caption_or_header(text: str) -> bool:
    t = (text or "").strip().lower()
    if not t:
        return True
    if len(t) <= 3:
        return True

    # Pure-ish page furniture
    if re.fullmatch(r"[\d\W_]+", t):
        return True

    # Common manual headers/captions (PDF/OCR heavy)
    bad_markers = [
        "maintenance manual",
        "manual part",
        "pratt",
        "whitney",
        "figure",
        "sheet",
        "page ",
        "contents",
        "practices",
        "description and operation",
    ]
    if any(m in t for m in bad_markers):
        return True

    # Date-like
    if re.search(r"\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\b", t):
        return True
    if re.search(r"\b\d{1,2}/\d{1,2}/\d{2,4}\b", t):
        return True
    return False


def _looks_like_contact_info(text: str) -> bool:
    t = (text or "").lower()
    if any(
        x in t
        for x in ["tel:", "fax:", "e-mail", "email", "@", "www.", "http://", "https://"]
    ):
        return True
    if re.search(r"\b1-800-[a-z0-9-]+\b", t):
        return True
    # Phone-ish
    if re.search(r"\b\d{3}[-\s]\d{3}[-\s]\d{4}\b", t):
        return True
    return False


def _intent_flags(query: str) -> dict[str, bool]:
    # Backwards-compatible wrapper; keep local name to reduce diff churn.
    return intent_flags(query)


def retrieve_hits(
    *,
    db: Db,
    query: str,
    top_k: int,
    prefer_tags: tuple[str, ...],
    only_tags: tuple[str, ...],
    debug: bool,
) -> list[dict[str, Any]]:
    cands = _fts_candidates(query)
    if not cands:
        return []

    intent = _intent_flags(query)
    q_toks = tokenize_query(query)

    # Optional tag filtering
    tag_filter_join = ""
    tag_filter_where = ""
    params: list[Any] = []

    if only_tags:
        tag_filter_join = "JOIN document_tags dt_filter ON dt_filter.doc_id = l.doc_id"
        tag_filter_where = "AND dt_filter.tag IN (%s)" % ",".join(
            ["?"] * len(only_tags)
        )
        params.extend(list(only_tags))

    def _run(fts: str) -> list[Any]:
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

        p = [*params]  # copy
        p.insert(0, fts)
        p.append(int(top_k))
        return db.execute(sql, tuple(p)).fetchall()

    # Try candidates in order until we get hits.
    rows = []
    used_terms: list[str] = []
    used_fts = ""
    for fts, terms in cands:
        rows = _run(fts)
        used_fts = fts
        used_terms = terms
        if rows:
            break

    # Apply deterministic tag boost (review preference)
    prefer_set = set(prefer_tags)
    doc_tags: dict[str, set[str]] = {}
    if prefer_set:
        for r in rows:
            did = r["doc_id"]
            if did in doc_tags:
                continue
            trows = db.execute(
                "SELECT tag FROM document_tags WHERE doc_id=?", (did,)
            ).fetchall()
            doc_tags[did] = {tr["tag"] for tr in trows}

    hits = []
    for r in rows:
        did = r["doc_id"]
        tags = sorted(doc_tags.get(did, set()))
        bm25 = float(r["bm25"]) if r["bm25"] is not None else 9999.0
        score = -bm25

        text = r["text"] or ""
        text_l = text.lower()
        text_toks = set(re.findall(r"[\w']+", text_l))

        # Deterministic overlap boost: prefer lines matching more query terms.
        overlap = len(set(used_terms).intersection(text_toks))
        score += 0.18 * float(overlap)

        # Penalize page furniture / captions and contact-info noise.
        if _looks_like_caption_or_header(text):
            score -= 2.50
        if intent.get("tooling") and _looks_like_contact_info(text):
            # If question is tooling-related, contact info is usually not the tooling list.
            score -= 1.25

        # Penalize very short lines (often labels) unless they carry strong signals.
        if len(text_l.strip()) < 18 and not re.search(r"\b\d+(?:\.\d+)?\b", text_l):
            score -= 0.25

        # Intent-aware boosts (all deterministic, offline)
        if intent.get("limits"):
            if re.search(
                r"\b(?:acceptable|unacceptable|must not|shall|not exceed|maximum|minimum|permitted)\b",
                text_l,
            ):
                score += 0.45
            has_number = bool(re.search(r"\b\d+(?:\.\d+)?\b", text_l))
            has_unit = bool(re.search(r"\b(?:inch|in\.|mm|percent|%)\b", text_l))
            if has_number and has_unit:
                score += 0.55
            elif has_number and not has_unit:
                # Captions often have numbers like 72-30-xx or Page 205 but no units.
                score -= 0.25

            if re.search(
                r"\b(?:not\s+exceed|must\s+not\s+exceed|reduced\s+by\s+more\s+than)\b",
                text_l,
            ):
                score += 0.65

        if intent.get("how_many"):
            if re.search(r"\b\d+\b", text_l):
                score += 0.35
            if re.search(r"\b(stage|stages)\b", text_l):
                score += 0.20

        if intent.get("tooling"):
            if re.search(r"\b(tool|tooling|fixture|equipment|special)\b", text_l):
                score += 0.45
            if re.search(r"\b(p/?n|part\s*no\.|part\s*number|ref\.)\b", text_l):
                score += 0.35

            # Tool codes in this corpus often look like PWC31771.
            if re.search(r"\bpwc\d{4,7}\b", text_l):
                score += 0.85
            if "special tools" in text_l:
                score += 0.35

            # TOC-ish / administrative sections are rarely the list itself.
            if any(
                x in text_l
                for x in ["temporary revision", "revision index", "incorporated tr"]
            ):
                score -= 0.40

        if intent.get("repairs"):
            if re.search(
                r"\b(approved\s+repairs?|repairable|blend|blend out|rework|overhaul)\b",
                text_l,
            ):
                score += 0.40
            if re.search(r"\b(field|on-wing|in\s+service)\b", text_l):
                score += 0.20

            if "removed from service" in text_l:
                score += 0.25
            if "overhaul facility" in text_l:
                score += 0.20

        if intent.get("definition"):
            if re.search(
                r"\b(is\s+a|is\s+an|used\s+to|to\s+prevent|to\s+provide)\b", text_l
            ):
                score += 0.35

        # Anchor requirement for some ambiguous terms: if question mentions stage(s),
        # prefer lines that also mention compressor unless query already has compressor.
        if (
            intent.get("stages")
            and ("compressor" not in q_toks)
            and ("compressor" not in text_toks)
        ):
            score -= 0.60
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
                **(
                    {
                        "debug_query": {
                            "fts": used_fts,
                            "terms": used_terms,
                            "overlap": overlap,
                        }
                    }
                    if debug
                    else {}
                ),
            }
        )

    hits.sort(
        key=lambda h: (
            -h["score"],
            h["doc_id"],
            h.get("page_number") or 0,
            h.get("slide_number") or 0,
            h["line_index"],
        )
    )
    return hits

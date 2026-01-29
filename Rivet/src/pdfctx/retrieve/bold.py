from __future__ import annotations

import re
from typing import Any

from pdfctx.index.db import Db


_REQ_WORDS = {
    "must",
    "ensure",
    "required",
    "require",
    "shall",
    "iaw",
    "before",
    "inspect",
    "caution",
    "warning",
}


def _role_guess(*, text: str, bold_ratio: float | None, bold_text: str | None, pos_pct: float | None) -> str:
    t = (text or "").strip().lower()
    bt = (bold_text or "").strip().lower()
    toks = set(re.findall(r"[\w']+", t))

    if toks.intersection(_REQ_WORDS):
        # Safety/requirement language is usually the point of the emphasis.
        return "requirement"

    if pos_pct is not None and pos_pct <= 0.22 and (bold_ratio is not None and bold_ratio >= 0.9) and len(t) <= 80:
        return "heading"

    if bold_ratio is not None and 0.0 < bold_ratio < 1.0 and bt and len(bt) < len(t):
        return "emphasis"

    if bold_ratio is not None and bold_ratio >= 0.9:
        return "emphasis_line"

    return "unknown"


def gather_bold_context(
    *,
    db: Db,
    context_lines: int,
    min_bold_ratio: float,
    only_tags: tuple[str, ...],
    prefer_tags: tuple[str, ...],
    limit: int,
    debug: bool,
) -> list[dict[str, Any]]:
    """Return records for bold/emphasized lines with surrounding context.

    This is a heuristic feature extractor meant for LLM tool use. It does NOT
    attempt free-form reasoning; it provides the emphasized text, context, and
    a small set of deterministic signals.
    """

    tag_filter_join = ""
    tag_filter_where = ""
    params: list[Any] = []

    if only_tags:
        tag_filter_join = "JOIN document_tags dt_filter ON dt_filter.doc_id = l.doc_id"
        tag_filter_where = "AND dt_filter.tag IN (%s)" % ",".join(["?"] * len(only_tags))
        params.extend(list(only_tags))

    # Join container heights for position percentile (best-effort).
    sql = (
        "SELECT l.*, d.filename, d.path, "
        "COALESCE(p.height, s.height) AS container_height "
        "FROM lines l "
        "JOIN documents d ON d.doc_id = l.doc_id "
        "LEFT JOIN pages p ON p.doc_id = l.doc_id AND p.page_number = l.page_number "
        "LEFT JOIN slides s ON s.doc_id = l.doc_id AND s.slide_number = l.slide_number "
        f"{tag_filter_join} "
        "WHERE l.source = 'native' "
        "AND (l.is_bold = 1 OR (l.bold_ratio IS NOT NULL AND l.bold_ratio >= ?) OR (l.bold_text IS NOT NULL AND length(l.bold_text) > 0)) "
        f"{tag_filter_where} "
        "ORDER BY l.doc_id ASC, COALESCE(l.page_number, 0) ASC, COALESCE(l.slide_number, 0) ASC, l.y0 ASC, l.x0 ASC "
        "LIMIT ?"
    )

    params = [*params]
    params.insert(0, float(min_bold_ratio))
    params.append(int(limit))

    rows = db.execute(sql, tuple(params)).fetchall()
    if not rows:
        return []

    prefer_set = set([t.lower() for t in prefer_tags])
    doc_tags: dict[str, list[str]] = {}
    if prefer_set:
        for r in rows:
            did = r["doc_id"]
            if did in doc_tags:
                continue
            trows = db.execute("SELECT tag FROM document_tags WHERE doc_id=?", (did,)).fetchall()
            doc_tags[did] = sorted({tr["tag"] for tr in trows})

    out: list[dict[str, Any]] = []
    for r in rows:
        did = r["doc_id"]
        page = r["page_number"]
        slide = r["slide_number"]
        li = int(r["line_index"])

        start = max(1, li - int(context_lines))
        end = li + int(context_lines)
        if page is not None:
            wrows = db.execute(
                "SELECT * FROM lines WHERE doc_id=? AND page_number=? AND line_index BETWEEN ? AND ? ORDER BY line_index ASC",
                (did, int(page), start, end),
            ).fetchall()
        else:
            wrows = db.execute(
                "SELECT * FROM lines WHERE doc_id=? AND slide_number=? AND line_index BETWEEN ? AND ? ORDER BY line_index ASC",
                (did, int(slide), start, end),
            ).fetchall()
        if not wrows:
            continue

        merged_text = "\n".join([wr["text"] for wr in wrows])
        bbox_list = [{"x0": wr["x0"], "y0": wr["y0"], "x1": wr["x1"], "y1": wr["y1"]} for wr in wrows]
        tags = doc_tags.get(did)
        if tags is None:
            tags = [tr["tag"] for tr in db.execute("SELECT tag FROM document_tags WHERE doc_id=?", (did,)).fetchall()]
            tags = sorted(set(tags))

        c0: dict[str, Any] = {
            "doc": r["filename"],
            "doc_tags": tags,
            "line_start": int(wrows[0]["line_index"]),
            "line_end": int(wrows[-1]["line_index"]),
            "bbox_list": bbox_list,
            "source": wrows[0]["source"],
        }
        if page is not None:
            c0["page"] = int(page)
        else:
            c0["slide"] = int(slide)
            c0["shape_id"] = r["shape_id"]
            c0["shape_type"] = r["shape_type"]
            if r["image_x0"] is not None:
                c0["image_bbox"] = {
                    "x0": r["image_x0"],
                    "y0": r["image_y0"],
                    "x1": r["image_x1"],
                    "y1": r["image_y1"],
                }

        container_h = r["container_height"]
        pos_pct = None
        try:
            if container_h is not None and float(container_h) > 0:
                pos_pct = float(r["y0"]) / float(container_h)
        except Exception:
            pos_pct = None

        bold_ratio = float(r["bold_ratio"]) if r["bold_ratio"] is not None else None
        bold_text = r["bold_text"] if r["bold_text"] is not None else None
        role = _role_guess(text=r["text"], bold_ratio=bold_ratio, bold_text=bold_text, pos_pct=pos_pct)

        # Deterministic score for ordering (for downstream clients).
        score = 0.0
        if bold_ratio is not None:
            score += float(bold_ratio)
        if pos_pct is not None:
            score += max(0.0, 0.5 - float(pos_pct))
        if prefer_set and prefer_set.intersection({t.lower() for t in tags}):
            score += 0.25

        record: dict[str, Any] = {
            "doc": r["filename"],
            "doc_tags": tags,
            "page": int(page) if page is not None else None,
            "slide": int(slide) if slide is not None else None,
            "hit_line_index": li,
            "text": r["text"],
            "bold_text": bold_text,
            "is_bold": int(r["is_bold"]) if r["is_bold"] is not None else None,
            "bold_ratio": bold_ratio,
            "font_name": r["font_name"],
            "font_size": float(r["font_size"]) if r["font_size"] is not None else None,
            "pos_pct": pos_pct,
            "role_guess": role,
            "score": score,
            "context": {"text": merged_text, "citations": [c0]},
        }
        if debug:
            record["debug"] = {
                "container_height": float(container_h) if container_h is not None else None,
                "context_lines": int(context_lines),
                "min_bold_ratio": float(min_bold_ratio),
            }
        out.append(record)

    out.sort(
        key=lambda d: (
            -float(d.get("score") or 0.0),
            str(d.get("doc") or ""),
            int(d.get("page") or 0),
            int(d.get("slide") or 0),
            int(d.get("hit_line_index") or 0),
        )
    )
    return out


from __future__ import annotations

import re
from typing import Any

from pdfctx.index.db import Db
from pdfctx.retrieve.intent import intent_flags


def _container_key(hit: dict[str, Any]) -> tuple:
    if hit.get("page_number") is not None:
        return (hit["doc_id"], "page", int(hit["page_number"]))
    return (hit["doc_id"], "slide", int(hit["slide_number"]))


def _looks_like_furniture(text: str) -> bool:
    """Best-effort header/footer/caption detection.

    Kept lightweight and local to avoid circular imports.
    """

    t = (text or "").strip().lower()
    if not t:
        return True
    if len(t) <= 3:
        return True
    if re.fullmatch(r"[\d\W_]+", t):
        return True
    if any(
        m in t
        for m in [
            "maintenance manual",
            "temporary revision",
            "revision index",
            "incorporated tr",
            "figure",
            "sheet",
            "contents",
            "page ",
        ]
    ):
        return True
    return False


def _score_line_for_intent(text: str, intent: dict[str, bool]) -> float:
    t = (text or "").strip().lower()
    if not t:
        return -10.0

    score = 0.0
    if _looks_like_furniture(t):
        score -= 1.75

    has_number = bool(re.search(r"\b\d+(?:\.\d+)?\b", t))
    has_unit = bool(re.search(r"\b(?:inch|in\.|mm|percent|%)\b", t))

    if intent.get("limits"):
        if has_number and has_unit:
            score += 2.25
        elif has_number:
            score += 0.35
        if re.search(
            r"\b(?:not\s+exceed|must\s+not\s+exceed|shall|must\s+not|maximum|minimum|acceptable|unacceptable|reduced\s+by\s+more\s+than)\b",
            t,
        ):
            score += 1.25

    if intent.get("tooling"):
        if re.search(r"\b(?:tool|tooling|fixture|equipment|special)\b", t):
            score += 1.0
        if re.search(r"\b(?:p/?n|part\s*no\.|part\s*number|ref\.)\b", t):
            score += 0.8
        if re.search(r"\bpwc\d{4,7}\b", t):
            score += 1.6

    if intent.get("repairs"):
        if re.search(
            r"\b(?:approved\s+repairs?|repairable|repairs?\s+allowed|not\s+allowed|not\s+permitted|permitted|field|on-wing|in\s+service|removed\s+from\s+service|overhaul\s+facility)\b",
            t,
        ):
            score += 1.0

    # Prefer informative lines over tiny labels.
    if len(t) < 14 and not (has_number and has_unit):
        score -= 0.25
    return score


def _best_center_line_index(
    rows: list[dict[str, Any]], *, hit_line_index: int, intent: dict[str, bool]
) -> int:
    """Pick the best line_index within `rows` to center a window around."""

    best = hit_line_index
    best_score = -1e9

    for r in rows:
        li = int(r["line_index"])
        s = _score_line_for_intent(r.get("text") or "", intent)
        # Small tie-breaker: prefer the hit line if equivalent.
        if li == hit_line_index:
            s += 0.05
        if s > best_score:
            best_score = s
            best = li

    return best


def build_windows(
    *,
    db: Db,
    hits: list[dict[str, Any]],
    context_lines: int,
    evidence_k: int,
    query: str | None = None,
    debug: bool = False,
) -> list[dict[str, Any]]:
    """Build context windows around hits.

    Improvements over the first version:
    - Builds more candidates (from top hits), then globally re-ranks.
    - For some intents (limits/tooling/repairs), searches a wider local neighborhood
      around each hit to pick a more answer-like center line.
    """

    intent = intent_flags(query or "") if query else {}
    widen = bool(intent.get("limits") or intent.get("tooling") or intent.get("repairs"))
    wide_context = max(int(context_lines), 25) if widen else int(context_lines)

    # Keyed by (doc_id, page, slide, start, end) → keep best scored window for that range.
    best_by_range: dict[tuple, dict[str, Any]] = {}

    # Cap how many hits we attempt to windowize (perf).
    max_hit_windows = max(60, int(evidence_k) * 20)

    for hit in hits[:max_hit_windows]:
        did = hit["doc_id"]
        page = hit.get("page_number")
        slide = hit.get("slide_number")
        hit_li = int(hit["line_index"])

        # Wide neighborhood rows (used only for selecting a better center line).
        wide_start = max(1, hit_li - wide_context)
        wide_end = hit_li + wide_context
        if page is not None:
            wide_rows = db.execute(
                "SELECT line_index, text FROM lines WHERE doc_id=? AND page_number=? AND line_index BETWEEN ? AND ? ORDER BY line_index ASC",
                (did, int(page), wide_start, wide_end),
            ).fetchall()
        else:
            wide_rows = db.execute(
                "SELECT line_index, text FROM lines WHERE doc_id=? AND slide_number=? AND line_index BETWEEN ? AND ? ORDER BY line_index ASC",
                (did, int(slide), wide_start, wide_end),
            ).fetchall()

        if not wide_rows:
            continue

        center_li = hit_li
        if widen:
            center_li = _best_center_line_index(
                wide_rows, hit_line_index=hit_li, intent=intent
            )

        start = max(1, center_li - int(context_lines))
        end = center_li + int(context_lines)
        key = (did, page, slide, start, end)

        if page is not None:
            rows = db.execute(
                "SELECT * FROM lines WHERE doc_id=? AND page_number=? AND line_index BETWEEN ? AND ? ORDER BY line_index ASC",
                (did, int(page), start, end),
            ).fetchall()
        else:
            rows = db.execute(
                "SELECT * FROM lines WHERE doc_id=? AND slide_number=? AND line_index BETWEEN ? AND ? ORDER BY line_index ASC",
                (did, int(slide), start, end),
            ).fetchall()

        if not rows:
            continue

        # Document metadata for citations
        doc_row = db.execute(
            "SELECT filename, path FROM documents WHERE doc_id=?", (did,)
        ).fetchone()
        doc_name = doc_row["filename"] if doc_row else did
        doc_path = doc_row["path"] if doc_row else None
        doc_tags = [
            r["tag"]
            for r in db.execute(
                "SELECT tag FROM document_tags WHERE doc_id=?", (did,)
            ).fetchall()
        ]

        text_lines = [r["text"] for r in rows]
        merged_text = "\n".join(text_lines)
        bbox_list = [
            {"x0": r["x0"], "y0": r["y0"], "x1": r["x1"], "y1": r["y1"]} for r in rows
        ]

        c0: dict[str, Any] = {
            "doc": doc_name,
            "doc_path": doc_path,
            "doc_tags": sorted(doc_tags),
            "line_start": int(rows[0]["line_index"]),
            "line_end": int(rows[-1]["line_index"]),
            "bbox_list": bbox_list,
            "source": rows[0]["source"],
            "coord_system": rows[0]["coord_system"],
        }
        if page is not None:
            c0["page"] = int(page)
        else:
            c0["slide"] = int(slide)
            c0["shape_id"] = rows[0]["shape_id"]
            c0["shape_type"] = rows[0]["shape_type"]
            if rows[0]["image_x0"] is not None:
                c0["image_bbox"] = {
                    "x0": rows[0]["image_x0"],
                    "y0": rows[0]["image_y0"],
                    "x1": rows[0]["image_x1"],
                    "y1": rows[0]["image_y1"],
                }
                c0["image_local_bbox"] = {
                    "x0": rows[0]["image_lx0"],
                    "y0": rows[0]["image_ly0"],
                    "x1": rows[0]["image_lx1"],
                    "y1": rows[0]["image_ly1"],
                }

        # Window-level rerank score: combine hit score with intent-aware “answer-ness” of the chosen center line.
        hit_score = float(hit.get("score") or 0.0)
        center_text = ""
        for r in rows:
            if int(r["line_index"]) == int(center_li):
                center_text = r["text"] or ""
                break
        window_bonus = (
            _score_line_for_intent(center_text, intent) if (query and widen) else 0.0
        )
        window_score = hit_score + 0.35 * float(window_bonus)

        window: dict[str, Any] = {
            "text": merged_text,
            "citations": [c0],
            "score": window_score,
        }
        if debug:
            window["debug"] = {
                "hit_line_index": hit_li,
                "selected_center_line_index": int(center_li),
                "window_bonus": float(window_bonus),
                "hit_score": float(hit_score),
            }

        prev = best_by_range.get(key)
        if prev is None or float(window["score"]) > float(prev.get("score") or 0.0):
            best_by_range[key] = window

    windows = list(best_by_range.values())
    windows.sort(
        key=lambda w: (
            -float(w.get("score") or 0.0),
            (w.get("citations") or [{}])[0].get("doc") or "",
            (w.get("citations") or [{}])[0].get("page") or 0,
            (w.get("citations") or [{}])[0].get("slide") or 0,
            (w.get("citations") or [{}])[0].get("line_start") or 0,
        )
    )
    return windows[: int(evidence_k)]

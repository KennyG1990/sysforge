from __future__ import annotations

from typing import Any

from pdfctx.index.db import Db


def _container_key(hit: dict[str, Any]) -> tuple:
    if hit.get("page_number") is not None:
        return (hit["doc_id"], "page", int(hit["page_number"]))
    return (hit["doc_id"], "slide", int(hit["slide_number"]))


def build_windows(*, db: Db, hits: list[dict[str, Any]], context_lines: int, evidence_k: int) -> list[dict[str, Any]]:
    windows: list[dict[str, Any]] = []
    seen_ranges: set[tuple] = set()

    for hit in hits:
        if len(windows) >= evidence_k:
            break
        did = hit["doc_id"]
        page = hit.get("page_number")
        slide = hit.get("slide_number")
        li = int(hit["line_index"])
        start = max(1, li - context_lines)
        end = li + context_lines

        # Dedupe overlapping windows within same container
        key = (did, page, slide, start, end)
        overlaps = any(
            (did == k[0] and page == k[1] and slide == k[2] and not (end < k[3] or start > k[4])) for k in seen_ranges
        )
        if overlaps:
            continue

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
        doc_row = db.execute("SELECT filename, path FROM documents WHERE doc_id=?", (did,)).fetchone()
        doc_name = doc_row["filename"] if doc_row else did
        doc_tags = [r["tag"] for r in db.execute("SELECT tag FROM document_tags WHERE doc_id=?", (did,)).fetchall()]

        text_lines = [r["text"] for r in rows]
        merged_text = "\n".join(text_lines)
        bbox_list = [{"x0": r["x0"], "y0": r["y0"], "x1": r["x1"], "y1": r["y1"]} for r in rows]

        c0: dict[str, Any] = {
            "doc": doc_name,
            "doc_tags": sorted(doc_tags),
            "line_start": int(rows[0]["line_index"]),
            "line_end": int(rows[-1]["line_index"]),
            "bbox_list": bbox_list,
            "source": rows[0]["source"],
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

        windows.append({"text": merged_text, "citations": [c0]})
        seen_ranges.add((did, page, slide, start, end))

    return windows


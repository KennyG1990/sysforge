from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Iterator, Optional

import fitz  # PyMuPDF

from pdfctx.config import OcrConfig
from pdfctx.index.db import Db
from pdfctx.ingest.ocr import ocr_page_to_lines
from pdfctx.util.hashing import stable_line_id


def _page_needs_ocr(page: fitz.Page) -> bool:
    # Deterministic heuristic tuned for recall: if little/no extractable text, OCR.
    text = page.get_text("text")
    if not text:
        return True
    stripped = "".join(text.split())
    if len(stripped) < 20:
        return True
    words = page.get_text("words")
    if words is None or len(words) < 5:
        return True
    return False


def _native_lines(page: fitz.Page) -> list[dict]:
    words = page.get_text("words")  # list of tuples
    # words: (x0, y0, x1, y1, word, block_no, line_no, word_no)
    by_line: dict[tuple[int, int], list[tuple]] = {}
    for w in words:
        key = (int(w[5]), int(w[6]))
        by_line.setdefault(key, []).append(w)

    # Best-effort bold detection for PDFs.
    # PyMuPDF doesn't expose a universal "bold" flag, but fonts often encode it in the name.
    # We'll compute a per-line bold_ratio based on word font names.
    word_fonts: dict[tuple[float, float, float, float, str, int, int, int], str] = {}
    try:
        raw = page.get_text("rawdict")
        for b in raw.get("blocks", []) or []:
            for ln in b.get("lines", []) or []:
                for sp in ln.get("spans", []) or []:
                    font = sp.get("font") or ""
                    for ch in sp.get("chars") or []:
                        # chars typically include bbox; but we can't reliably map char→word.
                        # Instead, map span bbox+text to font for fallback.
                        pass
    except Exception:
        raw = None

    # Use "dict" spans, which include font + per-span bbox + text.
    spans: list[dict] = []
    try:
        d = page.get_text("dict")
        for b in d.get("blocks", []) or []:
            for ln in b.get("lines", []) or []:
                for sp in ln.get("spans", []) or []:
                    spans.append(sp)
    except Exception:
        spans = []

    lines = []

    def _span_is_bold(font_name: str) -> bool:
        f = (font_name or "").lower()
        return ("bold" in f) or ("black" in f) or ("semibold" in f) or ("demibold" in f)

    for (_block, _line), ws in by_line.items():
        ws_sorted = sorted(ws, key=lambda t: (t[1], t[0]))
        text = " ".join([t[4] for t in ws_sorted]).strip()
        if not text:
            continue
        x0 = min(t[0] for t in ws_sorted)
        y0 = min(t[1] for t in ws_sorted)
        x1 = max(t[2] for t in ws_sorted)
        y1 = max(t[3] for t in ws_sorted)

        # Best-effort: consider spans that overlap this line bbox.
        bold_chars = 0
        total_chars = 0
        bold_text_parts: list[str] = []
        font_names: set[str] = set()
        font_sizes: set[float] = set()
        for sp in spans:
            try:
                sx0, sy0, sx1, sy1 = sp.get("bbox") or (None, None, None, None)
                if sx0 is None:
                    continue
                # AABB overlap
                if sx1 < x0 or sx0 > x1 or sy1 < y0 or sy0 > y1:
                    continue
                stxt = sp.get("text") or ""
                if not stxt.strip():
                    continue
                f = sp.get("font") or ""
                s = sp.get("size")
                if f:
                    font_names.add(str(f))
                if isinstance(s, (int, float)):
                    font_sizes.add(float(s))
                n_chars = len(stxt)
                total_chars += n_chars
                if _span_is_bold(str(f)):
                    bold_chars += n_chars
                    bold_text_parts.append(stxt.strip())
            except Exception:
                continue

        bold_ratio = (bold_chars / total_chars) if total_chars > 0 else None
        is_bold = None
        if bold_ratio is not None:
            is_bold = 1 if bold_ratio >= 0.5 else 0

        font_name = None
        if len(font_names) == 1:
            font_name = next(iter(font_names))
        font_size = None
        if len(font_sizes) == 1:
            font_size = next(iter(font_sizes))

        lines.append(
            {
                "text": text,
                "bbox": (x0, y0, x1, y1),
                "is_bold": is_bold,
                "bold_ratio": bold_ratio,
                "bold_text": " ".join(bold_text_parts).strip() or None,
                "font_name": font_name,
                "font_size": font_size,
            }
        )

    # Deterministic line_index assignment
    lines_sorted = sorted(
        lines, key=lambda d: (d["bbox"][1], d["bbox"][0], d["bbox"][3], d["bbox"][2])
    )
    for i, ln in enumerate(lines_sorted, start=1):
        ln["line_index"] = i
    return lines_sorted


def index_pdf(
    *, db: Db, doc_id: str, pdf_path: Path, ocr_cfg: OcrConfig
) -> tuple[int, dict[str, int]]:
    doc = fitz.open(str(pdf_path))
    total_lines = 0
    diag = {"ocr_pages": 0}
    for i in range(doc.page_count):
        page = doc.load_page(i)
        page_number = i + 1
        width = float(page.rect.width)
        height = float(page.rect.height)

        do_ocr = False
        extraction_method = "native"
        if ocr_cfg.mode == "force":
            do_ocr = True
            extraction_method = "ocr"
        elif ocr_cfg.mode == "auto":
            do_ocr = _page_needs_ocr(page)
            extraction_method = "ocr" if do_ocr else "native"
        elif ocr_cfg.mode == "off":
            do_ocr = False
            extraction_method = "native"
        else:
            raise ValueError("--ocr must be off|auto|force")

        db.execute(
            "INSERT OR REPLACE INTO pages(doc_id, page_number, width, height, extraction_method) VALUES(?,?,?,?,?)",
            (doc_id, page_number, width, height, extraction_method),
        )

        if do_ocr:
            lines = ocr_page_to_lines(page=page, dpi=ocr_cfg.dpi, lang=ocr_cfg.lang)
            source = "ocr"
            coord_system = "pdf_points"
            diag["ocr_pages"] += 1
        else:
            lines = _native_lines(page)
            source = "native"
            coord_system = "pdf_points"

        for ln in lines:
            text = ln["text"]
            x0, y0, x1, y1 = ln["bbox"]
            line_index = int(ln["line_index"])
            confidence = ln.get("confidence")
            is_bold = ln.get("is_bold")
            bold_ratio = ln.get("bold_ratio")
            bold_text = ln.get("bold_text")
            font_name = ln.get("font_name")
            font_size = ln.get("font_size")
            line_id = stable_line_id(
                doc_id=doc_id,
                container=str(page_number),
                line_index=line_index,
                source=source,
            )
            cur = db.execute(
                "INSERT INTO lines(line_id, doc_id, page_number, slide_number, line_index, source, is_bold, bold_ratio, bold_text, font_name, font_size, text, x0, y0, x1, y1, confidence, coord_system) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    line_id,
                    doc_id,
                    page_number,
                    None,
                    line_index,
                    source,
                    int(is_bold) if is_bold is not None else None,
                    float(bold_ratio) if bold_ratio is not None else None,
                    str(bold_text) if bold_text is not None else None,
                    str(font_name) if font_name is not None else None,
                    float(font_size) if font_size is not None else None,
                    text,
                    float(x0),
                    float(y0),
                    float(x1),
                    float(y1),
                    float(confidence) if confidence is not None else None,
                    coord_system,
                ),
            )
            line_pk = cur.lastrowid
            db.execute(
                "INSERT INTO lines_fts(rowid, text, doc_id, page_number, slide_number, line_index, source) VALUES(?,?,?,?,?,?,?)",
                (line_pk, text, doc_id, page_number, None, line_index, source),
            )
            total_lines += 1

    return total_lines, diag

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

from pdfctx.config import OcrConfig
from pdfctx.index.db import Db
from pdfctx.util.hashing import stable_line_id


def _emu_bbox(shape) -> tuple[float, float, float, float]:
    x0 = float(shape.left)
    y0 = float(shape.top)
    x1 = float(shape.left + shape.width)
    y1 = float(shape.top + shape.height)
    return x0, y0, x1, y1


def _insert_line(
    *,
    db: Db,
    doc_id: str,
    slide_number: int,
    line_index: int,
    source: str,
    text: str,
    bbox: tuple[float, float, float, float],
    shape_id: Optional[str],
    shape_type: Optional[str],
    is_bold: Optional[int] = None,
    bold_ratio: Optional[float] = None,
    bold_text: Optional[str] = None,
    font_name: Optional[str] = None,
    font_size: Optional[float] = None,
    confidence: Optional[float] = None,
    image_bbox: Optional[tuple[float, float, float, float]] = None,
    image_local_bbox: Optional[tuple[float, float, float, float]] = None,
) -> int:
    line_id = stable_line_id(
        doc_id=doc_id,
        container=f"slide:{slide_number}",
        line_index=line_index,
        source=source,
    )
    x0, y0, x1, y1 = bbox
    cur = db.execute(
        "INSERT INTO lines(line_id, doc_id, page_number, slide_number, line_index, source, is_bold, bold_ratio, bold_text, font_name, font_size, text, x0, y0, x1, y1, confidence, coord_system, shape_id, shape_type, image_x0, image_y0, image_x1, image_y1, image_lx0, image_ly0, image_lx1, image_ly1) "
        "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            line_id,
            doc_id,
            None,
            slide_number,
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
            "pptx_emu",
            shape_id,
            shape_type,
            float(image_bbox[0]) if image_bbox else None,
            float(image_bbox[1]) if image_bbox else None,
            float(image_bbox[2]) if image_bbox else None,
            float(image_bbox[3]) if image_bbox else None,
            float(image_local_bbox[0]) if image_local_bbox else None,
            float(image_local_bbox[1]) if image_local_bbox else None,
            float(image_local_bbox[2]) if image_local_bbox else None,
            float(image_local_bbox[3]) if image_local_bbox else None,
        ),
    )
    line_pk = cur.lastrowid
    db.execute(
        "INSERT INTO lines_fts(rowid, text, doc_id, page_number, slide_number, line_index, source) VALUES(?,?,?,?,?,?,?)",
        (line_pk, text, doc_id, None, slide_number, line_index, source),
    )
    return 1


def index_pptx(
    *, db: Db, doc_id: str, pptx_path: Path, ocr_cfg: OcrConfig
) -> tuple[int, dict[str, int]]:
    prs = Presentation(str(pptx_path))
    total_lines = 0
    diag = {"ocr_slides": 0, "ocr_images": 0, "ocr_images_skipped": 0}
    slide_width = int(prs.slide_width)
    slide_height = int(prs.slide_height)

    for si, slide in enumerate(prs.slides, start=1):
        title = None
        try:
            if slide.shapes.title is not None:
                title = (slide.shapes.title.text or "").strip() or None
        except Exception:
            title = None

        db.execute(
            "INSERT OR REPLACE INTO slides(doc_id, slide_number, title, width, height) VALUES(?,?,?,?,?)",
            (doc_id, si, title, slide_width, slide_height),
        )

        # Collect all lines first to assign deterministic line_index.
        pending: list[dict] = []

        # Shapes
        slide_had_image_ocr = False
        for shape in slide.shapes:
            sid = str(getattr(shape, "shape_id", "")) or None
            bbox = _emu_bbox(shape)

            # Text frames
            if getattr(shape, "has_text_frame", False):
                tf = shape.text_frame
                # Treat each paragraph as a citeable line to preserve run styling.
                paras = [p for p in tf.paragraphs if (p.text or "").strip()]
                n = len(paras)
                for idx, p in enumerate(paras):
                    ptext = (p.text or "").strip()
                    if not ptext:
                        continue
                    # Approximate bbox by splitting shape height
                    x0, y0, x1, y1 = bbox
                    h = (y1 - y0) / max(n, 1)
                    bb = (x0, y0 + idx * h, x1, y0 + (idx + 1) * h)

                    total = 0
                    bold = 0
                    bold_parts: list[str] = []
                    font_names: set[str] = set()
                    font_sizes: set[float] = set()
                    for r in p.runs:
                        rt = r.text or ""
                        if not rt:
                            continue
                        total += len(rt)
                        if r.font is not None and r.font.bold is True:
                            bold += len(rt)
                            bold_parts.append(rt)
                        if r.font is not None and r.font.name:
                            font_names.add(str(r.font.name))
                        if r.font is not None and r.font.size is not None:
                            try:
                                font_sizes.add(float(r.font.size.pt))
                            except Exception:
                                pass

                    bold_ratio = (bold / total) if total > 0 else None
                    is_bold = (
                        1
                        if (bold_ratio is not None and bold_ratio >= 0.5)
                        else 0
                        if bold_ratio is not None
                        else None
                    )
                    font_name = next(iter(font_names)) if len(font_names) == 1 else None
                    font_size = next(iter(font_sizes)) if len(font_sizes) == 1 else None

                    pending.append(
                        {
                            "text": ptext,
                            "bbox": bb,
                            "source": "native",
                            "shape_id": sid,
                            "shape_type": "textbox",
                            "is_bold": is_bold,
                            "bold_ratio": bold_ratio,
                            "bold_text": "".join(bold_parts).strip() or None,
                            "font_name": font_name,
                            "font_size": font_size,
                        }
                    )

            # Tables
            if getattr(shape, "has_table", False):
                tbl = shape.table
                rows = len(tbl.rows)
                cols = len(tbl.columns)
                x0, y0, x1, y1 = bbox
                cell_w = (x1 - x0) / max(cols, 1)
                cell_h = (y1 - y0) / max(rows, 1)
                for r in range(rows):
                    for c in range(cols):
                        cell = tbl.cell(r, c)
                        cx0 = x0 + c * cell_w
                        cy0 = y0 + r * cell_h
                        cx1 = cx0 + cell_w
                        cy1 = cy0 + cell_h
                        # Preserve styling by paragraph.
                        try:
                            tf = cell.text_frame
                            paras = [p for p in tf.paragraphs if (p.text or "").strip()]
                        except Exception:
                            paras = []
                        if not paras:
                            cell_text = (cell.text or "").strip()
                            if cell_text:
                                pending.append(
                                    {
                                        "text": cell_text,
                                        "bbox": (cx0, cy0, cx1, cy1),
                                        "source": "native",
                                        "shape_id": sid,
                                        "shape_type": "table",
                                    }
                                )
                            continue

                        npara = len(paras)
                        h2 = (cy1 - cy0) / max(npara, 1)
                        for pidx, p in enumerate(paras):
                            ptext = (p.text or "").strip()
                            if not ptext:
                                continue
                            bb = (cx0, cy0 + pidx * h2, cx1, cy0 + (pidx + 1) * h2)
                            total = 0
                            bold = 0
                            bold_parts: list[str] = []
                            font_names: set[str] = set()
                            font_sizes: set[float] = set()
                            for run in p.runs:
                                rt = run.text or ""
                                if not rt:
                                    continue
                                total += len(rt)
                                if run.font is not None and run.font.bold is True:
                                    bold += len(rt)
                                    bold_parts.append(rt)
                                if run.font is not None and run.font.name:
                                    font_names.add(str(run.font.name))
                                if run.font is not None and run.font.size is not None:
                                    try:
                                        font_sizes.add(float(run.font.size.pt))
                                    except Exception:
                                        pass
                            bold_ratio = (bold / total) if total > 0 else None
                            is_bold = (
                                1
                                if (bold_ratio is not None and bold_ratio >= 0.5)
                                else 0
                                if bold_ratio is not None
                                else None
                            )
                            font_name = (
                                next(iter(font_names)) if len(font_names) == 1 else None
                            )
                            font_size = (
                                next(iter(font_sizes)) if len(font_sizes) == 1 else None
                            )
                            pending.append(
                                {
                                    "text": ptext,
                                    "bbox": bb,
                                    "source": "native",
                                    "shape_id": sid,
                                    "shape_type": "table",
                                    "is_bold": is_bold,
                                    "bold_ratio": bold_ratio,
                                    "bold_text": "".join(bold_parts).strip() or None,
                                    "font_name": font_name,
                                    "font_size": font_size,
                                }
                            )

            # Pictures -> OCR
            if shape.shape_type == MSO_SHAPE_TYPE.PICTURE and ocr_cfg.mode != "off":
                try:
                    img_bytes = shape.image.blob
                except Exception:
                    img_bytes = None
                if img_bytes:
                    from pdfctx.ingest.pptx_ocr import ocr_image_bytes_to_lines

                    before = len(pending)
                    ocr_lines = ocr_image_bytes_to_lines(
                        img_bytes=img_bytes, lang=ocr_cfg.lang
                    )
                    if ocr_lines:
                        diag["ocr_images"] += 1
                        slide_had_image_ocr = True
                    else:
                        # Most common cause: unsupported WMF/EMF or decode failure.
                        diag["ocr_images_skipped"] += 1
                    for ol in ocr_lines:
                        pending.append(
                            {
                                "text": ol["text"],
                                "bbox": bbox,
                                "source": "ocr",
                                "shape_id": sid,
                                "shape_type": "image_ocr",
                                "confidence": ol.get("confidence"),
                                "image_bbox": bbox,
                                "image_local_bbox": ol.get("bbox"),
                            }
                        )

        # Speaker notes
        try:
            notes = slide.notes_slide
            ntf = notes.notes_text_frame
            ntext = (ntf.text or "").strip()
            if ntext:
                # Notes don't have a real bbox; put them at bottom margin deterministically.
                x0, y0, x1, y1 = (
                    0.0,
                    float(slide_height) * 0.85,
                    float(slide_width),
                    float(slide_height),
                )
                for line in [t.strip() for t in ntext.splitlines() if t.strip()]:
                    pending.append(
                        {
                            "text": line,
                            "bbox": (x0, y0, x1, y1),
                            "source": "native",
                            "shape_id": None,
                            "shape_type": "notes",
                        }
                    )
        except Exception:
            pass

        # Sort for deterministic line_index.
        pending_sorted = sorted(
            pending,
            key=lambda d: (d["bbox"][1], d["bbox"][0], d.get("shape_type") or ""),
        )
        for li, ln in enumerate(pending_sorted, start=1):
            total_lines += _insert_line(
                db=db,
                doc_id=doc_id,
                slide_number=si,
                line_index=li,
                source=ln["source"],
                text=ln["text"],
                bbox=ln["bbox"],
                shape_id=ln.get("shape_id"),
                shape_type=ln.get("shape_type"),
                is_bold=ln.get("is_bold"),
                bold_ratio=ln.get("bold_ratio"),
                bold_text=ln.get("bold_text"),
                font_name=ln.get("font_name"),
                font_size=ln.get("font_size"),
                confidence=ln.get("confidence"),
                image_bbox=ln.get("image_bbox"),
                image_local_bbox=ln.get("image_local_bbox"),
            )

        if slide_had_image_ocr:
            diag["ocr_slides"] += 1

    return total_lines, diag

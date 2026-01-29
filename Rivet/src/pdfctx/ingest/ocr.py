from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import fitz
import pytesseract


def ocr_page_to_lines(*, page: fitz.Page, dpi: int, lang: str) -> list[dict]:
    """OCR a PDF page. Returns line dicts with page-point bboxes and an aggregated confidence."""
    zoom = dpi / 72.0
    mat = fitz.Matrix(zoom, zoom)
    pix = page.get_pixmap(matrix=mat, alpha=False)

    # pytesseract expects PIL image; avoid extra conversions by using PNG bytes.
    png_bytes = pix.tobytes("png")
    from PIL import Image
    import io

    img = Image.open(io.BytesIO(png_bytes))

    data = pytesseract.image_to_data(img, lang=lang, output_type=pytesseract.Output.DICT)
    n = len(data.get("text", []))

    # Group by (block_num, par_num, line_num)
    grouped: dict[tuple[int, int, int], list[int]] = {}
    for idx in range(n):
        txt = (data["text"][idx] or "").strip()
        if not txt:
            continue
        key = (int(data["block_num"][idx]), int(data["par_num"][idx]), int(data["line_num"][idx]))
        grouped.setdefault(key, []).append(idx)

    lines = []
    for key, idxs in grouped.items():
        parts = []
        confs = []
        x0s = []
        y0s = []
        x1s = []
        y1s = []
        for i in idxs:
            txt = (data["text"][i] or "").strip()
            if not txt:
                continue
            parts.append(txt)
            try:
                conf = float(data["conf"][i])
                if conf >= 0:
                    confs.append(conf)
            except Exception:
                pass
            left = float(data["left"][i])
            top = float(data["top"][i])
            width = float(data["width"][i])
            height = float(data["height"][i])
            x0s.append(left)
            y0s.append(top)
            x1s.append(left + width)
            y1s.append(top + height)

        if not parts:
            continue

        text = " ".join(parts).strip()
        # Convert pixel coords -> PDF points
        x0 = min(x0s) / zoom
        y0 = min(y0s) / zoom
        x1 = max(x1s) / zoom
        y1 = max(y1s) / zoom
        confidence = (sum(confs) / len(confs)) if confs else None
        lines.append({"text": text, "bbox": (x0, y0, x1, y1), "confidence": confidence})

    lines_sorted = sorted(lines, key=lambda d: (d["bbox"][1], d["bbox"][0], d["bbox"][3], d["bbox"][2]))
    for i, ln in enumerate(lines_sorted, start=1):
        ln["line_index"] = i
    return lines_sorted


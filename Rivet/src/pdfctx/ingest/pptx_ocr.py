from __future__ import annotations

import io
import logging

import pytesseract
from PIL import Image


logger = logging.getLogger("pdfctx")


def ocr_image_bytes_to_lines(*, img_bytes: bytes, lang: str) -> list[dict]:
    """OCR image bytes. Returns line dicts with local bboxes in image pixels."""
    try:
        img = Image.open(io.BytesIO(img_bytes))
        # Force decoding; some stub formats (WMF/EMF) will fail here.
        img.load()
    except Exception as e:
        # Unsupported formats (WMF/EMF), corrupted images, etc. Skip OCR for this picture.
        logger.warning("PPTX image OCR skipped: cannot decode image (%s)", e)
        return []

    # Normalize to a raster mode Tesseract reliably accepts.
    try:
        if img.mode not in ("RGB", "L"):
            img = img.convert("RGB")
    except Exception as e:
        logger.warning("PPTX image OCR skipped: cannot convert image (%s)", e)
        return []

    try:
        data = pytesseract.image_to_data(img, lang=lang, output_type=pytesseract.Output.DICT)
    except Exception as e:
        # Common for vector stubs or unusual encodings.
        logger.warning("PPTX image OCR skipped: pytesseract error (%s)", e)
        return []
    n = len(data.get("text", []))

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
        bbox = (min(x0s), min(y0s), max(x1s), max(y1s))
        confidence = (sum(confs) / len(confs)) if confs else None
        lines.append({"text": text, "bbox": bbox, "confidence": confidence})

    lines_sorted = sorted(lines, key=lambda d: (d["bbox"][1], d["bbox"][0], d["bbox"][3], d["bbox"][2]))
    return lines_sorted


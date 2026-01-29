from __future__ import annotations

from pathlib import Path


def ensure_docx_converted_pdf(*, docx_path: Path, cache_dir: Path) -> Path:
    """Convert DOCX->PDF using Microsoft Word automation (required). Returns PDF path in cache."""
    docx_path = docx_path.resolve()
    out_dir = (cache_dir / "converted_docx")
    out_dir.mkdir(parents=True, exist_ok=True)

    # Stable output filename per input path
    from hashlib import sha1

    out_pdf = out_dir / f"{sha1(str(docx_path).lower().encode('utf-8')).hexdigest()}.pdf"

    # Only reconvert if missing or older than DOCX
    if out_pdf.exists() and out_pdf.stat().st_mtime >= docx_path.stat().st_mtime:
        return out_pdf

    try:
        import win32com.client  # type: ignore
    except Exception as e:
        raise RuntimeError("pywin32 is required for DOCX conversion") from e

    wdFormatPDF = 17
    word = None
    doc = None
    try:
        word = win32com.client.Dispatch("Word.Application")
        word.Visible = False
        doc = word.Documents.Open(str(docx_path))
        doc.SaveAs(str(out_pdf), FileFormat=wdFormatPDF)
    except Exception as e:
        raise RuntimeError("DOCX->PDF conversion failed (requires Microsoft Word)") from e
    finally:
        try:
            if doc is not None:
                doc.Close(False)
        except Exception:
            pass
        try:
            if word is not None:
                word.Quit()
        except Exception:
            pass

    return out_pdf


from __future__ import annotations

import time
from dataclasses import dataclass
from fnmatch import fnmatch
from pathlib import Path
from typing import Iterable, Iterator, Optional

from pdfctx.config import IndexConfig
from pdfctx.index.db import Db
from pdfctx.ingest.docx import ensure_docx_converted_pdf
from pdfctx.ingest.pdf_native import index_pdf
from pdfctx.ingest.pptx import index_pptx
from pdfctx.util.hashing import file_fingerprint
from pdfctx.util.paths import iter_files


@dataclass
class IndexStats:
    docs_seen: int = 0
    docs_indexed: int = 0
    docs_skipped_unchanged: int = 0
    lines_indexed: int = 0

    # Best-effort diagnostic counters (not all pipelines populate these yet).
    ocr_pages: int = 0
    ocr_slides: int = 0
    ocr_images: int = 0
    ocr_images_skipped: int = 0

    def __rich__(self) -> str:
        return (
            f"IndexStats(docs_seen={self.docs_seen}, docs_indexed={self.docs_indexed}, "
            f"docs_skipped_unchanged={self.docs_skipped_unchanged}, lines_indexed={self.lines_indexed}, "
            f"ocr_pages={self.ocr_pages}, ocr_slides={self.ocr_slides}, ocr_images={self.ocr_images}, "
            f"ocr_images_skipped={self.ocr_images_skipped})"
        )


def _doc_id_for(path: Path) -> str:
    # Stable on Windows: case-insensitive path.
    from hashlib import sha1

    p = str(path.resolve()).lower().encode("utf-8")
    return sha1(p).hexdigest()


def index_path(
    *,
    db: Db,
    target: Path,
    cache_dir: Path,
    cfg: IndexConfig,
    rebuild: bool,
    debug: bool,
) -> IndexStats:
    stats = IndexStats()
    for f in iter_files(
        target,
        recursive=cfg.recursive,
        include_globs=cfg.include_globs,
        exclude_globs=cfg.exclude_globs,
    ):
        stats.docs_seen += 1
        ext = f.suffix.lower()
        if ext not in {".pdf", ".pptx", ".docx"}:
            continue

        doc_id = _doc_id_for(f)
        fp = file_fingerprint(f)
        now = time.time()

        row = db.execute(
            "SELECT mtime, size FROM documents WHERE doc_id=?", (doc_id,)
        ).fetchone()
        unchanged = (
            row is not None
            and float(row["mtime"]) == fp.mtime
            and int(row["size"]) == fp.size
        )
        if unchanged and not rebuild:
            stats.docs_skipped_unchanged += 1
            continue

        # Clear existing content for this doc.
        if row is not None:
            # Delete FTS by joining rowids.
            ids = [
                r["line_pk"]
                for r in db.execute(
                    "SELECT line_pk FROM lines WHERE doc_id=?", (doc_id,)
                ).fetchall()
            ]
            if ids:
                db.executemany(
                    "DELETE FROM lines_fts WHERE rowid=?", [(i,) for i in ids]
                )
            db.execute("DELETE FROM lines WHERE doc_id=?", (doc_id,))
            db.execute("DELETE FROM pages WHERE doc_id=?", (doc_id,))
            db.execute("DELETE FROM slides WHERE doc_id=?", (doc_id,))
            db.execute("DELETE FROM document_tags WHERE doc_id=?", (doc_id,))

        doc_type = ext.lstrip(".")
        converted_pdf_path = None
        ingest_path = f
        if ext == ".docx":
            converted_pdf_path = ensure_docx_converted_pdf(
                docx_path=f, cache_dir=cache_dir
            )
            ingest_path = converted_pdf_path

        db.execute(
            "INSERT OR REPLACE INTO documents(doc_id, path, filename, doc_type, mtime, size, sha256, converted_pdf_path, added_at, updated_at) "
            "VALUES(?,?,?,?,?,?,?,?,COALESCE((SELECT added_at FROM documents WHERE doc_id=?), ?), ?)",
            (
                doc_id,
                str(f.resolve()),
                f.name,
                doc_type,
                fp.mtime,
                fp.size,
                None,
                str(converted_pdf_path) if converted_pdf_path else None,
                doc_id,
                now,
                now,
            ),
        )

        if cfg.tag_review and ("review" in f.name.lower()):
            db.execute(
                "INSERT OR IGNORE INTO document_tags(doc_id, tag) VALUES(?,?)",
                (doc_id, "review"),
            )

        if ingest_path.suffix.lower() == ".pdf":
            lines, diag = index_pdf(
                db=db, doc_id=doc_id, pdf_path=ingest_path, ocr_cfg=cfg.ocr
            )
            stats.ocr_pages += int(diag.get("ocr_pages") or 0)
        elif ext == ".pptx":
            lines, diag = index_pptx(db=db, doc_id=doc_id, pptx_path=f, ocr_cfg=cfg.ocr)
            stats.ocr_slides += int(diag.get("ocr_slides") or 0)
            stats.ocr_images += int(diag.get("ocr_images") or 0)
            stats.ocr_images_skipped += int(diag.get("ocr_images_skipped") or 0)
        else:
            raise RuntimeError(f"Unsupported ingest path: {ingest_path}")

        stats.docs_indexed += 1
        stats.lines_indexed += lines

    return stats

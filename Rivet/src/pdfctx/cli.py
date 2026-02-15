from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated, Optional

import typer
from rich.console import Console
from rich.panel import Panel

from pdfctx.config import AskDefaults, IndexConfig, OcrConfig
from pdfctx.index.db import Db
from pdfctx.index.indexer import index_path
from pdfctx.output.jsonl import write_jsonl
from pdfctx.output.bold_report_md import write_bold_report_md
from pdfctx.output.report_md import write_report_md
from pdfctx.retrieve.bold import gather_bold_context
from pdfctx.retrieve.ask import answer_questions
from pdfctx.retrieve.questions import load_questions
from pdfctx.retrieve.search import google_style_search
from pdfctx.util.logging import configure_logging

app = typer.Typer(add_completion=False)
console = Console()


def _warn_tesseract_missing() -> None:
    console.print(
        Panel(
            "Tesseract was not found on PATH. OCR will be disabled for this run.\n"
            "Install Tesseract and ensure `tesseract.exe` is on PATH to enable OCR.",
            title="OCR disabled",
            style="yellow",
        )
    )


def _tesseract_available() -> bool:
    try:
        import pytesseract  # noqa: F401

        # Triggers lookup; raises if missing.
        pytesseract.get_tesseract_version()  # type: ignore[attr-defined]
        return True
    except Exception:
        return False


def _maybe_configure_tesseract_cmd(tesseract_cmd: str | None) -> None:
    if not tesseract_cmd:
        return
    try:
        import pytesseract

        pytesseract.pytesseract.tesseract_cmd = tesseract_cmd
    except Exception:
        # If pytesseract isn't available yet, ignore. It will error later.
        return


@app.command()
def index(
    target: Annotated[Path, typer.Argument(exists=True, dir_okay=True, file_okay=True)],
    cache_dir: Annotated[
        Optional[Path],
        typer.Option(help="Cache directory (SQLite, OCR cache, conversions)"),
    ] = None,
    recursive: Annotated[
        bool, typer.Option(help="Recurse into subfolders when target is a folder")
    ] = True,
    include_glob: Annotated[
        list[str], typer.Option(help="Glob(s) to include", rich_help_panel="Filtering")
    ] = None,
    exclude_glob: Annotated[
        list[str], typer.Option(help="Glob(s) to exclude", rich_help_panel="Filtering")
    ] = None,
    tag_review: Annotated[
        bool, typer.Option(help="Tag files with 'review' if filename contains 'review'")
    ] = True,
    ocr: Annotated[str, typer.Option(help="OCR mode: off|auto|force")] = "auto",
    ocr_lang: Annotated[
        str, typer.Option(help="Tesseract languages, e.g. eng+fra")
    ] = "eng+fra",
    dpi: Annotated[int, typer.Option(help="OCR rendering DPI")] = 300,
    tesseract_cmd: Annotated[
        Optional[str],
        typer.Option(help="Optional full path to tesseract.exe (if not on PATH)"),
    ] = None,
    rebuild: Annotated[
        bool, typer.Option(help="Rebuild index entries even if unchanged")
    ] = False,
    debug: Annotated[bool, typer.Option(help="Verbose debug logging")] = False,
):
    """Index a PDF/PPTX/DOCX file or a folder containing them."""

    include_glob = include_glob or ["*.pdf", "*.pptx", "*.docx"]
    exclude_glob = exclude_glob or []

    if cache_dir is None:
        cache_dir = (target if target.is_dir() else target.parent) / ".pdfctx-cache"
    cache_dir.mkdir(parents=True, exist_ok=True)

    configure_logging(cache_dir=cache_dir, debug=debug)

    _maybe_configure_tesseract_cmd(tesseract_cmd)
    if ocr != "off" and not _tesseract_available():
        _warn_tesseract_missing()
        ocr = "off"

    cfg = IndexConfig(
        recursive=recursive,
        include_globs=tuple(include_glob),
        exclude_globs=tuple(exclude_glob),
        tag_review=tag_review,
        ocr=OcrConfig(mode=ocr, lang=ocr_lang, dpi=dpi, tesseract_cmd=tesseract_cmd),
    )

    db = Db.open(cache_dir / "cache.sqlite")
    with db:
        db.init_schema()
        stats = index_path(
            db=db,
            target=target,
            cache_dir=cache_dir,
            cfg=cfg,
            rebuild=rebuild,
            debug=debug,
        )
    console.print(stats)
    console.print(
        "OCR: "
        f"pages={getattr(stats, 'ocr_pages', 0)}, "
        f"slides={getattr(stats, 'ocr_slides', 0)}, "
        f"images={getattr(stats, 'ocr_images', 0)}, "
        f"images_skipped={getattr(stats, 'ocr_images_skipped', 0)}"
    )


@app.command()
def ask(
    target: Annotated[Path, typer.Argument(exists=True, dir_okay=True, file_okay=True)],
    questions: Annotated[
        Path,
        typer.Option(exists=True, dir_okay=False, help="Questions file (.md or .txt)"),
    ],
    out: Annotated[Path, typer.Option(help="Write JSONL output here")] = Path(
        "results.jsonl"
    ),
    report: Annotated[Path, typer.Option(help="Write markdown report here")] = Path(
        "report.md"
    ),
    cache_dir: Annotated[Optional[Path], typer.Option(help="Cache directory")] = None,
    no_index: Annotated[
        bool, typer.Option(help="Do not index; use existing cache only")
    ] = False,
    recursive: Annotated[
        bool, typer.Option(help="Recurse into subfolders when target is a folder")
    ] = True,
    include_glob: Annotated[list[str], typer.Option(help="Glob(s) to include")] = None,
    exclude_glob: Annotated[list[str], typer.Option(help="Glob(s) to exclude")] = None,
    tag_review: Annotated[
        bool, typer.Option(help="Tag files with 'review' if filename contains 'review'")
    ] = True,
    prefer_tag: Annotated[
        list[str],
        typer.Option(help="Prefer docs with this tag (deterministic score boost)"),
    ] = None,
    only_tag: Annotated[
        list[str], typer.Option(help="Only search docs with this tag")
    ] = None,
    top_k: Annotated[int, typer.Option(help="Candidate hits from FTS")] = 30,
    evidence_k: Annotated[
        int, typer.Option(help="Total excerpts returned: 1 primary + supports")
    ] = 6,
    context_lines: Annotated[int, typer.Option(help="Lines before/after the hit")] = 3,
    ocr: Annotated[
        str, typer.Option(help="OCR mode: off|auto|force (used if indexing happens)")
    ] = "auto",
    ocr_lang: Annotated[str, typer.Option(help="Tesseract languages")] = "eng+fra",
    dpi: Annotated[int, typer.Option(help="OCR rendering DPI")] = 300,
    tesseract_cmd: Annotated[
        Optional[str],
        typer.Option(help="Optional full path to tesseract.exe (if not on PATH)"),
    ] = None,
    debug: Annotated[
        bool, typer.Option(help="Include debug scoring and rationale")
    ] = False,
):
    """Answer batch questions by returning evidence excerpts with citations."""

    # Only validate/configure OCR dependencies if this command will actually index.
    # With `--no-index`, OCR settings are irrelevant (we're querying an existing cache).
    if not no_index:
        _maybe_configure_tesseract_cmd(tesseract_cmd)
        if ocr != "off" and not _tesseract_available():
            _warn_tesseract_missing()
            ocr = "off"

    include_glob = include_glob or ["*.pdf", "*.pptx", "*.docx"]
    exclude_glob = exclude_glob or []
    prefer_tag = prefer_tag or ["review"]
    only_tag = only_tag or []

    if cache_dir is None:
        cache_dir = (target if target.is_dir() else target.parent) / ".pdfctx-cache"
    cache_dir.mkdir(parents=True, exist_ok=True)

    configure_logging(cache_dir=cache_dir, debug=debug)

    db = Db.open(cache_dir / "cache.sqlite")
    with db:
        db.init_schema()
        if not no_index:
            cfg = IndexConfig(
                recursive=recursive,
                include_globs=tuple(include_glob),
                exclude_globs=tuple(exclude_glob),
                tag_review=tag_review,
                ocr=OcrConfig(
                    mode=ocr, lang=ocr_lang, dpi=dpi, tesseract_cmd=tesseract_cmd
                ),
            )
            index_path(
                db=db,
                target=target,
                cache_dir=cache_dir,
                cfg=cfg,
                rebuild=False,
                debug=debug,
            )

        qset = load_questions(questions)
        defaults = AskDefaults(
            top_k=top_k,
            evidence_k=evidence_k,
            context_lines=context_lines,
            prefer_tags=tuple(prefer_tag),
            only_tags=tuple(only_tag),
        )
        results = answer_questions(
            db=db, questions=qset, defaults=defaults, debug=debug
        )

    out.parent.mkdir(parents=True, exist_ok=True)
    report.parent.mkdir(parents=True, exist_ok=True)
    write_jsonl(out, results)
    write_report_md(report, results)

    console.print(f"Wrote {len(results)} results to {out}")
    console.print(f"Wrote report to {report}")


@app.command()
def repl(
    target: Annotated[Path, typer.Argument(exists=True, dir_okay=True, file_okay=True)],
    cache_dir: Annotated[Optional[Path], typer.Option(help="Cache directory")] = None,
):
    """Interactive questioning (minimal v1)."""
    if cache_dir is None:
        cache_dir = (target if target.is_dir() else target.parent) / ".pdfctx-cache"
    configure_logging(cache_dir=cache_dir, debug=False)
    db = Db.open(cache_dir / "cache.sqlite")
    with db:
        db.init_schema()
        console.print("Type a question (or blank to exit)")
        while True:
            q = console.input("? ").strip()
            if not q:
                break
            qset = {"questions": [q], "defaults": {}, "per_question": {}}
            defaults = AskDefaults(
                top_k=30,
                evidence_k=6,
                context_lines=3,
                prefer_tags=("review",),
                only_tags=(),
            )
            results = answer_questions(
                db=db, questions=qset, defaults=defaults, debug=False
            )
            console.print_json(json.dumps(results[0], ensure_ascii=False))


@app.command()
def export(
    results_jsonl: Annotated[Path, typer.Argument(exists=True, dir_okay=False)],
    csv: Annotated[Optional[Path], typer.Option(help="Write CSV here")] = None,
):
    """Export JSONL results to CSV (minimal v1)."""
    import csv as csv_mod

    if csv is None:
        csv = results_jsonl.with_suffix(".csv")

    rows = []
    with results_jsonl.open("r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                rows.append(json.loads(line))

    csv.parent.mkdir(parents=True, exist_ok=True)
    with csv.open("w", newline="", encoding="utf-8") as f:
        w = csv_mod.DictWriter(
            f,
            fieldnames=[
                "question_raw",
                "primary_text",
                "primary_doc",
                "primary_page_or_slide",
            ],
        )
        w.writeheader()
        for r in rows:
            primary = r.get("primary_excerpt") or {}
            c0 = (primary.get("citations") or [{}])[0]
            w.writerow(
                {
                    "question_raw": r.get("question_raw"),
                    "primary_text": primary.get("text"),
                    "primary_doc": c0.get("doc"),
                    "primary_page_or_slide": c0.get("page") or c0.get("slide"),
                }
            )

    console.print(f"Wrote CSV to {csv}")


@app.command()
def search(
    target: Annotated[Path, typer.Argument(exists=True, dir_okay=True, file_okay=True)],
    query: Annotated[str, typer.Option(help="Search query")],
    out: Annotated[Path, typer.Option(help="Write JSON output here")] = Path(
        "search.json"
    ),
    report: Annotated[Path, typer.Option(help="Write markdown report here")] = Path(
        "search_report.md"
    ),
    cache_dir: Annotated[Optional[Path], typer.Option(help="Cache directory")] = None,
    no_index: Annotated[
        bool, typer.Option(help="Do not index; use existing cache only")
    ] = False,
    recursive: Annotated[
        bool, typer.Option(help="Recurse into subfolders when target is a folder")
    ] = True,
    include_glob: Annotated[list[str], typer.Option(help="Glob(s) to include")] = None,
    exclude_glob: Annotated[list[str], typer.Option(help="Glob(s) to exclude")] = None,
    tag_review: Annotated[
        bool, typer.Option(help="Tag files with 'review' if filename contains 'review'")
    ] = True,
    prefer_tag: Annotated[
        list[str],
        typer.Option(help="Prefer docs with this tag (deterministic score boost)"),
    ] = None,
    only_tag: Annotated[
        list[str], typer.Option(help="Only search docs with this tag")
    ] = None,
    top_k: Annotated[int, typer.Option(help="Candidate hits from FTS")] = 60,
    snippet_k: Annotated[int, typer.Option(help="Total snippets returned")] = 12,
    context_lines: Annotated[
        int, typer.Option(help="Lines before/after the selected center line")
    ] = 3,
    ocr: Annotated[
        str, typer.Option(help="OCR mode: off|auto|force (used if indexing happens)")
    ] = "auto",
    ocr_lang: Annotated[str, typer.Option(help="Tesseract languages")] = "eng+fra",
    dpi: Annotated[int, typer.Option(help="OCR rendering DPI")] = 300,
    tesseract_cmd: Annotated[
        Optional[str],
        typer.Option(help="Optional full path to tesseract.exe (if not on PATH)"),
    ] = None,
    debug: Annotated[
        bool, typer.Option(help="Include debug scoring and rationale")
    ] = False,
):
    """Google-style search: return ranked snippets/windows with citations."""

    if not no_index:
        _maybe_configure_tesseract_cmd(tesseract_cmd)
        if ocr != "off" and not _tesseract_available():
            _warn_tesseract_missing()
            ocr = "off"

    include_glob = include_glob or ["*.pdf", "*.pptx", "*.docx"]
    exclude_glob = exclude_glob or []
    prefer_tag = prefer_tag or ["review"]
    only_tag = only_tag or []

    if cache_dir is None:
        cache_dir = (target if target.is_dir() else target.parent) / ".pdfctx-cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    configure_logging(cache_dir=cache_dir, debug=debug)

    db = Db.open(cache_dir / "cache.sqlite")
    with db:
        db.init_schema()
        if not no_index:
            cfg = IndexConfig(
                recursive=recursive,
                include_globs=tuple(include_glob),
                exclude_globs=tuple(exclude_glob),
                tag_review=tag_review,
                ocr=OcrConfig(
                    mode=ocr, lang=ocr_lang, dpi=dpi, tesseract_cmd=tesseract_cmd
                ),
            )
            index_path(
                db=db,
                target=target,
                cache_dir=cache_dir,
                cfg=cfg,
                rebuild=False,
                debug=debug,
            )

        result = google_style_search(
            db=db,
            query=query,
            top_k=top_k,
            snippet_k=snippet_k,
            context_lines=context_lines,
            prefer_tags=tuple(prefer_tag),
            only_tags=tuple(only_tag),
            debug=debug,
        )

    out.parent.mkdir(parents=True, exist_ok=True)
    report.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    # Reuse report writer by adapting to its expected schema.
    write_report_md(
        report,
        [
            {
                "question_raw": f"Search: {query}",
                "primary_excerpt": (result.get("snippets") or [None])[0],
                "supporting_excerpts": (result.get("snippets") or [])[1:],
                "fields": [],
                "warnings": result.get("warnings") or [],
            }
        ],
    )
    console.print(f"Wrote search results to {out}")


@app.command(name="bold")
def bold_context(
    target: Annotated[Path, typer.Argument(exists=True, dir_okay=True, file_okay=True)],
    out: Annotated[Path, typer.Option(help="Write JSONL output here")] = Path(
        "bold.jsonl"
    ),
    report: Annotated[Path, typer.Option(help="Write markdown report here")] = Path(
        "bold_report.md"
    ),
    cache_dir: Annotated[Optional[Path], typer.Option(help="Cache directory")] = None,
    no_index: Annotated[
        bool, typer.Option(help="Do not index; use existing cache only")
    ] = False,
    recursive: Annotated[
        bool, typer.Option(help="Recurse into subfolders when target is a folder")
    ] = True,
    include_glob: Annotated[list[str], typer.Option(help="Glob(s) to include")] = None,
    exclude_glob: Annotated[list[str], typer.Option(help="Glob(s) to exclude")] = None,
    tag_review: Annotated[
        bool, typer.Option(help="Tag files with 'review' if filename contains 'review'")
    ] = True,
    prefer_tag: Annotated[
        list[str],
        typer.Option(help="Prefer docs with this tag (deterministic score boost)"),
    ] = None,
    only_tag: Annotated[
        list[str], typer.Option(help="Only consider docs with this tag")
    ] = None,
    context_lines: Annotated[
        int, typer.Option(help="Lines before/after the bold hit")
    ] = 3,
    min_bold_ratio: Annotated[
        float, typer.Option(help="Minimum bold ratio to consider (0-1)")
    ] = 0.5,
    limit: Annotated[int, typer.Option(help="Max bold hits to return")] = 500,
    ocr: Annotated[
        str, typer.Option(help="OCR mode: off|auto|force (used if indexing happens)")
    ] = "auto",
    ocr_lang: Annotated[str, typer.Option(help="Tesseract languages")] = "eng+fra",
    dpi: Annotated[int, typer.Option(help="OCR rendering DPI")] = 300,
    tesseract_cmd: Annotated[
        Optional[str],
        typer.Option(help="Optional full path to tesseract.exe (if not on PATH)"),
    ] = None,
    debug: Annotated[bool, typer.Option(help="Include debug info in records")] = False,
):
    """Gather bold/emphasized context (PDF + PPTX), returning context windows with citations.

    Uses style metadata collected during indexing (native text only).
    """

    # Only validate/configure OCR dependencies if this command will actually index.
    if not no_index:
        _maybe_configure_tesseract_cmd(tesseract_cmd)
        if ocr != "off" and not _tesseract_available():
            _warn_tesseract_missing()
            ocr = "off"

    include_glob = include_glob or ["*.pdf", "*.pptx", "*.docx"]
    exclude_glob = exclude_glob or []
    prefer_tag = prefer_tag or ["review"]
    only_tag = only_tag or []

    if cache_dir is None:
        cache_dir = (target if target.is_dir() else target.parent) / ".pdfctx-cache"
    cache_dir.mkdir(parents=True, exist_ok=True)

    configure_logging(cache_dir=cache_dir, debug=debug)

    db = Db.open(cache_dir / "cache.sqlite")
    with db:
        db.init_schema()
        if not no_index:
            cfg = IndexConfig(
                recursive=recursive,
                include_globs=tuple(include_glob),
                exclude_globs=tuple(exclude_glob),
                tag_review=tag_review,
                ocr=OcrConfig(
                    mode=ocr, lang=ocr_lang, dpi=dpi, tesseract_cmd=tesseract_cmd
                ),
            )
            index_path(
                db=db,
                target=target,
                cache_dir=cache_dir,
                cfg=cfg,
                rebuild=False,
                debug=debug,
            )

        records = gather_bold_context(
            db=db,
            context_lines=context_lines,
            min_bold_ratio=min_bold_ratio,
            only_tags=tuple(only_tag),
            prefer_tags=tuple(prefer_tag),
            limit=limit,
            debug=debug,
        )

    out.parent.mkdir(parents=True, exist_ok=True)
    report.parent.mkdir(parents=True, exist_ok=True)
    write_jsonl(out, records)
    write_bold_report_md(report, records)
    console.print(f"Wrote {len(records)} bold-context records to {out}")

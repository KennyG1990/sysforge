# Blueprint: Offline PDF, PPTX, and DOCX context builder + question evidence extractor (CLI)

## 1) Goal

Build an **offline**, **audit-first**, **LLM-assisted** CLI tool that:

- Accepts a **single PDF, PPTX, or DOCX** or a **directory of PDFs, PPTX, and DOCX files (recursive)**.
- Extracts text with **precise citations**:
  - PDF: **doc + page + line index + bounding boxes**
  - PPTX: **doc + slide + line index + bounding boxes**
- Auto-detects pages that need OCR and can OCR locally using **Tesseract** (default languages **eng+fra**).
- For DOCX: convert DOCX to PDF locally using **Microsoft Word automation** (Windows-only) and then reuse the PDF pipeline for page+line+bbox citations.
- Builds a reusable **SQLite cache/index**.
- Takes a **questions markdown file** and detects questions as **non-empty lines ending with `?`**.
- Supports **per-question overrides** (e.g., different `top_k` or `context_lines`) via **YAML frontmatter** in `questions.md`.
- For each question returns:
  - **1 primary excerpt** (best evidence)
  - **up to 5 supporting excerpts**
  - optional **structured field extractions** (regex) with citations
- Produces **JSONL** (machine) + **report.md** (human).

Additional v1 behavior for real-world folders:

- The tool treats **the entire target folder** as the corpus (all supported files), but it also **tags** documents whose filename contains `review` (case-insensitive) as `doc_tag=review` to support “exam review material” workflows.
- The tool supports **include/exclude patterns** so you can restrict or expand what gets indexed when folders are large.

Non-goals v1:

- No built-in LLM.
- No cloud services.
- No semantic embeddings in v1 (but design an extension point).

## 2) Recommended stack (Windows-first, offline)

### PDF text + layout extraction

- **PyMuPDF** (`fitz`) for:
  - reading PDFs
  - extracting words/lines with bounding boxes
  - rendering pages to images for OCR

Why: It provides per-word bounding boxes reliably and can render pages, reducing dependency sprawl.

### OCR

- **Tesseract OCR** installed locally (system dependency)
- **pytesseract** Python wrapper
- Use `image_to_data` (TSV-like) to get **word-level boxes** and confidences; group into line-level snippets.

### Index/cache

- SQLite with:
  - normal tables for documents/pages/lines
  - **FTS5** virtual table for lexical search (BM25)

### CLI + UX

- `typer` (or `click`) for CLI structure
- `rich` for progress + readable terminal output

### PPTX extraction

- `python-pptx` for:
  - slide titles
  - text in shapes (titles, text boxes)
  - tables
  - speaker notes
  - shape geometry (bounding boxes)
- `Pillow` to decode embedded images before OCR.

Notes:

- PPTX citations are slide-based.
- For OCR over embedded images, store both:
  - the bbox of the image shape on the slide
  - the bbox of OCR text inside the image in image pixel coordinates

## 3) High-level architecture

```mermaid
flowchart TD
  A[Input documents
  PDF or PPTX or DOCX
  file or folder] --> B[Indexing pipeline]
  B --> C{Doc type}
  C -->|pdf| D[PDF native text extraction
  per page]
  D --> E{Page has enough
  selectable text}
  E -->|yes| F[Store native lines
  with bboxes]
  E -->|no and ocr auto| G[Render page image]
  G --> H[Run Tesseract
  eng+fra]
  H --> I[Store OCR lines
  with bboxes]
  C -->|pptx| J[PPTX extract text
  per slide]
  J --> K[Extract speaker notes
  and tables]
  J --> L[Extract embedded images]
  L --> M[OCR images
  Tesseract eng+fra]
  F --> N[Update SQLite
  tables + FTS]
  I --> N
  K --> N
  M --> N
  N --> O[Ask pipeline]
  O --> P[Parse questions
  from questions.md]
  P --> Q[FTS query
  retrieve top matches]
  Q --> R[Build context windows
  N lines around hit]
  R --> S[Structured extraction
  regex on evidence]
  S --> T[Output JSONL
  + report.md]
```

## 4) Command-line interface blueprint

Binary name suggestion: `pdfctx`

### 4.1 `pdfctx index`

Purpose: build/update cache for a file/folder.

Example:

- `pdfctx index ./docs --recursive --ocr auto --ocr-lang eng+fra --cache-dir ./.pdfctx-cache`

Flags:

- `PATH`: file or folder
- Supported inputs: `.pdf`, `.pptx`, `.docx`, or a folder containing them
- `--recursive/--no-recursive` (default: recursive for folders)
- `--include-glob TEXT` (repeatable; defaults to `*.pdf`, `*.pptx`, `*.docx`)
- `--exclude-glob TEXT` (repeatable; default none)
- `--tag-review/--no-tag-review` (default: tag files containing `review` in filename as `doc_tag=review`)
- `--cache-dir PATH` (default: `./.pdfctx-cache` next to target or user home fallback)
- `--ocr {off|auto|force}` (default: `auto`)
- `--ocr-lang TEXT` (default: `eng+fra`)
- `--dpi INT` (default: `300`)
- `--max-pages INT` (optional, for debugging)
- `--rebuild` (ignore cache, rebuild)
- `--verbose` / `--debug`

Exit codes:

- `0` success
- `2` invalid args
- `3` dependency missing (e.g., tesseract not found)
- `4` file read/extract failure

### 4.2 `pdfctx ask`

Purpose: answer a batch of questions by returning the best evidence excerpts.

Default behavior: **auto-index/update as needed** (reliability: ensures results reflect current PDFs).

Example:

- `pdfctx ask ./docs --questions ./questions.md --out ./out/results.jsonl --report ./out/report.md`

Flags:

- `PATH`: file or folder
- Supported inputs: `.pdf`, `.pptx`, `.docx`, or a folder containing them
- `--questions PATH` (supports `.md`, `.txt`)
- `--question-format {md-line-ends-with-q|txt-lines}` (default: `md-line-ends-with-q`)
- `--only-tag TEXT` (repeatable; restrict retrieval to documents with these tags, e.g., `review`)
- `--prefer-tag TEXT` (repeatable; apply deterministic score boost to hits from tagged documents)
- `--out PATH` (default: `./results.jsonl`)
- `--report PATH` (default: `./report.md`)
- `--top-k INT` (default: `30` candidates from FTS)
- `--evidence-k INT` (default: `6` excerpts returned: 1 primary + up to 5 support)
- `--context-lines INT` (default: `3` lines before/after)
- `--no-index` (use existing cache only; fail if missing)
- `--ocr {off|auto|force}` (default: `auto`, used if indexing happens)
- `--ocr-lang TEXT` (default: `eng+fra`)
- `--dpi INT` (default: `300`)
- `--debug` (adds retrieval explanations to JSON)

### 4.3 `pdfctx repl`

Purpose: interactive loop for ad-hoc questioning after indexing.

Example:

- `pdfctx repl ./docs --questions ./questions.md`

Features:

- paste a question, see top evidence excerpts
- commands like `:open <doc> <page>` (prints citations to help manual verification)

### 4.4 `pdfctx export`

Purpose: transform `results.jsonl` into `results.csv` or a consolidated JSON for downstream tools.

Example:

- `pdfctx export ./out/results.jsonl --csv ./out/results.csv`

## 5) Question parsing rules

For `questions.md`:

- If the file begins with YAML frontmatter (`---` on the first non-empty line), parse it and apply settings.
- Read file line by line
- Trim whitespace
- Ignore empty lines
- A line is a question iff it ends with `?`
- Preserve original ordering
- Keep original text as `question_raw`
- Create a normalized search query `question_query`:
  - lowercase
  - collapse whitespace
  - strip markdown bullet prefixes like `- `, `* `, `1. `

This keeps behavior deterministic and easy to explain.

### 5.1 YAML frontmatter: defaults + per-question overrides

YAML frontmatter is delimited by `---` lines and must appear at the very start of the file (after optional blank lines).

Supported keys (v1):

- `defaults`
  - `top_k` (int)
  - `context_lines` (int)
  - `evidence_k` (int)
- `per_question`
  - map keyed by **1-based question index** (recommended for determinism)
  - each value supports the same keys as `defaults`

Example `questions.md`:

```yaml
---
defaults:
  top_k: 30
  context_lines: 3
  evidence_k: 6
per_question:
  2:
    context_lines: 8
  5:
    top_k: 80
---
```

Rules:

- Question indices are assigned **after** extraction (lines ending in `?`), in the order they appear.
- Unknown keys are ignored with a warning.
- The tool writes the **effective** parameters used per question into JSONL (e.g., `effective.top_k`).

## 6) Context layer: data model

### 6.1 Core entities

**Document**

- `doc_id` (stable hash)
- `path` (absolute or normalized)
- `filename`
- `doc_type` (pdf, pptx, docx)
- `tags[]` (e.g., contains `review`)
- `mtime`, `size`
- `sha256` (optional but best for correctness)

**Page** (PDF only)

- `doc_id`
- `page_number` (1-based)
- `width`, `height` (points)
- `extraction_method` (native, ocr, mixed)

**Slide** (PPTX only)

- `doc_id`
- `slide_number` (1-based)
- `title` (string or null)
- `width`, `height` (EMU or converted units)

**Line** (the fundamental citeable unit)

- `line_id` (stable: hash(doc_id, container_number, line_index, source))
- `doc_id`
- `page_number` (PDF) or null
- `slide_number` (PPTX) or null
- `line_index` (1-based within the page, derived by top-to-bottom sort)
- `source` (native or ocr)
- `text`
- `bbox` in page coordinates: `x0, y0, x1, y1`
- `confidence` (null for native; numeric 0-100 for OCR aggregated)

PPTX-specific (optional but recommended):

- `shape_id` (stable identifier)
- `shape_type` (textbox, table, notes, image_ocr)
- `image_bbox` (bbox of the image shape on slide if `shape_type=image_ocr`)
- `image_local_bbox` (bbox of OCR line inside the image, in image pixels, if `shape_type=image_ocr`)

**Chunk / ContextWindow** (built at query-time)

- contains 1 hit line + surrounding lines (N before/after)
- merges adjacent lines into a quoted excerpt
- includes per-line citations and an overall bounding region

### 6.2 How “line numbers” are defined

PDFs and PPTX don’t have universal line numbers, so we define **our own line index**:

1. Extract words with bboxes.
2. Group words into visual lines.
3. Sort lines by `y0` then `x0`.
4. Assign `line_index` sequentially.

This is deterministic and works for both native text extraction and OCR.

## 7) SQLite cache and FTS blueprint

Database file: `cache.sqlite` inside `--cache-dir`.

### 7.1 Tables (conceptual)

- `documents(doc_id PRIMARY KEY, path, filename, doc_type, mtime, size, sha256, added_at, updated_at)`
- `document_tags(doc_id, tag, PRIMARY KEY(doc_id, tag))`
- `pages(doc_id, page_number, width, height, extraction_method, PRIMARY KEY(doc_id, page_number))`
- `slides(doc_id, slide_number, title, width, height, PRIMARY KEY(doc_id, slide_number))`
- `lines(line_id PRIMARY KEY, doc_id, page_number, slide_number, line_index, source, text, x0, y0, x1, y1, confidence, shape_id, shape_type, image_x0, image_y0, image_x1, image_y1, image_lx0, image_ly0, image_lx1, image_ly1)`

FTS:

- `lines_fts` as FTS5 over `text` with `content=lines` and `content_rowid` mapped to `lines.rowid` (or store line_id separately).

Indexes:

- `(doc_id, page_number, line_index)` for fast window building
- `(doc_id, slide_number, line_index)` for PPTX window building
- `(doc_id, page_number)` for page operations
- `(doc_id, slide_number)` for slide operations
- `(tag)` on `document_tags` (or `(tag, doc_id)`) for fast `--only-tag` filtering

### 7.2 Cache invalidation

- Each run computes a fingerprint per file:
  - `(path, mtime, size)` fast path
  - optionally compute `sha256` for correctness (slower but safest)
- If fingerprint changed: re-extract pages, re-OCR as needed, rebuild FTS entries for that doc.
- OCR cache is per-page: if page rendering hash changes, re-OCR.

DOCX conversion caching:

- For `.docx` documents, store conversion metadata:
  - `converted_pdf_path`
  - `converted_pdf_sha256` (optional)
  - conversion timestamp
- Reconvert when DOCX fingerprint changes.

## 8) Indexing/extraction algorithm details

### 8.1 Native text extraction

Using PyMuPDF per page:

- Extract words with `page.get_text('words')` to get `(x0, y0, x1, y1, text, block_no, line_no, word_no)`
- Group by `(block_no, line_no)` to form lines
- Compute line bbox as union of word boxes
- Store `Line` rows

### 8.2 Detecting pages needing OCR

Heuristic (tunable, deterministic):

- If native extracted text length `< min_chars` OR word count `< min_words`, consider “image-only or unusable”
- Additionally detect if extracted text is mostly whitespace or repeated artifacts
- If `--ocr auto`: OCR those pages
- If `--ocr force`: OCR all pages (store as source=ocr, but keep native too if desired)

### 8.3 OCR extraction with bboxes

- Render page to image at `--dpi`.
- Run Tesseract `image_to_data` with languages `eng+fra`.
- Group word-level results into lines using Tesseract’s line identifiers.
- Compute line bbox and mean confidence.
- Store `Line` rows with `source=ocr`.

### 8.4 PPTX extraction (text + notes + tables)

Using `python-pptx` per slide:

- Slide title: best-effort from title placeholder.
- For each shape:
  - If it has a text frame: extract text and form line units.
  - If it is a table: extract each cell’s text.
- Speaker notes: extract notes slide text.

Bounding boxes:

- Use shape geometry `(left, top, width, height)` as bbox in slide coordinates.
- When splitting into multiple lines within one shape, approximate each line bbox by dividing the shape’s height by the line count (deterministic, not perfect).

### 8.5 PPTX OCR over embedded images

For each image shape:

- Extract image bytes, decode with Pillow.
- Run Tesseract `image_to_data` to get word boxes.
- Group to lines; store both slide-level image bbox and image-local bbox.

## 9) Retrieval and ranking

### 9.1 Deterministic lexical retrieval

For each question:

1. Normalize query terms.
2. Run SQLite FTS query using:
   - exact phrase when quoted segments exist
   - otherwise token-based query
3. Retrieve top `--top-k` lines by BM25.
4. Re-rank with deterministic boosts:
   - phrase match boost
   - exact token overlap boost
   - prefer native over OCR when tie (optional)

### 9.2 Context window building

Given a hit line `(doc_id, page, line_index)`:

- Pull surrounding lines `[line_index - N .. line_index + N]` from `lines`
- Merge into an excerpt string with line breaks
- Keep per-line citations.

Return:

- primary excerpt = best score window
- support excerpts = next best windows excluding near-duplicates (same doc/page overlapping line ranges)

### 9.3 Semantic extension point (future)

Design an interface like:

- `Retriever.retrieve(query) -> list[Hit]`

so a future implementation can add `--semantic` without rewriting the pipeline.

## 10) Structured extraction (best-effort)

Run on the **primary excerpt** (and optionally top support excerpts):

- Dates
- Money amounts
- Percentages
- IDs/reference numbers
- Emails/URLs (optional)

Return:

- `fields`: list of `{name, value, pattern_id, source_excerpt_id, citations[]}`

Important: It’s “best-effort”; never claim certainty beyond the quoted evidence.

## 11) Output formats

### 11.1 JSONL record (per question)

Each line is a single JSON object:

- `question_raw`
- `question_query`
- `effective`
  - `top_k`
  - `context_lines`
  - `evidence_k`
- `primary_excerpt`
  - `text`
  - `citations`: list of
    - `doc`
    - `doc_tags[]`
    - `page` or `slide`
    - `line_start`
    - `line_end`
    - `bbox_list`: list of `{x0,y0,x1,y1}` per line (or per merged segment)
    - `shape_id` (pptx)
    - `shape_type` (pptx)
    - `image_bbox` and `image_local_bbox` (pptx image OCR)
    - `source` (native|ocr)
- `supporting_excerpts[]` (same structure)
- `fields[]` (structured extraction)
- `warnings[]` (e.g., no evidence found, OCR used)
- `debug` (optional, only with `--debug`): scores, query terms, match rationale

### 11.2 report.md

For each question:

- Question text
- Primary excerpt (quoted)
- Citations (doc/page/lines/bboxes)
- Supporting excerpts
- Extracted fields (if any)
- Warnings

## 12) Proposed repo/module layout

```
pdfctx/
  __init__.py
  cli.py
  config.py
  ingest/
    pdf_native.py
    ocr.py
    detect.py
  index/
    schema.py
    db.py
    fts.py
    cache.py
  retrieve/
    query.py
    lexical.py
    windows.py
    dedupe.py
  extract/
    regex_fields.py
  output/
    jsonl.py
    report_md.py
  util/
    hashing.py
    paths.py
    logging.py
tests/
README.md
HOWTO.md
pyproject.toml
```

## 13) Reliability and accuracy practices

- Always return **verbatim quotes** as the “answer substrate”.
- Prefer native text over OCR when both exist (but still surface OCR if it’s the only evidence).
- Make OCR usage explicit in output.
- Store extraction provenance per line.
- Provide a `--debug` mode to explain why something matched.

## 14) Acceptance checks

- Given a known PDF set + known questions, verify:
  - citations correctly identify page and approximate location
  - excerpts truly exist in the PDFs
  - OCR runs only when needed (in auto)
  - cache invalidates when PDFs change
  - results stable across runs (deterministic)
### DOCX conversion

- Requires **Microsoft Word** installed.
- Use Word automation (COM) to convert `.docx` -> `.pdf` during indexing.
- Then reuse the **PDF extraction/OCR/indexing pipeline**.

Implementation notes:

- Use `pywin32` to drive Word COM.
- Cache converted PDFs alongside the SQLite cache (so DOCX is not reconverted unless changed).
- If Word is not installed or COM automation fails: **fail** (no silent fallback), since citations must remain page-based.
  C -->|docx| U[Convert DOCX to PDF
  Word automation]
  U --> D

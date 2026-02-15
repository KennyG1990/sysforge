# pdfctx

Offline, audit-first CLI that indexes **PDF**, **PPTX**, and **DOCX** (DOCX via Word → PDF) and answers batch questions by returning **verbatim evidence excerpts with citations** (doc + page/slide + line range + bounding boxes).

Design blueprint: [`plans/pdfctx-blueprint.md`](plans/pdfctx-blueprint.md)

## Quickstart

1. Install system dependencies
   - Install **Tesseract** and ensure `tesseract.exe` is on PATH.
   - For `.docx` support, install **Microsoft Word** (required).

2. Install Python dependencies
   - `python -m pip install -e .`

3. Index a folder
   - `pdfctx index "C:\\Users\\RLm4a\\Downloads\\CARS  Exam1 Material" --recursive`

4. Ask questions from a markdown file
   - `pdfctx ask "C:\\Users\\RLm4a\\Downloads\\CARS  Exam1 Material" --questions ./questions.md --out ./out/results.jsonl --report ./out/report.md`

## Search (Google-style browsing)

Use this when you want a ranked list of citeable snippets/pages (LMNotebook-like), rather than strict Q&A.

Example:

- `pdfctx search "C:\\Users\\RLm4a\\Downloads\\CARS  Exam1 Material" --query "compressor stages" --out ./out/search.json --report ./out/search_report.md`

Notes:

- `search.json` contains `snippets[]` where each snippet has `citations[]` including doc + page/slide + line range + bbox list.
- Use `--only-tag review` / `--prefer-tag review` to bias ranking toward review material.

## Bold/emphasis context (new)

`pdfctx bold` scans the existing index for **native-text lines** that appear **bold/emphasized** and returns a context window around them.

Example:

- `pdfctx index ./docs --recursive`
- `pdfctx bold ./docs --out ./out/bold.jsonl --report ./out/bold_report.md --context-lines 3 --min-bold-ratio 0.5`

Notes:

- Bold detection is **best-effort**.
  - PPTX: uses run-level `font.bold` from `python-pptx`.
  - PDF: uses a heuristic based on font names containing `Bold/Black/SemiBold/DemiBold`.
- OCR-derived text does not currently carry bold/style metadata.

Output:

- `results.jsonl`: one JSON object per question
- `report.md`: human-auditable report with quoted excerpts + citations

## Docs

Usage and workflow details: [`HOWTO.md`](HOWTO.md)

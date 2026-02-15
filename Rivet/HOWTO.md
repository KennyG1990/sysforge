# How to use `pdfctx`

## What it does

`pdfctx` builds a local index over a folder of documents and then, given a list of questions, returns **evidence-first excerpts** that are likely to contain the answer.

- No built-in LLM.
- Designed to be called by an LLM tool-use loop.
- All outputs are auditable: excerpts + page/slide citations + bounding boxes.

## Supported input types

- PDF: native text extraction + optional OCR when pages are image-only.
- PPTX: text boxes + tables + speaker notes + OCR over embedded images.
- DOCX: converted to PDF using Microsoft Word automation, then processed as PDF.

## Questions file formats

### Markdown (`questions.md`)

Questions are detected as **non-empty lines ending with `?`**. Other lines are ignored.

Optional YAML frontmatter at top can set defaults and per-question overrides.

Example:

```yaml
---
defaults:
  top_k: 30
  context_lines: 3
  evidence_k: 6
per_question:
  2:
    context_lines: 8
---
```

```md
# Exam

- What is flight authority?
- What are the export airworthiness certificate requirements?
```

## Workflow recommendation

For exam folders:

- index the entire folder (recursive)
- filenames containing `review` are automatically tagged `review`
- `ask` prefers `review`-tagged docs by default but still searches all docs
- use `--only-tag review` to restrict to review material

## Commands

### `pdfctx index`

Build/update the index.

### `pdfctx ask`

Answer a batch of questions with evidence excerpts.

### `pdfctx repl`

Interactive questioning (v1: minimal).

### `pdfctx export`

Convert JSONL output to CSV (v1: minimal).

### `pdfctx search`

Google-style browsing: returns a ranked list of citeable snippets/windows for a query.

Example:

```bash
pdfctx search <path-to-docs> --query "compressor stages" --out ./out/search.json --report ./out/search_report.md
```

Useful flags:

- `--snippet-k`: number of snippets/windows to return
- `--context-lines`: snippet window radius
- `--only-tag review` / `--prefer-tag review`: restrict/bias ranking toward review material

Output:

- `search.json` contains ranked `snippets[]` with citations (doc/page/slide + line range + bbox list).

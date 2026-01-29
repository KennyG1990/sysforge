SCHEMA_SQL = r"""
CREATE TABLE IF NOT EXISTS documents (
  doc_id TEXT PRIMARY KEY,
  path TEXT NOT NULL,
  filename TEXT NOT NULL,
  doc_type TEXT NOT NULL, -- pdf|pptx|docx
  mtime REAL NOT NULL,
  size INTEGER NOT NULL,
  sha256 TEXT,
  converted_pdf_path TEXT,
  added_at REAL NOT NULL,
  updated_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS document_tags (
  doc_id TEXT NOT NULL,
  tag TEXT NOT NULL,
  PRIMARY KEY (doc_id, tag)
);

CREATE TABLE IF NOT EXISTS pages (
  doc_id TEXT NOT NULL,
  page_number INTEGER NOT NULL,
  width REAL NOT NULL,
  height REAL NOT NULL,
  extraction_method TEXT NOT NULL, -- native|ocr|mixed
  PRIMARY KEY (doc_id, page_number)
);

CREATE TABLE IF NOT EXISTS slides (
  doc_id TEXT NOT NULL,
  slide_number INTEGER NOT NULL,
  title TEXT,
  width INTEGER NOT NULL,
  height INTEGER NOT NULL,
  PRIMARY KEY (doc_id, slide_number)
);

CREATE TABLE IF NOT EXISTS lines (
  line_pk INTEGER PRIMARY KEY AUTOINCREMENT,
  line_id TEXT NOT NULL UNIQUE,
  doc_id TEXT NOT NULL,
  page_number INTEGER,
  slide_number INTEGER,
  line_index INTEGER NOT NULL,
  source TEXT NOT NULL, -- native|ocr
  is_bold INTEGER, -- 0|1; null when unknown (e.g., OCR)
  bold_ratio REAL, -- 0.0-1.0; null when unknown
  bold_text TEXT, -- best-effort concatenation of bold spans/runs
  font_name TEXT, -- best-effort; null when mixed/unknown
  font_size REAL, -- best-effort; null when mixed/unknown
  text TEXT NOT NULL,
  x0 REAL NOT NULL,
  y0 REAL NOT NULL,
  x1 REAL NOT NULL,
  y1 REAL NOT NULL,
  confidence REAL,
  coord_system TEXT NOT NULL, -- pdf_points|pptx_emu
  shape_id TEXT,
  shape_type TEXT,
  image_x0 REAL,
  image_y0 REAL,
  image_x1 REAL,
  image_y1 REAL,
  image_lx0 REAL,
  image_ly0 REAL,
  image_lx1 REAL,
  image_ly1 REAL
);

CREATE INDEX IF NOT EXISTS idx_lines_doc_page_line ON lines(doc_id, page_number, line_index);
CREATE INDEX IF NOT EXISTS idx_lines_doc_slide_line ON lines(doc_id, slide_number, line_index);

CREATE VIRTUAL TABLE IF NOT EXISTS lines_fts USING fts5(
  text,
  doc_id UNINDEXED,
  page_number UNINDEXED,
  slide_number UNINDEXED,
  line_index UNINDEXED,
  source UNINDEXED,
  tokenize = 'unicode61 remove_diacritics 2'
);
"""


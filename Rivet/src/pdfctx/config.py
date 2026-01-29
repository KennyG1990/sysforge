from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class OcrConfig:
    mode: str  # off|auto|force
    lang: str  # e.g. eng+fra
    dpi: int
    tesseract_cmd: str | None = None


@dataclass(frozen=True)
class IndexConfig:
    recursive: bool
    include_globs: tuple[str, ...]
    exclude_globs: tuple[str, ...]
    tag_review: bool
    ocr: OcrConfig


@dataclass(frozen=True)
class AskDefaults:
    top_k: int
    evidence_k: int
    context_lines: int
    prefer_tags: tuple[str, ...]
    only_tags: tuple[str, ...]


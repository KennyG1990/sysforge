from __future__ import annotations

from pathlib import Path
from typing import Any


def write_report_md(path: Path, records: list[dict[str, Any]]) -> None:
    lines: list[str] = []
    lines.append("# pdfctx report")
    lines.append("")
    for i, r in enumerate(records, start=1):
        q = r.get("question_raw")
        lines.append(f"## Q{i}. {q}")
        lines.append("")
        primary = r.get("primary_excerpt")
        if not primary:
            lines.append("**No evidence found.**")
            lines.append("")
            continue
        lines.append("### Primary evidence")
        lines.append("")
        lines.append("```text")
        lines.append(primary.get("text") or "")
        lines.append("```")
        lines.append("")
        lines.append("**Citations**")
        for c in primary.get("citations", []):
            doc = c.get("doc")
            tag = ",".join(c.get("doc_tags") or [])
            where = (
                f"p.{c.get('page')}"
                if c.get("page") is not None
                else f"slide {c.get('slide')}"
            )
            lines.append(
                f"- {doc} ({where}; lines {c.get('line_start')}-{c.get('line_end')}; tags={tag})"
            )
        lines.append("")
        supports = r.get("supporting_excerpts") or []
        if supports:
            lines.append("### Supporting evidence")
            lines.append("")
            for sidx, s in enumerate(supports, start=1):
                lines.append(f"#### Support {sidx}")
                lines.append("")
                lines.append("```text")
                lines.append(s.get("text") or "")
                lines.append("```")
                lines.append("")
                lines.append("**Citations**")
                for c in s.get("citations", []):
                    doc = c.get("doc")
                    tag = ",".join(c.get("doc_tags") or [])
                    where = (
                        f"p.{c.get('page')}"
                        if c.get("page") is not None
                        else f"slide {c.get('slide')}"
                    )
                    lines.append(
                        f"- {doc} ({where}; lines {c.get('line_start')}-{c.get('line_end')}; tags={tag})"
                    )
                lines.append("")
        fields = r.get("fields") or []
        if fields:
            lines.append("### Extracted fields (best-effort)")
            lines.append("")
            for f in fields:
                lines.append(f"- **{f.get('name')}**: {f.get('value')}")
                lines.append("")

        warns = r.get("warnings") or []
        if warns:
            lines.append("### Warnings")
            lines.append("")
            for w in warns:
                lines.append(f"- {w}")
            lines.append("")

    path.write_text("\n".join(lines), encoding="utf-8")

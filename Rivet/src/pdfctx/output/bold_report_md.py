from __future__ import annotations

from pathlib import Path
from typing import Any


def write_bold_report_md(path: Path, records: list[dict[str, Any]]) -> None:
    lines: list[str] = []
    lines.append("# pdfctx bold-context report")
    lines.append("")
    for i, r in enumerate(records, start=1):
        doc = r.get("doc")
        where = f"p.{r.get('page')}" if r.get("page") is not None else f"slide {r.get('slide')}"
        role = r.get("role_guess")
        lines.append(f"## {i}. {doc} ({where}) — {role}")
        lines.append("")

        lines.append("**Bold/emphasized line**")
        lines.append("")
        lines.append("```text")
        lines.append(r.get("text") or "")
        lines.append("```")
        lines.append("")

        bt = r.get("bold_text")
        if bt:
            lines.append("**Bold spans (best-effort)**")
            lines.append("")
            lines.append("```text")
            lines.append(bt)
            lines.append("```")
            lines.append("")

        sig = {
            "bold_ratio": r.get("bold_ratio"),
            "font_name": r.get("font_name"),
            "font_size": r.get("font_size"),
            "pos_pct": r.get("pos_pct"),
            "doc_tags": r.get("doc_tags"),
        }
        lines.append("**Signals**")
        lines.append("")
        for k, v in sig.items():
            lines.append(f"- {k}: {v}")
        lines.append("")

        ctx = (r.get("context") or {}).get("text")
        if ctx:
            lines.append("**Surrounding context**")
            lines.append("")
            lines.append("```text")
            lines.append(ctx)
            lines.append("```")
            lines.append("")

        cits = (r.get("context") or {}).get("citations") or []
        if cits:
            lines.append("**Citations**")
            for c in cits:
                doc2 = c.get("doc")
                tag = ",".join(c.get("doc_tags") or [])
                where2 = f"p.{c.get('page')}" if c.get("page") is not None else f"slide {c.get('slide')}"
                lines.append(f"- {doc2} ({where2}; lines {c.get('line_start')}-{c.get('line_end')}; tags={tag})")
            lines.append("")

    path.write_text("\n".join(lines), encoding="utf-8")


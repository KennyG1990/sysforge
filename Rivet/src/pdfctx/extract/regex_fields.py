from __future__ import annotations

import re
from typing import Any, Optional


_DATE = re.compile(r"\b(\d{4}-\d{2}-\d{2}|\d{1,2}/\d{1,2}/\d{2,4})\b")
_MONEY = re.compile(r"\b\$\s?\d{1,3}(?:,\d{3})*(?:\.\d{2})?\b")
_PERCENT = re.compile(r"\b\d+(?:\.\d+)?%\b")
_EMAIL = re.compile(r"\b[\w.+'-]+@[\w.-]+\.[A-Za-z]{2,}\b")
_URL = re.compile(r"\bhttps?://\S+\b")


def extract_fields(primary_excerpt: Optional[dict[str, Any]]) -> list[dict[str, Any]]:
    if not primary_excerpt:
        return []
    text = primary_excerpt.get("text") or ""
    fields: list[dict[str, Any]] = []

    def add(name: str, value: str) -> None:
        fields.append({"name": name, "value": value, "source_excerpt": "primary"})

    for m in _DATE.finditer(text):
        add("date", m.group(0))
    for m in _MONEY.finditer(text):
        add("money", m.group(0))
    for m in _PERCENT.finditer(text):
        add("percent", m.group(0))
    for m in _EMAIL.finditer(text):
        add("email", m.group(0))
    for m in _URL.finditer(text):
        add("url", m.group(0))

    # Deduplicate preserving order
    seen = set()
    out = []
    for f in fields:
        k = (f["name"], f["value"])
        if k in seen:
            continue
        seen.add(k)
        out.append(f)
    return out


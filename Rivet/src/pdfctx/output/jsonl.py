from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def write_jsonl(path: Path, records: list[dict[str, Any]]) -> None:
    with path.open("w", encoding="utf-8") as f:
        for r in records:
            # Internal scoring/debug fields are useful for ranking and diagnostics but
            # not part of the stable interchange schema.
            if isinstance(r, dict):
                primary = r.get("primary_excerpt")
                if isinstance(primary, dict):
                    primary.pop("score", None)
                supports = r.get("supporting_excerpts")
                if isinstance(supports, list):
                    for s in supports:
                        if isinstance(s, dict):
                            s.pop("score", None)
            f.write(json.dumps(r, ensure_ascii=False))
            f.write("\n")

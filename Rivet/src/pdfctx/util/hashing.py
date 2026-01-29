from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class FileFingerprint:
    mtime: float
    size: int


def file_fingerprint(path: Path) -> FileFingerprint:
    st = path.stat()
    return FileFingerprint(mtime=float(st.st_mtime), size=int(st.st_size))


def stable_line_id(*, doc_id: str, container: str, line_index: int, source: str) -> str:
    h = hashlib.sha1()
    h.update(doc_id.encode("utf-8"))
    h.update(b"|")
    h.update(container.encode("utf-8"))
    h.update(b"|")
    h.update(str(int(line_index)).encode("utf-8"))
    h.update(b"|")
    h.update(source.encode("utf-8"))
    return h.hexdigest()


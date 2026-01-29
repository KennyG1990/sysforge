from __future__ import annotations

from fnmatch import fnmatch
from pathlib import Path
from typing import Iterable, Iterator


def iter_files(target: Path, *, recursive: bool, include_globs: Iterable[str], exclude_globs: Iterable[str]) -> Iterator[Path]:
    if target.is_file():
        yield target
        return

    def included(p: Path) -> bool:
        name = p.name
        inc = any(fnmatch(name, g) for g in include_globs)
        exc = any(fnmatch(name, g) for g in exclude_globs)
        return inc and not exc

    it = target.rglob("*") if recursive else target.glob("*")
    for p in it:
        if p.is_file() and included(p):
            yield p


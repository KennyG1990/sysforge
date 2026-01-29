from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Iterator, Optional

from pdfctx.index.schema import SCHEMA_SQL


@dataclass
class Db:
    path: Path
    conn: sqlite3.Connection

    @staticmethod
    def open(path: Path) -> "Db":
        conn = sqlite3.connect(str(path))
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA synchronous = NORMAL")
        return Db(path=path, conn=conn)

    def __enter__(self) -> "Db":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        if exc is None:
            self.conn.commit()
        else:
            self.conn.rollback()

    def init_schema(self) -> None:
        self.conn.executescript(SCHEMA_SQL)
        self._migrate_schema()

    def _migrate_schema(self) -> None:
        """Best-effort forward-only schema migrations for existing caches.

        The project started without some columns (e.g., bold/style metadata). Since
        we use `CREATE TABLE IF NOT EXISTS`, existing DBs need `ALTER TABLE`.
        """

        # Add missing columns to `lines` table (safe to run repeatedly).
        cols = {r[1] for r in self.conn.execute("PRAGMA table_info(lines)").fetchall()}
        add_cols: list[tuple[str, str]] = [
            ("is_bold", "INTEGER"),
            ("bold_ratio", "REAL"),
            ("bold_text", "TEXT"),
            ("font_name", "TEXT"),
            ("font_size", "REAL"),
        ]
        for name, typ in add_cols:
            if name not in cols:
                self.conn.execute(f"ALTER TABLE lines ADD COLUMN {name} {typ}")

    def execute(self, sql: str, params: tuple = ()) -> sqlite3.Cursor:
        return self.conn.execute(sql, params)

    def executemany(self, sql: str, seq_of_params: Iterable[tuple]) -> sqlite3.Cursor:
        return self.conn.executemany(sql, seq_of_params)


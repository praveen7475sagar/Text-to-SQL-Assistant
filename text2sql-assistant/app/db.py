"""Database access. We only ever open the SQLite file read-only, so a write
can't happen even if something slips past the validator."""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from functools import lru_cache

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine

from app import config


@dataclass
class Column:
    name: str
    type: str
    pk: bool
    notnull: bool


@dataclass
class ForeignKey:
    column: str
    ref_table: str
    ref_column: str


@dataclass
class Table:
    name: str
    columns: list[Column] = field(default_factory=list)
    foreign_keys: list[ForeignKey] = field(default_factory=list)
    row_count: int = 0


def _read_only_connection() -> sqlite3.Connection:
    if not config.DB_PATH.exists():
        raise FileNotFoundError(
            f"Database not found at {config.DB_PATH}. "
            "Run `python -m scripts.load_data` first."
        )
    return sqlite3.connect(
        f"file:{config.DB_PATH}?mode=ro", uri=True, check_same_thread=False
    )


@lru_cache(maxsize=1)
def get_engine() -> Engine:
    return create_engine("sqlite://", creator=_read_only_connection, poolclass=None)


@lru_cache(maxsize=1)
def introspect() -> list[Table]:
    conn = _read_only_connection()
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    names = [
        r[0]
        for r in cur.execute(
            "SELECT name FROM sqlite_master WHERE type='table' "
            "AND name NOT LIKE 'sqlite_%' ORDER BY name"
        ).fetchall()
    ]

    tables: list[Table] = []
    for name in names:
        cols = [
            Column(c["name"], c["type"] or "TEXT", bool(c["pk"]), bool(c["notnull"]))
            for c in cur.execute(f'PRAGMA table_info("{name}")').fetchall()
        ]
        fks = [
            ForeignKey(f["from"], f["table"], f["to"])
            for f in cur.execute(f'PRAGMA foreign_key_list("{name}")').fetchall()
        ]
        count = cur.execute(f'SELECT COUNT(*) FROM "{name}"').fetchone()[0]
        tables.append(Table(name, cols, fks, count))

    conn.close()
    return tables


def table_names() -> set[str]:
    return {t.name for t in introspect()}

"""Runs a validated query and times how long it took."""
from __future__ import annotations

import time
from dataclasses import dataclass

import pandas as pd
from sqlalchemy import text

from app import config, db


@dataclass
class QueryResult:
    ok: bool
    dataframe: pd.DataFrame | None = None
    row_count: int = 0
    latency_ms: float = 0.0
    error: str = ""
    truncated: bool = False


def run(sql: str, max_rows: int | None = None) -> QueryResult:
    max_rows = max_rows or config.MAX_ROWS
    engine = db.get_engine()

    start = time.perf_counter()
    try:
        with engine.connect() as conn:
            result = conn.execute(text(sql))
            # Grab one extra row so we can tell the user if we cut things off.
            rows = result.fetchmany(max_rows + 1)
            columns = list(result.keys())
    except Exception as exc:
        return QueryResult(
            ok=False,
            error=str(exc),
            latency_ms=round((time.perf_counter() - start) * 1000, 2),
        )

    latency_ms = round((time.perf_counter() - start) * 1000, 2)
    truncated = len(rows) > max_rows
    frame = pd.DataFrame(rows[:max_rows], columns=columns)
    return QueryResult(
        ok=True,
        dataframe=frame,
        row_count=len(frame),
        latency_ms=latency_ms,
        truncated=truncated,
    )

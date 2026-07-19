"""Ties the pieces together: ask the model, then either come back with a
follow-up question or validate the SQL and run it.

Everything the UI needs ends up on the Response object.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field

import pandas as pd

from app import config, executor, llm, schema, validator


@dataclass
class Response:
    kind: str  # "result" | "clarify" | "blocked" | "error"
    question: str = ""
    clarifying_question: str = ""
    generated_sql: str = ""
    safe_sql: str = ""
    explanation: str = ""
    tables: list[str] = field(default_factory=list)
    dataframe: pd.DataFrame | None = None
    row_count: int = 0
    truncated: bool = False
    exec_latency_ms: float = 0.0
    llm_latency_ms: float = 0.0
    total_latency_ms: float = 0.0
    reason: str = ""


def answer(
    question: str,
    history: list[dict] | None = None,
    model: str | None = None,
    max_rows: int | None = None,
) -> Response:
    max_rows = max_rows or config.MAX_ROWS
    total_start = time.perf_counter()

    def elapsed() -> float:
        return round((time.perf_counter() - total_start) * 1000, 2)

    schema_text = schema.schema_prompt_text()

    llm_start = time.perf_counter()
    try:
        decision = llm.decide(question, schema_text, history=history, model=model)
    except Exception as exc:
        return Response(
            kind="error", question=question,
            reason=f"LLM request failed: {exc}", total_latency_ms=elapsed(),
        )
    llm_ms = round((time.perf_counter() - llm_start) * 1000, 2)

    # The model wasn't sure what we meant - bounce a question back.
    if decision.action == "clarify" or not decision.sql:
        return Response(
            kind="clarify", question=question,
            clarifying_question=decision.clarifying_question
            or "Could you rephrase or add more detail to your question?",
            llm_latency_ms=llm_ms, total_latency_ms=elapsed(),
        )

    vr = validator.validate(decision.sql, max_rows=max_rows)
    if not vr.ok:
        return Response(
            kind="blocked", question=question,
            generated_sql=decision.sql, explanation=decision.explanation,
            reason=vr.reason, llm_latency_ms=llm_ms, total_latency_ms=elapsed(),
        )

    result = executor.run(vr.safe_sql, max_rows=max_rows)
    tables = vr.tables or schema.tables_involved(decision.tables)

    if not result.ok:
        return Response(
            kind="error", question=question,
            generated_sql=decision.sql, safe_sql=vr.safe_sql,
            explanation=decision.explanation, tables=tables, reason=result.error,
            exec_latency_ms=result.latency_ms, llm_latency_ms=llm_ms,
            total_latency_ms=elapsed(),
        )

    return Response(
        kind="result", question=question,
        generated_sql=decision.sql, safe_sql=vr.safe_sql,
        explanation=decision.explanation, tables=tables,
        dataframe=result.dataframe, row_count=result.row_count,
        truncated=result.truncated, exec_latency_ms=result.latency_ms,
        llm_latency_ms=llm_ms, total_latency_ms=elapsed(),
    )

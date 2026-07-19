"""Turns the live schema into a short text block we hand to the model.

Kept compact on purpose - the model needs to see every table, column and join
path, but we don't want to burn tokens on a full CREATE TABLE dump.
"""
from __future__ import annotations

from functools import lru_cache

from app import db


def _quote(name: str) -> str:
    return f'"{name}"' if " " in name else name


@lru_cache(maxsize=1)
def schema_prompt_text() -> str:
    lines: list[str] = []
    for t in db.introspect():
        cols = ", ".join(f"{c.name} {c.type}" + (" PK" if c.pk else "") for c in t.columns)
        lines.append(f"TABLE {_quote(t.name)} ({t.row_count} rows):")
        lines.append("  " + cols)
        for fk in t.foreign_keys:
            lines.append(f"  FK {fk.column} -> {_quote(fk.ref_table)}.{fk.ref_column}")
        lines.append("")
    return "\n".join(lines).strip()


def tables_involved(candidates: list[str]) -> list[str]:
    """Keep only the candidate names that are real tables, mapped back to their
    actual (correctly-cased) name."""
    real = {t.name.lower(): t.name for t in db.introspect()}
    out: list[str] = []
    for c in candidates or []:
        key = (c or "").strip().strip('"').lower()
        if key in real and real[key] not in out:
            out.append(real[key])
    return out

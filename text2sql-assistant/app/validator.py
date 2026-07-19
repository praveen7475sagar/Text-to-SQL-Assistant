"""Checks a query is safe to run before we hand it to the database.

We parse the SQL with sqlglot and only let it through if it's a single
read-only SELECT. Anything that writes, or tries to sneak in a second
statement, gets rejected here. Combined with the read-only connection in
db.py, there's no path for a destructive query to actually execute.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

import sqlglot
from sqlglot import exp

from app import config

# These should never show up anywhere in the tree.
FORBIDDEN_NODES: tuple[type, ...] = (
    exp.Insert,
    exp.Update,
    exp.Delete,
    exp.Drop,
    exp.Alter,
    exp.Create,
    exp.TruncateTable,
    exp.Command,   # PRAGMA / VACUUM / ATTACH / etc.
    exp.Set,
    exp.Merge,
)

# The top-level statement has to be one of these (all read-only).
ALLOWED_ROOTS: tuple[type, ...] = (
    exp.Select,
    exp.Union,
    exp.Intersect,
    exp.Except,
    exp.Subquery,
)

# Plain-text safety net in case a keyword somehow survives parsing.
FORBIDDEN_KEYWORDS = [
    "DROP", "DELETE", "UPDATE", "INSERT", "ALTER", "TRUNCATE",
    "CREATE", "REPLACE", "ATTACH", "DETACH", "PRAGMA", "GRANT",
    "REVOKE", "VACUUM", "REINDEX", "MERGE",
]


@dataclass
class ValidationResult:
    ok: bool
    reason: str = ""
    safe_sql: str = ""
    statement_type: str = ""
    tables: list[str] = field(default_factory=list)


def validate(sql: str, max_rows: int | None = None) -> ValidationResult:
    max_rows = max_rows or config.MAX_ROWS
    raw = (sql or "").strip().rstrip(";").strip()
    if not raw:
        return ValidationResult(ok=False, reason="Empty query.")

    try:
        statements = [s for s in sqlglot.parse(raw, dialect=config.SQL_DIALECT) if s]
    except sqlglot.errors.ParseError as exc:
        return ValidationResult(ok=False, reason=f"Invalid SQL syntax: {exc}")

    if not statements:
        return ValidationResult(ok=False, reason="No executable statement found.")
    if len(statements) > 1:
        return ValidationResult(
            ok=False, reason="Multiple statements are not allowed (only a single SELECT)."
        )

    tree = statements[0]

    if not isinstance(tree, ALLOWED_ROOTS):
        return ValidationResult(
            ok=False,
            reason=f"Only read-only SELECT queries are allowed (got {type(tree).__name__}).",
        )

    for node_type in FORBIDDEN_NODES:
        found = tree.find(node_type)
        if found is not None:
            return ValidationResult(
                ok=False,
                reason=f"Unsafe operation detected ({type(found).__name__}); "
                "only read-only queries are permitted.",
            )

    stripped = _strip_string_literals(raw).upper()
    for kw in FORBIDDEN_KEYWORDS:
        if re.search(rf"\b{kw}\b", stripped):
            return ValidationResult(
                ok=False, reason=f"Disallowed keyword '{kw}' found; query rejected."
            )

    tables = _extract_tables(tree)

    # Add a LIMIT if the query doesn't have one. If this fails for some reason
    # the executor caps the row count anyway.
    try:
        inner = tree.this if isinstance(tree, exp.Subquery) else tree
        if inner.args.get("limit") is None:
            tree = tree.limit(max_rows)
    except Exception:
        pass

    return ValidationResult(
        ok=True,
        safe_sql=tree.sql(dialect=config.SQL_DIALECT, pretty=True),
        statement_type=type(statements[0]).__name__,
        tables=tables,
    )


def _extract_tables(tree: exp.Expression) -> list[str]:
    tables: list[str] = []
    for node in tree.find_all(exp.Table):
        if node.name and node.name not in tables:
            tables.append(node.name)
    return tables


def _strip_string_literals(sql: str) -> str:
    """Blank out quoted content so the keyword scan doesn't trip on data like
    a city called 'Update' or a comment."""
    out = []
    quote: str | None = None
    for ch in sql:
        if quote:
            if ch == quote:
                quote = None
            continue
        if ch in ("'", '"'):
            quote = ch
            out.append(" ")
            continue
        out.append(ch)
    return "".join(out)

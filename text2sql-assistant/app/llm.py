"""Talks to Ollama and gets back either a SQL query or a follow-up question."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass

import requests

from app import config

_THINK_RE = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)


@dataclass
class LLMDecision:
    action: str  # "sql" | "clarify"
    sql: str = ""
    explanation: str = ""
    tables: list[str] | None = None
    clarifying_question: str = ""
    raw: str = ""

    def __post_init__(self) -> None:
        if self.tables is None:
            self.tables = []


SYSTEM_TEMPLATE = """You are an expert data analyst that translates business \
questions into SQLite SQL for the Northwind sales database.

You must reply with a SINGLE JSON object and nothing else. Schema:

{schema}

Rules:
- Only produce READ-ONLY SELECT queries. Never DROP, DELETE, UPDATE, INSERT, \
ALTER, TRUNCATE, CREATE, REPLACE, ATTACH, or PRAGMA.
- Use exact table and column names from the schema above. The table \
"Order Details" contains a space and MUST be quoted with double quotes.
- Sales/revenue for a line item = UnitPrice * Quantity * (1 - Discount) from \
"Order Details".
- Use SQLite syntax. For dates, OrderDate is stored as text/datetime; use \
strftime('%Y', OrderDate) to extract the year.
- If the question is ambiguous or missing information needed to write correct \
SQL, DO NOT guess. Instead return action "clarify" with a single, specific \
follow-up question. A question is ambiguous when several very different queries \
would be equally valid, for example:
  * a vague deliverable with no metric or time frame ("show the sales report", \
"give me the numbers") -> ask which metric / period.
  * a filter that names something you cannot resolve ("orders from that region", \
"reporting to the manager") with no prior context -> ask which one.
- A question is NOT ambiguous just because it is broad. "Top 10 customers by \
sales", "which category has the most products", "orders per country" are clear \
-> return action "sql".
- Otherwise return action "sql".

Examples:
Q: "Show the sales report"
-> {{"action":"clarify","sql":"","tables":[],"explanation":"","clarifying_question":"Which time period and metric would you like in the sales report (for example, total revenue by year, or monthly sales for 1997)?"}}
Q: "Show the top 10 customers by sales"
-> {{"action":"sql","sql":"SELECT c.CompanyName, SUM(od.UnitPrice*od.Quantity*(1-od.Discount)) AS Sales FROM Customers c JOIN Orders o ON o.CustomerID=c.CustomerID JOIN \\"Order Details\\" od ON od.OrderID=o.OrderID GROUP BY c.CompanyName ORDER BY Sales DESC LIMIT 10","tables":["Customers","Orders","Order Details"],"explanation":"Sums line-item revenue per customer and returns the 10 highest.","clarifying_question":""}}

Respond with JSON of exactly this shape:
{{
  "action": "sql" | "clarify",
  "sql": "<the SELECT statement, empty string if clarifying>",
  "tables": ["<tables used>"],
  "explanation": "<one or two sentences on how the SQL answers the question>",
  "clarifying_question": "<the follow-up question, empty string if action is sql>"
}}"""


def list_models() -> list[str]:
    try:
        resp = requests.get(f"{config.OLLAMA_HOST}/api/tags", timeout=10)
        resp.raise_for_status()
        return [m["name"] for m in resp.json().get("models", [])]
    except Exception:
        return []


def _extract_json(text: str) -> dict:
    cleaned = _THINK_RE.sub("", text).strip()

    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, re.DOTALL)
    if fence:
        cleaned = fence.group(1)

    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        pass

    # Last resort: grab the outermost {...} and try that.
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start != -1 and end > start:
        try:
            return json.loads(cleaned[start : end + 1])
        except json.JSONDecodeError:
            pass
    return {}


def decide(
    question: str,
    schema_text: str,
    history: list[dict] | None = None,
    model: str | None = None,
) -> LLMDecision:
    model = model or config.DEFAULT_MODEL

    messages = [{"role": "system", "content": SYSTEM_TEMPLATE.format(schema=schema_text)}]
    for turn in (history or [])[-config.HISTORY_TURNS :]:
        role, content = turn.get("role"), turn.get("content", "")
        if role in ("user", "assistant") and content:
            messages.append({"role": role, "content": content})
    messages.append({"role": "user", "content": question})

    payload = {
        "model": model,
        "messages": messages,
        "stream": False,
        "format": "json",
        "think": False,  # newer thinking models honor this; older ones ignore it
        "options": {"temperature": 0, "num_ctx": 8192},
    }

    resp = requests.post(
        f"{config.OLLAMA_HOST}/api/chat", json=payload, timeout=config.LLM_TIMEOUT
    )
    resp.raise_for_status()
    content = resp.json().get("message", {}).get("content", "")

    data = _extract_json(content)
    action = (data.get("action") or "").strip().lower()
    if action not in ("sql", "clarify"):
        action = "sql" if data.get("sql") else "clarify"

    return LLMDecision(
        action=action,
        sql=(data.get("sql") or "").strip(),
        explanation=(data.get("explanation") or "").strip(),
        tables=data.get("tables") or [],
        clarifying_question=(data.get("clarifying_question") or "").strip(),
        raw=content,
    )

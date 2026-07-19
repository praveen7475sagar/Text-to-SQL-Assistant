"""Streamlit front end. Run it with `streamlit run streamlit_app.py`."""
from __future__ import annotations

import streamlit as st

from app import config, db, llm, pipeline

st.set_page_config(page_title="Text-to-SQL Assistant", layout="wide")

EXAMPLES = [
    "Show the top 10 customers by sales",
    "Which category has the most products?",
    "List employees reporting to Andrew Fuller",
    "Which country has the highest number of orders?",
    "What are the top 5 best-selling products by revenue?",
    "Show the sales report",  # deliberately vague - should ask a follow-up
]


def reset_conversation() -> None:
    st.session_state.history = []
    st.session_state.display = []


st.session_state.setdefault("history", [])   # what we replay to the model
st.session_state.setdefault("display", [])   # what we redraw on screen


with st.sidebar:
    st.title("Text-to-SQL")
    st.caption("Northwind sales data | local Ollama | read-only queries")

    installed = llm.list_models()
    choices = [m for m in config.MODEL_CHOICES if m in installed] or config.MODEL_CHOICES
    choices += [m for m in installed if m not in choices]
    default_idx = choices.index(config.DEFAULT_MODEL) if config.DEFAULT_MODEL in choices else 0
    model = st.selectbox("Model", choices, index=default_idx)

    max_rows = st.slider("Max rows", 10, 1000, config.MAX_ROWS, step=10)

    st.divider()
    st.subheader("Database")
    try:
        tables = db.introspect()
        st.caption(f"{len(tables)} tables, read-only")
        with st.expander("Schema"):
            for t in tables:
                st.markdown(f"**{t.name}** ({t.row_count:,} rows)")
                st.caption(", ".join(c.name for c in t.columns))
    except Exception as exc:
        st.error(f"Database not ready: {exc}")

    st.divider()
    st.subheader("Examples")
    for ex in EXAMPLES:
        if st.button(ex, key=f"ex_{ex}", use_container_width=True):
            st.session_state.pending = ex

    st.divider()
    if st.button("Clear conversation", use_container_width=True):
        reset_conversation()
        st.rerun()


def render_response(resp: pipeline.Response) -> None:
    if resp.kind == "clarify":
        st.markdown("**I need a bit more detail:**")
        st.info(resp.clarifying_question)
        st.caption(f"LLM latency: {resp.llm_latency_ms:.0f} ms")
        return

    if resp.kind == "blocked":
        st.error(f"Query blocked by safety validation: {resp.reason}")
        if resp.generated_sql:
            st.markdown("**Generated SQL (not executed):**")
            st.code(resp.generated_sql, language="sql")
        return

    if resp.kind == "error":
        st.error(resp.reason)
        if resp.generated_sql:
            st.markdown("**Generated SQL:**")
            st.code(resp.safe_sql or resp.generated_sql, language="sql")
        return

    # result
    if resp.explanation:
        st.markdown(resp.explanation)

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Rows", resp.row_count)
    c2.metric("Query latency", f"{resp.exec_latency_ms:.0f} ms")
    c3.metric("LLM latency", f"{resp.llm_latency_ms:.0f} ms")
    c4.metric("Total", f"{resp.total_latency_ms:.0f} ms")

    if resp.dataframe is not None:
        st.dataframe(resp.dataframe, use_container_width=True, hide_index=True)
        if resp.truncated:
            st.caption(f"Showing first {resp.row_count} rows (result truncated).")

    with st.expander("Generated SQL", expanded=True):
        st.code(resp.safe_sql, language="sql")
    with st.expander("Tables involved"):
        st.write(", ".join(resp.tables) if resp.tables else "-")


def context_line(resp: pipeline.Response) -> str:
    """Short note about this turn so follow-up questions have context."""
    if resp.kind == "clarify":
        return f"(Asked for clarification: {resp.clarifying_question})"
    if resp.kind == "result":
        return f"(Answered using SQL: {' '.join(resp.safe_sql.split())})"
    if resp.kind == "blocked":
        return f"(Blocked unsafe query: {resp.reason})"
    return f"(Error: {resp.reason})"


st.title("Enterprise Text-to-SQL Assistant")
st.caption(
    "Ask questions about the sales data in plain English. Every query is "
    "validated as read-only before it runs."
)

for item in st.session_state.display:
    with st.chat_message(item["role"]):
        if item["role"] == "user":
            st.markdown(item["content"])
        else:
            render_response(item["response"])

prompt = st.chat_input("Ask a question about the sales data...")
if not prompt and "pending" in st.session_state:
    prompt = st.session_state.pop("pending")

if prompt:
    with st.chat_message("user"):
        st.markdown(prompt)
    st.session_state.display.append({"role": "user", "content": prompt})

    with st.chat_message("assistant"):
        with st.spinner(f"Thinking with {model}..."):
            resp = pipeline.answer(
                prompt,
                history=st.session_state.history,
                model=model,
                max_rows=max_rows,
            )
        render_response(resp)

    st.session_state.display.append({"role": "assistant", "response": resp})
    st.session_state.history.append({"role": "user", "content": prompt})
    st.session_state.history.append({"role": "assistant", "content": context_line(resp)})

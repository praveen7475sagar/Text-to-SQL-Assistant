# Text-to-SQL Assistant

Ask questions about a sales database in plain English and get back the answer,
the SQL that produced it, and how long it took. A local LLM (through Ollama)
writes the SQL, and everything is checked to be a read-only query before it
runs.

I used the **Northwind** dataset (customers, orders, order details, products,
categories, suppliers, employees, shippers) as a SQLite file, keeping its
original tables and foreign keys. The model runs locally via Ollama, so there's
no API key and nothing leaves the machine. The UI is a small Streamlit chat.

## Getting started

You'll need Python 3.10+ and Ollama running with a decent model pulled:

```bash
ollama pull llama3.1
# deepseek-coder-v2 works well too
```

Then:

```bash
cd text2sql-assistant
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

python -m scripts.load_data      # downloads northwind.db and writes SCHEMA.md
streamlit run streamlit_app.py
```

Open the URL Streamlit prints. Pick a model in the sidebar or click one of the
example questions to try it out.

## How it hangs together

```
question
  -> llm.decide()        ask the model for SQL, or a follow-up if it's unclear
  -> validator.validate() make sure it's a single read-only SELECT
  -> executor.run()       run it read-only and time it
  -> shown in the UI      SQL + results + latency + tables + explanation
```

- `app/llm.py` prompts Ollama and gets back a small JSON blob (either a SQL
  query or a clarifying question).
- `app/validator.py` parses the SQL with sqlglot and rejects anything that
  isn't a lone SELECT - no INSERT/UPDATE/DELETE/DROP/ALTER/TRUNCATE/PRAGMA, no
  stacked `;` statements. It also tacks on a LIMIT if there isn't one.
- `app/db.py` opens SQLite in read-only mode (`mode=ro`), so a write can't
  happen even if a bad query somehow got past the validator.
- `app/pipeline.py` runs the whole thing and hands the UI one object with
  everything on it.

Follow-up questions work because the previous turns (including the SQL that ran)
are replayed to the model, so "which country are they from?" after "top 10
customers" keeps its context.

### A note on safety

Only read-only queries can run. There are three layers: the prompt tells the
model to write SELECTs only, the validator refuses anything else, and the
database connection itself is read-only. If the validator blocks a query the UI
shows the SQL it *would* have run and the reason it was rejected.

## Some questions to try

- Show the top 10 customers by sales
- Which category has the most products?
- List employees reporting to Andrew Fuller
- Which country has the highest number of orders?
- Show the sales report  (too vague - it'll ask you what you mean)
- ...then a follow-up like "which country are they from?"

## Layout

```
app/
  config.py     settings (model, db path, row limit)
  db.py         read-only connection + schema introspection
  schema.py     schema text for the prompt
  llm.py        Ollama call, question -> JSON
  validator.py  the SQL safety checks
  executor.py   run + time the query
  pipeline.py   glue
scripts/
  load_data.py  download + document the dataset
streamlit_app.py
data/northwind.db
SCHEMA.md
```

## Config

Everything has a sensible default, but you can override with env vars:

| Variable | Default | What it does |
|----------|---------|--------------|
| `T2SQL_MODEL` | `llama3.1:latest` | which Ollama model to use |
| `OLLAMA_HOST` | `http://localhost:11434` | where Ollama is |
| `T2SQL_MAX_ROWS` | `200` | row cap / auto-LIMIT |
| `T2SQL_HISTORY_TURNS` | `6` | how many past turns to send back |
| `T2SQL_LLM_TIMEOUT` | `180` | per-call timeout in seconds |

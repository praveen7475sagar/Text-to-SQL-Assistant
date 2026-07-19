"""App settings. Env vars override the defaults so we can move this around."""
from __future__ import annotations

import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"

DB_PATH = Path(os.environ.get("T2SQL_DB_PATH", DATA_DIR / "northwind.db"))
SQL_DIALECT = "sqlite"

OLLAMA_HOST = os.environ.get("OLLAMA_HOST", "http://localhost:11434")

# llama3.1 and deepseek-coder-v2 both follow the "give me JSON + SQL" prompt
# well. The Qwen3-Q4 build kept ignoring it, so it's not the default.
DEFAULT_MODEL = os.environ.get("T2SQL_MODEL", "llama3.1:latest")
MODEL_CHOICES = [
    "llama3.1:latest",
    "deepseek-coder-v2:latest",
    "codellama:13b",
    "codellama:34b",
    "Qwen3-8B-Q6:latest",
    "Qwen3-8B-Q8:latest",
    "mistral:latest",
]
LLM_TIMEOUT = int(os.environ.get("T2SQL_LLM_TIMEOUT", "180"))

# Cap on rows we pull back (also used as the auto-LIMIT).
MAX_ROWS = int(os.environ.get("T2SQL_MAX_ROWS", "200"))
# How many past turns we replay to the model for follow-up questions.
HISTORY_TURNS = int(os.environ.get("T2SQL_HISTORY_TURNS", "6"))

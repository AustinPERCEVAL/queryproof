"""Build model prompts and read SQL back out of model replies."""

import re
from pathlib import Path

from queryproof.linking import find_values, select_schema
from queryproof.schema import format_schema, load_schema

# Frozen after Phase 3: changing this file, schema.py or linking.py means training again.
MAX_SCHEMA_CHARS = 10_000

SYSTEM = (
    "You translate questions into SQLite queries. Use only the tables and columns in the schema. "
    "Copy names exactly, and keep the backticks around names that have them. "
    "Return exactly the columns the question asks for, in the order it asks for them."
)

FENCE = re.compile(r"```[ \t]*(\w*)[^\n]*\n(.*?)(?:```|\Z)", re.DOTALL)
BARE_QUERY = re.compile(
    r"^[ \t]*(?:SELECT\b|WITH\s+(?:RECURSIVE\s+)?[\w`\"]+\s*(?:\([^)]*\)\s*)?AS\b).*",
    re.IGNORECASE | re.DOTALL | re.MULTILINE,
)


def build_messages(schema: str, question: str, evidence: str = "") -> list[dict[str, str]]:
    hint = f"Hint: {evidence.strip()}\n" if evidence.strip() else ""
    user = (
        f"Schema:\n{schema}\n\n"
        f"Question: {question.strip()}\n{hint}\n"
        "Think briefly, then give one SELECT query in a ```sql block."
    )
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}]


def build_prompt(
    database: Path,
    question: str,
    evidence: str = "",
    *,
    max_schema_chars: int = MAX_SCHEMA_CHARS,
    link_values: bool = True,
) -> list[dict[str, str]]:
    """Build the messages for a question about a database."""
    text = f"{question}\n{evidence}"
    matches = find_values(database, text) if link_values else {}
    tables = select_schema(load_schema(database), text, matches, max_schema_chars)
    return build_messages(format_schema(tables, matches), question, evidence)


def extract_sql(reply: str) -> str | None:
    """Return the last SQL block in a reply, or a bare query if it has no block."""
    reply = reply.rpartition("</think>")[2]
    blocks = [(language.lower(), body.strip()) for language, body in FENCE.findall(reply)]
    for languages in (("sql", "sqlite"), ("",)):
        found = [body for language, body in blocks if language in languages and body]
        if found:
            return found[-1]
    match = None if blocks else BARE_QUERY.search(reply)
    return match.group().strip() if match else None

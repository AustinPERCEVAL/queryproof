"""Build model prompts and read SQL back out of model replies."""

import re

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

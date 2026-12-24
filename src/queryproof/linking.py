"""Link a question to a database: find mentioned values and keep the relevant schema parts."""

import re
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from dataclasses import replace
from pathlib import Path

from queryproof.schema import Table, format_schema, load_schema, quote

INDEX_NAME = "value_index.db"
MAX_VALUE_CHARS = 60  # Longer text is prose, which questions do not quote in full.
MAX_VALUES_PER_COLUMN = 100_000
MAX_PHRASE_WORDS = 10
MAX_MATCHES_PER_COLUMN = 2
STOP_WORDS = frozenset(
    "a all an and any are as at be by can did do does each every find first for from give had has "
    "have he her his how in is it its last list many max me min more most much name no not number "
    "of on one or out per please refers she show tell than that the their them there these they "
    "this to total was were what when where which who whose will with yes you".split()
)

Matches = dict[tuple[str, str], tuple[str, ...]]


def words(text: str) -> list[str]:
    """Lowercase words, splitting snake_case and camelCase names."""
    text = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", text)
    return re.findall(r"[^\W_]+", text.lower())


def phrase(text: str) -> str:
    return " ".join(re.findall(r"[^\W_]+", text.lower()))


def build_value_index(database: Path) -> Path:
    """Store the short text values of every column next to the database.

    shortcut: built once and never refreshed, rebuild when databases can change.
    """
    index = database.with_name(INDEX_NAME)
    if index.exists():
        return index
    partial = index.with_suffix(".partial")
    partial.unlink(missing_ok=True)
    with (
        closing(sqlite3.connect(f"{database.resolve().as_uri()}?mode=ro", uri=True)) as source,
        closing(sqlite3.connect(partial)) as target,
    ):
        source.text_factory = lambda value: value.decode("utf-8", errors="replace")
        target.execute("CREATE TABLE value (phrase TEXT, tab TEXT, col TEXT, value TEXT)")
        for table in load_schema(database):
            for column in table.columns:
                if not column.examples:
                    continue  # No text among the sampled rows.
                name = quote(column.name)
                rows = source.execute(
                    f"SELECT DISTINCT {name} FROM {quote(table.name)} WHERE typeof({name}) = 'text'"  # noqa: S608
                    f" AND length({name}) <= {MAX_VALUE_CHARS} LIMIT {MAX_VALUES_PER_COLUMN}"
                )
                target.executemany(
                    "INSERT INTO value VALUES (?, ?, ?, ?)",
                    (
                        (key, table.name, column.name, value)
                        for (value,) in rows
                        if len(key := phrase(value)) >= 3
                    ),
                )
        target.execute("CREATE INDEX by_phrase ON value (phrase)")
        target.commit()
    partial.replace(index)
    return index


def find_values(database: Path, text: str) -> Matches:
    """Find stored values that appear in the text, ignoring case and punctuation."""
    tokens = phrase(text).split()
    phrases = {
        " ".join(tokens[start:end])
        for start in range(len(tokens))
        for end in range(start + 1, min(start + MAX_PHRASE_WORDS, len(tokens)) + 1)
        if end - start > 1 or tokens[start] not in STOP_WORDS
    }
    found = defaultdict(list)
    index = build_value_index(database)
    with closing(sqlite3.connect(f"{index.resolve().as_uri()}?mode=ro", uri=True)) as connection:
        for candidate in sorted(phrases, key=lambda p: (-len(p), p)):
            for table, column, value in connection.execute(
                "SELECT tab, col, value FROM value WHERE phrase = ? ORDER BY tab, col, value",
                (candidate,),
            ):
                matches = found[table, column]
                covered = any(f" {candidate} " in f" {phrase(match)} " for match in matches)
                if len(matches) < MAX_MATCHES_PER_COLUMN and not (
                    covered and candidate not in map(phrase, matches)
                ):
                    matches.append(" ".join(value.split()))
    return {key: tuple(values) for key, values in found.items()}


def select_schema(
    tables: tuple[Table, ...], text: str, matches: Matches, max_chars: int
) -> tuple[Table, ...]:
    """Return the whole schema if it fits, otherwise its most relevant columns that do.

    A table always comes with its primary key, foreign keys and columns others refer to.
    """
    if len(format_schema(tables, matches)) <= max_chars:
        return tables
    asked = set(map(_stem, words(text)))
    names = {
        (table.name, column.name): set(map(_stem, words(column.name)))
        for table in tables
        for column in table.columns
    }
    frequency = Counter(word for column_words in names.values() for word in column_words)
    keys = {(t.name, c.name) for t in tables for c in t.columns if c.primary_key}
    canonical = {(t.lower(), c.lower()): (t, c) for t, c in names}
    for table in tables:
        for column, other, target in table.foreign_keys:
            keys |= {(table.name, column)} & names.keys()
            if (other.lower(), target.lower()) in canonical:
                keys.add(canonical[other.lower(), target.lower()])

    def score(table: Table, column) -> float:
        name = names[table.name, column.name]
        overlap = sum(1 / frequency[word] ** 0.5 for word in name & asked) / len(name or [0])
        described = len(set(map(_stem, words(column.description))) & asked - STOP_WORDS)
        table_words = set(map(_stem, words(table.name)))
        return (
            3 * overlap
            + 3 * ((table.name, column.name) in matches)
            + len(table_words & asked) / len(table_words or [0])
            + 0.2 * min(described, 3)
        )

    ranked = sorted(
        ((table, column) for table in tables for column in table.columns),
        key=lambda pair: -score(*pair),
    )
    kept: dict[str, set[str]] = {}
    size = 0
    for table, column in ranked:
        added = {column.name} - kept.get(table.name, set())
        if table.name not in kept:
            added |= {name for owner, name in keys if owner == table.name}
        if not added:
            continue
        extra = len(format_schema((_only(table, added),), matches))
        if size + extra <= max_chars:
            kept.setdefault(table.name, set()).update(added)
            size = len(format_schema(_keep(tables, kept), matches))
    return _keep(tables, kept)


def _stem(word: str) -> str:
    return word[:-1] if len(word) > 3 and word.endswith("s") else word


def _only(table: Table, names: set[str]) -> Table:
    return replace(table, columns=tuple(c for c in table.columns if c.name in names))


def _keep(tables: tuple[Table, ...], kept: dict[str, set[str]]) -> tuple[Table, ...]:
    present = {name.lower() for name in kept}
    return tuple(
        replace(
            _only(table, kept[table.name]),
            foreign_keys=tuple(key for key in table.foreign_keys if key[1].lower() in present),
        )
        for table in tables
        if table.name in kept
    )

"""Read a database's schema and write it as compact, commented CREATE TABLE text."""

import csv
import io
import re
import sqlite3
from collections.abc import Mapping
from contextlib import closing
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from types import MappingProxyType

MAX_DESCRIPTION_CHARS = 300
MAX_EXAMPLES = 3
MAX_EXAMPLE_CHARS = 40
EXAMPLE_ROWS = 1000  # Enough to find a few distinct values without scanning huge tables.


@dataclass(frozen=True)
class Column:
    name: str
    type: str
    primary_key: bool
    description: str
    examples: tuple[str, ...]


@dataclass(frozen=True)
class Table:
    name: str
    columns: tuple[Column, ...]
    foreign_keys: tuple[tuple[str, str, str], ...]  # (column, other table, other column)


@cache
def load_schema(database: Path) -> tuple[Table, ...]:
    """Read tables, keys, example text values and BIRD's `database_description` files."""
    with closing(sqlite3.connect(f"{database.resolve().as_uri()}?mode=ro", uri=True)) as connection:
        connection.text_factory = lambda value: value.decode("utf-8", errors="replace")
        names = [
            name
            for (name,) in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite!_%'"
                " ESCAPE '!' ORDER BY rowid"
            )
        ]
        info = {name: _pragma(connection, "table_info", name) for name in names}
        primary_keys = {
            name.lower(): [row[1] for row in sorted(rows, key=lambda row: row[5]) if row[5]]
            for name, rows in info.items()
        }
        tables = []
        for name, rows in info.items():
            descriptions = _read_descriptions(database.parent / "database_description", name)
            columns = tuple(
                Column(
                    name=column,
                    type=type_.upper(),
                    primary_key=bool(key),
                    description=descriptions.get(column.strip().lower(), ""),
                    examples=_example_values(connection, name, column),
                )
                for _, column, type_, _, _, key in rows
            )
            foreign_keys = []
            for _, position, other, column, target, *_ in _pragma(
                connection, "foreign_key_list", name
            ):
                if target is None:  # Declared without columns: refers to the primary key.
                    keys = primary_keys.get(other.lower(), [])
                    if position >= len(keys):
                        continue
                    target = keys[position]
                foreign_keys.append((column, other, target))
            tables.append(Table(name, columns, tuple(sorted(set(foreign_keys)))))
    return tuple(tables)


def format_schema(
    tables: tuple[Table, ...],
    matches: Mapping[tuple[str, str], tuple[str, ...]] = MappingProxyType({}),
) -> str:
    """Write the schema. `matches` maps (table, column) to stored values the question mentions."""
    return "\n\n".join(_format_table(table, matches) for table in tables)


def _format_table(table: Table, matches: Mapping[tuple[str, str], tuple[str, ...]]) -> str:
    keys = [column.name for column in table.columns if column.primary_key]
    lines = []
    for column in table.columns:
        line = f"{quote(column.name)} {column.type}".rstrip()
        if keys == [column.name]:
            line += " PRIMARY KEY"
        notes = [column.description] if column.description else []
        if found := matches.get((table.name, column.name)):
            notes.append("matches " + ", ".join(f"'{value}'" for value in found))
        elif column.examples:
            notes.append("e.g. " + ", ".join(f"'{value}'" for value in column.examples))
        lines.append((line, "; ".join(notes)))
    if len(keys) > 1:
        lines.append((f"PRIMARY KEY ({', '.join(map(quote, keys))})", ""))
    for column, other, target in table.foreign_keys:
        reference = f"{quote(other)} ({quote(target)})"
        lines.append((f"FOREIGN KEY ({quote(column)}) REFERENCES {reference}", ""))
    body = "\n".join(
        f"  {line}{',' if i < len(lines) - 1 else ''}{f' -- {note}' if note else ''}"
        for i, (line, note) in enumerate(lines)
    )
    return f"CREATE TABLE {quote(table.name)} (\n{body}\n);"


@cache
def quote(name: str) -> str:
    """Backtick-quote a name only if SQLite needs it, as in BIRD's own queries."""
    if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name):
        with closing(sqlite3.connect(":memory:")) as connection:
            try:
                connection.execute(f"SELECT {name}.{name} FROM (SELECT 1 AS {name}) AS {name}")  # noqa: S608
                return name
            except sqlite3.OperationalError:
                pass  # A reserved word such as "order".
    return "`" + name.replace("`", "``") + "`"


def _pragma(connection: sqlite3.Connection, pragma: str, table: str) -> list[tuple]:
    return connection.execute(f"SELECT * FROM pragma_{pragma}(?)", (table,)).fetchall()  # noqa: S608


def _example_values(connection: sqlite3.Connection, table: str, column: str) -> tuple[str, ...]:
    """A few distinct text values. Numbers are skipped: they rarely help and cost tokens."""
    name = quote(column)
    rows = connection.execute(
        f"SELECT DISTINCT {name} FROM (SELECT {name} FROM {quote(table)} LIMIT {EXAMPLE_ROWS})"  # noqa: S608
        f" WHERE typeof({name}) = 'text' AND trim({name}) <> '' LIMIT {MAX_EXAMPLES}"
    )
    return tuple(_one_line(value, MAX_EXAMPLE_CHARS) for (value,) in rows)


def _read_descriptions(folder: Path, table: str) -> dict[str, str]:
    path = next((path for path in folder.glob("*.csv") if path.stem.lower() == table.lower()), None)
    if path is None:
        return {}
    data = path.read_bytes()
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("cp1252", errors="replace")
    descriptions = {}
    for row in csv.DictReader(io.StringIO(text, newline="")):
        name = (row.pop("original_column_name") or "").strip()
        row.pop("data_format", None)
        # Some files keep value notes in an unnamed extra column, so use every remaining field.
        seen, notes = {_letters(name)}, []
        for value in row.values():
            note = _one_line(value or "") if isinstance(value, str) else ""
            if note and _letters(note) not in seen:
                seen.add(_letters(note))
                notes.append(note)
        descriptions[name.lower()] = _one_line("; ".join(notes), MAX_DESCRIPTION_CHARS)
    return descriptions


def _letters(text: str) -> str:
    return re.sub(r"[\W_]+", "", text).lower()


def _one_line(text: str, limit: int | None = None) -> str:
    """Collapse whitespace, so text from the database can never leave its SQL comment."""
    text = " ".join(text.split())
    return text if limit is None or len(text) <= limit else text[: limit - 3] + "..."

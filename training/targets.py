"""Write the reply we want the model to learn: a short plan, then the gold SQL."""

import sqlglot
from sqlglot import exp
from sqlglot.dialects.sqlite import SQLite


class _BacktickSQLite(SQLite):
    """SQLite that quotes names the way our prompts and BIRD's queries do."""

    class Tokenizer(SQLite.Tokenizer):
        IDENTIFIERS = ["`"]


def make_plan(sql: str) -> str:
    """Describe a query's parts in the order they are worked out. Built by rules, not a model."""
    tree = sqlglot.parse_one(sql, dialect="sqlite")
    common = {cte.alias_or_name.lower() for cte in tree.find_all(exp.CTE)}
    aliases, tables = {}, []
    for table in tree.find_all(exp.Table):
        if table.name.lower() not in common:
            aliases[table.alias_or_name.lower()] = table
            tables.append(_text(exp.to_table(table.name, quoted=table.this.quoted)))
    for column in tree.find_all(exp.Column):
        if (table := aliases.get(column.table.lower())) is not None:
            column.set("table", table.this.copy())

    joins = [_text(join.args["on"]) for join in tree.find_all(exp.Join) if join.args.get("on")]
    filters = [_text(node.this) for node in tree.find_all(exp.Where, exp.Having)]
    groups = [_text(e) for node in tree.find_all(exp.Group) for e in node.expressions]
    orders = [_text(e) for node in tree.find_all(exp.Order) for e in node.expressions]
    parts = {
        "Tables": tables,
        "Join on": joins,
        "Keep rows where": filters,
        "Group by": groups,
        "Order by": orders,
        "Return": [_text(expression) for expression in tree.selects],
    }
    return "\n".join(
        f"{name}: {'; '.join(dict.fromkeys(values))}" for name, values in parts.items() if values
    )


def make_target(sql: str, with_plan: bool) -> str:
    block = f"```sql\n{sql.strip().rstrip(';').rstrip()}\n```"
    return f"{make_plan(sql)}\n\n{block}" if with_plan else block


def _text(node: exp.Expression) -> str:
    return node.sql(dialect=_BacktickSQLite)

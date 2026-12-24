"""Decide whether a predicted query returned the same answer as the gold query."""

import math
from collections import Counter, defaultdict

import sqlglot

from queryproof.sandbox import Result


def official_match(predicted: Result, gold: Result) -> bool:
    """BIRD execution accuracy: equal sets of rows, ignoring row order and duplicates.

    Unlike BIRD's script, a prediction over the sandbox size limit counts as wrong.
    """
    return _comparable(predicted, gold) and set(predicted.rows) == set(gold.rows)


def strict_match(predicted: Result, gold: Result, ordered: bool) -> bool:
    """Equal rows including duplicates, with a small float tolerance, in order if `ordered`.

    Column order matters and column names do not, as in the official rule.
    shortcut: rows tied on the gold ORDER BY must also match in order, relax if the
    Phase 2 error analysis shows correct answers failing on ties.
    """
    if not _comparable(predicted, gold) or len(predicted.rows) != len(gold.rows):
        return False
    if ordered:
        return all(map(_rows_close, predicted.rows, gold.rows))

    predicted_counts, gold_counts = Counter(predicted.rows), Counter(gold.rows)
    unmatched = _by_non_numbers(predicted_counts - gold_counts)
    for key, gold_rows in _by_non_numbers(gold_counts - predicted_counts).items():
        candidates = unmatched[key]
        # Both lists are sorted, so matches sit at the end, where deleting is cheap.
        for gold_row in reversed(gold_rows):
            positions = range(len(candidates) - 1, -1, -1)
            match = next((i for i in positions if _rows_close(candidates[i], gold_row)), None)
            if match is None:
                return False
            del candidates[match]
    return True


def is_ordered(sql: str) -> bool:
    """True if the query has a top-level ORDER BY."""
    return sqlglot.parse_one(sql, dialect="sqlite").args.get("order") is not None


def _comparable(predicted: Result, gold: Result) -> bool:
    if gold.status != "ok":
        raise ValueError(f"Gold result is unusable: {gold.status} {gold.message}")
    return predicted.status == "ok"


def _is_number(value) -> bool:
    return isinstance(value, (int, float))


def _rows_close(left: tuple, right: tuple) -> bool:
    return len(left) == len(right) and all(map(_values_close, left, right))


def _values_close(left, right) -> bool:
    if left == right:
        return True
    # Two integers must match exactly: large IDs that differ by one are not "close".
    if (
        _is_number(left)
        and _is_number(right)
        and (isinstance(left, float) or isinstance(right, float))
    ):
        return math.isclose(left, right, rel_tol=1e-9, abs_tol=1e-9)
    return False


def _by_non_numbers(counts: Counter) -> dict[tuple, list[tuple]]:
    """Group rows by their non-numeric cells, sorted by the numeric ones so matches sit close."""
    groups = defaultdict(list)
    for row in counts.elements():
        groups[tuple((True, None) if _is_number(v) else (False, v) for v in row)].append(row)
    for rows in groups.values():
        rows.sort(key=lambda row: [v for v in row if _is_number(v)])
    return groups

"""Choose a chart from the shape of a result. Most results are best left as a table."""

import re

MAX_BARS = 25
DATE = re.compile(r"\d{4}(-\d{2}(-\d{2})?)?")
# Numbers with these column names are not amounts, so their size means nothing.
NOT_AN_AMOUNT = re.compile(r"(^|_|\s)[iI][dD]$|[a-z]I[dD]$|[yY]ear$|YEAR$")


def choose_chart(columns: list[str], rows: list[tuple]) -> dict | None:
    """Return `{"type", "label", "value"}` with two column numbers, or None for only a table.

    A chart needs one column of distinct labels and one of numbers. Labels that are years or
    dates in order make a line, and other labels make bars.
    """
    if len(columns) != 2 or len(rows) < 2:
        return None
    for label, value in ((0, 1), (1, 0)):
        labels = [row[label] for row in rows]
        if (
            not all(_is_number(row[value]) for row in rows)
            or NOT_AN_AMOUNT.search(columns[value])
            or None in labels
            or len(set(labels)) < len(labels)
        ):
            continue
        # Years are often stored as numbers, so other numeric labels are ruled out below.
        dated = all(DATE.fullmatch(str(text)) for text in labels)
        if dated and len(rows) > 2 and labels == sorted(labels):
            return {"type": "line", "label": label, "value": value}
        if len(rows) <= MAX_BARS and (dated or all(isinstance(text, str) for text in labels)):
            return {"type": "bar", "label": label, "value": value}
    return None


def _is_number(value) -> bool:
    return isinstance(value, (int, float)) and abs(value) < float("inf")

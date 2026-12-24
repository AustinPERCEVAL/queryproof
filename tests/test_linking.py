import sqlite3
from contextlib import closing

import pytest

from queryproof.linking import INDEX_NAME, find_values, select_schema, words
from queryproof.schema import format_schema, load_schema


@pytest.fixture
def market(tmp_path):
    path = tmp_path / "market.sqlite"
    filler = ", ".join(f"filler{i} TEXT" for i in range(40))
    with closing(sqlite3.connect(path)) as connection:
        connection.executescript(
            f"""
            CREATE TABLE category (categoryId INTEGER PRIMARY KEY, label TEXT);
            CREATE TABLE product (productId INTEGER PRIMARY KEY, unitPrice REAL, {filler},
                                  category INTEGER REFERENCES category);
            CREATE TABLE unrelated (unrelatedId INTEGER PRIMARY KEY, {filler});
            INSERT INTO category VALUES (1, 'Dairy Products'), (2, 'Dairy'), (3, 'The');
            """
        )
        connection.commit()
    return path


def test_values_match_despite_case_and_the_longest_wins(market):
    found = find_values(market, "How many dairy-products are in the shop?")
    assert found == {("category", "label"): ("Dairy Products",)}
    assert find_values(market, "Is dairy sold? Are Dairy Products?") == found
    assert find_values(market, "What is the price?") == {}
    assert market.with_name(INDEX_NAME).exists()


def test_matched_values_replace_examples_in_the_schema(market):
    text = format_schema(load_schema(market), {("category", "label"): ("Dairy",)})
    assert "label TEXT -- matches 'Dairy'" in text
    assert "e.g." not in text


def test_small_schemas_are_kept_whole(market):
    tables = load_schema(market)
    assert select_schema(tables, "anything", {}, 100_000) is tables


def test_selection_keeps_what_the_question_needs_and_its_join(market):
    question = "What is the unit price of dairy products?"
    kept = select_schema(load_schema(market), question, find_values(market, question), 400)
    columns = {(table.name, column.name) for table in kept for column in table.columns}
    assert columns >= {
        ("category", "categoryId"),
        ("category", "label"),
        ("product", "productId"),
        ("product", "unitPrice"),
        ("product", "category"),
    }
    text = format_schema(kept, find_values(market, question))
    assert "FOREIGN KEY (category) REFERENCES category (categoryId)" in text
    assert len(text) <= 400
    with closing(sqlite3.connect(":memory:")) as connection:
        connection.executescript(text)


def test_words_splits_names():
    assert words("unitPrice of order_ID2") == ["unit", "price", "of", "order", "id2"]

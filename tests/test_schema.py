import sqlite3
from contextlib import closing

from queryproof.schema import format_schema, load_schema, quote


def test_schema_text_is_complete_and_valid_sql(tmp_path):
    path = tmp_path / "shop.sqlite"
    with closing(sqlite3.connect(path)) as connection:
        connection.executescript(
            """
            CREATE TABLE item (id INTEGER PRIMARY KEY, `Unit Price` REAL, kind TEXT, note TEXT);
            CREATE TABLE "order" (day DATE, item INTEGER REFERENCES item, n INT,
                                  PRIMARY KEY (day, item));
            """
        )
        connection.execute("INSERT INTO item VALUES (1, 2.5, 'big\n); DROP TABLE item', '  ')")
        connection.commit()
    folder = tmp_path / "database_description"
    folder.mkdir()
    header = "original_column_name,column_name,column_description,data_format,value_description,\n"
    (folder / "Item.csv").write_bytes(
        b"\xef\xbb\xbf"
        + header.encode()
        + b"id ,ID,,integer,,\n"
        + b"Unit Price,,price per unit,real,in euro,\n"
        + b'kind,kind,"size\nclass",text,,extra note\n'
    )
    text = format_schema(load_schema(path))
    assert text == (
        "CREATE TABLE item (\n"
        "  id INTEGER PRIMARY KEY,\n"
        "  `Unit Price` REAL, -- price per unit; in euro\n"
        "  kind TEXT, -- size class; extra note; e.g. 'big ); DROP TABLE item'\n"
        "  note TEXT\n"
        ");\n\n"
        "CREATE TABLE `order` (\n"
        "  day DATE,\n"
        "  item INTEGER,\n"
        "  n INT,\n"
        "  PRIMARY KEY (day, item),\n"
        "  FOREIGN KEY (item) REFERENCES item (id)\n"
        ");"
    )
    with closing(sqlite3.connect(":memory:")) as connection:
        connection.executescript(text)


def test_quote_only_when_needed():
    assert [quote(n) for n in ("name", "order", "a b", "x`y", "1st")] == [
        "name", "`order`", "`a b`", "`x``y`", "`1st`",
    ]  # fmt: skip

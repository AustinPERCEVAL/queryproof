import sqlite3
from contextlib import closing

import pytest


@pytest.fixture
def database(tmp_path):
    path = tmp_path / "shop #1.sqlite"  # The space and # check URI escaping.
    with closing(sqlite3.connect(path)) as connection:
        connection.execute("CREATE TABLE item (id INTEGER PRIMARY KEY, name TEXT, price REAL)")
        connection.executemany(
            "INSERT INTO item (name, price) VALUES (?, ?)",
            [("lamp", 20.5), ("desk", 150.0), ("chair", None)],
        )
        connection.commit()
    return path

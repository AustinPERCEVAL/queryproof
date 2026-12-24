"""The SQL sandbox (Phase 1) relies on these SQLite features on every platform we run on."""

import importlib
import sqlite3
from contextlib import closing

import pytest


@pytest.fixture
def database(tmp_path):
    path = tmp_path / "shop.sqlite"
    with closing(sqlite3.connect(path)) as connection:
        connection.execute("CREATE TABLE item (name TEXT)")
        connection.execute("INSERT INTO item VALUES ('lamp')")
        connection.commit()
    return path


def test_package_is_installed():
    assert importlib.import_module("queryproof").__doc__


def test_read_only_connection_reads_but_cannot_write(database):
    with closing(sqlite3.connect(f"{database.as_uri()}?mode=ro", uri=True)) as connection:
        assert connection.execute("SELECT name FROM item").fetchall() == [("lamp",)]
        with pytest.raises(sqlite3.OperationalError, match="readonly"):
            connection.execute("DELETE FROM item")


def test_authorizer_can_deny_attach(database, tmp_path):
    def deny_attach(action, *_):
        return sqlite3.SQLITE_DENY if action == sqlite3.SQLITE_ATTACH else sqlite3.SQLITE_OK

    other = tmp_path / "other.sqlite"
    with closing(sqlite3.connect(database)) as connection:
        connection.set_authorizer(deny_attach)
        with pytest.raises(sqlite3.DatabaseError, match="not authorized"):
            connection.execute("ATTACH DATABASE ? AS other", (str(other),))
    assert not other.exists()

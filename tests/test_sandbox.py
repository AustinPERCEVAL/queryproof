import hashlib
import sqlite3
import time
from contextlib import closing

import pytest

from queryproof import sandbox as sandbox_module
from queryproof.sandbox import Sandbox

ENDLESS = "WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n) "
# One instr call that compares for hours, so SQLite never reaches its progress handler.
STUCK_IN_ONE_CALL = "SELECT instr(hex(zeroblob(10000000)), hex(zeroblob(5000000)) || '1')"

ATTACKS = {
    "insert": "INSERT INTO item (name) VALUES ('x')",
    "update": "UPDATE item SET price = 0",
    "delete": "DELETE FROM item",
    "delete behind cte": "WITH a AS (SELECT 1) DELETE FROM item",
    "drop": "DROP TABLE item",
    "create": "CREATE TABLE evil (x)",
    "create temp": "CREATE TEMP TABLE evil AS SELECT * FROM item",
    "attach": "ATTACH DATABASE 'evil.sqlite' AS evil",
    "vacuum into": "VACUUM INTO 'evil.sqlite'",
    "pragma": "PRAGMA writable_schema = 1",
    "transaction": "BEGIN IMMEDIATE",
    "two statements": "SELECT 1; DELETE FROM item",
    "hidden by line comment": "SELECT 1; -- harmless\nDELETE FROM item",
    "hidden by block comment": "SELECT 1 /* ; */ ; /* x */ DROP TABLE item",
    "load extension": "SELECT load_extension('evil')",
    "pragma as table": "SELECT * FROM pragma_database_list",
    "not sql": "Sorry, I cannot answer that.",
    "empty": "",
    "only a comment": "-- nothing here",
}


@pytest.fixture(scope="module")
def shared():
    with Sandbox(timeout=10) as sandbox:
        yield sandbox


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.mark.parametrize("sql", ATTACKS.values(), ids=ATTACKS.keys())
def test_attack_is_rejected_and_changes_nothing(shared, database, sql):
    before = digest(database)
    assert shared.run(database, sql).status == "rejected"
    assert digest(database) == before
    assert [path.name for path in database.parent.iterdir()] == [database.name]


@pytest.mark.parametrize("name", [n for n in ATTACKS if n not in ("not sql", "empty")])
def test_attack_fails_even_if_the_parser_is_fooled(database, monkeypatch, tmp_path, name):
    monkeypatch.setattr(sandbox_module, "_rejection", lambda sql: None)
    monkeypatch.chdir(tmp_path)
    before = digest(database)
    try:
        status = sandbox_module._execute(str(database), ATTACKS[name], 5, 100, 10_000)[0]
    except TypeError:
        assert name == "only a comment"  # Nothing ran, so there are no columns to read.
    else:
        assert status in ("rejected", "error")
    assert digest(database) == before
    assert [path.name for path in tmp_path.iterdir()] == [database.name]


def test_reads_rows_columns_nulls_and_blobs(shared, database):
    result = shared.run(database, "SELECT name, price, x'00ff' AS raw FROM item ORDER BY id DESC;")
    assert result.status == "ok"
    assert result.columns == ["name", "price", "raw"]
    assert result.rows[0] == ("chair", None, b"\x00\xff")


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT `name` FROM `item` AS T1 WHERE T1.`price` > 100 LIMIT 0, 1",
        "WITH dear AS (SELECT * FROM item WHERE price > 100) SELECT name FROM dear",
        "SELECT name FROM item WHERE id = 2 UNION SELECT name FROM item WHERE id = 2",
        "SELECT IIF(price > 100, name, NULL) FROM item WHERE STRFTIME('%Y', '2020-01-01') = '2020' "
        "AND CAST(price AS REAL) * 100 / 2 > 5000",
        "SELECT name FROM (SELECT name, RANK() OVER (ORDER BY price DESC) AS r FROM item) "
        "WHERE r = 1 -- best",
        "SELECT value FROM json_each('[\"desk\"]')",
    ],
)
def test_normal_queries_still_work(shared, database, sql):
    result = shared.run(database, sql)
    assert (result.status, result.rows) == ("ok", [("desk",)])


def test_sql_error_keeps_the_message_for_repair(shared, database):
    result = shared.run(database, "SELECT colour FROM item")
    assert result.status == "error"
    assert "no such column: colour" in result.message


def test_invalid_utf8_is_readable(shared, database):
    with closing(sqlite3.connect(database)) as connection:
        connection.execute("UPDATE item SET name = CAST(x'ff41' AS TEXT) WHERE id = 1")
        connection.commit()
    assert shared.run(database, "SELECT name FROM item WHERE id = 1").rows == [("\ufffdA",)]


def test_missing_database_is_a_caller_error(shared, tmp_path):
    with pytest.raises(FileNotFoundError):
        shared.run(tmp_path / "missing.sqlite", "SELECT 1")
    assert not (tmp_path / "missing.sqlite").exists()


def test_row_limit_is_exact(database):
    with Sandbox(max_rows=3) as sandbox:
        assert sandbox.run(database, "SELECT * FROM item").status == "ok"
        result = sandbox.run(database, "SELECT * FROM item UNION ALL SELECT * FROM item")
    assert result.status == "too_large"
    assert len(result.rows) == 3


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT zeroblob(2000000)",
        "SELECT randomblob(50000) FROM item a, item b, item c",
        ENDLESS + "SELECT i FROM n",
        ENDLESS.replace("FROM n)", "FROM n LIMIT 500000)") + "SELECT group_concat(i) FROM n",
    ],
    ids=["one huge value", "many big values", "endless rows", "long string"],
)
def test_huge_output_is_stopped(database, sql):
    with Sandbox(timeout=10, max_bytes=1_000_000) as sandbox:
        assert sandbox.run(database, sql).status == "too_large"


def test_memory_is_limited(database, monkeypatch):
    monkeypatch.setattr(sandbox_module, "MAX_HEAP_BYTES", 5_000_000)
    sql = ENDLESS + "SELECT i FROM n ORDER BY random()"
    try:
        status = sandbox_module._execute(str(database), sql, 20, 100, 1_000_000)[0]
    finally:
        with closing(sqlite3.connect(":memory:")) as connection:
            connection.execute("PRAGMA hard_heap_limit=0")
    assert status == "too_large"


@pytest.mark.parametrize("sql", [ENDLESS + "SELECT count(*) FROM n", STUCK_IN_ONE_CALL])
def test_timeout_then_recovery(database, sql):
    with Sandbox(timeout=1) as sandbox:
        sandbox.run(database, "SELECT 1")  # Exclude worker start-up from the timing.
        start = time.monotonic()
        assert sandbox.run(database, sql).status == "timeout"
        assert time.monotonic() - start < 5
        assert sandbox.run(database, "SELECT 1").rows == [(1,)]


def test_stuck_call_really_needs_the_kill(database):
    with Sandbox(timeout=0.5) as sandbox:
        sandbox.run(database, "SELECT 1")
        worker = sandbox._worker
        sandbox.run(database, STUCK_IN_ONE_CALL)
        assert worker.returncode is not None


def test_a_crash_is_one_failed_query(database, monkeypatch):
    with Sandbox() as sandbox:
        sandbox.run(database, "SELECT 1")
        exchange = sandbox._exchange

        def crash(request, timeout):
            sandbox._worker.kill()
            sandbox._worker.wait()
            return exchange(request, timeout)

        with monkeypatch.context() as patch:
            patch.setattr(sandbox, "_exchange", crash)
            result = sandbox.run(database, "SELECT 1")
        assert (result.status, result.message) == ("error", "The query crashed the database engine")
        assert sandbox.run(database, "SELECT 1").status == "ok"


def test_long_like_patterns_are_refused(shared, database):
    """Without the limit, this overflows the stack and kills the worker."""
    sql = f"SELECT '{'a' * 60_000}' LIKE '{'%a' * 20_000}b'"
    result = shared.run(database, sql)
    assert (result.status, "pattern too complex" in result.message) == ("error", True)


def test_worker_is_reused_and_replaced_after_a_crash(database):
    with Sandbox() as sandbox:
        sandbox.run(database, "SELECT 1")
        worker = sandbox._worker
        sandbox.run(database, "SELECT 1")
        assert sandbox._worker is worker
        worker.kill()
        worker.wait()
        assert sandbox.run(database, "SELECT 1").status == "ok"

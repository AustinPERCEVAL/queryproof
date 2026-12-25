"""Run untrusted SQL against a SQLite file without letting it write, escape or run away.

Queries run in a separate worker process, so even one stuck inside a single SQLite call can be
killed. Inside the worker, parsing, a read-only connection and an authorizer each block writes
on their own.
"""

import logging
import pickle
import sqlite3
import subprocess
import sys
import threading
import time
from collections.abc import Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

import sqlglot
from sqlglot import exp

Status = Literal["ok", "rejected", "error", "timeout", "too_large"]

KILL_GRACE_SECONDS = 1.0
WORKER_START_SECONDS = 60.0
# BIRD allows 30 seconds, but some gold queries come close to that when the machine is busy.
BENCHMARK_TIMEOUT = 60.0
MAX_HEAP_BYTES = 512 * 1024 * 1024
MAX_PATTERN_BYTES = 1000  # SQLite recurses for each % in a LIKE pattern, which can crash it.

ALLOWED_ACTIONS = {
    sqlite3.SQLITE_SELECT,
    sqlite3.SQLITE_READ,
    sqlite3.SQLITE_RECURSIVE,
    sqlite3.SQLITE_FUNCTION,
}
# Python's SQLite has no file-access functions; these two can load native code.
DENIED_FUNCTIONS = {"load_extension", "fts3_tokenizer"}


@dataclass(frozen=True)
class Result:
    """`rows` is complete only when `status` is "ok"; "too_large" keeps the first rows."""

    status: Status
    columns: list[str] = field(default_factory=list)
    rows: list[tuple] = field(default_factory=list)
    message: str = ""


class WorkerCrashedError(RuntimeError):
    pass


class Sandbox:
    """Owns one reusable worker process. Use one Sandbox per thread."""

    def __init__(self, timeout: float = 30.0, max_rows: int = 100_000, max_bytes: int = 50_000_000):
        self.timeout = timeout
        self.max_rows = max_rows
        self.max_bytes = max_bytes
        self._worker: subprocess.Popen | None = None

    def __enter__(self) -> "Sandbox":
        return self

    def __exit__(self, *_) -> None:
        self.close()

    def close(self) -> None:
        if self._worker is None:
            return
        worker, self._worker = self._worker, None
        worker.kill()
        worker.wait()
        worker.stdout.close()
        try:
            worker.stdin.close()
        except OSError:
            pass  # Unsent bytes for a worker that is already dead.

    def run(self, database: Path, sql: str) -> Result:
        database = Path(database).resolve()
        if not database.is_file():
            raise FileNotFoundError(database)
        try:
            if self._worker is None or self._worker.poll() is not None:
                self._start_worker()
            request = (str(database), sql, self.timeout, self.max_rows, self.max_bytes)
            try:
                reply = self._exchange(request, self.timeout + KILL_GRACE_SECONDS)
            except WorkerCrashedError:
                self.close()
                return Result("error", message="The query crashed the database engine")
        except BaseException:
            self.close()  # A half-finished exchange would corrupt the next one.
            raise
        if reply is None:
            self.close()
            return Result("timeout", message=f"Query exceeded {self.timeout:g} seconds")
        return Result(*reply)

    def _start_worker(self) -> None:
        self.close()
        self._worker = subprocess.Popen(  # noqa: S603
            [sys.executable, "-P", "-m", "queryproof.sandbox"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
        )
        if self._exchange(None, WORKER_START_SECONDS) is None:
            raise RuntimeError("Sandbox worker did not start in time")

    def _exchange(self, request, timeout: float):
        """Send one request and return the reply, or None if the worker had to be killed."""
        worker = self._worker
        timed_out = threading.Event()

        def kill():
            timed_out.set()
            worker.kill()

        timer = threading.Timer(timeout, kill)
        timer.start()
        try:
            pickle.dump(request, worker.stdin)
            worker.stdin.flush()
            reply = pickle.load(worker.stdout)  # noqa: S301 - written by our own worker
        except (EOFError, OSError, pickle.UnpicklingError):
            if timed_out.is_set():
                return None
            raise WorkerCrashedError("Sandbox worker crashed") from None
        finally:
            timer.cancel()
        return reply


def run_many(queries: Iterable[tuple[Path, str]], workers: int = 4, **limits) -> Iterator[Result]:
    """Run (database, sql) pairs in parallel and yield results in order."""
    local, sandboxes = threading.local(), []

    def run(query):
        if not hasattr(local, "sandbox"):
            local.sandbox = Sandbox(**limits)
            sandboxes.append(local.sandbox)
        return local.sandbox.run(*query)

    pool = ThreadPoolExecutor(workers)
    try:
        yield from pool.map(run, queries)
    finally:
        pool.shutdown(cancel_futures=True)
        for sandbox in sandboxes:
            sandbox.close()


def _rejection(sql: str) -> str | None:
    """Return why this is not a single SELECT, or None if it is one."""
    try:
        statements = [
            statement
            for statement in sqlglot.parse(sql, dialect="sqlite")
            if statement is not None and not isinstance(statement, exp.Semicolon)
        ]
    except (sqlglot.errors.SqlglotError, RecursionError) as error:
        return f"Could not parse SQL: {error}"
    if len(statements) != 1:
        return f"Expected one statement, found {len(statements)}"
    if not isinstance(statements[0], (exp.Select, exp.SetOperation)):
        return "Only SELECT queries are allowed"
    return None


def _execute(database: str, sql: str, timeout: float, max_rows: int, max_bytes: int) -> tuple:
    deadline = time.monotonic() + timeout
    if reason := _rejection(sql):
        return "rejected", [], [], reason

    denied = []

    def authorize(action, first, second, *_):
        if action in ALLOWED_ACTIONS and not (
            action == sqlite3.SQLITE_FUNCTION and second.lower() in DENIED_FUNCTIONS
        ):
            return sqlite3.SQLITE_OK
        denied.append(second or first or "statement")
        return sqlite3.SQLITE_DENY

    columns, rows, size = [], [], 0
    with closing(sqlite3.connect(f"{Path(database).as_uri()}?mode=ro", uri=True)) as connection:
        connection.text_factory = lambda value: value.decode("utf-8", errors="replace")
        connection.execute("PRAGMA query_only=ON")
        connection.execute("PRAGMA temp_store=MEMORY")  # Keep sorts under the heap limit.
        connection.execute(f"PRAGMA hard_heap_limit={MAX_HEAP_BYTES}")
        connection.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, max_bytes)
        connection.setlimit(sqlite3.SQLITE_LIMIT_LIKE_PATTERN_LENGTH, MAX_PATTERN_BYTES)
        connection.set_authorizer(authorize)
        connection.set_progress_handler(lambda: time.monotonic() > deadline, 10_000)
        try:
            cursor = connection.execute(sql)
            columns = [column[0] for column in cursor.description]
            for row in cursor:
                size += sum(len(v) if isinstance(v, (str, bytes)) else 8 for v in row)
                if len(rows) == max_rows or size > max_bytes:
                    return "too_large", columns, rows, "Result exceeds the size limit"
                rows.append(row)
        except MemoryError:
            return "too_large", columns, [], "Query exceeds the memory limit"
        except (sqlite3.Error, UnicodeError) as error:
            if denied:
                return "rejected", [], [], f"Not allowed: {denied[0]}"
            code = getattr(error, "sqlite_errorcode", None)
            if code == sqlite3.SQLITE_INTERRUPT:
                return "timeout", [], [], f"Query exceeded {timeout:g} seconds"
            if code == sqlite3.SQLITE_TOOBIG:
                return "too_large", columns, [], "A value exceeds the size limit"
            return "error", [], [], str(error)
    return "ok", columns, rows, ""


def _serve() -> None:
    logging.getLogger("sqlglot").setLevel(logging.CRITICAL)
    requests, replies = sys.stdin.buffer, sys.stdout.buffer
    sys.stdout = sys.stderr  # A stray print must not corrupt the reply stream.
    while True:
        try:
            request = pickle.load(requests)  # noqa: S301 - written by our own parent
        except EOFError:
            return
        pickle.dump("ready" if request is None else _execute(*request), replies)
        replies.flush()


if __name__ == "__main__":
    _serve()

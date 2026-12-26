"""Serve the web page and the API it uses.

    uv run python -m queryproof.api --databases F:/queryproof-data/train_databases \\
        --base-url http://127.0.0.1:8080/v1 --model sft-plan-q5_k_m \\
        --traces F:/queryproof-data/traces.sqlite
"""

import argparse
import json
import logging
import re
import sqlite3
import threading
import time
import urllib.error
import urllib.request
import uuid
from collections import Counter, defaultdict, deque
from collections.abc import Callable
from contextlib import asynccontextmanager, closing
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from typing import Annotated

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, StringConstraints
from starlette.middleware.body_limit import RequestBodyLimitMiddleware

from queryproof import agent
from queryproof.charts import choose_chart
from queryproof.linking import build_value_index
from queryproof.llm import PromptTooLongError, complete
from queryproof.report import load_report
from queryproof.sandbox import Result, Sandbox
from queryproof.schema import load_schema

ROOT = Path(__file__).resolve().parents[2]
ROWS_SHOWN = 200
ALTERNATIVES_SHOWN = 3
ALTERNATIVE_ROWS = 5
MAX_CELL_CHARS = 500
MAX_WAITING = 4  # Questions in progress or in line. More get a "busy" reply.
QUESTIONS_PER_MINUTE = 10  # For each client address.
TRACES_KEPT = 1000
HEADERS = {
    "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; object-src 'none'; "
    "base-uri 'none'; form-action 'self'; frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}
TERMINAL_CODES = re.compile(r"\x1b\[[0-9;]*m")  # sqlglot underlines the bad part of a query.

log = logging.getLogger("queryproof")


class Ask(BaseModel):
    model_config = ConfigDict(extra="forbid")

    database: Annotated[str, StringConstraints(max_length=100)]
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=500)]
    hint: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] = ""


def load_catalog(file: Path, root: Path) -> dict[str, dict]:
    """Read the databases on offer. Each lives in `<root>/<id>/<id>.sqlite`."""
    catalog = json.loads(file.read_text(encoding="utf-8"))
    for name, entry in catalog.items():
        entry["path"] = root / name / f"{name}.sqlite"
        if not entry["path"].is_file():
            raise FileNotFoundError(entry["path"])
    return catalog


def model_is_ready(base_url: str) -> bool:
    """Check quickly, so a stopped model gives an error at once and not after the retries."""
    try:
        urllib.request.urlopen(f"{base_url.rstrip('/')}/models", timeout=2).close()  # noqa: S310
    except urllib.error.HTTPError as error:
        return error.code < 500  # For example, a server that wants a key for this page.
    except OSError:
        return False
    return True


def create_app(
    catalog: dict[str, dict],
    model: agent.Model,
    is_ready: Callable[[], bool],
    traces: Path,
    results: Path = ROOT / "results",
) -> FastAPI:
    report = load_report(results)
    sandbox = Sandbox()
    # shortcut: one question at a time, add workers when the model server has spare slots.
    running, waiting = threading.Lock(), threading.BoundedSemaphore(MAX_WAITING)
    counting, recent = threading.Lock(), defaultdict(deque)
    outcomes, seconds_spent = Counter(), Counter()

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        with closing(sqlite3.connect(traces)) as connection, connection:
            connection.execute(
                "CREATE TABLE IF NOT EXISTS trace (number INTEGER PRIMARY KEY, id TEXT, time TEXT,"
                " database TEXT, question TEXT, hint TEXT, status TEXT, confidence REAL,"
                " seconds REAL, details TEXT)"
            )
        for entry in catalog.values():  # Slow the first time, so not during a question.
            load_schema(entry["path"])
            build_value_index(entry["path"])
        with sandbox:
            sandbox.run(next(iter(catalog.values()))["path"], "SELECT 1")
            yield

    app = FastAPI(title="QueryProof", lifespan=lifespan, docs_url=None, redoc_url=None)
    # Not FastAPI's own setting: uv.lock has an older FastAPI for Linux, which ignores it silently.
    app.add_middleware(RequestBodyLimitMiddleware, max_body_size=10_000)

    @app.middleware("http")
    async def add_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers.update(HEADERS)
        return response

    @app.exception_handler(RequestValidationError)
    async def explain_validation(_: Request, error: RequestValidationError):
        first = error.errors()[0]
        field = first["loc"][-1] if len(first["loc"]) > 1 else "request"
        return JSONResponse({"detail": f"{field}: {first['msg']}"}, 422)

    def find_database(name: str) -> dict:
        if name not in catalog:
            raise HTTPException(404, "There is no database with that name.")
        return catalog[name]

    def refuse(status: int, outcome: str, message: str, retry: int):
        with counting:
            outcomes[outcome] += 1
        raise HTTPException(status, message, {"Retry-After": str(retry)})

    def check_rate(client: str) -> None:
        now = time.monotonic()
        with counting:
            for address in [a for a, times in recent.items() if times[-1] < now - 60]:
                del recent[address]
            times = recent[client]
            while times and times[0] < now - 60:
                times.popleft()
            allowed = len(times) < QUESTIONS_PER_MINUTE
            if allowed:
                times.append(now)
        if not allowed:
            wait = int(times[0] + 60 - now) + 1
            refuse(429, "rate_limited", f"Too many questions. Try again in {wait} seconds.", wait)

    @app.get("/healthz")
    def health() -> dict:
        return {"status": "ok", "model_ready": is_ready()}

    @app.get("/metrics", response_class=PlainTextResponse)
    def metrics() -> str:
        with counting:
            lines = ["# TYPE queryproof_questions_total counter"]
            lines += [
                f'queryproof_questions_total{{outcome="{name}"}} {count}'
                for name, count in sorted(outcomes.items())
            ]
            lines += ["# TYPE queryproof_answer_seconds summary"]
            lines += [
                f"queryproof_answer_seconds_{name} {seconds_spent[name]:g}"
                for name in ("sum", "count")
            ]
        return "\n".join(lines) + "\n"

    @app.get("/api/databases")
    def databases() -> list[dict]:
        shown = ("title", "description", "examples")
        return [
            {"id": name} | {key: entry[key] for key in shown} for name, entry in catalog.items()
        ]

    @app.get("/api/databases/{name}/schema")
    def schema(name: str) -> list[dict]:
        return [
            {
                "name": table.name,
                "columns": [
                    {
                        "name": column.name,
                        "type": column.type,
                        "primary_key": column.primary_key,
                        "description": column.description,
                    }
                    for column in table.columns
                ],
                "links": [
                    {"column": column, "table": other, "target": target}
                    for column, other, target in table.foreign_keys
                ],
            }
            for table in load_schema(find_database(name)["path"])
        ]

    @app.get("/api/results")
    def evaluation() -> dict:
        return report

    @app.post("/api/ask")
    def ask(body: Ask, request: Request) -> dict:
        path = find_database(body.database)["path"]
        check_rate(request.client.host if request.client else "")
        if not waiting.acquire(blocking=False):
            refuse(503, "busy", "Other questions are in line. Try again in a moment.", 10)
        try:
            with running:
                if not is_ready():
                    refuse(503, "model_down", "The model is not running at the moment.", 30)
                start = time.perf_counter()
                try:
                    answer = agent.answer(path, body.question, body.hint, model, sandbox)
                except PromptTooLongError:
                    refuse(422, "too_long", "The question is too long for the model.", 0)
                except RuntimeError:  # The model server or a sandbox worker stopped halfway.
                    log.exception("Question failed")
                    refuse(503, "error", "Something stopped while answering. Try again.", 5)
                reply = describe(answer) | {"total_seconds": time.perf_counter() - start}
                with counting:
                    outcomes[reply["status"]] += 1
                    seconds_spent.update(sum=reply["total_seconds"], count=1)
                try:
                    save_trace(traces, body, reply)
                except sqlite3.Error:
                    log.exception("Trace not saved")
                return reply
        finally:
            waiting.release()

    app.mount("/", StaticFiles(directory=ROOT / "web", html=True))
    return app


def describe(answer: agent.Answer) -> dict:
    """Turn an answer into JSON. Group numbers in `attempts` count from 0, most votes first."""
    status = "failed" if not answer.groups else "declined" if answer.declined else "answered"
    group_of = {index: number for number, group in enumerate(answer.groups) for index in group}
    reply = {
        "id": uuid.uuid4().hex,
        "status": status,
        "confidence": answer.confidence,
        "votes": len(answer.groups[0]) if answer.groups else 0,
        "votes_needed": round(agent.THRESHOLD * answer.planned),
        "planned": answer.planned,
        "out_of_time": answer.out_of_time,
        "seconds": answer.seconds,
        "attempts": [
            {
                "plan": attempt.reply.partition("```")[0].strip()[:1000] if attempt.sql else "",
                "sql": attempt.sql,
                "status": attempt.result.status,
                "message": TERMINAL_CODES.sub("", attempt.result.message)[:500],
                "rows": len(attempt.result.rows),
                "group": group_of.get(index),
            }
            for index, (*_, attempt) in enumerate(answer.candidates)
        ],
    }
    if status == "answered":
        reply |= {"sql": answer.best.sql, "result": show(answer.best.result, ROWS_SHOWN)}
        reply["chart"] = choose_chart(answer.best.result.columns, answer.best.result.rows)
    if status == "declined":
        reply["alternatives"] = [
            {
                "votes": len(group),
                "sql": attempt.sql,
                "result": show(attempt.result, ALTERNATIVE_ROWS),
            }
            for group, attempt in zip(answer.groups, answer.interpretations, strict=True)
        ][:ALTERNATIVES_SHOWN]
    return reply


def show(result: Result, limit: int) -> dict:
    return {
        "columns": result.columns,
        "rows": [[show_value(value) for value in row] for row in result.rows[:limit]],
        "row_count": len(result.rows),
    }


def show_value(value):
    """Keep what JSON and JavaScript can hold exactly, and describe the rest as text."""
    if isinstance(value, bytes):
        return f"[{len(value)} bytes]"
    if isinstance(value, str) and len(value) > MAX_CELL_CHARS:
        return value[:MAX_CELL_CHARS] + "…"
    if isinstance(value, (int, float)) and abs(value) > 2**53:
        return str(value)  # Includes infinity. SQLite turns NaN into NULL.
    return value


def save_trace(file: Path, body: Ask, reply: dict) -> None:
    """Store how a question was answered, without its result rows. Old traces are deleted."""
    details = {
        key: reply[key] for key in ("votes", "planned", "out_of_time", "seconds", "attempts")
    }
    with closing(sqlite3.connect(file)) as connection, connection:
        connection.execute(
            "INSERT INTO trace (id, time, database, question, hint, status, confidence, seconds,"
            " details) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                reply["id"],
                datetime.now(UTC).isoformat(timespec="seconds"),
                body.database,
                body.question,
                body.hint,
                reply["status"],
                reply["confidence"],
                reply["total_seconds"],
                json.dumps(details, ensure_ascii=False),
            ),
        )
        connection.execute(
            "DELETE FROM trace WHERE number <= (SELECT max(number) FROM trace) - ?", (TRACES_KEPT,)
        )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--databases", type=Path, required=True, help="folder with the databases")
    parser.add_argument("--catalog", type=Path, default=ROOT / "configs" / "databases.json")
    parser.add_argument("--base-url", required=True, help="model server address ending in /v1")
    parser.add_argument("--model", required=True, help="model name on the server")
    parser.add_argument("--traces", type=Path, required=True, help="SQLite file for past questions")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    if not args.base_url.startswith(("http://", "https://")):
        parser.error("--base-url must start with http:// or https://")
    app = create_app(
        load_catalog(args.catalog, args.databases),
        partial(complete, args.base_url, args.model),
        partial(model_is_ready, args.base_url),
        args.traces,
    )
    # Forwarded addresses are ignored, because anyone could send them to dodge the rate limit.
    uvicorn.run(app, host=args.host, port=args.port, proxy_headers=False)


if __name__ == "__main__":
    main()

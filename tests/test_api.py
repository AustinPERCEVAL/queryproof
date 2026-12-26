import json
import re
import sqlite3
import threading
from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from queryproof import api
from queryproof.llm import Completion, PromptTooLongError

GOOD = "SELECT name, price FROM item WHERE price > 1"


class FakeModel:
    """Every question gets the queries in `sql`, or raises `error`."""

    sql = [GOOD] * 9
    error = None
    ready = True

    def __call__(self, messages, *, n, **_):
        if self.error:
            raise self.error
        chosen = self.sql[:1] if n == 1 else self.sql[1:]
        texts = [f"Plan: look at items.\n```sql\n{sql}\n```" for sql in chosen]
        return Completion(texts[0], "stop", 10, 5, 0.0, tuple(texts[1:]))


@pytest.fixture
def model():
    return FakeModel()


@pytest.fixture
def client(database, model, tmp_path):
    entry = {"title": "Shop", "description": "Items", "examples": [], "path": database}
    app = api.create_app({"shop": entry}, model, lambda: model.ready, tmp_path / "traces.sqlite")
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client


def ask(client, question="Which items cost money?", **more):
    return client.post("/api/ask", json={"database": "shop", "question": question} | more)


def traces(tmp_path):
    with closing(sqlite3.connect(tmp_path / "traces.sqlite")) as connection:
        connection.row_factory = sqlite3.Row
        return [dict(row) for row in connection.execute("SELECT * FROM trace ORDER BY number")]


def test_answered(client, tmp_path):
    reply = ask(client, hint="none").json()
    assert reply["status"] == "answered"
    assert (reply["votes"], reply["votes_needed"], reply["planned"]) == (9, 8, 9)
    assert reply["sql"] == GOOD
    assert reply["result"] == {
        "columns": ["name", "price"],
        "rows": [["lamp", 20.5], ["desk", 150.0]],
        "row_count": 2,
    }
    assert reply["chart"] == {"type": "bar", "label": 0, "value": 1}
    assert reply["attempts"][0]["plan"] == "Plan: look at items."

    (trace,) = traces(tmp_path)
    assert (trace["id"], trace["status"], trace["hint"]) == (reply["id"], "answered", "none")
    details = json.loads(trace["details"])
    assert len(details["attempts"]) == 9 and "result" not in details


def test_declined_shows_alternatives_and_no_answer(client, model):
    model.sql = [GOOD] * 5 + ["SELECT 1"] * 3 + ["SELECT nope FROM item"]
    reply = ask(client).json()
    assert reply["status"] == "declined"
    assert "sql" not in reply and "result" not in reply
    assert [option["votes"] for option in reply["alternatives"]] == [5, 3]
    assert [attempt["group"] for attempt in reply["attempts"]] == [0] * 5 + [1] * 3 + [None]
    assert reply["attempts"][8]["message"] == "no such column: nope"


def test_failed(client, model):
    model.sql = ["SELECT nope FROM item"] * 5 + ["SELECT 'it's' FROM item"] * 4
    reply = ask(client).json()
    assert (reply["status"], reply["votes"], reply["confidence"]) == ("failed", 0, 0.0)
    assert {attempt["status"] for attempt in reply["attempts"]} == {"error", "rejected"}
    assert not any("\x1b" in attempt["message"] for attempt in reply["attempts"])


def test_empty_and_long_results(client, model):
    model.sql = ["SELECT name FROM item WHERE id = 99"] * 9
    assert ask(client).json()["result"] == {"columns": ["name"], "rows": [], "row_count": 0}
    count = "WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n LIMIT 1000)"
    model.sql = [f"{count} SELECT i FROM n"] * 9
    result = ask(client).json()["result"]
    assert (len(result["rows"]), result["row_count"]) == (api.ROWS_SHOWN, 1000)


def test_values_json_cannot_hold(client, model):
    model.sql = ["SELECT x'00ff', 9e999, 9007199254740993, NULL, printf('%.*c', 900, 'a')"] * 9
    ((binary, infinite, big, null, long),) = ask(client).json()["result"]["rows"]
    assert (binary, infinite, big, null) == ("[2 bytes]", "inf", "9007199254740993", None)
    assert len(long) == api.MAX_CELL_CHARS + 1


@pytest.mark.parametrize(
    ("body", "status"),
    [
        ({"database": "../shop", "question": "Which items?"}, 404),
        ({"database": "C:/shop #1.sqlite", "question": "Which items?"}, 404),
        ({"database": "shop", "question": "   "}, 422),
        ({"database": "shop", "question": "a" * 501}, 422),
        ({"database": "shop", "question": "Which items?", "hint": "a" * 1001}, 422),
        ({"database": "shop", "question": "Which items?", "path": "x"}, 422),
        ({"database": "shop"}, 422),
    ],
)
def test_bad_requests(client, body, status):
    response = client.post("/api/ask", json=body)
    assert response.status_code == status
    assert isinstance(response.json()["detail"], str)


def test_large_bodies_are_refused(client):
    assert ask(client, "a" * 20_000).status_code == 413


def test_only_json_is_accepted(client):
    """A form on another site can send plain text but not JSON."""
    body = json.dumps({"database": "shop", "question": "Which items?"})
    response = client.post("/api/ask", content=body, headers={"Content-Type": "text/plain"})
    assert response.status_code == 422


def test_model_problems(client, model):
    model.error = RuntimeError("secret address")
    response = ask(client)
    assert response.status_code == 503 and "secret" not in response.text
    model.error = PromptTooLongError("secret")
    response = ask(client)
    assert response.status_code == 422 and "secret" not in response.text
    model.error, model.ready = None, False
    assert ask(client).status_code == 503
    assert client.get("/healthz").json() == {"status": "ok", "model_ready": False}
    model.ready = True
    assert ask(client).json()["status"] == "answered"


def test_rate_limit(client, monkeypatch):
    monkeypatch.setattr(api, "QUESTIONS_PER_MINUTE", 2)
    assert [ask(client).status_code for _ in range(3)] == [200, 200, 429]
    assert int(ask(client).headers["Retry-After"]) > 0


def test_busy(database, model, tmp_path, monkeypatch):
    monkeypatch.setattr(api, "MAX_WAITING", 1)
    entry = {"title": "", "description": "", "examples": [], "path": database}
    started, finish = threading.Event(), threading.Event()

    def is_ready():
        started.set()
        return finish.wait(10)

    app = api.create_app({"shop": entry}, model, is_ready, tmp_path / "traces.sqlite")
    with TestClient(app) as client:
        first = []
        thread = threading.Thread(target=lambda: first.append(ask(client)))
        thread.start()
        assert started.wait(10)
        try:
            assert ask(client).status_code == 503
        finally:
            finish.set()
            thread.join()
        assert first[0].status_code == 200
        assert ask(client).status_code == 200


def test_old_traces_are_deleted(client, tmp_path, monkeypatch):
    monkeypatch.setattr(api, "TRACES_KEPT", 2)
    for number in range(4):
        ask(client, f"Question {number}")
    assert [trace["question"] for trace in traces(tmp_path)] == ["Question 2", "Question 3"]


def test_databases_do_not_reveal_paths(client):
    assert client.get("/api/databases").json() == [
        {"id": "shop", "title": "Shop", "description": "Items", "examples": []}
    ]
    (table,) = client.get("/api/databases/shop/schema").json()
    assert (table["name"], len(table["columns"])) == ("item", 3)
    assert client.get("/api/databases/nope/schema").status_code == 404


def test_metrics(client):
    ask(client)
    text = client.get("/metrics").text
    assert 'queryproof_questions_total{outcome="answered"} 1\n' in text
    assert "queryproof_answer_seconds_count 1\n" in text


def test_pages_and_headers(client):
    for page in ("/", "/evaluation.html", "/app.js", "/styles.css"):
        response = client.get(page)
        assert response.status_code == 200
        assert "default-src 'self'" in response.headers["Content-Security-Policy"]
    assert client.get("/..%2fpyproject.toml").status_code == 404


def test_report_matches_the_published_numbers(client):
    report = client.get("/api/results").json()
    assert [round(100 * s["official"]["accuracy"], 1) for s in report["validation"]["systems"]] == [
        37.6,
        66.1,
        64.2,
        65.7,
    ]
    chosen = report["validation"]["thresholds"][8]
    assert (round(chosen["coverage"], 2), round(chosen["accuracy"], 3)) == (0.41, 0.839)
    assert [test["questions"] for test in report["tests"]] == [1532, 500]
    assert [round(100 * test["base"]["official"]["accuracy"], 1) for test in report["tests"]] == [
        29.8,
        4.0,
    ]
    assert [round(100 * test["app"]["official"]["accuracy"], 1) for test in report["tests"]] == [
        51.4,
        4.4,
    ]


def test_pages_and_what_they_load(client):
    for page in ("", "how.html", "evaluation.html"):
        html = client.get(f"/{page}").text
        for file in re.findall(r'(?:src|href)="(\w+\.\w+)[#"]', html):
            assert client.get(f"/{file}").status_code == 200, file
    examples = client.get("/examples.json").json()
    assert [example["reply"]["status"] for example in examples] == ["answered", "declined"]


def test_every_listed_database_has_examples():
    catalog = json.loads((api.ROOT / "configs" / "databases.json").read_text(encoding="utf-8"))
    for entry in catalog.values():
        assert entry["title"] and entry["description"] and entry["examples"]
        for example in entry["examples"]:
            api.Ask(database="x", **example)

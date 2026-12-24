import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from evaluation.run_eval import evaluate
from queryproof import llm

REPLIES = {
    "right": "```sql\nSELECT name FROM item WHERE id = 2\n```",
    "duplicated": "```sql\nSELECT name FROM item WHERE id = 2 UNION ALL SELECT 'desk'\n```",
    "wrong": "```sql\nSELECT name FROM item\n```",
    "broken": "```sql\nSELECT nope FROM item\n```",
    "unsafe": "```sql\nDELETE FROM item\n```",
    "silent": "I cannot answer that.",
}


@pytest.fixture
def server():
    """A fake model that answers by looking for a key of REPLIES in the question."""

    class Handler(BaseHTTPRequestHandler):
        requests, failures = [], []

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            self.requests.append(body)
            prompt = body["messages"][-1]["content"]
            code, answer = 200, {}
            if self.failures:
                code, answer = self.failures.pop(0)
            elif "huge" in prompt:
                code, answer = 400, {"error": "exceeds the maximum context length"}
            else:
                text = next(reply for key, reply in REPLIES.items() if key in prompt)
                answer = {
                    "choices": [{"message": {"content": text}, "finish_reason": "stop"}],
                    "usage": {"prompt_tokens": 10, "completion_tokens": 5},
                }
            data = json.dumps(answer).encode()
            self.send_response(code)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *_):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as http:
        threading.Thread(target=http.serve_forever).start()
        http.url = f"http://127.0.0.1:{http.server_port}/v1"
        yield http
        http.shutdown()


@pytest.fixture
def data_dir(tmp_path, database):
    folder = tmp_path / "data" / "train_databases" / "shop"
    folder.mkdir(parents=True)
    database.rename(folder / "shop.sqlite")
    rows = [
        {
            "question_id": question,
            "db_id": "shop",
            "question": question,
            "evidence": "a hint",
            "SQL": "SELECT name FROM item WHERE id = 2",
        }
        for question in (*REPLIES, "huge")
    ]
    (tmp_path / "data" / "questions").mkdir()
    text = "".join(json.dumps(row) + "\n" for row in rows)
    (tmp_path / "data" / "questions" / "validation.jsonl").write_text(text)
    return tmp_path / "data"


def settings(server, **changes):
    defaults = {"model": "m", "revision": "r1", "max_tokens": 50, "temperature": 0.0, "seed": 0}
    return {"base_url": server.url} | defaults | changes


def test_scores_every_kind_of_reply(server, data_dir):
    metrics, predictions = evaluate(data_dir, "validation", settings(server))
    outcome = {p["question_id"]: (p["status"], p["official"], p["strict"]) for p in predictions}
    assert outcome == {
        "right": ("ok", True, True),
        "duplicated": ("ok", True, False),
        "wrong": ("ok", False, False),
        "broken": ("error", False, False),
        "unsafe": ("rejected", False, False),
        "silent": ("no_sql", False, False),
        "huge": ("prompt_too_long", False, False),
    }
    assert metrics["official"]["accuracy"] == pytest.approx(2 / 7)
    assert metrics["strict"]["accuracy"] == pytest.approx(1 / 7)
    assert metrics["valid_sql"] == pytest.approx(3 / 7)
    assert metrics["by_db_id"]["shop"]["questions"] == 7


def test_gold_never_reaches_the_model_and_hints_are_optional(server, data_dir):
    evaluate(data_dir, "validation", settings(server), evidence=False)
    sent = json.dumps(server.RequestHandlerClass.requests)
    assert "id = 2" not in sent
    assert "a hint" not in sent


def test_cache_is_reused_only_for_identical_settings(server, data_dir):
    requests = server.RequestHandlerClass.requests
    first = evaluate(data_dir, "validation", settings(server))
    assert len(requests) == 7
    assert evaluate(data_dir, "validation", settings(server)) == first
    assert len(requests) == 7
    evaluate(data_dir, "validation", settings(server, revision="r2"))
    assert len(requests) == 14
    evaluate(data_dir, "validation", settings(server), fresh=True)
    assert len(requests) == 21


def test_interrupted_run_keeps_finished_replies(server, data_dir):
    handler = server.RequestHandlerClass
    evaluate(data_dir, "validation", settings(server), limit=3, workers=1)
    handler.failures.append((401, {"error": "bad key"}))
    with pytest.raises(RuntimeError, match="returned 401"):
        evaluate(data_dir, "validation", settings(server), workers=1)
    handler.requests.clear()
    metrics, _ = evaluate(data_dir, "validation", settings(server), workers=1)
    assert metrics["questions"] == 7
    assert len(handler.requests) <= 4


def test_busy_server_is_retried(server, data_dir, monkeypatch):
    monkeypatch.setattr(llm, "RETRY_DELAYS", (0, 0))
    server.RequestHandlerClass.failures += [(503, {}), (429, {})]
    metrics, _ = evaluate(data_dir, "validation", settings(server), limit=1)
    assert metrics["official"]["accuracy"] == 1

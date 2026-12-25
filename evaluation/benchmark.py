"""Measure size, GPU memory and speed of GGUF files served on this machine.

    uv run python -m evaluation.benchmark --data-dir F:/queryproof-data \\
        --server F:/queryproof-data/llama.cpp/llama-server.exe --name laptop-speed \\
        F:/queryproof-data/models/sft-plan-q8_0.gguf F:/queryproof-data/models/sft-plan-q4_k_m.gguf

Runs the agent on validation questions, including those with the longest prompts, while
watching GPU memory. Accuracy is measured separately, by `evaluation.run_agent`.
Writes `results/<name>.json`.
"""

import argparse
import json
import statistics
import subprocess
import threading
import time
import urllib.request
from contextlib import contextmanager
from functools import partial
from pathlib import Path

from evaluation.run_eval import DATABASES, ROOT
from queryproof import agent
from queryproof.llm import complete
from queryproof.prompt import build_prompt
from queryproof.sandbox import Sandbox

PORT = 8080
URL = f"http://127.0.0.1:{PORT}"
SERVER_FLAGS = [
    *("--host", "127.0.0.1", "--port", str(PORT), "-ngl", "all"),
    *("-c", "49152", "-np", str(agent.SAMPLES + 1), "--kv-unified", "-cram", "2048"),
    *("--chat-template-kwargs", '{"enable_thinking":false}'),
]


def post(path: str, body: dict) -> dict:
    request = urllib.request.Request(  # noqa: S310 - fixed local address
        URL + path, json.dumps(body).encode(), {"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(request, timeout=300) as response:  # noqa: S310
        return json.load(response)


@contextmanager
def serve(server: Path, model: Path):
    command = [server, "-m", model, "--alias", model.stem, *SERVER_FLAGS]
    process = subprocess.Popen(  # noqa: S603
        command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )
    try:
        for _ in range(120):
            if process.poll() is not None:
                raise RuntimeError(f"The server stopped with code {process.returncode}")
            try:
                urllib.request.urlopen(f"{URL}/health", timeout=2).close()  # noqa: S310
                break
            except OSError:
                time.sleep(0.5)
        else:
            raise RuntimeError("The server did not start in time")
        yield
    finally:
        process.kill()
        process.wait()


def gpu_memory() -> int:
    """MiB in use on the GPU, by every program."""
    command = ["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"]
    return int(subprocess.run(command, capture_output=True, check=True).stdout.split()[0])  # noqa: S603


@contextmanager
def watch_memory(samples: list[int]):
    stop = threading.Event()

    def watch():
        while not stop.wait(0.2):
            samples.append(gpu_memory())

    thread = threading.Thread(target=watch)
    thread.start()
    try:
        yield
    finally:
        stop.set()
        thread.join()


def measure(server: Path, model: Path, questions: list[tuple[Path, dict]]) -> dict:
    before, memory, timings, seconds = gpu_memory(), [], [], []
    with serve(server, model), watch_memory(memory), Sandbox() as sandbox:
        for database, row in questions:
            messages = build_prompt(database, row["question"], row["evidence"])
            body = {"messages": messages, "max_tokens": agent.MAX_TOKENS, "temperature": 0}
            # `cache_prompt` is off so that every prompt is read in full.
            timings.append(post("/v1/chat/completions", body | {"cache_prompt": False})["timings"])
            ask = partial(complete, f"{URL}/v1", model.stem)
            start = time.perf_counter()
            agent.answer(database, row["question"], row["evidence"], ask, sandbox)
            seconds.append(time.perf_counter() - start)
    return {
        "file_mb": round(model.stat().st_size / 1e6),
        "gpu_mib_before": before,
        "gpu_mib_peak": max(memory),
        "gpu_mib_added": max(memory) - before,
        "prompt_tokens_per_second": round(
            sum(t["prompt_n"] for t in timings) / sum(t["prompt_ms"] for t in timings) * 1000
        ),
        "tokens_per_second": round(
            sum(t["predicted_n"] for t in timings) / sum(t["predicted_ms"] for t in timings) * 1000,
            1,
        ),
        "agent_seconds_median": round(statistics.median(seconds), 2),
        "agent_seconds_max": round(max(seconds), 2),
        "longest_prompt": max(t["prompt_n"] for t in timings),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("models", type=Path, nargs="+")
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument("--server", type=Path, required=True, help="llama-server program")
    parser.add_argument("--name", required=True, help="name of the file in results/")
    parser.add_argument("--questions", type=int, default=12)
    args = parser.parse_args()
    text = (args.data_dir / "questions" / "validation.jsonl").read_text(encoding="utf-8")
    rows = [json.loads(line) for line in text.splitlines()]
    root = args.data_dir / DATABASES["validation"]
    paired = [(root / row["db_id"] / f"{row['db_id']}.sqlite", row) for row in rows]
    # Evenly spaced questions, plus the two with the longest prompts.
    questions = paired[:: len(paired) // args.questions][: args.questions]
    questions += sorted(
        paired,
        key=lambda pair: len(str(build_prompt(pair[0], pair[1]["question"], pair[1]["evidence"]))),
    )[-2:]
    report = {"questions": len(questions), "server_flags": SERVER_FLAGS, "models": {}}
    for model in args.models:
        report["models"][model.stem] = measure(args.server, model, questions)
        print(model.stem, report["models"][model.stem], flush=True)
    output = ROOT / "results" / f"{args.name}.json"
    output.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8", newline="\n")
    print("saved", output)


if __name__ == "__main__":
    main()

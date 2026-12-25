"""Runs on Kaggle: test and time everything the GRPO runs need, on two T4 GPUs.

1. Merge the fine-tuned adapter and serve it with vLLM on GPU 1.
2. Check its validation accuracy, then sample 8 answers for some training questions.
3. Train 50 GRPO steps on GPU 0 with that server, then check validation again.
4. Time a few steps without a server, with two ways of generating on the training GPU.

Writes `report.json`, logs and all sampled replies. A failed part is reported, not fatal.
"""

import json
import os
import random
import re
import shutil
import statistics
import subprocess
import sys
import time
import traceback
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import yaml
from transformers import AutoTokenizer

from evaluation.run_eval import evaluate
from queryproof.llm import complete
from training.export import merge
from training.prepare_data import database_path, read_jsonl, sha256, write_jsonl
from training.rewards import score_replies
from training.sft import render

INPUT, WORK = Path("/kaggle/input"), Path("/kaggle/working")
SCRATCH = Path("/tmp")  # noqa: S108 - Kaggle's scratch disk, not saved as output
DATA, MODEL = SCRATCH / "data", SCRATCH / "sft-plan"
URL = "http://127.0.0.1:8000"
ADAPTER_SHA256 = "c12bc3b8a9df71d47b42f71f85e746a485fec2521b273ba712ac1cef195d29eb"
QUESTIONS, SAMPLES, STEPS, SHORT_STEPS = 300, 8, 50, 6

report = {}


def part(name: str, function, *args) -> object:
    """Run one part, record its result and time, and keep going if it fails."""
    start = time.monotonic()
    try:
        result = function(*args)
        report[name] = {"result": result}
    except Exception as error:
        traceback.print_exc()
        result = None
        report[name] = {"error": f"{type(error).__name__}: {error}"}
    report[name]["seconds"] = round(time.monotonic() - start)
    print(name, json.dumps(report[name]), flush=True)
    (WORK / "report.json").write_text(json.dumps(report, indent=2))
    return result


def prepare() -> None:
    adapter = next(INPUT.rglob("sft-plan/final/adapter_config.json")).parent
    if sha256(adapter / "adapter_model.safetensors") != ADAPTER_SHA256:
        raise ValueError("Not the adapter that was evaluated in Phase 4")
    merge(adapter, MODEL)
    # A local copy, because the input folder is slow and read-only.
    source = next(INPUT.rglob("train_databases")).parent
    for folder in ("questions", "train_databases"):
        shutil.copytree(source / folder, DATA / folder)
    # Leave out long prompts here too, because the server refuses them.
    tokenizer = AutoTokenizer.from_pretrained(MODEL)
    limit = yaml.safe_load(Path("configs/grpo.yaml").read_text())["max_prompt_tokens"]
    rows = [
        row
        for row in read_jsonl(next(INPUT.rglob("grpo.jsonl")))
        if len(tokenizer(render(tokenizer, row["messages"]))["input_ids"]) <= limit
    ]
    rows = random.Random(0).sample(rows, QUESTIONS)  # noqa: S311
    write_jsonl(DATA / "questions" / "grpo.jsonl", rows)
    # Training falls back to these if sampling fails and cannot pick the useful ones.
    write_jsonl(WORK / "useful.jsonl", rows)


def start_server(*extra: str) -> subprocess.Popen:
    command = [
        ".venv/bin/vllm", "serve", MODEL, "--port", "8000", "--dtype", "half",
        "--max-model-len", "4096", "--max-num-seqs", "64", "--gpu-memory-utilization", "0.75",
        "--weight-transfer-config", '{"backend": "nccl"}',
        "--logprobs-mode", "processed_logprobs",
        "--default-chat-template-kwargs", '{"enable_thinking": false}', *extra,
    ]  # fmt: skip
    environment = os.environ | {"CUDA_VISIBLE_DEVICES": "1", "VLLM_SERVER_DEV_MODE": "1"}
    with (WORK / "vllm.log").open("a") as log:
        server = subprocess.Popen(  # noqa: S603
            command, env=environment, stdout=log, stderr=subprocess.STDOUT
        )
    deadline = time.monotonic() + 15 * 60
    while time.monotonic() < deadline and server.poll() is None:
        try:
            with urllib.request.urlopen(f"{URL}/health", timeout=5):  # noqa: S310
                return server
        except OSError:
            time.sleep(3)
    server.kill()
    server.wait()
    print((WORK / "vllm.log").read_text(errors="replace")[-6000:], flush=True)
    raise RuntimeError("vLLM did not start")


def validate(revision: str) -> dict:
    server = {
        "base_url": f"{URL}/v1",
        "model": str(MODEL),
        "revision": revision,
        "max_tokens": 1024,
        "temperature": 0.0,
        "seed": 0,
    }
    metrics, predictions = evaluate(DATA, "validation", server, workers=8)
    run = {"settings": server | {"split": "validation"}, "metrics": metrics}
    text = json.dumps(run | {"predictions": predictions}, indent=1, ensure_ascii=False)
    (WORK / f"val-{revision}.json").write_text(text, encoding="utf-8")
    return {key: metrics[key] for key in ("official", "strict", "valid_sql", "statuses")}


def sample() -> dict:
    """Sample answers as GRPO does, and keep the questions that are solved only sometimes."""
    rows = read_jsonl(DATA / "questions" / "grpo.jsonl")
    jobs = [(row, seed) for row in rows for seed in range(SAMPLES)]

    def ask(job):
        row, seed = job
        return complete(
            f"{URL}/v1", str(MODEL), row["messages"], max_tokens=384, temperature=1.0, seed=seed
        )

    start = time.monotonic()
    with ThreadPoolExecutor(64) as pool:
        replies = list(pool.map(ask, jobs))
    generated = time.monotonic()
    scores = score_replies(
        [reply.text for reply in replies],
        [database_path(DATA / "train_databases", row["db_id"]) for row, _ in jobs],
        [row["gold_sql"] for row, _ in jobs],
    )
    scored = time.monotonic()
    solved = Counter()
    lines = []
    for (row, _), reply, score in zip(jobs, replies, scores, strict=True):
        solved[row["question_id"]] += score.outcome == "correct"
        lines.append(
            {
                "question_id": row["question_id"],
                "outcome": score.outcome,
                "dense": score.dense,
                "reply": reply.text,
            }
        )
    write_jsonl(WORK / "sampled.jsonl", lines)
    useful = [row for row in rows if 0 < solved[row["question_id"]] < SAMPLES]
    write_jsonl(WORK / "useful.jsonl", useful)
    return {
        "replies": len(replies),
        "generate_seconds": round(generated - start),
        "score_seconds": round(scored - generated),
        "completion_tokens": sum(reply.completion_tokens for reply in replies),
        "prompt_tokens": sum(reply.prompt_tokens for reply in replies),
        "cut_off": sum(reply.finish_reason == "length" for reply in replies),
        "outcomes": Counter(score.outcome for score in scores),
        "questions_by_times_solved": {n: list(solved.values()).count(n) for n in range(9)},
    }


def train(name: str, gpu: int, reward: str, steps: int, vllm: bool, overrides: dict) -> dict:
    config = yaml.safe_load(Path("configs/grpo.yaml").read_text())
    config["trainer"] |= overrides
    path = WORK / f"{name}.yaml"
    path.write_text(yaml.safe_dump(config))
    command = [
        sys.executable, "-m", "training.grpo", "--config", path, "--model", MODEL,
        "--reward", reward, "--data", WORK / "useful.jsonl",
        "--databases", DATA / "train_databases", "--output", WORK / name, "--steps", str(steps),
        "--max-hours", "1.5", *(["--vllm-url", URL] if vllm else []),
    ]  # fmt: skip
    environment = os.environ | {
        "CUDA_VISIBLE_DEVICES": str(gpu),
        "USE_HUB_KERNELS": "YES",
        "PYTHONUNBUFFERED": "1",
    }
    log = WORK / f"{name}.log"
    with (
        log.open("w") as output,
        subprocess.Popen(  # noqa: S603
            command, env=environment, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True
        ) as process,
    ):
        for line in process.stdout:
            output.write(line)
            if "'loss'" in line or "Error" in line:
                print(name, line.strip()[:900], flush=True)
    result = {"exit": process.returncode} | read_log(log.read_text(errors="replace"))
    if process.returncode:
        raise RuntimeError(json.dumps(result))
    return result


def read_log(text: str) -> dict:
    def values(key: str) -> list[float]:
        return [float(v) for v in re.findall(rf"'{key}': '?([\d.e+-]+|nan)", text)]

    steps, memory = values("step_time"), re.search(r"peak GPU memory: ([\d.]+)", text)
    return {
        "steps": len(steps),
        "median_step_seconds": statistics.median(steps) if steps else None,
        "first_step_seconds": steps[0] if steps else None,
        "peak_gib": float(memory[1]) if memory else None,
        "correct": values("outcome/correct"),
        "same_reward_groups": values("frac_reward_zero_std"),
        "grad_norm": values("grad_norm"),
    }


def main() -> None:
    part("prepare", prepare)
    if "error" in report["prepare"]:
        raise SystemExit("Nothing to test without the model and data")
    server = None

    def serve(*extra):
        nonlocal server
        server = start_server(*extra)

    part("serve", serve)
    if server is None:
        part("serve_eager", serve, "--enforce-eager")
    if server is not None:
        part("validation_before", validate, "sft-plan-vllm")
        part("sample", sample)
        part("grpo_vllm", train, "grpo-vllm", 0, "simple", STEPS, True, {})
        # The server got its last weights before the final step, so this is one step behind.
        part("validation_after", validate, "grpo-pilot-vllm")
        server.terminate()
        server.wait()
    with ThreadPoolExecutor(2) as pool:
        for gpu, (name, options) in enumerate(
            {
                "grpo-generate": {},
                "grpo-batching": {"use_transformers_continuous_batching": True},
            }.items()
        ):
            pool.submit(part, name, train, name, gpu, "dense", SHORT_STEPS, False, options)


if __name__ == "__main__":
    main()

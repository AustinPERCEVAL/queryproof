"""Runs on Kaggle: time a few training steps of each candidate setup on the two T4 GPUs.

Writes `pilot.json` with samples per second, peak memory and losses for every setup.
"""

import json
import os
import re
import subprocess
import tarfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

INPUT, WORK = Path("/kaggle/input"), Path("/kaggle/working")
SCRATCH = Path("/tmp")  # noqa: S108 - Kaggle's scratch disk, not saved as output
REPOSITORY = SCRATCH / "queryproof"
QWEN = {"model": "Qwen/Qwen3.5-2B", "revision": "15852e8c16360a2fea060d615a32b45270f8a8fc"}
CODER = {
    "model": "Qwen/Qwen2.5-Coder-1.5B-Instruct",
    "revision": "2e1fd397ee46e1388853d2af2c993145b0f1098a",
}
# One list per GPU, run in order. Every setup sees the same 64 random examples.
SETUPS = [
    [
        ("qwen-plain-batch4", QWEN, 4, "NO"),
        ("qwen-plain-batch8", QWEN, 8, "NO"),
    ],
    [
        ("qwen-kernels-batch4", QWEN, 4, "YES"),
        ("coder-batch4", CODER, 4, "NO"),
        ("qwen-kernels-batch8", QWEN, 8, "YES"),
    ],
]
EXAMPLES = 64
SETUP_TIMEOUT = 40 * 60


def find(name: str) -> Path:
    return next(INPUT.rglob(name))


def measure(gpu: int, name: str, model: dict, batch: int, kernels: str) -> dict:
    config = json.loads((WORK / "sft-plan.json").read_text())
    config |= model
    config["trainer"] |= {
        "num_train_epochs": 1,
        "per_device_train_batch_size": batch,
        "gradient_accumulation_steps": 16 // batch,
        "logging_steps": 1,
        "warmup_steps": 1,
        "save_strategy": "no",
    }
    path = WORK / f"{name}.json"
    path.write_text(json.dumps(config))  # JSON is valid YAML.
    command = [
        ".venv/bin/python", "-m", "training.sft",
        "--config", path, "--data", WORK / "sample.jsonl", "--output", SCRATCH / "runs" / name,
    ]  # fmt: skip
    environment = os.environ | {"CUDA_VISIBLE_DEVICES": str(gpu), "USE_HUB_KERNELS": kernels}
    log = WORK / f"{name}.log"
    try:
        with log.open("w") as output:
            code = subprocess.run(  # noqa: S603
                command,
                cwd=REPOSITORY,
                env=environment,
                stdout=output,
                stderr=subprocess.STDOUT,
                timeout=SETUP_TIMEOUT,
            ).returncode
    except subprocess.TimeoutExpired:
        code = "timeout"
    result = {"setup": name, "exit": code} | read_log(log.read_text(errors="replace"))
    print(json.dumps(result), flush=True)
    return result


def read_log(text: str) -> dict:
    """Pull the timing, memory and losses out of a training log."""
    speed = re.search(r"'train_samples_per_second': '?([\d.]+)", text)
    memory = re.search(r"peak GPU memory: ([\d.]+)", text)
    return {
        "samples_per_second": float(speed[1]) if speed else None,
        "peak_gib": float(memory[1]) if memory else None,
        "losses": re.findall(r"'loss': '?([\d.e+-]+|nan)", text),
        "slow_fallback": "falling back to its reference PyTorch implementation" in text,
    }


def main() -> None:
    with tarfile.open(find("code.pkg")) as archive:
        print("code version:", archive.pax_headers.get("comment"), flush=True)
        archive.extractall(REPOSITORY, filter="data")
    subprocess.run(["pip", "install", "-q", "uv"], check=True)  # noqa: S607
    subprocess.run(  # noqa: S603
        ["uv", "sync", "--locked", "--group", "train", "--python", "3.12"],  # noqa: S607
        cwd=REPOSITORY,
        check=True,
    )
    convert = "import json, yaml; print(json.dumps(yaml.safe_load(open('configs/sft-plan.yaml'))))"
    config = subprocess.run(  # noqa: S603
        [".venv/bin/python", "-c", convert],
        cwd=REPOSITORY,
        capture_output=True,
        text=True,
        check=True,
    )
    (WORK / "sft-plan.json").write_text(config.stdout)
    lines = find("train.jsonl").read_text(encoding="utf-8").splitlines()
    step = len(lines) // EXAMPLES
    (WORK / "sample.jsonl").write_text("\n".join(lines[::step][:EXAMPLES]) + "\n", "utf-8")

    with ThreadPoolExecutor(len(SETUPS)) as pool:
        per_gpu = pool.map(
            lambda gpu: [measure(gpu, *setup) for setup in SETUPS[gpu]], range(len(SETUPS))
        )
        results = [result for gpu_results in per_gpu for result in gpu_results]
    (WORK / "pilot.json").write_text(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()

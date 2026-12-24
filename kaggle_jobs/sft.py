"""Runs on Kaggle: fine-tune with and without the plan, one version on each T4 GPU.

Leaves a log, the last checkpoints and, if training finished, the final adapter of each version.
"""

import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

INPUT, WORK = Path("/kaggle/input"), Path("/kaggle/working")
CONFIGS = ("sft-plan", "sft-sql")
MAX_HOURS = 10.9  # Kaggle ends a session after 12 hours and then loses its files.


def train(gpu: int, name: str) -> int:
    command = [
        sys.executable, "-m", "training.sft", "--config", f"configs/{name}.yaml",
        "--data", next(INPUT.rglob("train.jsonl")), "--output", WORK / name,
        "--max-hours", str(MAX_HOURS),
    ]  # fmt: skip
    environment = os.environ | {
        "CUDA_VISIBLE_DEVICES": str(gpu),
        "USE_HUB_KERNELS": "YES",
        "PYTHONUNBUFFERED": "1",
    }
    with (
        (WORK / f"{name}.log").open("w") as log,
        subprocess.Popen(  # noqa: S603
            command, env=environment, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True
        ) as process,
    ):
        for line in process.stdout:
            log.write(line)
            if any(word in line for word in ("'loss'", "Error", "examples", "GPU memory", "early")):
                print(name, line.strip(), flush=True)
    return process.returncode


def main() -> None:
    with ThreadPoolExecutor(len(CONFIGS)) as pool:
        codes = list(pool.map(train, range(len(CONFIGS)), CONFIGS))
    # A failure is reported here, not raised, so Kaggle keeps the other version's files.
    print("exit codes:", dict(zip(CONFIGS, codes, strict=True)), flush=True)


if __name__ == "__main__":
    main()

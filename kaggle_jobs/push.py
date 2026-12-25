"""Upload the code and training examples as private Kaggle datasets, then start a job.

    uv run python -m kaggle_jobs.push pilot --data-dir F:/queryproof-data --kaggle <path to kaggle>

Sign in first with `kaggle auth login`. Everything uploaded is private to that account.
"""

import argparse
import json
import re
import shutil
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).parent.parent
# For each job: datasets with their file in the data directory, and earlier jobs whose output it
# reads. The databases are uploaded once: `training.build_bundle` writes the file.
EXAMPLES = {"queryproof-examples": "sft/train.jsonl"}
JOBS = {
    "pilot": (EXAMPLES, []),
    "sft": (EXAMPLES, []),
    "grpo_pilot": (
        {
            "queryproof-grpo": "grpo/grpo.jsonl",
            "queryproof-databases": "bundle/queryproof-train.zip",
        },
        ["queryproof-sft"],
    ),
}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("job", choices=JOBS)
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument("--kaggle", default="kaggle", help="path to the Kaggle command")
    parser.add_argument("--new-data", action="store_true", help="upload changed examples again")
    args = parser.parse_args()

    def kaggle(*command, check=True) -> str:
        done = subprocess.run(  # noqa: S603
            [args.kaggle, *map(str, command)], capture_output=True, text=True, encoding="utf-8"
        )
        if check and done.returncode:
            raise SystemExit(
                f"kaggle {command[0]} {command[1]} failed:\n{done.stdout}{done.stderr}"
            )
        return done.stdout + done.stderr

    if subprocess.run(["git", "status", "--porcelain"], cwd=ROOT, capture_output=True).stdout:  # noqa: S607
        raise SystemExit("Commit first, so the job runs a known version of the code.")
    match = re.search(r"username: *(\S+)", kaggle("config", "view"))
    if not match or match[1] == "None":
        raise SystemExit("Not signed in. Run: kaggle auth login")
    user = match[1]
    staging = args.data_dir / "kaggle"

    def upload(slug: str, file: Path, replace: bool) -> None:
        """Create or update a private dataset holding one file, and wait until it is ready."""
        dataset = f"{user}/{slug}"

        def ready() -> bool:
            return bool(re.search(r"\bready\b", kaggle("datasets", "status", dataset, check=False)))

        exists = ready()
        if not exists or replace:
            folder = staging / slug
            shutil.rmtree(folder, ignore_errors=True)
            folder.mkdir(parents=True)
            shutil.copy(file, folder)
            metadata = {"title": slug, "id": dataset, "licenses": [{"name": "CC-BY-SA-4.0"}]}
            (folder / "dataset-metadata.json").write_text(json.dumps(metadata))
            if exists:
                kaggle("datasets", "version", "-p", folder, "-m", "update", "-t")
            else:
                kaggle("datasets", "create", "-p", folder, "-t")
            time.sleep(15)  # Until the update registers, the status still describes the old one.
        for _ in range(60):
            if ready():
                print("ready:", dataset, flush=True)
                return
            time.sleep(5)
        raise SystemExit(f"{dataset} is still not ready")

    staging.mkdir(exist_ok=True)
    code = staging / "code.pkg"  # Not named .tar.gz, because Kaggle would unpack it.
    subprocess.run(  # noqa: S603
        ["git", "archive", "--format=tar.gz", "-o", code, "HEAD"],  # noqa: S607
        cwd=ROOT,
        check=True,
    )
    datasets, earlier_jobs = JOBS[args.job]
    for slug, file in datasets.items():
        upload(slug, args.data_dir / file, args.new_data)
    upload("queryproof-code", code, replace=True)

    folder = staging / args.job
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir()
    start = (ROOT / "kaggle_jobs" / "start.py").read_text(encoding="utf-8")
    (folder / "start.py").write_text(start.replace('JOB = "pilot"', f'JOB = "{args.job}"'), "utf-8")
    slug = f"queryproof-{args.job.replace('_', '-')}"
    metadata = {
        "id": f"{user}/{slug}",
        "title": slug,
        "code_file": "start.py",
        "language": "python",
        "kernel_type": "script",
        "is_private": True,
        "enable_gpu": True,
        "enable_internet": True,
        "machine_shape": "NvidiaTeslaT4",
        "dataset_sources": [f"{user}/{name}" for name in (*datasets, "queryproof-code")],
        "kernel_sources": [f"{user}/{name}" for name in earlier_jobs],
    }
    (folder / "kernel-metadata.json").write_text(json.dumps(metadata, indent=2))
    print(kaggle("kernels", "push", "-p", folder))


if __name__ == "__main__":
    main()

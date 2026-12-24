"""Runs first on Kaggle: unpack this repository, install the locked packages and start a job."""

import subprocess
import tarfile
from pathlib import Path

JOB = "pilot"  # push.py puts the job's name here.
REPOSITORY = Path("/tmp/queryproof")  # noqa: S108 - scratch disk, not saved as output

with tarfile.open(next(Path("/kaggle/input").rglob("code.pkg"))) as archive:
    print("code version:", archive.pax_headers.get("comment"), flush=True)
    archive.extractall(REPOSITORY, filter="data")
subprocess.run(["pip", "install", "-q", "uv"], check=True)  # noqa: S607
subprocess.run(
    ["uv", "sync", "-q", "--locked", "--group", "train", "--python", "3.12"],  # noqa: S607
    cwd=REPOSITORY,
    check=True,
)
subprocess.run(  # noqa: S603
    [".venv/bin/python", "-m", f"kaggle_jobs.{JOB}"], cwd=REPOSITORY, check=True
)

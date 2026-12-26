"""Check that a model may be released and collect the files to publish. Uploads nothing.

    uv run python -m evaluation.release --model F:/queryproof-data/models/sft-plan-q5_k_m.gguf \\
        --databases F:/queryproof-data/train_databases --output F:/queryproof-data/release

A model may ship only if `results/` holds an evaluation of exactly this file on validation and on
both test sets, and its validation accuracy is at most 1 point below the previous release.
"""

import argparse
import hashlib
import json
import shutil
import zipfile
from pathlib import Path

from evaluation.report import SPLITS
from evaluation.run_eval import ROOT
from queryproof.linking import build_value_index

RESULTS = ROOT / "results"
MAX_LOSS = 0.01
NOTICE = """The databases in this folder come from BIRD (https://bird-bench.github.io), CC BY-SA 4.0
(https://creativecommons.org/licenses/by-sa/4.0/). The databases and descriptions are unchanged.
Added: value_index.db in each folder, an index of the short text values. Same licence.
"""


def sha256(file: Path) -> str:
    with file.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def check(digest: str, results: Path) -> dict:
    """Return the release record, or raise ValueError if the model may not ship."""
    runs = [
        json.loads(path.read_text(encoding="utf-8")) for path in results.glob("agent-val*.json")
    ]
    run = next((run for run in runs if run["settings"]["revision"] == digest), None)
    if run is None:
        raise ValueError("results/ has no validation run of the agent for this exact file")
    final = json.loads((results / "final.json").read_text(encoding="utf-8"))["splits"]
    for split in SPLITS:
        if digest not in {one["revision"] for one in final[split]["runs"].values()}:
            raise ValueError(f"results/final.json has no {split} run for this exact file")
    system = run["systems"]["samples={samples} repairs={repairs}".format(**run["final"])]
    accuracy = system["official"]["accuracy"]
    previous = results / "release.json"
    if previous.exists():
        before = json.loads(previous.read_text(encoding="utf-8"))["validation_accuracy"]
        if accuracy < before - MAX_LOSS:
            raise ValueError(f"validation accuracy fell from {before:.1%} to {accuracy:.1%}")
    return {
        "model": run["settings"]["model"],
        "sha256": digest,
        "validation_accuracy": accuracy,
    }


def pack_databases(databases: Path, target: Path) -> None:
    names = json.loads((ROOT / "configs" / "databases.json").read_text(encoding="utf-8"))
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("databases/NOTICE.txt", NOTICE)
        for name in names:
            folder = databases / name
            database = folder / f"{name}.sqlite"
            descriptions = sorted((folder / "database_description").glob("*.csv"))
            # The index goes along, because the app cannot write next to a read-only database.
            for path in (database, build_value_index(database), *descriptions):
                archive.write(path, Path("databases", name, path.relative_to(folder)))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--databases", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    record = check(sha256(args.model), RESULTS)
    args.output.mkdir(parents=True, exist_ok=True)
    model = args.output / f"{record['model']}.gguf"
    if not model.exists() or sha256(model) != record["sha256"]:
        shutil.copyfile(args.model, model)
    archive = args.output / "queryproof-demo-databases.zip"
    pack_databases(args.databases, archive)
    card = args.output / "README.md"
    shutil.copyfile(ROOT / "docs" / "model-card.md", card)
    sums = "".join(f"{sha256(path)}  {path.name}\n" for path in (model, archive))
    (args.output / "SHA256SUMS").write_text(sums, encoding="utf-8", newline="\n")
    text = json.dumps(record, indent=1) + "\n"
    (RESULTS / "release.json").write_text(text, encoding="utf-8", newline="\n")
    print(sums, record, sep="")


if __name__ == "__main__":
    main()

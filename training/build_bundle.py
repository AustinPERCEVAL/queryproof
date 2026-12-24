"""Zip the questions and all but the largest training databases for GPU sessions.

    uv run python -m training.build_bundle --data-dir F:/queryproof-data

Run after `training.prepare_data`. Records what was left out in `data/manifest.json`.
"""

import argparse
import json
import zipfile
from pathlib import Path

from queryproof.linking import build_value_index
from training.prepare_data import (
    MANIFEST,
    MAX_BUNDLED_DATABASE_BYTES,
    database_path,
    read_jsonl,
    sha256,
    write_jsonl,
)


def build_bundle(data_dir: Path, bundle: Path, max_bytes: int = MAX_BUNDLED_DATABASE_BYTES) -> dict:
    """Write the bundle and describe it. Never includes the dev or test set."""
    databases = data_dir / "train_databases"
    excluded, counts = set(), {}
    with zipfile.ZipFile(bundle, "w", zipfile.ZIP_DEFLATED, compresslevel=1) as archive:
        included = set()
        for split in ("train", "validation"):
            rows = read_jsonl(data_dir / "questions" / f"{split}.jsonl")
            for db_id in sorted({row["db_id"] for row in rows}):
                too_big = database_path(databases, db_id).stat().st_size > max_bytes
                (excluded if too_big else included).add(db_id)
            kept = [row for row in rows if row["db_id"] in included]
            counts[split] = {"kept": len(kept), "removed": len(rows) - len(kept)}
            questions = bundle.with_name(f"{split}.jsonl")
            write_jsonl(questions, kept)
            archive.write(questions, f"questions/{split}.jsonl")
            questions.unlink()
        for db_id in sorted(included):
            build_value_index(database_path(databases, db_id))
            for path in sorted((databases / db_id).rglob("*")):
                if path.is_file():
                    archive.write(path, f"train_databases/{path.relative_to(databases).as_posix()}")
        archive.write(data_dir / "downloads" / "column_meaning.json", "column_meaning.json")
    return {
        "bytes": bundle.stat().st_size,
        "sha256": sha256(bundle),
        "max_database_bytes": max_bytes,
        "excluded_databases": sorted(excluded),
        "questions": counts,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", type=Path, required=True)
    data_dir = parser.parse_args().data_dir
    folder = data_dir / "bundle"
    folder.mkdir(exist_ok=True)
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    manifest["kaggle_bundle"] = build_bundle(data_dir, folder / "queryproof-train.zip")
    MANIFEST.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(manifest["kaggle_bundle"], indent=2))


if __name__ == "__main__":
    main()

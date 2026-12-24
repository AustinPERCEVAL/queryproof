"""Verify, extract, filter and split the BIRD data.

    uv run python -m training.prepare_data --data-dir F:/queryproof-data

Expects `downloads/train.zip` and `downloads/dev.zip` in the data directory (see ARCHIVES).
Writes databases and question files there, and a committed summary to `data/manifest.json`.
"""

import argparse
import hashlib
import json
import random
import re
import shutil
import tarfile
import urllib.request
import zipfile
from collections import Counter
from pathlib import Path, PurePosixPath

from queryproof.sandbox import BENCHMARK_TIMEOUT, run_many
from queryproof.schema import format_schema, load_schema

ARCHIVES = {
    "train": "https://bird-bench.oss-cn-beijing.aliyuncs.com/train.zip",
    "dev": "https://bird-bench.oss-cn-beijing.aliyuncs.com/dev.zip",
}
HUB = "https://huggingface.co/datasets/birdsql"
QUESTIONS = {
    "train": (
        f"{HUB}/bird23-train-filtered/resolve/4068469807b255fcfc0816bdd520946fe460d256"
        "/data/train-00000-of-00001.jsonl",
        "2ee64aa593e1adc59be7d5b9ce2395372a8ee27fdd94a3fb4d2fe09f3cd34bc8",
    ),
    "column_meaning": (
        f"{HUB}/bird23-train-filtered/resolve/4068469807b255fcfc0816bdd520946fe460d256"
        "/train_column_meaning.json",
        None,
    ),
    "dev": (
        f"{HUB}/bird_sql_dev_20251106/resolve/3c11fb193e5439b338e23677fa0aae11e8b85db9"
        "/data/dev_20251106-00000-of-00001.json",
        "ffd8018378ddb1a8794753e0a31cfc81862ff7318a5184c22f3dc4ce03a03feb",
    ),
    "test": (
        f"{HUB}/bird_mini_dev/resolve/5b256b5a9c17478f06ed6912612e9a14d17065c8"
        "/data/mini_dev_sqlite.jsonl",
        "926af2a0d1b47e5d0d15a7aa8a34d4721007f4550a881555b6a89496b54a2606",
    ),
}
# The test questions (Mini-Dev 2026) use newer copies of these databases than dev.zip, while the
# dev questions still match dev.zip. The Mini-Dev card links images whose last layer holds one
# database: (layer digest, SHA-256 of the database).
UPDATED_IMAGE = "3036197201/bird-mini-dev-sqlite"
UPDATED_DATABASES = {
    "california_schools": (
        "8569ccfa46196208519bde00dc8b6e560678a03dc8eee9df99fcded4a3783c2b",
        "c0903eec662e63068fd1d14403d3d6c1d473287fc10c4356333ea58f878db983",
    ),
    "european_football_2": (
        "abd13f5508b88e42767d43aa1b48c3dd6fba5cabcea94b317253ed553c5ab1c6",
        "f72f5c9b990371417288a67b27a02e601ef904d45525c2c9f7931fb01001c536",
    ),
    "formula_1": (
        "66b2ceb89e1944cae67540af2037956596f34eaf1a206a76b03362035bc586ef",
        "79770caf966707e35516fa566e24b40ae515c74ec1ec4631235245645b87b24d",
    ),
    "thrombosis_prediction": (
        "908b4bb0961baf42e0508b62a70e4301d60ec51952ad7c25b04777bc29bb29a6",
        "87583183c3dc472fba04de702965560a9d7c0a548836613f242317e0eeb83f00",
    ),
    "toxicology": (
        "4e7958410b66a21959c5e5ec13abf303bc2693a769c30d94cff6064a28b59ca3",
        "4df4094208e0799d5e5f0e2b5bc5c415cf87b1208ebaf8f4c14c7af445b682c5",
    ),
}
MANIFEST = Path(__file__).parent.parent / "data" / "manifest.json"
SEED = 20261224
VALIDATION_SHARE = 0.10
NEAR_DUPLICATE_JACCARD = 0.8
MAX_BUNDLED_DATABASE_BYTES = 1_100_000_000


def sha256(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def write_jsonl(path: Path, rows: list[dict]) -> None:
    text = "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows)
    path.write_text(text, encoding="utf-8", newline="\n")


def fetch(url: str, target: Path, expected: str | None) -> None:
    if not target.exists():
        with urllib.request.urlopen(url, timeout=60) as response:  # noqa: S310 - fixed https URL
            target.write_bytes(response.read())
    if expected and sha256(target) != expected:
        raise ValueError(f"Checksum mismatch: {target}")


def database_entry(name: str) -> PurePosixPath | None:
    """Map an archive entry to `<db_id>/...`, or None if it is not a file we need."""
    path = PurePosixPath(name)
    if path.is_absolute() or ".." in path.parts or "\\" in name or ":" in name:
        raise ValueError(f"Unsafe path in archive: {name}")
    if "__MACOSX" in path.parts or path.name.startswith("._"):
        return None
    root = next((i for i, part in enumerate(path.parts) if part.endswith("_databases")), None)
    if root is None or path.suffix not in (".sqlite", ".csv"):
        return None
    return PurePosixPath(*path.parts[root + 1 :])


def extract_databases(archive: Path, target: Path) -> None:
    """Extract databases and their column descriptions, including from a nested zip."""
    with zipfile.ZipFile(archive) as outer:
        for info in outer.infolist():
            entry = database_entry(info.filename)
            if entry is not None:
                destination = target / entry
                destination.parent.mkdir(parents=True, exist_ok=True)
                with outer.open(info) as source, destination.open("wb") as output:
                    shutil.copyfileobj(source, output, 1 << 20)
            elif info.filename.endswith("_databases.zip") and "__MACOSX" not in info.filename:
                nested = target / "nested.zip"
                target.mkdir(parents=True, exist_ok=True)
                with outer.open(info) as source, nested.open("wb") as output:
                    shutil.copyfileobj(source, output, 1 << 20)
                extract_databases(nested, target)
                nested.unlink()


def update_test_databases(downloads: Path, databases: Path) -> None:
    """Replace the dev.zip databases that the 2026 Mini-Dev annotations no longer match."""
    for db_id, (layer, expected) in UPDATED_DATABASES.items():
        target = database_path(databases, db_id)
        if sha256(target) == expected:
            continue
        token_url = (
            "https://auth.docker.io/token?service=registry.docker.io"
            f"&scope=repository:{UPDATED_IMAGE}:pull"
        )
        with urllib.request.urlopen(token_url, timeout=60) as response:  # noqa: S310
            token = json.load(response)["token"]
        request = urllib.request.Request(  # noqa: S310
            f"https://registry-1.docker.io/v2/{UPDATED_IMAGE}/blobs/sha256:{layer}",
            headers={"Authorization": f"Bearer {token}"},
        )
        archive = downloads / f"{db_id}.tar.gz"
        with urllib.request.urlopen(request, timeout=60) as response, archive.open("wb") as file:  # noqa: S310
            shutil.copyfileobj(response, file)
        updated = target.with_suffix(".new")
        with tarfile.open(archive) as tar, updated.open("wb") as file:
            shutil.copyfileobj(tar.extractfile("opt/dii/seed.sqlite"), file)
        archive.unlink()
        if sha256(updated) != expected:
            raise ValueError(f"Checksum mismatch: {updated}")
        updated.replace(target)


def database_path(databases: Path, db_id: str) -> Path:
    return databases / db_id / f"{db_id}.sqlite"


def gold_problems(rows: list[dict], databases: Path, workers: int) -> list[str | None]:
    """For each row, why its gold query is unusable for training, or None."""
    queries = ((database_path(databases, row["db_id"]), row["SQL"]) for row in rows)
    return [
        ("empty result" if not result.rows else None)
        if result.status == "ok"
        else f"{result.status}: {result.message}"
        for result in run_many(queries, workers, timeout=BENCHMARK_TIMEOUT)
    ]


def split_by_database(
    rows: list[dict], schema_sizes: dict[str, int], share: float, seed: int
) -> tuple[list[dict], list[dict]]:
    """Hold out whole databases with small, medium and large schemas alike.

    Only databases in `schema_sizes` can be held out. Each third of them, by schema size, gives
    up about `share` of its questions. Databases holding more than a third of that amount are
    skipped, so every group supplies at least three and none dominates validation.
    """
    counts = Counter(row["db_id"] for row in rows)
    db_ids = sorted(counts.keys() & schema_sizes, key=lambda db_id: (schema_sizes[db_id], db_id))
    generator = random.Random(seed)  # noqa: S311 - reproducibility, not security
    held_out = set()
    for third in range(3):
        group = db_ids[third * len(db_ids) // 3 : (third + 1) * len(db_ids) // 3]
        generator.shuffle(group)
        target, size = share * sum(counts[db_id] for db_id in group), 0
        for db_id in group:
            if size < target and counts[db_id] <= target / 3:
                held_out.add(db_id)
                size += counts[db_id]
    train = [row for row in rows if row["db_id"] not in held_out]
    return train, [row for row in rows if row["db_id"] in held_out]


def near_duplicates(train: list[dict], test: list[dict]) -> list[tuple]:
    """Pairs of question IDs whose word sets overlap by at least the Jaccard threshold."""

    def words(row):
        return frozenset(re.findall(r"\w+", row["question"].lower()))

    test_words = [(row["question_id"], words(row)) for row in test]
    pairs = []
    for row in train:
        left = words(row)
        for test_id, right in test_words:
            if len(left & right) >= NEAR_DUPLICATE_JACCARD * len(left | right):
                pairs.append((row["question_id"], test_id))
    return pairs


def summary(rows: list[dict]) -> dict:
    return {"questions": len(rows), "databases": sorted({row["db_id"] for row in rows})}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=6)
    args = parser.parse_args()
    downloads, questions = args.data_dir / "downloads", args.data_dir / "questions"
    questions.mkdir(parents=True, exist_ok=True)

    sources = {}
    for name, (url, expected) in QUESTIONS.items():
        target = downloads / f"{name}{Path(url).suffix}"
        fetch(url, target, expected)
        sources[target.name] = {"url": url, "sha256": sha256(target)}
    for name, url in ARCHIVES.items():
        archive, databases = downloads / f"{name}.zip", args.data_dir / f"{name}_databases"
        sources[archive.name] = {
            "url": url,
            "bytes": archive.stat().st_size,
            "sha256": sha256(archive),
        }
        if not databases.exists():
            partial = databases.with_suffix(".partial")
            shutil.rmtree(partial, ignore_errors=True)
            extract_databases(archive, partial)
            partial.rename(databases)
    test_databases = args.data_dir / "test_databases"
    if not test_databases.exists():
        partial = test_databases.with_suffix(".partial")
        shutil.rmtree(partial, ignore_errors=True)
        shutil.copytree(args.data_dir / "dev_databases", partial)
        partial.rename(test_databases)
    update_test_databases(downloads, test_databases)

    test = read_jsonl(downloads / "test.jsonl")
    test_problems = gold_problems(test, test_databases, args.workers)
    all_dev = json.loads((downloads / "dev.json").read_text(encoding="utf-8"))
    dev_problems = gold_problems(all_dev, args.data_dir / "dev_databases", args.workers)
    dev = [row for row, problem in zip(all_dev, dev_problems, strict=True) if problem is None]
    raw = [
        {"question_id": f"train-{i}", **row}
        for i, row in enumerate(read_jsonl(downloads / "train.jsonl"))
    ]
    problems = gold_problems(raw, args.data_dir / "train_databases", args.workers)
    usable = [row for row, problem in zip(raw, problems, strict=True) if problem is None]
    # Databases too big for the GPU bundle stay in training, so validation is the same everywhere.
    paths = {
        row["db_id"]: database_path(args.data_dir / "train_databases", row["db_id"])
        for row in usable
    }
    schema_sizes = {
        db_id: len(format_schema(load_schema(path)))
        for db_id, path in paths.items()
        if path.stat().st_size <= MAX_BUNDLED_DATABASE_BYTES
    }
    train, validation = split_by_database(usable, schema_sizes, VALIDATION_SHARE, SEED)

    # Dev and test share their databases with each other, but never with training or validation.
    split_databases = [{row["db_id"] for row in rows} for rows in (train, validation, test + dev)]
    if sum(map(len, split_databases)) != len(set.union(*split_databases)):
        raise ValueError("A database appears in more than one split")

    splits = {"train": train, "validation": validation, "dev": dev, "test": test}
    for name, rows in splits.items():
        write_jsonl(questions / f"{name}.jsonl", rows)
    manifest = {
        "license": "CC BY-SA 4.0, BIRD (https://bird-bench.github.io)",
        "sources": sources,
        "seed": SEED,
        **{name: summary(rows) for name, rows in splits.items()},
        "dropped_from_training": {
            row["question_id"]: problem
            for row, problem in zip(raw, problems, strict=True)
            if problem is not None
        },
        "dropped_from_dev": {
            row["question_id"]: problem
            for row, problem in zip(all_dev, dev_problems, strict=True)
            if problem is not None
        },
        "unusable_test_gold": {
            row["question_id"]: problem
            for row, problem in zip(test, test_problems, strict=True)
            if problem is not None
        },
        "near_duplicates_of_dev": near_duplicates(train + validation, dev),
        "near_duplicates_of_test": near_duplicates(train + validation, test),
    }
    MANIFEST.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n")
    print({name: manifest[name]["questions"] for name in splits})
    print("dropped:", Counter(p.split(":")[0] for p in problems if p))
    print("dropped from dev:", manifest["dropped_from_dev"])
    print("unusable test gold:", manifest["unusable_test_gold"])
    for name in ("dev", "test"):
        print(f"near duplicates of {name}:", len(manifest[f"near_duplicates_of_{name}"]))


if __name__ == "__main__":
    main()

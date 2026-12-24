import json
import zipfile

from training.build_bundle import build_bundle


def test_bundle_drops_big_databases_and_never_contains_test_data(tmp_path):
    sizes = {"small": 10, "big": 1000, "held_out": 20}
    for db_id, size in sizes.items():
        folder = tmp_path / "train_databases" / db_id
        folder.mkdir(parents=True)
        (folder / f"{db_id}.sqlite").write_bytes(b"x" * size)
    (tmp_path / "questions").mkdir()
    for split, db_ids in {"train": ["small", "big"], "validation": ["held_out"]}.items():
        text = "".join(json.dumps({"db_id": db_id}) + "\n" for db_id in db_ids)
        (tmp_path / "questions" / f"{split}.jsonl").write_text(text)
    (tmp_path / "questions" / "test.jsonl").write_text('{"db_id": "secret"}\n')
    (tmp_path / "downloads").mkdir()
    (tmp_path / "downloads" / "column_meaning.json").write_text("{}")

    info = build_bundle(tmp_path, tmp_path / "bundle.zip", max_bytes=100)

    assert info["excluded_databases"] == ["big"]
    assert info["questions"]["train"] == {"kept": 1, "removed": 1}
    with zipfile.ZipFile(tmp_path / "bundle.zip") as archive:
        assert set(archive.namelist()) == {
            "questions/train.jsonl",
            "questions/validation.jsonl",
            "train_databases/small/small.sqlite",
            "train_databases/held_out/held_out.sqlite",
            "column_meaning.json",
        }
        assert json.loads(archive.read("questions/train.jsonl")) == {"db_id": "small"}

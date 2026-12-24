import io
import zipfile

import pytest

from queryproof.sandbox import run_many
from training import prepare_data


def make_zip(files):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return buffer.getvalue()


def test_extracts_databases_from_a_nested_archive(tmp_path):
    inner = make_zip(
        {
            "dev_databases/shop/shop.sqlite": b"db",
            "dev_databases/shop/database_description/item.csv": b"csv",
            "dev_databases/shop/.DS_Store": b"junk",
            "__MACOSX/dev_databases/shop/._shop.sqlite": b"junk",
        }
    )
    archive = tmp_path / "dev.zip"
    archive.write_bytes(make_zip({"dev/dev_databases.zip": inner, "dev/dev.json": b"[]"}))
    prepare_data.extract_databases(archive, tmp_path / "out")
    files = {p.relative_to(tmp_path / "out").as_posix() for p in tmp_path.glob("out/**/*.*")}
    assert files == {"shop/shop.sqlite", "shop/database_description/item.csv"}


@pytest.mark.parametrize(
    "name", ["x_databases/../../evil.sqlite", "/x_databases/evil.sqlite", "C:/evil.sqlite"]
)
def test_refuses_paths_that_leave_the_target(name):
    with pytest.raises(ValueError, match="Unsafe path"):
        prepare_data.database_entry(name)


def test_split_holds_out_whole_databases_and_is_repeatable():
    rows = [{"db_id": f"db{i % 20}", "question_id": i} for i in range(200)]
    train, validation = prepare_data.split_by_database(rows, 0.1, seed=1)
    assert len(validation) == 20
    assert not {r["db_id"] for r in train} & {r["db_id"] for r in validation}
    assert prepare_data.split_by_database(rows, 0.1, seed=1) == (train, validation)


def test_gold_problems_flags_failed_and_empty_queries(database):
    folder = database.parent / "shop"
    folder.mkdir()
    database.rename(folder / "shop.sqlite")
    rows = [
        {"db_id": "shop", "SQL": sql}
        for sql in ("SELECT 1", "SELECT nope", "SELECT 1 FROM item WHERE id = 99")
    ]
    problems = prepare_data.gold_problems(rows, database.parent, workers=2)
    assert problems == [None, "error: no such column: nope", "empty result"]


def test_near_duplicates_ignore_case_and_punctuation():
    train = [
        {"question_id": "a", "question": "How many lamps were sold in May?"},
        {"question_id": "b", "question": "Who is the tallest player?"},
    ]
    test = [{"question_id": 7, "question": "how many lamps were sold in may"}]
    assert prepare_data.near_duplicates(train, test) == [("a", 7)]


def test_run_many_keeps_order(database):
    queries = [(database, f"SELECT {i}") for i in range(20)]
    assert [r.rows[0][0] for r in run_many(queries, workers=3)] == list(range(20))

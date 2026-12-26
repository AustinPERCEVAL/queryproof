import json
import zipfile

import pytest

from evaluation import release


@pytest.fixture
def results(tmp_path):
    def write(accuracy, tested="abc"):
        run = {
            "settings": {"model": "m", "revision": "abc"},
            "final": {"samples": 8, "repairs": 0},
            "systems": {"samples=8 repairs=0": {"official": {"accuracy": accuracy}}},
        }
        (tmp_path / "agent-val-x.json").write_text(json.dumps(run))
        splits = {
            "dev": {"runs": {"x": {"revision": "abc"}}},
            "test": {"runs": {"x": {"revision": tested}}},
        }
        (tmp_path / "final.json").write_text(json.dumps({"splits": splits}))
        return tmp_path

    return write


def test_only_the_measured_file_may_ship(results):
    assert release.check("abc", results(0.6))["validation_accuracy"] == 0.6
    with pytest.raises(ValueError, match="no validation run"):
        release.check("other", results(0.6))
    with pytest.raises(ValueError, match="no test run"):
        release.check("abc", results(0.6, tested="other"))


def test_accuracy_may_not_fall_by_more_than_a_point(results):
    folder = results(0.655)
    (folder / "release.json").write_text('{"validation_accuracy": 0.66}')
    release.check("abc", folder)
    with pytest.raises(ValueError, match="fell"):
        release.check("abc", results(0.645))


def test_database_archive_has_what_the_app_reads(tmp_path, monkeypatch, database):
    (tmp_path / "configs").mkdir()
    (tmp_path / "configs" / "databases.json").write_text('{"shop": {}}')
    monkeypatch.setattr(release, "ROOT", tmp_path)
    descriptions = tmp_path / "shop" / "database_description"
    descriptions.mkdir(parents=True)
    (descriptions / "item.csv").write_text("original_column_name\nname\n")
    database.rename(tmp_path / "shop" / "shop.sqlite")
    release.pack_databases(tmp_path, tmp_path / "out.zip")
    assert sorted(zipfile.ZipFile(tmp_path / "out.zip").namelist()) == [
        "databases/NOTICE.txt",
        "databases/shop/database_description/item.csv",
        "databases/shop/shop.sqlite",
        "databases/shop/value_index.db",
    ]

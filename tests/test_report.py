import json

import pytest

from evaluation import report


def attempt(group, correct):
    return {"group": group, "official": correct, "strict": correct}


def line(question, groups, right):
    """A trace line. Candidate 0 fails when its group is None and is then repaired correctly."""
    candidates = [[attempt(g, g == right)] for g in groups]
    if groups[0] is None:
        candidates[0].append(attempt(right, True))
    return {
        "question_id": question,
        "db_id": "shop",
        "difficulty": None,
        "candidates": candidates,
        "seconds": {"greedy": 1.0, "sample": 2.0, "execute": 0.5, "repair_1": 4.0},
    }


@pytest.fixture
def predictions(tmp_path):
    (tmp_path / "questions").mkdir()
    (tmp_path / "agent").mkdir()
    lines = {
        "base-q8_0": [line(1, [1], 0), line(2, [0], 0)],
        "agent-q8_0": [line(1, [None, *[1] * 4, *[0] * 4], 0), line(2, [0] * 9, 0)],
        "agent-q5_k_m": [line(1, [1] * 5 + [0] * 4, 0), line(2, [0] * 8 + [1], 0)],
    }
    for split in report.SPLITS:
        (tmp_path / "questions" / f"{split}.jsonl").write_text(
            '{"question_id": 1}\n' * 1 + '{"question_id": 2}\n'
        )
        for name, content in lines.items():
            text = "\n".join(map(json.dumps, [{"split": split}, *content]))
            (tmp_path / "agent" / f"final-{split}-{name}.jsonl").write_text(text)
    return {"hardware": "x", "gpu_watts": 55, "splits": report.collect(tmp_path / "agent")}


def test_rows_come_from_the_right_part_of_the_traces(predictions):
    rows = report.build(predictions)["splits"]["dev"]["rows"]
    accuracy = {name: row["official"]["accuracy"] for name, row in rows.items()}
    assert accuracy == {
        "base": 0.5,
        "sft": 0.5,
        "repair": 1.0,
        "voting": 0.5,
        "voting+repair": 1.0,
        "app": 0.5,
    }
    assert rows["sft"]["seconds"]["mean"] == 1.5
    assert rows["voting"]["seconds"]["mean"] == 3.5
    assert rows["voting+repair"]["seconds"]["mean"] == 5.5  # Only one question needed a repair.
    assert rows["repair"]["official"]["change"]["fixed"] == 1
    assert rows["base"]["official"]["change"] is None
    # 1,000 answers of 1.5 s at 100 W are 0.0417 kWh.
    assert rows["sft"]["rupees_per_1000"] == 0.3


def test_declining_uses_the_frozen_threshold(predictions):
    app = report.build(predictions)["splits"]["test"]["rows"]["app"]
    declining = app["declining"]["official"]
    assert (declining["answered"], declining["accuracy"]) == (1, 1.0)  # 8 of 9 is enough.
    assert declining["accuracy_if_not_declined"] == 0.0


def test_incomplete_traces_are_refused(predictions, tmp_path):
    path = tmp_path / "agent" / "final-dev-base-q8_0.jsonl"
    path.write_text("\n".join(path.read_text().splitlines()[:-1]))
    with pytest.raises(ValueError, match="does not cover"):
        report.collect(tmp_path / "agent")


def test_tables_have_every_row(predictions):
    text = report.tables(report.build(json.loads(json.dumps(predictions))))
    for *_, label, _ in report.ROWS.values():
        assert text.count(f"| {label} |") == len(report.SPLITS)

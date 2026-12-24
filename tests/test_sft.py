from pathlib import Path

import pytest

pytest.importorskip("trl", reason="needs the train dependency group")
import yaml  # noqa: E402

from training.sft import IGNORED, encode, load_examples  # noqa: E402


class FakeTokenizer:
    """One token per character, with a chat template that ends in an assistant header."""

    eos_token_id = 0

    def apply_chat_template(self, messages, *, tokenize, add_generation_prompt, enable_thinking):
        assert not tokenize and add_generation_prompt and not enable_thinking
        return "".join(m["content"] for m in messages) + ">"

    def __call__(self, text, *, add_special_tokens):
        assert not add_special_tokens
        return {"input_ids": [ord(c) for c in text]}


def test_only_the_reply_and_its_end_are_learned():
    encoded = encode(FakeTokenizer(), [{"role": "user", "content": "ab"}], "cd")
    assert encoded["input_ids"] == [97, 98, 62, 99, 100, 0]
    assert encoded["labels"] == [IGNORED, IGNORED, IGNORED, 99, 100, 0]


def test_long_examples_are_dropped_not_cut(tmp_path):
    path = tmp_path / "train.jsonl"
    row = '{"messages": [{"role": "user", "content": "%s"}], "reply_sql": "x"}\n'
    path.write_text(row % "short" + row % ("long" * 10), encoding="utf-8")
    examples = load_examples(path, FakeTokenizer(), "sql", max_tokens=10, limit=None)
    assert len(examples) == 1
    assert examples[0]["labels"][-2:] == [ord("x"), 0]


def test_the_two_real_configs_differ_only_in_their_target():
    folder = Path(__file__).parent.parent / "configs"
    plan, sql = (yaml.safe_load((folder / f"sft-{t}.yaml").read_text()) for t in ("plan", "sql"))
    assert (plan.pop("target"), sql.pop("target")) == ("plan", "sql")
    assert plan == sql

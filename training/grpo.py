"""Improve the fine-tuned model with GRPO, rewarding SQL that returns the right answer.

    python -m training.grpo --config configs/grpo.yaml --model merged/sft-plan --reward simple \\
        --data grpo.jsonl --databases train_databases --output runs/grpo-simple --steps 50

`--vllm-url` samples from a vLLM server on another GPU; without it the training GPU does both.
Every sampled reply is saved in `samples.jsonl` for the manual check for reward hacking.
Rerun the same command to continue from the last checkpoint in the output folder.
"""

import argparse
import json
import os
from collections import Counter
from pathlib import Path

import torch
import yaml
from datasets import Dataset
from peft import LoraConfig
from transformers import AutoModelForCausalLM, AutoTokenizer
from transformers.integrations import MLflowCallback
from transformers.trainer_utils import get_last_checkpoint
from trl import GRPOConfig, GRPOTrainer

from training.prepare_data import database_path, read_jsonl
from training.rewards import score_replies
from training.sft import StopAtDeadline, render


def load_questions(path: Path, tokenizer, max_tokens: int) -> Dataset:
    rows = [
        {
            "prompt": render(tokenizer, row["messages"]),
            **{key: row[key] for key in ("question_id", "db_id", "gold_sql")},
        }
        for row in read_jsonl(path)
    ]
    kept = [row for row in rows if len(tokenizer(row["prompt"])["input_ids"]) <= max_tokens]
    print(f"{len(kept)} questions, {len(rows) - len(kept)} dropped for length", flush=True)
    return Dataset.from_list(kept)


def make_reward(kind: str, databases: Path, samples: Path):
    def reward(completions, question_id, db_id, gold_sql, trainer_state, log_metric, **_):
        paths = [database_path(databases, name) for name in db_id]
        scores = score_replies(completions, paths, gold_sql)
        outcomes = Counter(score.outcome for score in scores)
        for outcome in ("correct", "wrong", "empty", "error", "timeout", "gold_failed"):
            log_metric(f"outcome/{outcome}", outcomes[outcome] / len(scores))
        rewards = [getattr(score, kind) for score in scores]
        with samples.open("a", encoding="utf-8") as file:
            for question, reply, score, value in zip(
                question_id, completions, scores, rewards, strict=True
            ):
                row = {
                    "step": trainer_state.global_step,
                    "question_id": question,
                    "outcome": score.outcome,
                    "reward": value,
                    "reply": reply,
                }
                file.write(json.dumps(row, ensure_ascii=False) + "\n")
        return rewards

    reward.__name__ = kind
    return reward


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--model", required=True, help="folder with the merged SFT model")
    parser.add_argument("--reward", choices=["simple", "dense"], required=True)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--databases", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--steps", type=int, required=True)
    parser.add_argument("--vllm-url", help="address of a running `vllm serve`")
    parser.add_argument("--max-hours", type=float, default=float("inf"))
    args = parser.parse_args()
    config = yaml.safe_load(args.config.read_text(encoding="utf-8"))
    args.output.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("MLFLOW_TRACKING_URI", f"sqlite:///{args.output.as_posix()}/mlflow.db")
    os.environ.setdefault("MLFLOW_EXPERIMENT_NAME", "grpo")

    bf16 = torch.cuda.is_bf16_supported(including_emulation=False)  # False on Kaggle's T4.
    tokenizer = AutoTokenizer.from_pretrained(args.model, padding_side="left")
    # Not quantized: 2B parameters in 16-bit fit a T4, and the server then samples from
    # exactly the weights being trained.
    model = AutoModelForCausalLM.from_pretrained(
        args.model, dtype=torch.bfloat16 if bf16 else torch.float16, device_map={"": 0}
    )
    server = (
        {"use_vllm": True, "vllm_mode": "server", "vllm_server_base_url": args.vllm_url}
        if args.vllm_url
        else {}
    )
    trainer = GRPOTrainer(
        model=model,
        processing_class=tokenizer,
        reward_funcs=make_reward(args.reward, args.databases, args.output / "samples.jsonl"),
        train_dataset=load_questions(args.data, tokenizer, config["max_prompt_tokens"]),
        peft_config=LoraConfig(
            r=config["lora_rank"],
            lora_alpha=config["lora_alpha"],
            target_modules="all-linear",
            task_type="CAUSAL_LM",
        ),
        args=GRPOConfig(
            output_dir=str(args.output),
            run_name=args.output.name,
            max_steps=args.steps,
            bf16=bf16,
            fp16=not bf16,
            gradient_checkpointing=True,
            save_total_limit=3,
            report_to="none",  # TRL also sends timings under a name MLflow rejects.
            **server,
            **config["trainer"],
        ),
        callbacks=[MLflowCallback(), StopAtDeadline(args.max_hours)],
    )
    trainer.train(resume_from_checkpoint=get_last_checkpoint(str(args.output)))
    if trainer.state.global_step < trainer.state.max_steps:
        print(f"stopped early at step {trainer.state.global_step} of {trainer.state.max_steps}")
    else:
        trainer.save_model(str(args.output / "final"))
    print(f"peak GPU memory: {torch.cuda.max_memory_allocated() / 2**30:.2f} GiB")


if __name__ == "__main__":
    main()

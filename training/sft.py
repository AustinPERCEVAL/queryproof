"""Fine-tune a model on the SFT examples with QLoRA.

    python -m training.sft --config configs/sft-plan.yaml --data train.jsonl --output runs/plan

Rerun the same command to continue from the last checkpoint in the output folder.
"""

import argparse
import json
import os
import time
from pathlib import Path

import torch
import yaml
from datasets import Dataset
from peft import LoraConfig
from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig, TrainerCallback
from transformers.trainer_utils import get_last_checkpoint
from trl import SFTConfig, SFTTrainer

IGNORED = -100  # Label for tokens that do not count towards the loss.


def render(tokenizer, messages: list[dict[str, str]]) -> str:
    """Write the prompt exactly as the server does."""
    return tokenizer.apply_chat_template(
        messages, tokenize=False, add_generation_prompt=True, enable_thinking=False
    )


def encode(tokenizer, messages: list[dict[str, str]], reply: str) -> dict[str, list[int]]:
    """Tokenize the prompt and learn only the reply."""
    prompt = render(tokenizer, messages)
    prompt_ids = tokenizer(prompt, add_special_tokens=False)["input_ids"]
    reply_ids = tokenizer(reply, add_special_tokens=False)["input_ids"] + [tokenizer.eos_token_id]
    return {"input_ids": prompt_ids + reply_ids, "labels": [IGNORED] * len(prompt_ids) + reply_ids}


def load_examples(path: Path, tokenizer, target: str, max_tokens: int, limit: int | None):
    lines = path.read_text(encoding="utf-8").splitlines()[:limit]
    encoded = [
        encode(tokenizer, example["messages"], example[f"reply_{target}"])
        for example in map(json.loads, lines)
    ]
    # Cutting an example short would teach unfinished SQL, so long ones are left out.
    kept = [example for example in encoded if len(example["input_ids"]) <= max_tokens]
    print(f"{len(kept)} examples, {len(encoded) - len(kept)} dropped for length", flush=True)
    return Dataset.from_list(kept)


class StopAtDeadline(TrainerCallback):
    """Save a checkpoint and stop after a number of hours."""

    def __init__(self, hours: float):
        self.deadline = time.monotonic() + hours * 3600

    def on_step_end(self, args, state, control, **kwargs):
        if time.monotonic() >= self.deadline:
            control.should_save = control.should_training_stop = True


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--limit", type=int, help="use only the first N examples")
    parser.add_argument("--max-hours", type=float, default=float("inf"))
    args = parser.parse_args()
    config = yaml.safe_load(args.config.read_text(encoding="utf-8"))
    args.output.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("MLFLOW_TRACKING_URI", f"sqlite:///{args.output.as_posix()}/mlflow.db")
    os.environ.setdefault("MLFLOW_EXPERIMENT_NAME", "sft")

    bf16 = torch.cuda.is_bf16_supported(including_emulation=False)  # False on Kaggle's T4.
    dtype = torch.bfloat16 if bf16 else torch.float16
    tokenizer = AutoTokenizer.from_pretrained(config["model"], revision=config["revision"])
    model = AutoModelForCausalLM.from_pretrained(
        config["model"],
        revision=config["revision"],
        dtype=dtype,
        device_map={"": 0},
        quantization_config=BitsAndBytesConfig(
            load_in_4bit=True,
            bnb_4bit_quant_type="nf4",
            bnb_4bit_use_double_quant=True,
            bnb_4bit_compute_dtype=dtype,
        ),
    )
    trainer = SFTTrainer(
        model=model,
        processing_class=tokenizer,
        train_dataset=load_examples(
            args.data, tokenizer, config["target"], config["max_tokens"], args.limit
        ),
        peft_config=LoraConfig(
            r=config["lora_rank"],
            lora_alpha=config["lora_alpha"],
            lora_dropout=config["lora_dropout"],
            target_modules="all-linear",
            task_type="CAUSAL_LM",
            revision=config["revision"],  # export.py merges into this exact base.
        ),
        args=SFTConfig(
            output_dir=str(args.output),
            run_name=args.output.name,
            max_length=None,  # Long examples are already gone.
            bf16=bf16,
            fp16=not bf16,
            gradient_checkpointing=True,
            seed=config["seed"],
            save_total_limit=3,
            report_to="mlflow",
            **config["trainer"],
        ),
        callbacks=[StopAtDeadline(args.max_hours)],
    )
    trainer.train(resume_from_checkpoint=get_last_checkpoint(str(args.output)))
    if trainer.state.global_step < trainer.state.max_steps:
        print(f"stopped early at step {trainer.state.global_step} of {trainer.state.max_steps}")
    else:
        trainer.save_model(str(args.output / "final"))
    print(f"peak GPU memory: {torch.cuda.max_memory_allocated() / 2**30:.2f} GiB")


if __name__ == "__main__":
    main()

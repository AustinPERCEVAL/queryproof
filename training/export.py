"""Merge a trained adapter into its base model and convert the result for llama.cpp.

    python -m training.export --adapter runs/sft-plan/final --output merged/sft-plan \\
        --converter llama.cpp-src/convert_hf_to_gguf.py
"""

import argparse
import subprocess
import sys
from pathlib import Path

import torch
from peft import PeftConfig, PeftModel
from transformers import AutoModelForCausalLM, AutoTokenizer


def merge(adapter: Path, output: Path) -> None:
    """Merge in 16-bit, not in the 4-bit form used for training, to keep full precision."""
    config = PeftConfig.from_pretrained(str(adapter))
    base = AutoModelForCausalLM.from_pretrained(
        config.base_model_name_or_path, revision=config.revision, dtype=torch.bfloat16
    )
    PeftModel.from_pretrained(base, str(adapter)).merge_and_unload().save_pretrained(str(output))
    AutoTokenizer.from_pretrained(str(adapter)).save_pretrained(str(output))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--adapter", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--converter", type=Path, help="llama.cpp's convert_hf_to_gguf.py")
    args = parser.parse_args()
    merge(args.adapter, args.output)
    if args.converter:
        gguf = args.output.with_name(f"{args.output.name}-q8_0.gguf")
        command = [sys.executable, args.converter, args.output, "--outtype", "q8_0"]
        subprocess.run([*command, "--outfile", gguf], check=True)  # noqa: S603
        print("wrote", gguf)


if __name__ == "__main__":
    main()

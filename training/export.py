"""Merge a trained adapter into its base model and convert the result for llama.cpp.

    python -m training.export --adapter runs/sft-plan/final --output merged/sft-plan \\
        --converter llama.cpp-src/convert_hf_to_gguf.py --quantizer llama.cpp/llama-quantize.exe

An existing merged model in `--output` is used as it is.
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


def convert(model: Path, converter: Path, outtype: str) -> Path:
    gguf = model.with_name(f"{model.name}-{outtype}.gguf")
    command = [sys.executable, converter, model, "--outtype", outtype, "--outfile", gguf]
    subprocess.run(command, check=True)  # noqa: S603
    return gguf


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--adapter", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--converter", type=Path, help="llama.cpp's convert_hf_to_gguf.py")
    parser.add_argument("--quantizer", type=Path, help="llama-quantize, for smaller versions")
    args = parser.parse_args()
    if not (args.output / "config.json").exists():
        merge(args.adapter, args.output)
    if args.converter:
        print("wrote", convert(args.output, args.converter, "q8_0"))
    if args.converter and args.quantizer:
        # From 16-bit, not from Q8_0, so rounding errors do not add up.
        full = convert(args.output, args.converter, "bf16")
        for kind in ("Q5_K_M", "Q4_K_M"):
            gguf = args.output.with_name(f"{args.output.name}-{kind.lower()}.gguf")
            subprocess.run([args.quantizer, full, gguf, kind], check=True)  # noqa: S603
            print("wrote", gguf)
        full.unlink()


if __name__ == "__main__":
    main()

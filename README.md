# QueryProof

A text-to-SQL analyst built on a small open model that checks its own queries and declines when it is unsure.

**Status:** early development. The untrained base model scores 29.0% on the standard BIRD dev set (1,532 of 1,534 questions) and 2.6% on the much harder BIRD Mini-Dev 2026. On our own validation set (604 questions, 15 unseen databases), fine-tuning raised accuracy from 37.6% to 66.1%. The trained model has not been run on the test sets yet, and cost is not measured. See [PROGRESS.md](PROGRESS.md) for the current phase and [PROJECT_SPEC.md](PROJECT_SPEC.md) for the design.

## Development

Requires [uv](https://docs.astral.sh/uv/), which installs the right Python version.

```sh
uv sync
uv run pytest
uv run ruff check .
uv run ruff format --check .
```

## Run it

Serve the model with [llama.cpp](https://github.com/ggml-org/llama.cpp), keeping `--reasoning off` so that prompts look as they did in training, then start the web app and open http://127.0.0.1:8000. The databases on offer are listed in [configs/databases.json](configs/databases.json).

```sh
llama-server -m sft-plan-q5_k_m.gguf --alias sft-plan-q5_k_m --port 8080 -ngl all -c 49152 -np 9 --kv-unified --reasoning off
uv run python -m queryproof.api --databases path/to/train_databases --base-url http://127.0.0.1:8080/v1 --model sft-plan-q5_k_m --traces traces.sqlite
```

## Data

Questions and databases come from [BIRD](https://bird-bench.github.io), licensed under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). This project filters and splits the training questions; the filtered data keeps the same license. The data is not stored in this repository. Sources, checksums and splits are in [data/manifest.json](data/manifest.json).

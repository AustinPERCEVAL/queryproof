# QueryProof

Ask a database a question in plain English. A small fine-tuned model writes the SQL nine times, runs every version safely, and answers only if at least eight agree.

![Asking a question, getting an answer with a chart, and a question the app declines](docs/demo.gif)

*The real app, with the waiting time cut out.*

It runs on a laptop with a 4 GB GPU, or without a GPU. No data leaves the machine.

## Results

Measured once on two test sets after everything was frozen, with 95% intervals. The model never saw their databases in training.

| Test set | Before training | The app, always answering | Questions it chooses to answer | Right among those |
|---|---|---|---|---|
| Standard BIRD dev (1,532 of 1,534 questions) | 29.8% (27.5 to 32.0) | **51.4% (49.0 to 53.9)** | 24.7% | **85.4% (82.0 to 88.9)** |
| BIRD Mini-Dev 2026, much harder (500) | 4.0% (2.4 to 5.8) | **4.4% (2.6 to 6.2)** | 3.0% | 20.0%, 3 of 15 |

What I learned:

- **Fine-tuning did most of the work:** about 19 of the 22 points gained on the standard set. Voting added 2.6.
- **Agreement is a useful warning sign.** On the standard set, declined questions would have been right only 40.3% of the time.
- **It does not carry over to very hard questions.** On Mini-Dev, training made no measurable difference, and most of the few answers it gives are wrong.
- **Letting the model repair its failed queries** cost up to a minute per question and added nothing significant to voting, so it is off.
- **Attacks did not get through:** 0 writes and 0 leaks in 56 hostile queries and 78 hostile or unanswerable questions.

All systems, databases and intervals are in [results/final.md](results/final.md). The [report](docs/report.md) explains the method, the failures and the limits. The [model card](docs/model-card.md) describes the model.

## How it works

```mermaid
flowchart TD
  Q[Question] --> S[Pick relevant tables,<br>columns and values]
  S --> M[Fine-tuned Qwen3.5-2B<br>writes 9 queries]
  M --> X[Read-only sandbox<br>runs each one]
  X --> V{Do 8 of 9<br>give the same result?}
  V -->|yes| A[Answer, chart and SQL]
  V -->|no| N[Decline, and show<br>the competing results]
```

The model was fine-tuned with QLoRA on 5,972 BIRD questions, using free Kaggle GPUs. It is served by [llama.cpp](https://github.com/ggml-org/llama.cpp) as a 1.4 GB file.

## Run it

You need [Docker](https://docs.docker.com/get-started/get-docker/) with about 4 GB of free memory, and two files: the [model](https://huggingface.co/AustinPERCEVAL/queryproof-qwen3.5-2b-gguf/resolve/main/sft-plan-q5_k_m.gguf) (1.4 GB) and the [demo databases](https://github.com/AustinPERCEVAL/queryproof/releases/latest/download/queryproof-demo-databases.zip) (28 MB).

> The model is not public yet, so its link does not work for now.

1. Make a folder `demo` in this repository. Put the model in it, and extract the zip there, so that you have `demo/sft-plan-q5_k_m.gguf` and `demo/databases/`.
2. Start it. The first start downloads about 400 MB.

   ```sh
   docker compose up
   ```

3. When it says `Uvicorn running`, open http://127.0.0.1:8000.

Without a GPU, a question took 11 to 28 seconds on a laptop with an Intel i7-11800H. With an NVIDIA GPU, use this instead. It downloads 2.7 GB, and this container has not been tested yet:

```sh
docker compose -f compose.yaml -f compose.gpu.yaml up
```

If port 8000 is taken, set `QUERYPROOF_PORT` to another one first. Both containers run without root rights and with read-only files, and the page is reachable from your own computer only. The app has no login, so do not put it on the internet as it is.

<details>
<summary>Without Docker</summary>

Serve the model with llama.cpp, keeping `--reasoning off` so that prompts look as they did in training. This is how all results were measured.

```sh
llama-server -m demo/sft-plan-q5_k_m.gguf --alias sft-plan-q5_k_m --port 8080 -ngl all -c 49152 -np 9 --kv-unified --reasoning off
uv run python -m queryproof.api --databases demo/databases --base-url http://127.0.0.1:8080/v1 --model sft-plan-q5_k_m --traces traces.sqlite
```

</details>

## Limits

- It answers one question at a time and has no conversation memory.
- Test questions came with a written hint about the data. Without hints, expect lower accuracy. On validation, the untrained model lost about 4 points.
- All nine queries can share the same mistake. On the standard set, 28 of 240 unanimous answers were wrong.
- It reads SQLite only, and the demo has five fixed databases.
- Reinforcement learning (GRPO) was tried in a short pilot, showed no clear gain, and is not in this model.

## Development

Requires [uv](https://docs.astral.sh/uv/), which installs the right Python version.

```sh
uv sync
uv run pytest
uv run ruff check .
uv run ruff format --check .
```

`uv run python -m evaluation.report` rebuilds the result tables from saved predictions. The tests check that every percentage in these documents exists in `results/`. The build log is in [PROGRESS.md](PROGRESS.md) and the original plan in [PROJECT_SPEC.md](PROJECT_SPEC.md).

## Licences

The code is under the [MIT licence](LICENSE). The model is based on [Qwen3.5-2B](https://huggingface.co/Qwen/Qwen3.5-2B) (Apache 2.0). Questions and databases come from [BIRD](https://bird-bench.github.io) under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). This project filters and splits the training questions, and adds an index to the demo databases. Those keep the same licence. The web pages use the [Geist](https://github.com/vercel/geist-font) typeface (SIL Open Font License) and [Lucide](https://lucide.dev) icons (ISC). Sources and checksums of the data are in [data/manifest.json](data/manifest.json).

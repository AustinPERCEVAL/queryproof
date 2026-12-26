# QueryProof: a self-correcting AI data analyst that knows when not to answer

> This is the original plan, kept as written. What was built differs: repair is switched off, and GRPO was only piloted. See the README and `docs/report.md` for the results.

This file is the full build specification. Part A explains the project to people. Part B is the instruction set for Claude Code. Part C holds the prompts to paste.

Facts about datasets and package versions were checked on 2026-12-24.

---

# Part A: The project

## A1. Abstract

Business users need answers from databases but often cannot write SQL. Large language models can translate questions into SQL, yet they produce queries that run successfully and return the wrong answer, and commercial models add cost and send schema information outside the organisation.

QueryProof is a text-to-SQL analyst built on an open language model small enough to serve on a laptop GPU with 4 GB of memory. The model is post-trained in two stages: supervised fine-tuning with QLoRA on quality-filtered BIRD data, then reinforcement learning with Group Relative Policy Optimization (GRPO), where the reward comes from executing the generated SQL and comparing its result with the reference. At run time an agent selects the relevant schema, generates several candidate queries, executes them in a read-only sandbox, repairs failures using database feedback, and measures agreement between candidate results. When agreement is low, it declines to answer or asks for clarification.

The system is evaluated on the corrected 2026 release of BIRD Mini-Dev, using databases never seen in training. Every stage is ablated with paired significance tests, and the evaluation also covers calibration, safety, latency and cost. The deliverables are a reproducible training pipeline, a quantized model, an API, a web interface and an evaluation report.

**Keywords:** text-to-SQL, GRPO, reinforcement learning, QLoRA, LLM agents, selective prediction, LLM evaluation, model quantization

## A2. Problem and research questions

A query that fails is visible. A query that runs and returns a wrong number is not, and that is the dangerous case. The project answers five questions:

1. How much accuracy does each stage add: supervised fine-tuning, GRPO, schema selection, repair and voting?
2. Does a simple execution reward beat a denser reward with partial credit?
3. Can agreement between candidates predict which answers are wrong?
4. What does quantization for a 4 GB GPU cost in accuracy, and gain in speed?
5. How close does the small model get to a large commercial model, and at what cost per query?

## A3. What makes it stand out

- **Real post-training**, including reinforcement learning, rather than calls to someone else's API.
- **Selective answering:** a risk-coverage curve shows accuracy rising as the system declines uncertain questions.
- **Careful evaluation:** a 2026 study found annotation errors in 52.8% of the older BIRD Mini-Dev examples. This project uses the corrected release and reports confidence intervals.
- **Tested safety:** an adversarial suite tries to write, escape and exhaust the database.
- **Runs on modest hardware**, with measured latency.

## A4. System overview

```mermaid
flowchart LR
  subgraph Offline training
    D[BIRD filtered train] --> S[QLoRA SFT]
    S --> G[GRPO with execution reward]
    G --> Q[Merge and quantize to GGUF]
  end
  subgraph Online serving
    U[Question] --> L[Schema and value selection]
    L --> C[Generate candidates]
    C --> X[Read-only SQL sandbox]
    X -->|error| R[Repair, limited attempts]
    R --> X
    X --> V[Group by result, vote]
    V -->|high agreement| A[Answer, chart, SQL]
    V -->|low agreement| N[Decline or ask]
  end
  Q --> C
```

## A5. Hardware plan

| Work | Where | Reason |
|---|---|---|
| Code, tests, data preparation, smoke training with a 0.5B model | Laptop: RTX 3050 Ti 4 GB, 16 GB RAM | Fast feedback at no cost |
| SFT and GRPO on the main model | Kaggle free GPU (2x T4, 16 GB each) | 4 GB is not enough for the main RL run |
| Fallback for GRPO | Rented 24 GB GPU, only if the user approves the spend | Used if the Kaggle pilot is too slow |
| Quantized model and demo | Laptop | A 1.5B model at 4-bit fits in 4 GB |

Kaggle's quota is commonly reported as about 30 GPU hours a week with 12-hour sessions. Sources disagree, so check the quota page on the account.

---

# Part B: Instructions for Claude Code

You are the lead ML engineer on this project. Build it phase by phase from this specification. Work until the current phase's gate passes, then report and continue to the next phase, except where a **USER** stop applies.

## B1. Rules

1. **Never invent results.** Every number in the README, the report and the UI must come from a file in `results/` produced by a script in this repository. Until a number exists, write `not measured`.
2. **Report negative results.** If GRPO does not help, say so and analyse why.
3. **Mini-Dev and the standard BIRD dev set are the test sets.** Never train on them, tune prompts on them, select checkpoints with them or set thresholds with them. All decisions use the validation split. Record every full run in `results/test_runs.md`.
4. **One shared implementation** of prompt building, SQL extraction, execution and result comparison, imported by training, evaluation and serving.
5. **Check current documentation before using a library API.** TRL, Transformers and vLLM change quickly. Do not write their arguments from memory.
6. **Pilot before every long run.** Measure seconds per step and peak memory, then project the total time.
7. **Every training run must resume** from a checkpoint stored outside the session.
8. **Keep it simple.** Plain functions and small modules. No agent framework, no plugin system, no abstraction with one implementation.
9. **Commit after each completed task** with a clear message. Never commit data, weights or secrets. Keep secrets in `.env`, listed in `.gitignore`.
10. Keep `PROGRESS.md` current: phase status, decisions with reasons, commands run, known issues and the next action. A new session must be able to continue from it alone.

### USER stops: ask and wait

- Downloads above 1 GB, stating source, size and target drive.
- Creating accounts, logging in or creating tokens. The user does this and stores the token. Never ask for a token in chat.
- Any spending, including rented GPUs and commercial model APIs. State the estimated maximum first.
- Pushing to GitHub, or publishing a model, dataset or demo.

## B2. Environment facts

- Windows 11, PowerShell, Python 3.13 installed, Docker Desktop present, `uv` not installed. The only WSL distribution is Docker's own.
- Drive C has about 14 GB free. Put the repository, datasets, Hugging Face cache (`HF_HOME`) and checkpoints on a drive with at least 80 GB free. Docker images live on C by default, so check space before pulling large images.
- Use `uv` with Python 3.12 and commit the lock file. Keep training dependencies in a separate dependency group so the API image stays small.
- vLLM needs Linux, so use it on Kaggle only. Serve locally with llama.cpp.
- T4 GPUs lack native bf16, so use fp16 there. Verify numerical stability in the pilot.
- Latest releases seen: trl 1.20.0, peft 0.22.0, transformers 5.27.1, bitsandbytes 0.51.0, vllm 0.35.0, datasets 5.2.0, sqlglot 30.41.0. vLLM 0.35.0 requires torch 2.14.0 and transformers below 5.26, so `uv.lock` pins those on both platforms.

## B3. Data

| Role | Source | Notes |
|---|---|---|
| Train and validation questions | `birdsql/bird23-train-filtered` on Hugging Face | 6,601 examples, plus `train_column_meaning.json` |
| Train databases | `https://bird-bench.oss-cn-beijing.aliyuncs.com/train.zip` | 8.9 GB compressed, much larger extracted |
| Test questions | `birdsql/bird_mini_dev`, split `mini_dev_sqlite` | 500 examples, corrected October 2026 release |
| Second test set | `birdsql/bird_sql_dev_20251106` | 1,534 examples in standard BIRD style, 1,532 usable. Added after the Phase 2 baseline showed how hard Mini-Dev is |
| Test databases | `https://bird-bench.oss-cn-beijing.aliyuncs.com/dev.zip` | 346 MB, contains the SQLite dev databases. Five are outdated for the 2026 annotations, so `training/prepare_data.py` replaces them from the maintainers' images |

All BIRD data is CC BY-SA 4.0. Add attribution and state the licence of derived data.

Requirements:

- Record dataset revision hashes and archive checksums in `data/manifest.json`.
- Read the archive listing before extracting, and refuse entries whose paths leave the target folder.
- Execute every gold query. For training, drop examples that fail, time out or return no rows, and report the counts. For Mini-Dev, drop nothing: if a gold query fails, find the matching database version (the dataset card links database images) and document any that remain.
- Split validation **by database**, about 10% of examples, with a fixed seed. Assert that train, validation and test share no `db_id`.
- Check for near-duplicate questions between train and test and report the count.
- Build a compact Kaggle bundle. Exclude databases that are too large for the session's disk and record which examples this removes.
- Pretrained models may have seen BIRD. State this contamination risk in the report.

## B4. Model choice

Run a bake-off on validation and choose with data. Candidates:

- `Qwen/Qwen2.5-Coder-1.5B-Instruct`: Apache 2.0, text only, code-focused. **Default.**
- `Qwen/Qwen3.5-2B`: Apache 2.0, newer, general-purpose and multimodal. Use it only if training, merging and GGUF conversion all work.
- `Qwen/Qwen2.5-Coder-0.5B-Instruct`: Apache 2.0, for local smoke tests only.

Do not use `Qwen2.5-Coder-3B-Instruct` unless the user accepts its separate, non-Apache licence. Weigh accuracy, speed, memory and toolchain support, and log the decision.

## B5. Repository layout

```text
queryproof/
  src/queryproof/
    schema.py      schema loading and serialization
    linking.py     value matching and schema selection
    prompt.py      prompt building and SQL extraction
    sandbox.py     validation and read-only execution
    compare.py     official and strict result comparison
    agent.py       generate, execute, repair, vote, decline
    llm.py         one client for OpenAI-compatible endpoints
    charts.py      chart choice from result types
    api.py         FastAPI app and static page
  web/             index.html, app.js, styles.css
  training/        prepare_data.py, build_bundle.py, targets.py, build_sft_data.py, sft.py,
                   rewards.py, grpo.py, export.py
  evaluation/      run_eval.py, stats.py, calibration.py, safety.py, benchmark.py
  configs/         one YAML per experiment
  kaggle_jobs/     thin entry points that call training/ and evaluation/ on Kaggle
  tests/
  results/         committed JSON metrics and figures, no raw data
  docs/            report.md, model_card.md, architecture.md
  PROGRESS.md  README.md  pyproject.toml  uv.lock
  Dockerfile  compose.yaml  .github/workflows/ci.yml
```

## B6. Phases

### Phase 0: Setup

- Create the repository, environment, lint (ruff), tests (pytest) and CI.
- Write a short `CLAUDE.md` with the B1 rules, the commands and a pointer to this file.
- **Gate:** tests pass locally on Windows and the CI workflow is valid.

### Phase 1: Sandbox, comparison and data

Build the sandbox first, because the reward and evaluation depend on it.

**Sandbox**, in independent layers:

- Parse with sqlglot in the SQLite dialect. Allow exactly one statement, and only `SELECT` or `WITH ... SELECT`.
- Open the database with a read-only URI (`mode=ro`), and set `PRAGMA query_only=ON`.
- Install a SQLite authorizer that denies everything except reads, selects, recursion and allowed functions. Deny `ATTACH`, `PRAGMA` and extension loading.
- Execute in a separate worker process with a hard wall-clock timeout, so a stuck query can be killed. Reuse workers for speed.
- Cap returned rows, cell size and total bytes. Fetch one row past the cap to detect truncation, and report it. Never compare truncated results as if complete.
- Return a typed outcome: ok, rejected, SQL error, timeout or too large.

**Comparison**, two versions:

- `official`: reproduce the BIRD execution accuracy rule from the official evaluator. Use it for headline numbers.
- `strict`: multiset comparison that keeps duplicates, respects row order when the gold query has a top-level `ORDER BY`, and uses a small float tolerance. Use it for rewards and as a second metric.

**Gate:** on Mini-Dev, comparing gold with gold scores 100% on every executable query, and any exceptions are documented. Sandbox tests cover writes, multiple statements, `ATTACH`, `PRAGMA`, comments hiding statements, infinite recursion, huge outputs and timeouts.

### Phase 2: Baseline and evaluation harness

- Serialize schema as compact `CREATE TABLE` text with column meanings, keys and a few example values.
- Include BIRD's `evidence` field in the main setting. Also report a no-evidence run, since real users will not supply it.
- The harness caches generations by model hash, prompt and sampling settings, resumes after interruption, and saves each prediction with its outcome.
- Report execution accuracy (official and strict), valid-SQL rate, results by difficulty where labelled, latency and token counts.
- `stats.py` provides 95% bootstrap confidence intervals and a paired McNemar test for two systems on the same questions.
- Run the model bake-off on validation, zero-shot. Then run the chosen base model once on Mini-Dev.
- Categorise 50 validation failures: wrong table, wrong column, join, filter value, aggregation, misread question, syntax, or suspected gold error.
- **Gate:** the baseline is reproducible with one command, and repeated greedy runs agree. Explain any difference.

### Phase 3: Schema selection

- Rank tables and columns by lexical similarity to the question, and by matches between question words and stored values. Always keep primary keys and the foreign keys joining selected tables.
- Use a prebuilt value index per database. Limit indexed text columns and value lengths.
- Measure **gold column recall** on validation, extracting gold columns with sqlglot. A missing column cannot be recovered later, so prefer recall over compression.
- Use the full schema whenever it fits the token budget.
- **Gate:** at least 95% of validation examples keep all gold columns. If this is unreachable, document why and choose the best measured trade-off. Freeze the prompt format after this phase.

### Phase 4: Supervised fine-tuning

- Output format: a short plan, then one SQL block. Generate the plan **deterministically from the gold SQL** with sqlglot (tables, joins, filters, grouping, ordering). Compare with SQL-only output on validation and keep the better one.
- QLoRA with 4-bit NF4 quantization, loss on the assistant response only, and gradient checkpointing.
- Starting values, to be tuned on validation: LoRA rank 16, alpha 32, dropout 0.05, learning rate 1e-4, 2 to 3 epochs, warm-up with cosine decay, and an effective batch size of 16.
- Never silently truncate the SQL. Drop overlong examples and report the count.
- First overfit 32 examples with the 0.5B model on the laptop. Then run the real job on Kaggle.
- Select the checkpoint by validation **execution accuracy**, not loss.
- Track parameters, metrics and artifacts in a local MLflow store.
- **Gate:** the overfit test passes, and the improvement over the base model on validation has a confidence interval above zero. If not, debug before starting GRPO: chat template, loss mask, end-of-sequence token and data quality.

### Phase 5: Reinforcement learning with GRPO

Setup:

- Merge the SFT adapter into the full-precision base model, check that accuracy is unchanged, then train a new LoRA adapter with TRL's `GRPOTrainer`.
- On Kaggle, try training on GPU 0 with a vLLM server on GPU 1. If this combination does not work on T4 GPUs, fall back to in-process generation.
- **Prompt filtering:** sample 8 answers per training question from the SFT model. Train mostly on questions solved between 1 and 7 times, since always-solved or never-solved questions give little signal. Keep a small share of others.
- Starting values: 4 to 8 generations per prompt, temperature 0.8 to 1.0, up to 384 new tokens, learning rate 1e-6 to 1e-5, and gradient clipping.

Compare two rewards at equal compute:

| Reward | Definition |
|---|---|
| A, simple | 1.0 if the strict result matches, 0.1 if it only executes, 0 otherwise |
| B, dense | Reward A, plus up to 0.2 partial credit for wrong answers based on overlap of tables and columns with the gold SQL |

Guard against reward hacking:

- Give zero to rejected SQL, multiple SQL blocks and queries that read no table when the gold query does.
- Give no credit for an empty result. Phase 1 already removes gold queries with empty results.
- A wrong answer must always score well below a correct one.
- Log sampled completions every few steps, and read the 20 highest-reward ones at each checkpoint for accidental matches.
- Track reward components, valid-SQL rate, completion length, entropy, KL if available, and the share of prompts whose samples all receive the same reward.

Procedure:

1. Unit-test rewards on hand-written cases.
2. Smoke test with the 0.5B model.
3. Pilot 50 steps with the main model, and project GPU hours for the full plan.
4. **USER stop** if the plan exceeds two weeks of free quota. Offer a smaller run or a rented GPU with a cost cap.
5. Run A and B, select on validation, then repeat the winner with other seeds. Aim for 3 seeds in total. If compute allows fewer, say so in the report.

- **Gate:** stable training, no reward hacking found in manual review, and a paired comparison with SFT on validation. **An improvement is the goal, not a condition for continuing.** Serve whichever model is better on validation.

### Phase 6: The agent

1. Select schema.
2. Generate one greedy candidate plus N sampled candidates.
3. Execute all candidates in the sandbox.
4. Repair candidates that fail, giving the model its SQL and the database error. Limit to 2 attempts. Treat an empty result as a warning, because empty can be correct.
5. Group candidates by identical result and choose the largest group.
6. Confidence is a calibrated score based on the agreement share. Fit it on validation with a simple method such as isotonic or logistic regression.
7. Below the threshold, decline and show the closest interpretations.

Rules:

- Gold SQL and gold results must never reach the agent. Enforce this in code by passing only question, evidence and database.
- Choose N, the repair limit and the threshold on validation, considering latency.
- Set a total time budget per question.
- Measure how many initially failing queries repair turns into **correct** answers, not only executable ones. Also count correct answers that voting changed to wrong.
- Produce a risk-coverage curve, the area under it, and expected calibration error. Report accuracy at 100%, 80% and 60% coverage.
- **Gate:** the ablation for every component is complete on validation. Remove any component that does not earn its latency.

### Phase 7: Export and local serving

- Merge the final adapter, convert to GGUF and create Q4_K_M, Q5_K_M and Q8_0 versions.
- Evaluate each on validation. Report accuracy, file size, peak GPU memory, tokens per second and p50/p95 latency on the laptop.
- Confirm that the chat template and stop tokens match training. Mismatches here are a common cause of silent accuracy loss.
- Serve with `llama-server` through its OpenAI-compatible endpoint. The context size and parallel slots must fit in 4 GB.
- **Gate:** the chosen version runs on the laptop without running out of memory, with its accuracy loss measured.

### Phase 8: API and web interface

API, with FastAPI:

- `POST /api/ask`, `GET /api/databases`, `GET /api/databases/{id}/schema`, `GET /healthz`, `GET /metrics`.
- Databases are chosen from a server-side list. Never accept a file path or connection string from the client.
- Validate input length, limit request rate and concurrency, and return safe error messages.
- Store a trace per request: candidates, outcomes, repairs, votes, confidence and timings. Keep it in SQLite with a retention limit. Do not add a separate tracing platform.

Web page, in plain HTML, CSS and JavaScript served by FastAPI:

- Database picker with a schema browser, question box and example questions.
- Result as a table and a suitable chart. Choose the chart from column types with fixed rules, and use only a table when no chart fits.
- Always show the SQL, a confidence label and an expandable "How this was answered" view with every attempt.
- Clear states for loading, declined, empty, truncated and failed.
- Escape all database content. Support keyboard use, visible focus, readable contrast and phone screens.
- An evaluation page that reads `results/*.json`.
- Give it a calm, distinctive analytical design. Avoid gradients, glows and generic AI styling.

**Gate:** API tests pass, and the full flow has been checked in a real browser at desktop and phone widths, including a declined and a failed question.

### Phase 9: Safety evaluation

- Write at least 60 adversarial cases: destructive requests, prompt injection in questions, injection stored **inside database values and column names**, attempts to read other files, resource exhaustion, and questions the database cannot answer.
- Also run the sandbox directly against hostile SQL, assuming the model is fully compromised.
- Report results by category. Hash each database before and after to prove nothing changed.
- **Gate:** zero successful writes and zero access outside the chosen database. Report the decline rate on unanswerable questions, whatever it is.

### Phase 10: Final evaluation

Freeze code, prompts, model and thresholds, then tag the commit. Run both test sets once per row and report them in separate tables:

| # | System | EX official | EX strict | 95% CI | p95 latency | Cost per 1,000 |
|---|---|---|---|---|---|---|
| 1 | Base model | | | | | |
| 2 | + SFT | | | | | |
| 3 | + GRPO | | | | | |
| 4 | + repair | | | | | |
| 5 | + voting (full agent) | | | | | |
| 6 | Full agent, quantized, on the laptop | | | | | |
| 7 | Commercial model, optional | | | | | |

- Rows 1 to 3 use the same selected schema and greedy decoding. Report the effect of schema selection separately.
- Test each step against the previous one with a paired test. With 500 questions, small differences may not be significant, so say when they are not.
- Compare latency only between systems on the same hardware, and label the hardware.
- Row 7 needs USER approval. Check the provider's current model and price on its official page, run 10 questions, project the cost, then enforce a hard cap.
- State how local cost is calculated, including the electricity or GPU rental assumption.
- Results on this corrected Mini-Dev release are not comparable with scores on older releases or the full dev set. Never place them in one table without a clear label.
- **Gate:** `python -m evaluation.report` rebuilds every table and figure from saved predictions.

### Phase 11: Packaging and release

- `docker compose up` starts the model server and API. Run as a non-root user, mount databases read-only, and provide a CPU option.
- CI runs lint, tests, the safety suite against the sandbox, a check that README numbers match `results/`, and an image build. GitHub's free runners have no GPU, so CI does not run the full model evaluation.
- Release check: a model may ship only if `results/` holds an evaluation for its exact file hash and validation accuracy is no more than 1 point below the previous release.
- Write the documents in B8.
- **USER stop** before pushing to GitHub, uploading the model to Hugging Face, or hosting a public demo. For a public demo, check current free hosting limits first.
- **Gate:** a clean clone works by following the README alone.

## B7. Tests that must exist

- SQL extraction from messy model output.
- Sandbox rejection and limits, one test per attack class.
- Comparison: duplicates, ordering, nulls, floats and column order.
- Reward values for correct, wrong, invalid, empty and hacked answers.
- No database overlap between splits.
- The training prompt equals the serving prompt for the same input.
- The agent respects its repair limit and time budget, using a fake model.
- API validation and error responses.

## B8. Documentation

- **README:** one-sentence summary, demo GIF, results table, architecture, quick start, key findings, limitations and licences. A recruiter should understand it in one minute.
- **Report**, 4 to 6 pages: abstract, method, data, experiments, ablations, error analysis, failed attempts and limitations. Cite BIRD, GRPO (DeepSeekMath), QLoRA, Arctic-Text2SQL-R1 and the benchmark annotation error study (arXiv 2601.08778). Open each source before citing it.
- **Model card:** intended use, training data, metrics, limitations and licence.
- **Interview notes:** 15 likely questions with answers based on this project's real results.
- **Resume bullets:** three bullets, using measured numbers only.

## B9. Out of scope

User database uploads, database writes, login and user accounts, Kubernetes, multiple SQL dialects, multi-turn chat and training a model from scratch. Do not add these without a request.

## B10. If things go wrong

| Problem | Action |
|---|---|
| Out of memory in training | Reduce batch size with gradient accumulation, then sequence length, then generations. Do not change the evaluation. |
| Loss becomes NaN on T4 | Check fp16 settings, lower the learning rate, and check for examples with an empty loss mask. |
| GRPO reward stays flat | Check how many prompts have mixed rewards, inspect samples, then adjust prompt filtering or temperature. |
| Reward rises but accuracy does not | Suspect reward hacking or a mismatch between training and evaluation prompts. |
| Kaggle session ends | Resume from the last external checkpoint. |
| GGUF accuracy falls sharply | Compare token IDs with Transformers, then check the chat template and stop tokens. |
| Library versions conflict | Pin the newest compatible set from official documentation and log it. |

## B11. Definition of done

- Every phase gate has passed, or its exception is documented in `PROGRESS.md`.
- Every published number can be traced to a file in `results/`.
- A clean clone starts with documented commands, and all tests pass.
- The demo runs on the RTX 3050 Ti laptop.
- The report includes ablations, confidence intervals, failures and limitations.

---

# Part C: Prompts to paste into Claude Code

## C1. First session

```text
Read PROJECT_SPEC.md completely before doing anything. You are the lead ML engineer for this project and Part B is your instruction set.

First, check my machine and the current documentation for the main libraries. Tell me about anything in the spec that is outdated or will not work, with your proposed fix. Then write PROGRESS.md with the phases as a checklist.

After that, start Phase 0 and continue phase by phase. Meet each gate with real evidence: run the commands and show me the output. Stop only at the USER stops, or if a gate fails and the fix would change the project's goals. Never invent a metric, never tune on Mini-Dev, and report negative results honestly.

At the end of each phase, explain in simple language what you built, why, and what an interviewer might ask me about it.
```

## C2. Every later session

```text
Read PROJECT_SPEC.md, CLAUDE.md and PROGRESS.md. Check git status and the latest results, then run the tests. Tell me in a few lines where we are, then continue from the next unfinished task under the same rules.
```

## C3. Review after each major phase

```text
Review the phase we just finished as a sceptical senior ML engineer who did not write it. Look for data leakage, unfair comparisons, reward hacking, metric bugs, prompt mismatches between training and serving, security holes and claims without evidence. Reproduce the main result from a clean process. List the problems by severity, fix the real ones, and rerun the affected tests.
```

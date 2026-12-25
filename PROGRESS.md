# Progress

**Next action:** the GRPO pilot is done and works, but the plan at one full pass per run needs about 120 GPU hours, over the two-week limit of 60. **USER stop:** the user must choose the size of the full runs (see "Phase 5 evidence"; 250 steps per run is recommended). Then write the full job (sample questions, runs A and B from the same questions, then two more seeds of the winner), and compare with the SFT model on validation.

## Phases

- [x] 0. Setup (local gate passed 2026-12-24; Linux not run yet)
- [x] 1. Sandbox, comparison and data
- [x] 2. Baseline and evaluation harness
- [x] 3. Schema selection (gate passed; no accuracy gain before training)
- [x] 4. Supervised fine-tuning (gate passed 2026-12-25: validation 37.6% to 66.1%)
- [ ] 5. Reinforcement learning with GRPO
- [ ] 6. The agent
- [ ] 7. Export and local serving
- [ ] 8. API and web interface
- [ ] 9. Safety evaluation
- [ ] 10. Final evaluation
- [ ] 11. Packaging and release

## Phase 0 evidence

On Windows with Python 3.12.0: 3 tests passed, ruff lint and format clean, `uv lock --check` clean, actionlint clean on `ci.yml`.

Not verified: CI has never run on GitHub, and no training package has been installed or imported. The lock file only proves that their declared requirements are compatible.

## Phase 1 evidence so far

`sandbox.py` and `compare.py` are done: 84 tests pass on Windows, lint and format clean. The attack tests also run with the parser check switched off, and the database file hash stays the same.

Measured once on the laptop: about 1.7 ms per small query after the worker starts.

**Gate passed 2026-12-24:** all 500 Mini-Dev gold queries run and return rows. Comparing two separate passes gives 500/500 under both the official and strict rules.

| Data (`data/manifest.json`) | Questions | Databases |
|---|---|---|
| Train | 5,972 | 54 |
| Validation | 604 | 15 |
| Dev, second test set (standard BIRD dev, 2025-11-06) | 1,532 | 11 |
| Test (Mini-Dev, 2026 release) | 500 | 11, same as dev |

- 25 of 6,601 training questions were dropped, all because the gold result exceeds the sandbox size limit. None failed, timed out or came back empty.
- No database is shared between splits. No train or validation question reaches 0.8 word overlap (Jaccard) with a test question. This does not rule out paraphrases.
- The parser accepts all 7,101 gold queries.
- Kaggle bundle: 1.8 GB with value indexes, without the 9 databases over 1.1 GB. It keeps 5,271 train and all 604 validation questions. Not uploaded.

Not verified: Linux.

Data lives in `F:/queryproof-data` (about 45 GB). To rebuild it, put `train.zip` and `dev.zip` in its `downloads` folder, then run `training.prepare_data` and `training.build_bundle`.

## Phase 2 evidence

Schema text, prompts, model client, `evaluation/run_eval.py` and `evaluation/stats.py` are done.

- All 80 real schemas format in about 1 second, and SQLite accepts each one as valid SQL.
- Harness check on the first validation split (721 questions) with a fake model that was wrong on every fourth question: expected 74.8960%, measured 74.8960% on both metrics. No question was misjudged and no prompt contained its gold SQL. The fake results were deleted.

**Base model: Qwen3.5-2B** (8-bit GGUF, served by llama.cpp b13683 on the laptop).

| Run (files in `results/`) | Official | Strict | Valid SQL |
|---|---|---|---|
| Validation, Qwen2.5-Coder-1.5B | 27.3% (23.8 to 30.8) | 24.3% | 47.0% |
| Validation, Qwen3.5-2B | 36.8% (32.9 to 40.6) | 34.3% | 68.5% |
| Validation, Qwen3.5-2B without hints | 33.1% (29.5 to 36.8) | 30.5% | 75.0% |
| **Dev, Qwen3.5-2B** | **29.0% (26.8 to 31.3)** | 25.9% | 60.2% |
| **Test, Qwen3.5-2B** | **2.6% (1.2 to 4.0)** | 2.4% | 49.2% |

- Qwen3.5-2B beats the Coder model by 9.4 points (95% CI 5.3 to 13.6, p < 0.0001).
- Asking the model to keep backticks changed nothing measurable: +0.3 points for Qwen3.5 (p = 0.86), -0.8 for Coder (p = 0.64). The line stays.
- Repeating a parallel run changed the verdict on 9 of 604 questions (36.8% and 36.6%). With one request at a time and prompt reuse off, 41 of 41 replies were identical. The test run used those settings.
- 50 failures are categorised in `results/failures-val-qwen3.5-2b-base.md`.
- For context, BIRD reports 36.7% for Llama-3.1-8B and 49.2% for Qwen2.5-Coder-7B on this dev release, with a different prompt and on all 1,534 questions. Separate code agreed on all 132 dev predictions it rescored.
- The low test score was checked for bugs: separate code agreed on all 120 predictions it rescored. Four wrong answers were read for this check, and nothing was changed because of them.

Training Qwen3.5 on Kaggle T4 GPUs was unverified here and was confirmed in Phase 4.

## Phase 3 evidence

**Gate passed:** at the chosen limit of 10,000 characters, 99.5% of validation questions keep every column the gold query reads with BIRD's hints, and 96.2% without (`results/schema_recall.json`). Without trimming it is 100% by definition.

Accuracy on validation, untrained Qwen3.5-2B, official metric:

| Setting | With hints | Without hints |
|---|---|---|
| Phase 2 format | 36.8% | 33.1% |
| + value matching, no trimming | 37.6% | 34.4% |
| + trimming to 6,000 characters | 37.4% | 34.3% |
| + trimming to 4,000 characters | 37.3% | not measured |
| **Frozen: value matching, 10,000 characters** | **37.6% (33.8 to 41.4)** | not measured |

- **No setting is significantly better than the Phase 2 format** (all p > 0.25). Trimming loses no measurable accuracy and shortens prompts: the longest validation prompt is 3,032 tokens instead of 4,314.
- Value matching finds 565 of 623 exact text filters from the gold queries with hints and 489 without, in about 7 ms per question.
- Compare trained models with `results/val-frozen-base.json`. The dev and test baselines used the Phase 2 format, so Phase 10 must rerun them.

## Phase 4 evidence

**Gate passed:** fine-tuning raised validation accuracy by 28.5 points, with a 95% interval of +24.3 to +32.6. The overfit test passed earlier.

| Validation, 604 questions, 8-bit GGUF | Official | Strict | Valid SQL | Change (official) |
|---|---|---|---|---|
| Untrained Qwen3.5-2B (`val-frozen-base`) | 37.6% (33.8 to 41.4) | 34.4% | 68.5% | |
| **Plan, then SQL (`val-sft-plan`), chosen** | **66.1% (62.4 to 69.9)** | 57.5% | 93.4% | +28.5 (+24.3 to +32.6), 190 fixed, 18 broken |
| SQL only (`val-sft-sql`) | 63.4% (59.6 to 67.2) | 57.0% | 90.7% | +25.8 (+21.5 to +30.3), 188 fixed, 32 broken |

- **The plan is not proven to help.** Plan beats SQL-only by 2.6 points, but the interval is -0.8 to +6.1 (p = 0.15), and 0.5 points on the strict metric (p = 0.85). It writes about twice as many tokens (118 against 60) and takes 5.1 s against 3.8 s per question at the median, with 6 requests in parallel.
- **Value matching now helps.** Removing it from the prompts of the plan model lowers accuracy to 62.1% (`val-sft-plan-novalues`), so it adds 4.0 points (+1.8 to +6.3, p = 0.0007). The model was trained with it, so this shows that the model uses it, not that training without it would do worse.
- "No such column" errors fell from 107 to 23.
- 18 questions that the untrained model got right are now wrong, and `college_completion` stayed at 42%. Four replies hit the 1,024-token limit.
- Checks on this result: separate scoring code agreed on all 604 verdicts for both models, no validation database or question is in the training data, and one validation gold query also occurs in the training set.
- Training: 748 steps, 2 epochs, all 5,972 examples, about 9 hours on two T4s in one session, 7.1 GiB peak. One gradient norm was NaN early in the SQL-only run; every logged loss was finite.
- Only the final checkpoint was measured. The job kept steps 650, 700 and 748, when the learning rate was already close to zero, so an earlier, better checkpoint cannot be ruled out.
- One training seed per format, so the intervals do not include variation between training runs.

Adapters are in `F:/queryproof-data/kaggle/sft-output/` and in the private Kaggle job `queryproof-sft`. Not measured: accuracy without hints, and the dev and test sets (kept for Phase 10).

The training examples (`F:/queryproof-data/sft/train.jsonl`, 5,972) hold the serving prompt and two versions of the reply: a rule-based plan followed by SQL, or SQL only. The harness reads the exact gold SQL back from every one, and no example uses a validation, dev or test database. With the plan, examples have a median of 2,153 tokens and at most 4,993.

**Laptop overfit test** (Qwen3.5-0.8B, 32 short examples from 16 databases, 15 epochs, 20 minutes, 1.7 GiB peak):

- Loss fell from 1.23 to about 0.001, with 100% token accuracy at the end.
- After merging, conversion to 8-bit GGUF and serving with llama.cpp, 31 of 32 replies matched the target word for word and 31 of 32 results were correct. The miss is one wrong table name; its cause was not investigated.
- Prompt token IDs were identical in training and serving for all 32.
- Training resumed from a step-80 checkpoint and finished.

This shows the code works, including for the Qwen3.5 architecture. It says nothing about accuracy on new questions.

**Kaggle pilot** (2026-12-24, 64 examples, 4 steps per setup, one T4 each, fp16; `results/kaggle_pilot.json`):

| Setup | Seconds per example after startup | Two epochs, estimated | Peak memory |
|---|---|---|---|
| Qwen3.5-2B, no kernels, batch 4 | 4.3 | 14 to 15 h | 9.3 GiB |
| Qwen3.5-2B, no kernels, batch 8 | - | - | out of memory |
| **Qwen3.5-2B, Hub kernels, batch 4** | **about 3.0** | **10 to 11 h** | 6.5 GiB |
| Qwen3.5-2B, Hub kernels, batch 8 | 3.8 | 13 h | 11.3 GiB |
| Qwen2.5-Coder-1.5B, batch 4 | 2.1 | 7 to 8 h | 5.6 GiB |

- `samples_per_second` in the JSON includes startup. The first kernels run lost about 5 minutes to one-off setup, so its value there (0.123) is misleading. Its first step is estimated from the other steps.
- The estimates rest on four steps each and are rough.
- Losses with and without the kernels agree to within 0.0002, and no loss was NaN in fp16.
- The pilot's longest example has 4,534 tokens and the training set's longest 4,993, so batch 4 should fit easily.
- Kaggle charged 0.31 GPU hours for the pilot and the access checks. Two GPUs in one session are charged once.

Not verified: resuming on Kaggle. The full run did not need it.

## Phase 5 evidence so far

Rewards (`training/rewards.py`), training (`training/grpo.py`) and the Kaggle pilot are done. **No accuracy gain has been shown yet.** 5,136 of 5,972 training questions are usable: 701 have a database outside the training bundle, 75 have a result of just 0, and 60 have a slow gold query.

**Kaggle pilot** (2026-12-25, simple reward, learning rate 1e-5, trainer on one T4 and vLLM on the other; `results/grpo_pilot.json`):

| Measured | Result |
|---|---|
| Steps finished | 40 of 50; the 1.5-hour limit stopped it |
| Time per step (4 questions, 8 answers each) | 120 s at the median, 410 s for the first |
| Peak memory on the training GPU | 7.8 GiB |
| Gradient norms | 36 of 40 finite. NaN at steps 1, 2, 4 and 14, consistent with the fp16 loss scaler skipping steps |
| Questions where all 8 answers got the same reward | 12% |
| Sampling 8 answers for 300 questions | 12.5 minutes; 210 questions (70%) solved 1 to 7 times |
| Validation in vLLM (fp16), before | 65.7% official, 56.8% strict |
| Validation in vLLM (fp16), after 39 of the 40 steps | 66.6% official, 57.9% strict |

- **The change on validation is not significant:** +0.8 points (-1.0 to +2.6, p = 0.49) official and +1.2 (-0.5 to +2.8, p = 0.25) strict. 40 steps cover at most 160 questions.
- Training does change the model: 151 of 604 validation queries differ after it, against 5 between two runs of the same weights.
- The merged SFT model scores 65.7% in vLLM and 66.1% as 8-bit GGUF, so merging did not hurt it.
- **Manual check for reward hacking:** read 37 rewarded answers, the 25 with the least word overlap with the gold SQL and 12 random ones from steps 25 to 39. No exploit (constants, no table, several blocks) was found. Five of the 25 are wrong queries that return the right value by luck (train-4118, 2698, 2702, 847, 2676); none of the 12 random ones are. This list was chosen to be suspicious, so 5 in 25 is not the overall rate. All top rewards tie at 1.0, which is why "the 20 highest" was replaced by this selection.
- The dense reward ran in the laptop smoke test only, not on Kaggle.

**Projected GPU hours** (120 s per step, about 0.6 h of startup and validation per run; plan of 4 runs: rewards A and B, then the winner with two more seeds):

| Steps per run | Different questions | Per run | 4 runs plus sampling |
|---|---|---|---|
| 875 (one pass over about 3,500 useful questions) | 3,500 | 30 h | about 123 h |
| 300 | 1,200 | 10.6 h | about 44 h |
| **250 (recommended)** | 1,000 | 8.9 h | **about 37 h** |
| 150 | 600 | 5.6 h | about 23 h |

Sampling is only needed for enough questions to fill a run, so it shrinks with the run. At 250 steps each run fits in one session about as long as the Phase 4 one. With 604 validation questions, a gain below about 2 points will probably not be significant.

Not verified: resuming on Kaggle, runs longer than 40 steps, and whether learning rate 1e-5 is a good choice.

## Decisions

| Date | Decision | Reason |
|---|---|---|
| 2026-12-24 | torch 2.14.0 and transformers 5.25.1 everywhere, not the newest releases | vLLM 0.35.0 requires torch 2.14.0 and transformers below 5.26 |
| 2026-12-24 | Windows torch comes from the PyTorch cu130 index | PyPI's Windows wheels are CPU-only |
| 2026-12-24 | vLLM is a separate, Linux-only dependency group | It has no Windows build and is used on Kaggle only |
| 2026-12-24 | Sandbox functions use a denylist (`load_extension`, `fts3_tokenizer`), not an allowlist | Python's SQLite has no file-access functions, and an allowlist would reject valid queries |
| 2026-12-24 | Result over a size limit gets status `too_large` and never counts as a match | A partial result must not be compared as if complete |
| 2026-12-24 | Strict comparison requires column order, and row order when gold has a top-level ORDER BY | Column order follows the official rule. Ties in ORDER BY may be judged too harshly; review in Phase 2 |
| 2026-12-24 | Five test databases come from the maintainers' 2026 images, not `dev.zip` | The corrected annotations need them: with `dev.zip`, 2 gold queries timed out and 3 returned nothing. All 11 now match the hash prefixes in the published image tags |
| 2026-12-24 | Validation is 15 whole databases across small, medium and large schemas, seed 20261224 | The first split (10 databases) had schemas half the size of the test set's. Rebuilt before any model was measured |
| 2026-12-24 | Column notes come from BIRD's `database_description` files, not `train_column_meaning.json` | The files exist for training and test databases, so both get the same format |
| 2026-12-24 | Query timeout in evaluation is 60 s, not BIRD's 30 s | The slowest gold query takes 16 s under load, and scores should not depend on load |
| 2026-12-24 | `results/*.json` stores SQL and scores but not full replies | Replies stay in `cache/replies.sqlite` in the data directory |
| 2026-12-24 | Base model is Qwen3.5-2B, not the default Qwen2.5-Coder-1.5B | More accurate and faster on validation. Fall back to Coder if training or conversion fails in Phase 4 |
| 2026-12-24 | Standard BIRD dev set added as a second test set; both scores are always reported | Decided after seeing 2.6% on Mini-Dev, which leaves little room to measure progress. Must be disclosed in the report |
| 2026-12-24 | `dev_databases` is `dev.zip` as published; `test_databases` has the 2026 updates | Dev gold answers fit the original files: with the updated ones, 6 come back empty and 84 change |
| 2026-12-24 | Two dev questions are left out | Gold query 1131 runs over 60 s, and 384 returns too many rows |
| 2026-12-24 | One 60 s limit for data preparation and evaluation | With 30 s, a busy PC silently dropped 7 training questions. The 60 s rebuild restored an identical file |
| 2026-12-24 | Prompt format frozen: value matching on, schemas trimmed to 10,000 characters | Best measured balance of recall and length. Changing `prompt.py`, `schema.py` or `linking.py` now means training again |
| 2026-12-24 | Value matching kept without a significant gain | It is cheap, and a trained model may learn to use it. Repeat the ablation after Phase 4 and remove it if it still does nothing |
| 2026-12-24 | Gold columns are read from SQLite's authorizer, not sqlglot | SQLite resolves aliases and subqueries itself |
| 2026-12-24 | Training code does not use Transformers' Hub kernels by default | They download and run extra code, and crash on Windows because Triton is missing. Without them Qwen3.5's linear attention is slow |
| 2026-12-24 | Stay with Qwen3.5-2B, batch 4, and turn the Hub kernels on for Kaggle | Fastest Qwen setup, with the same losses. Both reply formats fit in one session on two GPUs. Coder is faster but was 9.4 points worse on validation |
| 2026-12-25 | Continue with the plan-then-SQL model | Best validation score and most valid SQL, although its lead over SQL-only is not significant. The plan costs about 60 extra tokens per answer |
| 2026-12-25 | Value matching stays | The repeated ablation shows a significant gain with the trained model |
| 2026-12-25 | GRPO trains the merged model in 16-bit, not 4-bit | It fits a T4, and the server samples from exactly the weights being trained |
| 2026-12-25 | Answers are generated by vLLM on the second GPU only | In-process generation ran out of memory on a T4, and continuous batching does not support Qwen3.5's linear attention |
| 2026-12-25 | GRPO batch is 4 answers per backward pass, 8 accumulated | Same loss as batch 8 with less memory |
| 2026-12-25 | The dense reward gives partial credit only to queries that ran and returned rows | Otherwise a failing query could earn more than a wrong answer |
| 2026-12-25 | GRPO leaves out questions whose gold result is just 0 | Many wrong queries also return 0, so the reward would be luck |

## Known issues

- Some GRPO rewards go to wrong queries that return the right single value by luck. The strict comparison cannot see this. Recheck samples in the full runs.
- GRPO saves `final` only when all steps finish. After a time limit, use the last checkpoint.
- The Hub kernels are extra code downloaded from Hugging Face at run time. They run only on Kaggle, never on this PC.
- Full-length examples need about 4.7 GB more than the laptop GPU has, even with the 0.8B model, so real training is not possible there.

- **The Mini-Dev test set is far harder than the training and validation data.** Median question length is 346 characters against 77, gold SQL 304 against 164, 30% of gold queries use a CTE against none, and 460 of 500 questions are labelled challenging. Training may barely move this score, so the standard dev set (median question 80 characters, SQL 158) was added as a second test. The two sets share 11 databases and 11 question texts, so they are not independent.
- In the dev baseline, 455 of 609 failed or rejected queries name a column that does not exist, and accuracy is about 2% on `financial` and `california_schools`. This is test data: do not tune on it.

- Half the validation questions have schemas under 5,023 characters, against 7,712 in test. The range now matches (up to 15,042 and 15,582), so check results on large schemas separately.
- Confidence intervals treat questions as independent, which understates uncertainty for new databases.

- Query time depends on load. The slowest gold query (test question 40) takes about 12 s alone and 16 s with 6 workers, and two others hit the 30 s limit once while the PC was busy. Do not run evaluations next to other heavy work, and recheck any gold timeout.
- Validation has only 15 databases, so also report accuracy per database.

- Inside the Claude desktop app, uv's default cache under `AppData` fails with "cannot move the file to a different disk drive". Set `UV_CACHE_DIR` to a folder outside `AppData`.
- Drive C has about 14 GB free. Before installing the training packages, put the repository's `.venv`, `HF_HOME` and `UV_CACHE_DIR` on another drive.
- Docker Desktop was not running on 2026-12-24.

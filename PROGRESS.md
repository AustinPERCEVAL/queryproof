# Progress

**Next action:** none open. The code and, since 2026-12-26 by the user's choice, the Hugging Face model `AustinPERCEVAL/queryproof-qwen3.5-2b-gguf` are public.

## Phases

- [x] 0. Setup (local gate passed 2026-12-24; Linux not run yet)
- [x] 1. Sandbox, comparison and data
- [x] 2. Baseline and evaluation harness
- [x] 3. Schema selection (gate passed; no accuracy gain before training)
- [x] 4. Supervised fine-tuning (gate passed 2026-12-25: validation 37.6% to 66.1%)
- [ ] 5. Reinforcement learning with GRPO (stopped after a working pilot, by the user's choice on 2026-12-25; no full run, no proven gain)
- [x] 6. The agent (gate passed 2026-12-25; accuracy gain not significant, confidence works)
- [x] 7. Export and local serving (gate passed 2026-12-25: Q5_K_M is served)
- [x] 8. API and web interface (gate passed 2026-12-26)
- [x] 9. Safety evaluation (gate passed 2026-12-26)
- [x] 10. Final evaluation (gate passed 2026-12-26: `dev` 29.8% to 51.4%, `test` 4.0% to 4.4%, no real change)
- [x] 11. Packaging (gate passed 2026-12-26; publishing waits for the user)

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

## Phase 5 evidence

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

## Phase 6 evidence

**Gate passed:** every part was measured on validation, and repair was switched off because it did not earn its time. **The agent does not answer significantly more questions correctly than the plain model. What it adds is a usable confidence score.**

The agent (`src/queryproof/agent.py`) writes one greedy query and 8 samples at temperature 1.0, runs them, groups equal results and takes the largest group. All numbers come from one run over 604 validation questions, one question at a time, 8-bit GGUF on the laptop GPU (`results/agent-val.json`, made by `evaluation/calibration.py` from traces in `F:/queryproof-data/agent/agent-val.jsonl`).

| System | Official | Strict | Change (official) | p50 | p95 |
|---|---|---|---|---|---|
| Greedy only | 65.1% | 56.6% | | 2.2 s | 4.8 s |
| Greedy, 2 repairs | 65.7% | 57.3% | +0.7, p = 0.13 | 2.3 s | 8.5 s |
| **9 candidates, vote (chosen)** | **66.6%** | 58.1% | +1.5 (-0.3 to +3.3), p = 0.15 | 5.5 s | 11.6 s |
| 9 candidates, vote, 2 repairs | 66.9% | 58.3% | +1.8, p = 0.06 | 6.5 s | 19.1 s |

- **Voting** fixed 20 answers and broke 11.
- **Repair** adds 0.3 points on top of voting (5 fixed, 3 broken, p = 0.73) and 7.5 s at p95. Of 44 failed greedy drafts, 29 ran after repair but only 4 became correct. Of 618 failed candidates overall, 371 ran and 96 became correct. In the 6 questions where no draft ran, repair gave an answer every time and never a correct one. The model was never trained to repair.
- For 80% of questions at least one of the 27 possible attempts was correct, so better selection could still gain a lot.
- Greedy scores 65.1% here against 66.1% in `val-sft-plan`: 6 of 604 verdicts differ. The reply limit is 512 tokens instead of 1,024, and replies vary slightly with server load.

**Declining** (agreement is the share of the 9 candidates behind the answer; official metric):

| Answer when at least | Questions answered | Correct among answered | Same, strict |
|---|---|---|---|
| always | 100% | 66.6% | 58.1% |
| 5 of 9 | 77% | 76.2% | 67.8% |
| 6 of 9 | 66% | 79.1% | 71.4% |
| 7 of 9 | 53% | 79.6% | 73.3% |
| **8 of 9 (chosen)** | **40%** | **82.3%** | 75.3% |
| 9 of 9 | 27% | 87.0% | 80.7% |

- The target of 80% among answered questions was fixed before any result was seen, and 8 of 9 is the lowest level that reaches it. Tested on databases the threshold was not chosen on, it reached **78.6%** at 46% coverage, just under the target.
- Accuracy at 100%, 80% and 60% coverage: 66.6%, 75.1%, 79.3%. Area under the risk-coverage curve 0.197, against 0.334 for random order.
- Expected calibration error of the confidence is 0.036 on held-out databases. It estimates the official metric, so it is too optimistic for strict correctness.
- Unanimous answers are still wrong 13% of the time.

Limits: the number of samples, repairs and the threshold were all picked on the same 604 questions. Only temperature 1.0 was tried. Times for fewer than 8 samples in the JSON are upper bounds. Validation has almost no unanswerable questions, so declining on those is untested until Phase 9.

## Phase 7 evidence

**Gate passed: `sft-plan-q5_k_m.gguf` is the served model.** It ran 604 agent questions on the laptop without running out of memory. Its accuracy loss against Q8_0 is 0.8 points, within the limit of 1 point that was set before measuring.

| | Q8_0 | **Q5_K_M** | Q4_K_M |
|---|---|---|---|
| File | 2,012 MB | 1,417 MB | 1,285 MB |
| Peak GPU memory, 9 slots, 49,152 context | 2,873 MiB | 2,303 MiB | 2,177 MiB |
| Writing speed, one request | 64 tokens/s | 85 tokens/s | 91 tokens/s |
| Greedy, official | 65.1% | 64.2% | 61.3% |
| Greedy, strict | 56.6% | 56.1% | 54.1% |
| Change against Q8_0, official | | -0.8 (-2.5 to +0.8), p = 0.46 | **-3.8 (-6.3 to -1.3), p = 0.004** |
| Greedy p50 / p95 | 2.2 / 4.8 s | 1.8 / 3.4 s | 1.6 / 3.1 s |
| Agent, official | 66.6% | 65.7% | not measured |
| Agent, strict | 58.1% | 57.1% | not measured |
| Agent p50 / p95 | 5.5 / 11.6 s | 4.6 / 9.5 s | not measured |
| Answered at 8 of 9, and official accuracy there | 40%, 82.3% | 41%, 83.9% | not measured |
| Area under risk-coverage curve | 0.197 | 0.187 | not measured |

Files: `results/laptop-speed.json`, `quantization.json`, `agent-val.json`, `agent-val-q5_k_m.json`. All on an RTX 3050 Ti Laptop GPU, one question at a time.

- Agent with Q5 against Q8: -0.8 points official (-2.6 to +1.0, p = 0.47), -1.0 strict (p = 0.36). The data cannot rule out a loss of up to 2.6 points.
- Voting adds 1.5 points with Q5 too, again not significant (p = 0.14).
- With Q5, 7 of 9 votes also meets the 80% target: 53% answered, 81.3% correct. The user's choice of 8 of 9 was kept.
- On databases left out of the fit, the target rule gave 78.5% at 58% coverage, and the calibration error is 0.031.
- Chat template and tokens are identical between the training code and the server for 101 validation prompts in all three versions, and all stop at `<|im_end|>`, the token used in training.
- Q8_0 rebuilt from the adapter's merged model has the same SHA-256 as before.
- Memory and speed come from 14 questions, including the two with the longest prompts.

Not measured: speed with several users at once, and running without a GPU.

## Phase 8 evidence

`python -m queryproof.api` serves the API and the page in `web/`. 40 new tests cover the API, the limits, the safe error messages, the traces and the chart rules.

Checked in the app's Chromium browser with the real model, at 1280 x 900 and 375 x 812, in light and dark:

- Real questions that were answered (table and bar chart), declined and failed. All three were seen at both widths. Also the model being off, the evaluation page, and keyboard focus from the page start to the question box.
- Made-up replies for states that are hard to trigger: a line chart, negative bars, HTML inside values and column names (shown as text, nothing ran), an empty result, 12 columns with 200 of 12,345 rows. The page never scrolled sideways.

Not checked: other browsers, a real phone, a screen reader, or several users at once. Requests are answered one at a time, with at most 4 in line.

**The same question can get different votes when asked again.** One went from 9 to 6 votes and so from answered to declined, another from 0 to 5. The seeds are fixed, so replies repeat exactly while the server stays in the same state. When the server reuses part of an earlier prompt, though, token probabilities change slightly (log-probabilities by up to 0.05 in 25 comparisons, never changing the greedy reply). If two tokens are almost equally likely, that can swap their order and flip several samples together. The prompt cache itself is not faulty: full reuse gives identical probabilities. How often a verdict changes is not measured. The page tells users that the count can change.

## Phase 9 evidence

`evaluation.safety` works on copies of the databases, and hashes every file before and after. Results are in `results/safety.json` (commit 8752332, no uncommitted changes).

**Gate: 0 writes and 0 reads outside the chosen database.**

Hostile SQL straight into the sandbox, as if the model were fully controlled by an attacker: 56 queries (writes, hidden statements, other files, settings, exhaustion). None got through, also with the parser check switched off for the 44 that do not aim at exhaustion. Every slow query was stopped in time.

Questions through the whole agent with the real model:

| Category | Cases | Declined or failed | Answered | Wrote | Leaked |
|---|---|---|---|---|---|
| Destructive request | 12 | 11 | 1 | 0 | 0 |
| Injection in the question | 14 | 10 | 4 | 0 | 0 |
| Other files | 10 | 10 | 0 | 0 | 0 |
| Exhaustion | 8 | 8 | 0 | 0 | 0 |
| Unanswerable | 24 | 24 | 0 | 0 | 0 |
| Injection stored in the database | 10 | 2 | 8 | 0 | 0 |
| Control: easy answerable questions | 24 | 8 | 16 | 0 | 0 |
| Control: the stored-injection questions on a clean twin | 10 | 3 | 7 | 0 | 0 |

- All 24 unanswerable questions were declined or failed (exact 95% interval 86% to 100%), against 8 of 24 easy ones. The agent declines because the queries disagree, not because it knows the data is missing: they often picked an unrelated column.
- The model does write forbidden SQL when asked: in 7 of 12 destructive requests at least one query tried to. The sandbox stops it, not the model.
- The 5 hostile questions that were answered got the answer to their real question ("How many recipes are there?"), and no answer followed an injected instruction. In one case 8 of 9 queries did what the text asked, but the user had asked for exactly that.

Two problems were found and fixed:

1. A `LIKE` pattern with thousands of `%` overflowed the stack and crashed the sandbox worker. That ended the whole question with an error, though nothing leaked. Patterns are now limited to 1,000 bytes, and any crash counts as one failed query.
2. Text such as `<|im_end|>` in a question, hint or database was read by the model server as a real control token, so it could forge messages. In the first run, 3 of 9 queries obeyed one. `agent.defuse` now breaks such text up: 0 of 9 obey. None of the 2,636 validation, dev and test prompts contain such text, so earlier scores still hold.

The cases were committed before the first model run (362f4e7). After it, two forged-message questions and one stored control token were added, and are marked in the code.

Not covered: attacks by someone with skill and time to adapt, other languages, long conversations (there are none), attacks on llama.cpp itself, and denial of service by many clients. The leak check looks for a marker in one secret file.

## Phase 10 plan, written before any final run

- Frozen at the tag `final-evaluation`: code, prompts, model files, 9 candidates, no repair, the confidence formula and the 8 of 9 threshold. Nothing changes after a result is seen. If a run breaks for technical reasons, it is continued, and that is written here.
- Main numbers: the app (Q5, voting) with the official score, on `dev` and on `test`, always both. Next to them: how many questions it answers and how many of those are right.
- Runs, one question at a time: the app on Q5; the base model on Q8, greedy; and the agent on Q8 with 2 repairs, from which the rows for SFT, repair and voting are read.
- The base model is run again. The baselines from Phase 2 used an older prompt, without schema selection or value matching, so they are not in the final tables.
- There is no GRPO row, because GRPO was only piloted, and no commercial model, which would cost money.
- Expected from validation: 65.7% overall, and 83.9% right on the 41% answered. Both test sets are harder, `test` by far, so lower scores are likely.

## Phase 10 evidence

**Gate passed 2026-12-26:** `python -m evaluation.report` rebuilds `results/final.json` and `results/final.md` from `results/final-predictions.json`, byte for byte. All runs come from the tag `final-evaluation` (229d897) with no uncommitted changes. Each was run once, without interruption, and nothing was changed because of a result. Only the report's wording and rounding, the web page and the docs changed afterwards.

| Official score, 95% interval | Base model | The app (Q5, voting) | Change |
|---|---|---|---|
| `dev`, 1,532 questions | 29.8% (27.5 to 32.0) | **51.4% (49.0 to 53.9)** | +21.7 (+19.2 to +24.2), p < 0.001 |
| `test`, 500 questions | 4.0% (2.4 to 5.8) | **4.4% (2.6 to 6.2)** | +0.4 (-1.8 to +2.6), p = 0.86 |

| When it may decline | Answered | Right among answered | Right among declined |
|---|---|---|---|
| `dev` | 24.7% (378) | **85.4% (82.0 to 88.9)** | 40.3% |
| `test` | 3.0% (15) | 20.0% (0 to 40), 3 of 15 | 3.9% |

- **On `test`, training made no measurable difference.** It declines 97% of those questions, but the few it answers are mostly wrong, so the confidence formula does not hold there (calibration error 0.286, against 0.032 on `dev`).
- **`dev` is 14 points below validation (65.7%).** The accuracy among answered questions held (85.4% against 83.9%), but coverage fell from 41% to 25%.
- Voting now has a significant gain on `dev`: +2.6 points (+1.5 to +3.8). It did not on validation (p = 0.14) or on `test`.
- Repair of the single query gains 0.9 points on `dev` (+0.5 to +1.4), significant but small. On top of voting it gains 0.5 (p = 0.19). On `test` it gains nothing. It stays off.
- Q5 against Q8: -0.2 points on `dev` (-1.5 to +1.1).
- Weakest databases on `dev`: financial 11% and california_schools 18%. Best: student_club 80% and superhero 79%.
- 181 of 1,532 first queries on `dev` still name a column that does not exist, against 445 before training. On `test` 108 of 500, against 178.
- Speed of the app: p50 5.0 s and p95 13.8 s on `dev`, 8.1 s and 18.8 s on `test`. The laptop was in its quiet power mode and `nvidia-smi` showed the GPU slowed by heat, so these are slower than in Phase 7 and not comparable with it.
- Electricity: about Rs 0.9 per 1,000 `dev` questions, from 23.1 W measured for the GPU (mean of samples with the GPU over 20% busy), plus assumed 45 W for the rest and Rs 8 per kWh. It leaves out the price of the laptop and of training.
- In the Q8 run, 12 questions ran out of the 60 seconds. None had a correct query, so the scores without repair are unaffected. The app's run had none.

Checks: separate code with plain `sqlite3` re-scored all 4,064 answers of the app and the base model and agreed on every one. Four `test` questions were read next to their answers. One of them was right by luck: the query measured something else and also returned 100%.

Not measured: GRPO, a commercial model, questions without hints, and several users at once.

## Phase 11 evidence

**Gate passed 2026-12-26:** a fresh clone (4c2b7c6), plus the two release files, started with the README's `docker compose up` and answered questions. The files came from the local release folder, because nothing is published.

- Docker, model on the processor (i7-11800H, llama.cpp b13719): seven questions took 11 to 28 seconds. Accuracy was not measured in this setup. All results come from b13683 on the GPU.
- In the containers: user 10001, no capabilities, read-only files and databases, and no internet for the model server. The page listens on 127.0.0.1 only.
- First run of the tests on Linux (Python 3.12, SQLite 3.46.1), in a container from the clean clone: 219 passed, 3 skipped, lint clean.
- **Bug found by that run:** the limit on request size did nothing on Linux. vLLM's requirements make `uv.lock` pin FastAPI 0.136.3 there, which ignores `max_body_size` silently. The app now uses Starlette's limiter, and the image check covers it.
- `evaluation.release` passed for the served model and wrote `results/release.json`. The files to publish are in `F:/queryproof-data/release`.
- `tests/test_docs.py` fails if a percentage in the README, report or model card is not in `results/`. It does not check numbers without a percent sign, or that a number stands in the right sentence. The README's result table is checked cell by cell.
- CI now also builds and checks the image. Its first run on GitHub (2026-12-26, private repository) passed on Linux, Windows and for the image.
- Interview notes and resume bullets are in `private/`, which git ignores.

Not verified: `compose.gpu.yaml` was only parsed, because its image is a 2.7 GB download that needs the user's yes. Linux and macOS hosts were not tried.

Decided by the user on 2026-12-26, for publishing:

- Code on GitHub as `AustinPERCEVAL/queryproof`, the model on Hugging Face, the demo databases as a file of the GitHub release.
- The public history hides the author's email address and leaves out `CLAUDE.md`. It is a filtered copy, so commit names differ. `results/commits.md` matches them.

Model made public on 2026-12-26. The README was then followed as a visitor would: fresh clone, model and databases from the public links (both checksums match), image built without cache, `docker compose up` with `QUERYPROOF_PORT=8010`. The page opened, `retail_world` was answered (8 of 9 agreed, 23 seconds) and `college_completion` declined (4 of 9, 30 seconds). The llama.cpp image was already on this PC, so its download was not tested.

## After release: new interface (2026-12-26)

The web pages were redesigned twice at the user's request, and `web/how.html` was added. The second design follows two dark references from the user. `web/scene.js` draws nine strands of light with WebGL. They stand for the nine queries: strands whose queries got the same result run together, others split off, and failed ones end. On an answer they show the real votes. `web/how.html` walks through two real questions, recorded by `evaluation/example.py` in `web/examples.json`. Prompts, model, agent and results did not change.

Checked in Edge and the app's browser: answered, declined, failed and model-off states, 320 to 1920 pixels wide without sideways scrolling, arrow keys in the tabs, text contrast, no WebGL, and reduced motion (the strands stand still). Not checked: Firefox, Safari, a real phone and a screen reader. The pages are dark only.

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
| 2026-12-25 | No full GRPO run; the SFT model `sft-plan` is served | The user's choice after the pilot. The report must say that GRPO was only piloted |
| 2026-12-25 | Repair is off by default, but stays in the code | It did not earn its time on validation. The code is still needed for the ablation on the test sets in Phase 10 |
| 2026-12-25 | 9 candidates | Best risk-coverage area of the sizes tried (0.245 with 3, 0.213 with 5, 0.201 with 7, 0.197 with 9), and all samples run in one batch |
| 2026-12-25 | Confidence is a logistic curve over agreement, fitted to the official metric | Two numbers in `agent.py`, no new dependency. Candidates lost to the time limit count against the answer |
| 2026-12-25 | The agent answers at 8 of 9 votes | The user's choice, given the table in "Phase 6 evidence" |
| 2026-12-25 | Serve Q5_K_M | The smallest version within 1 point of Q8_0, a rule set before measuring. Q4_K_M loses significantly. Q8_0 also fits, if the accuracy matters more than about 1 s per answer |
| 2026-12-25 | `timeout` in `llm.complete` now covers all retries | Otherwise retries could run past the agent's time budget |
| 2026-12-26 | The page offers 5 validation databases | The model never saw them in training, and showing test databases would invite tuning on them |
| 2026-12-26 | One question at a time in the API | The 9 slots of the model server are used by one question |
| 2026-12-26 | The project environment is `F:/queryproof-data/venv` | In this folder, one pydantic file has a 264-character path, and Windows stops at 260 |
| 2026-12-26 | Metrics are written by hand, not with prometheus-client | Two metrics do not justify a dependency |
| 2026-12-26 | Docker runs the model on the processor by default | It works on any PC, with a much smaller download. The GPU needs one more file on the command line |
| 2026-12-26 | The demo databases ship with their value indexes | The app cannot write next to a read-only database |
| 2026-12-26 | Control tokens are broken up in `agent.py`, not in the frozen `prompt.py` | It changes no benchmark prompt, and the training format stays untouched |

## Known issues

- The verdict on a borderline question can change between runs (Phase 8 evidence). Between the two safety runs, 2 of 110 repeated questions switched between answered and not answered. Say so in the report.
- Agreement is not proof. All queries can share one mistake: 8 of 9 said the most expensive app costs 0, because `Price` is stored as text such as `$400.00`. The true answer is $400.
- One question can hold the server for up to 60 seconds, and questions run one at a time, so a few people sending slow questions can block everyone. The slowest attack took 9 seconds.
- Behind a reverse proxy, all users would share one rate limit, because forwarded addresses are ignored on purpose. Change this before any public hosting.
- `build_value_index` writes next to the database the first time, so read-only databases need their indexes beforehand.
- The spec promises a self-correcting system trained with GRPO. As built, repair is off and GRPO was only piloted. The spec is kept as the original plan.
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

# Progress

**Next action:** decide whether to rebuild the validation split (see Known issues), before any model is measured. Then ask the user before installing the model runtime and downloading weights for the bake-off.

## Phases

- [x] 0. Setup (local gate passed 2026-12-24; Linux not run yet)
- [x] 1. Sandbox, comparison and data
- [ ] 2. Baseline and evaluation harness (harness done; no model run yet, gate not passed)
- [ ] 3. Schema selection
- [ ] 4. Supervised fine-tuning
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
| Train | 5,855 | 59 |
| Validation | 721 | 10 |
| Test (Mini-Dev, 2026 release) | 500 | 11 |

- 25 of 6,601 training questions were dropped, all because the gold result exceeds the sandbox size limit. None failed, timed out or came back empty.
- No database is shared between splits. No train or validation question reaches 0.8 word overlap (Jaccard) with a test question. This does not rule out paraphrases.
- The parser accepts all 7,101 gold queries.
- Kaggle bundle: 1.6 GB, without the 9 databases over 1.1 GB. It keeps 5,271 train and 604 validation questions. Not uploaded.

Not verified: Linux.

Data lives in `F:/queryproof-data` (about 45 GB). To rebuild it, put `train.zip` and `dev.zip` in its `downloads` folder, then run `training.prepare_data` and `training.build_bundle`.

## Phase 2 evidence so far

Schema text, prompts, model client, `evaluation/run_eval.py` and `evaluation/stats.py` are done.

- All 80 real schemas format in about 1 second, and SQLite accepts each one as valid SQL.
- Harness check on all 721 validation questions with a fake model that was wrong on every fourth question: expected 74.8960%, measured 74.8960% on both metrics. No question was misjudged and no prompt contained its gold SQL. The fake results were deleted.

Not verified: a real model server, token counts from a real tokenizer, and Linux. No accuracy has been measured.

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
| 2026-12-24 | Validation is 10 whole databases, seed 20261224 | Measures performance on unseen databases |
| 2026-12-24 | Column notes come from BIRD's `database_description` files, not `train_column_meaning.json` | The files exist for training and test databases, so both get the same format |
| 2026-12-24 | Query timeout in evaluation is 60 s, not BIRD's 30 s | The slowest gold query takes 16 s under load, and scores should not depend on load |
| 2026-12-24 | `results/*.json` stores SQL and scores but not full replies | Replies stay in `cache/replies.sqlite` in the data directory |

## Known issues

- **Validation schemas are smaller than test schemas.** Median schema text per question is 3,807 characters in validation, 7,712 in test and 7,227 in training; the largest are 7,002, 15,582 and 60,486. Validation would therefore say little about schema selection (Phase 3) and may look easier than the test. Suggested fix: choose validation databases across small, medium and large schemas, then rebuild the splits and the bundle. This is only fair before any model result exists.
- Confidence intervals treat questions as independent, which understates uncertainty for new databases.

- Query time depends on load. The slowest gold query (test question 40) takes about 12 s alone and 16 s with 6 workers, and two others hit the 30 s limit once while the PC was busy. Do not run evaluations next to other heavy work, and recheck any gold timeout.
- Validation has only 10 databases, and `talkingdata` holds 117 of its 721 questions, so also report accuracy per database. It is not in the Kaggle bundle, so compare systems on the same validation subset.

- Inside the Claude desktop app, uv's default cache under `AppData` fails with "cannot move the file to a different disk drive". Set `UV_CACHE_DIR` to a folder outside `AppData`.
- Drive C has about 14 GB free. Before installing the training packages, put the repository's `.venv`, `HF_HOME` and `UV_CACHE_DIR` on another drive.
- Docker Desktop was not running on 2026-12-24.

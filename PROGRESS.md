# Progress

**Next action:** the data half of Phase 1. Ask the user which drive to use (D or F) and get approval for the 8.9 GB `train.zip` download first.

## Phases

- [x] 0. Setup (local gate passed 2026-12-24; Linux not run yet)
- [ ] 1. Sandbox, comparison and data (sandbox and comparison done; data not started, gate not passed)
- [ ] 2. Baseline and evaluation harness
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

Not verified: Linux, real BIRD databases, and the gate itself (gold against gold on Mini-Dev). Check then whether sqlglot rejects any valid gold query, and whether the limits (30 s, 100,000 rows, 50 MB, 512 MB heap) fit the gold results.

## Decisions

| Date | Decision | Reason |
|---|---|---|
| 2026-12-24 | torch 2.14.0 and transformers 5.25.1 everywhere, not the newest releases | vLLM 0.35.0 requires torch 2.14.0 and transformers below 5.26 |
| 2026-12-24 | Windows torch comes from the PyTorch cu130 index | PyPI's Windows wheels are CPU-only |
| 2026-12-24 | vLLM is a separate, Linux-only dependency group | It has no Windows build and is used on Kaggle only |
| 2026-12-24 | Sandbox functions use a denylist (`load_extension`, `fts3_tokenizer`), not an allowlist | Python's SQLite has no file-access functions, and an allowlist would reject valid queries |
| 2026-12-24 | Result over a size limit gets status `too_large` and never counts as a match | A partial result must not be compared as if complete |
| 2026-12-24 | Strict comparison requires column order, and row order when gold has a top-level ORDER BY | Column order follows the official rule. Ties in ORDER BY may be judged too harshly; review in Phase 2 |

## Known issues

- Inside the Claude desktop app, uv's default cache under `AppData` fails with "cannot move the file to a different disk drive". Set `UV_CACHE_DIR` to a folder outside `AppData`.
- Drive C has about 14 GB free. Before Phase 1 data or the training packages, put data, `HF_HOME` and `UV_CACHE_DIR` on a drive with at least 80 GB free.
- Docker Desktop was not running on 2026-12-24.

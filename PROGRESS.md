# Progress

**Next action:** Phase 1, starting with the SQL sandbox and result comparison. Neither needs a download.

## Phases

- [x] 0. Setup (local gate passed 2026-12-24; Linux not run yet)
- [ ] 1. Sandbox, comparison and data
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

## Decisions

| Date | Decision | Reason |
|---|---|---|
| 2026-12-24 | torch 2.14.0 and transformers 5.25.1 everywhere, not the newest releases | vLLM 0.35.0 requires torch 2.14.0 and transformers below 5.26 |
| 2026-12-24 | Windows torch comes from the PyTorch cu130 index | PyPI's Windows wheels are CPU-only |
| 2026-12-24 | vLLM is a separate, Linux-only dependency group | It has no Windows build and is used on Kaggle only |

## Known issues

- Inside the Claude desktop app, uv's default cache under `AppData` fails with "cannot move the file to a different disk drive". Set `UV_CACHE_DIR` to a folder outside `AppData`.
- Drive C has about 14 GB free. Before Phase 1 data or the training packages, put data, `HF_HOME` and `UV_CACHE_DIR` on a drive with at least 80 GB free.
- Docker Desktop was not running on 2026-12-24.

# Runs on the test sets

`test` is BIRD Mini-Dev, 2026 release (500 hard questions). `dev` is the standard BIRD dev set, 2025-11-06 release (1,532 usable questions), added on 2026-12-24 after the 2.6% baseline on `test` was known.

`evaluation/run_eval.py` adds a line for every full run. No decision may be based on these runs.

- 2026-12-24T07:33:06+00:00 `test-base` (test): qwen3.5-2b-q8 at 1b04acba824817554f4ce23639bc8495ff70453b8fcb047900c731521021f2c1, official 2.6%, commit 464e111
- 2026-12-24T09:26:40+00:00 `dev-base` (dev): qwen3.5-2b-q8 at 1b04acba824817554f4ce23639bc8495ff70453b8fcb047900c731521021f2c1, official 29.0%, commit 8184f16

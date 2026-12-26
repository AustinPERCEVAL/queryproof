# Runs on the test sets

`test` is BIRD Mini-Dev, 2026 release (500 hard questions). `dev` is the standard BIRD dev set, 2025-11-06 release (1,532 usable questions), added on 2026-12-24 after the 2.6% baseline on `test` was known.

`evaluation/run_eval.py` adds a line for every full run. The final runs of `evaluation.run_agent` were added from `results/final.json`. No decision may be based on these runs.

- 2026-12-24T07:33:06+00:00 `test-base` (test): qwen3.5-2b-q8 at 1b04acba824817554f4ce23639bc8495ff70453b8fcb047900c731521021f2c1, official 2.6%, commit 464e111
- 2026-12-24T09:26:40+00:00 `dev-base` (dev): qwen3.5-2b-q8 at 1b04acba824817554f4ce23639bc8495ff70453b8fcb047900c731521021f2c1, official 29.0%, commit 8184f16
- 2026-12-25T22:15:45+00:00 `final-dev-agent-q5_k_m` (dev): sft-plan-q5_k_m at c8f4702b95cde37fc61ecf55e5c86bd2c0def59f72e327c3cd53953c29e21733, official 51.4% with voting, commit 229d897
- 2026-12-26T00:51:16+00:00 `final-test-agent-q5_k_m` (test): sft-plan-q5_k_m at c8f4702b95cde37fc61ecf55e5c86bd2c0def59f72e327c3cd53953c29e21733, official 4.4% with voting, commit 229d897
- 2026-12-26T02:13:22+00:00 `final-dev-base-q8_0` (dev): qwen3.5-2b-q8_0 at 1b04acba824817554f4ce23639bc8495ff70453b8fcb047900c731521021f2c1, official 29.8%, commit 229d897
- 2026-12-26T03:07:10+00:00 `final-test-base-q8_0` (test): qwen3.5-2b-q8_0 at 1b04acba824817554f4ce23639bc8495ff70453b8fcb047900c731521021f2c1, official 4.0%, commit 229d897
- 2026-12-26T03:35:09+00:00 `final-dev-agent-q8_0` (dev): sft-plan-q8_0 at ffcc554d64325cbfab15044684683fadfbb68ccf648307777450b5500e329b72, official 52.1% with voting and repair, commit 229d897
- 2026-12-26T08:28:13+00:00 `final-test-agent-q8_0` (test): sft-plan-q8_0 at ffcc554d64325cbfab15044684683fadfbb68ccf648307777450b5500e329b72, official 4.0% with voting and repair, commit 229d897

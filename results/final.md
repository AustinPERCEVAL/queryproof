# Final evaluation

Official is BIRD's execution accuracy. Strict also checks repeated rows and, where the question asks for an order, row order. The two test sets must not be compared with each other or with other releases. GRPO was only piloted, so it has no row. Times are for one question at a time on an RTX 3050 Ti Laptop GPU with 4 GB, in the laptop's quiet power mode and slowed by its heat limit. Cost is electricity only: 23.1 W measured for the GPU, plus 45 W for the rest of the laptop and Rs 8 per kWh, both assumed. Rows with fewer queries are read out of the full agent run, stopping earlier, so the times of the two repair rows are upper bounds. Intervals treat questions as independent, which understates the uncertainty for a new database.

## BIRD dev, standard release of 2025-11-06 (1,532 questions)

| System | Official % | 95% CI | Strict % | Change, official | p | p50 s | p95 s | Rs per 1,000 |
|---|---|---|---|---|---|---|---|---|
| Base model | 29.8 | 27.5 to 32.0 | 26.8 |  |  | 1.6 | 5.3 | 0.3 |
| + fine-tuning (SFT) | 49.0 | 46.5 to 51.4 | 43.3 | +19.3 (+16.8 to +21.7) vs Base model | <0.001 | 2.5 | 6.2 | 0.5 |
| SFT + repair | 49.9 | 47.5 to 52.3 | 43.9 | +0.9 (+0.5 to +1.4) vs + fine-tuning (SFT) | <0.001 | 2.7 | 18.0 | 0.7 |
| SFT + voting | 51.6 | 49.2 to 54.1 | 45.1 | +2.6 (+1.5 to +3.8) vs + fine-tuning (SFT) | <0.001 | 6.0 | 17.0 | 1.1 |
| SFT + voting + repair | 52.1 | 49.7 to 54.6 | 45.6 | +0.5 (-0.1 to +1.0) vs SFT + voting | 0.189 | 8.3 | 36.3 | 1.7 |
| SFT + voting, Q5 (the app) | 51.4 | 49.0 to 53.9 | 46.0 | -0.2 (-1.5 to +1.1) vs SFT + voting | 0.841 | 5.0 | 13.8 | 0.9 |

When the app may decline (8 of 9 queries must agree):

| Score | Answered % | Right among answered % | 95% CI | Right among declined % | Calibration error |
|---|---|---|---|---|---|
| official | 24.7 | 85.4 | 82.0 to 88.9 | 40.3 | 0.032 |
| strict | 24.7 | 78.3 | 74.1 to 82.3 | 35.4 | 0.082 |

| Database | Questions | Base % | App % |
|---|---|---|---|
| california_schools | 89 | 1.1 | 18.0 |
| card_games | 190 | 35.3 | 51.1 |
| codebase_community | 186 | 48.9 | 64.0 |
| debit_card_specializing | 64 | 21.9 | 50.0 |
| european_football_2 | 128 | 36.7 | 56.2 |
| financial | 106 | 4.7 | 11.3 |
| formula_1 | 174 | 25.3 | 48.9 |
| student_club | 158 | 41.8 | 80.4 |
| superhero | 129 | 41.9 | 79.1 |
| thrombosis_prediction | 163 | 12.9 | 38.0 |
| toxicology | 145 | 31.7 | 44.1 |

| Difficulty | Questions | Base % | App % |
|---|---|---|---|
| challenging | 231 | 8.7 | 22.1 |
| moderate | 443 | 19.4 | 44.0 |
| simple | 858 | 40.8 | 63.2 |

## BIRD Mini-Dev, corrected release of 2026 (500 questions)

| System | Official % | 95% CI | Strict % | Change, official | p | p50 s | p95 s | Rs per 1,000 |
|---|---|---|---|---|---|---|---|---|
| Base model | 4.0 | 2.4 to 5.8 | 3.6 |  |  | 2.3 | 8.9 | 0.5 |
| + fine-tuning (SFT) | 3.6 | 2.0 to 5.2 | 3.0 | -0.4 (-2.4 to +1.6) vs Base model | 0.845 | 3.6 | 10.0 | 0.7 |
| SFT + repair | 3.6 | 2.0 to 5.2 | 3.0 | +0.0 (+0.0 to +0.0) vs + fine-tuning (SFT) | 1.000 | 4.1 | 29.2 | 1.4 |
| SFT + voting | 4.0 | 2.4 to 5.8 | 3.4 | +0.4 (-0.6 to +1.4) vs + fine-tuning (SFT) | 0.688 | 9.8 | 21.7 | 1.7 |
| SFT + voting + repair | 4.0 | 2.4 to 5.8 | 3.4 | +0.0 (+0.0 to +0.0) vs SFT + voting | 1.000 | 17.6 | 46.1 | 3.1 |
| SFT + voting, Q5 (the app) | 4.4 | 2.6 to 6.2 | 3.6 | +0.4 (-0.8 to +1.6) vs SFT + voting | 0.754 | 8.1 | 18.8 | 1.4 |

When the app may decline (8 of 9 queries must agree):

| Score | Answered % | Right among answered % | 95% CI | Right among declined % | Calibration error |
|---|---|---|---|---|---|
| official | 3.0 | 20.0 | 0.0 to 40.0 | 3.9 | 0.286 |
| strict | 3.0 | 13.3 | 0.0 to 33.3 | 3.3 | 0.294 |

| Database | Questions | Base % | App % |
|---|---|---|---|
| california_schools | 49 | 2.0 | 2.0 |
| card_games | 69 | 5.8 | 4.3 |
| codebase_community | 31 | 6.5 | 3.2 |
| debit_card_specializing | 14 | 7.1 | 0.0 |
| european_football_2 | 31 | 6.5 | 6.5 |
| financial | 46 | 4.3 | 4.3 |
| formula_1 | 55 | 5.5 | 3.6 |
| student_club | 37 | 2.7 | 13.5 |
| superhero | 50 | 2.0 | 2.0 |
| thrombosis_prediction | 86 | 2.3 | 2.3 |
| toxicology | 32 | 3.1 | 9.4 |

| Difficulty | Questions | Base % | App % |
|---|---|---|---|
| challenging | 460 | 3.0 | 3.7 |
| moderate | 32 | 12.5 | 12.5 |
| simple | 8 | 25.0 | 12.5 |

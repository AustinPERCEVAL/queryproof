# 50 failures of Qwen3.5-2B on validation

A random sample (seed 0) of the 382 questions that `val-qwen3.5-2b-base` got wrong under the official rule. Claude read each one and gave it one main cause, without a second reviewer, so treat the counts as approximate.

| Main cause | Count | Example |
|---|---|---|
| Wrong column, or a column taken from the wrong table | 12 | `year` read from a table that does not have it |
| Syntax: names with spaces left unquoted (8), functions SQLite lacks (2) | 10 | `c.Customer ID`, `YEAR(...)` |
| Missing or wrong join | 9 | `SELECT name FROM Credit`, but names are in `Person` |
| Wrong filter value | 6 | `'dairy products'` instead of `'Dairy Products'` |
| Wrong aggregation or grouping | 4 | An added `HAVING COUNT(*) = 8` |
| Suspected error in the gold query | 4 | The question asks for the winner, gold filters on `'Nominee'` |
| Misread question | 3 | Returned an extra column |
| Wrong table | 2 | `Award` instead of `Credit` |

Questions by cause (position in the sample, from 0):
column 2 3 6 15 16 18 23 32 33 38 42 44; syntax 0 1 4 5 10 13 26 39 40 47; join 7 11 12 14 17 20 21 29 30; filter 9 22 25 43 48 49; aggregation 19 24 27 35; gold 28 34 41 45; misread 8 31 37; table 36 46.

## What this suggests

- Half of all 382 failures never ran (132 errors, 57 rejected). Fine-tuning may fix these, and the repair step in Phase 6 will see the database error.
- Some BIRD hints are wrong: two say "not credited" is an empty string, but the data stores `'false'`. Showing real column values matters.
- If the gold error share (4 of 50) holds, roughly 30 of the 382 failures may not be the model's fault. This sample is too small for a precise figure.

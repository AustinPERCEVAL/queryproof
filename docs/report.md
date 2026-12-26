# QueryProof: a small text-to-SQL model that knows when not to answer

## Abstract

A query that fails is easy to notice. A query that runs and returns a wrong number is not. QueryProof turns questions into SQL with a 2B open model, runs nine versions of each query in a read-only sandbox, and answers only when at least eight agree. Fine-tuning with QLoRA and voting raised accuracy on the standard BIRD development set from 29.8% to 51.4%. When the system may decline, it answers 24.7% of those questions and is right on 85.4% of them. On the much harder BIRD Mini-Dev 2026 it fails: 4.4%, no better than before training. Everything runs on a laptop GPU with 4 GB of memory.

## 1. Questions

1. How much accuracy does each step add?
2. Can agreement between queries predict which answers are wrong?
3. What does shrinking the model for a 4 GB GPU cost?

The plan also asked how rewards compare in reinforcement learning, and how close the model comes to a large commercial one. The first was only piloted. The second would have cost money and was not measured.

## 2. Data

All questions and databases come from BIRD [1]. Test databases never appear in training or validation.

| Part | Questions | Databases | Used for |
|---|---|---|---|
| Training | 5,972 | 54 | Fine-tuning |
| Validation | 604 | 15 | Every decision |
| BIRD dev, release 2025-11-06 | 1,532 | 11 | Final test |
| BIRD Mini-Dev, 2026 release | 500 | The same 11 | Final test |

I ran every reference query. 25 training questions were dropped because their results were too large. Two of the 1,534 dev questions were left out: one reference query runs for over a minute, and one returns too many rows.

Benchmark labels are not perfect. Jin et al. [2] found annotation errors in 52.8% of the earlier Mini-Dev examples. This project uses the corrected release, whose remaining error rate I did not measure.

Mini-Dev was the only planned test set. The untrained model scored 2.6% on it, which left little room to measure progress, so I added BIRD dev **after seeing that score**. Both are always reported. They share databases, so they are not independent, and their scores must not be compared with each other.

## 3. Method

**Prompt.** The model sees the schema as `CREATE TABLE` text with column notes and a few example values. A search finds stored values that the question mentions. Schemas above 10,000 characters are cut to the most relevant columns. On validation this kept every needed column for 99.5% of questions.

**Fine-tuning.** Qwen3.5-2B was trained with QLoRA [3] (rank 16, 4-bit base) for two epochs, about 9 hours on two free T4 GPUs. The target is a short plan built by rules, followed by the reference SQL.

**Agent.** It writes one query without randomness and eight with, in the spirit of self-consistency [4]. It groups equal results and takes the largest group. The share of queries in that group is the confidence signal.

**Sandbox.** Each query runs in a separate process. A parser accepts one `SELECT` only, the database is opened read-only, and SQLite's authorizer blocks everything but reading. Time, memory and result size are limited.

**Scoring.** The official score is BIRD's execution accuracy: the result must hold the same set of rows. The strict score also checks repeated rows and, where asked, their order. Intervals are 95% bootstrap intervals, and paired tests compare systems on the same questions.

**Fair testing.** All settings were chosen on validation. Code, model and thresholds were then tagged in git, and each test ran once.

## 4. Results

### 4.1 What each step adds

BIRD dev, 1,532 questions. "Q8" and "Q5" are the 8-bit and 5-bit files.

| System | Official | Strict | Change, official | p95 time |
|---|---|---|---|---|
| Base model, Q8 | 29.8% | 26.8% | | 5.3 s |
| + fine-tuning | 49.0% | 43.3% | +19.3 points (+16.8 to +21.7) | 6.2 s |
| Fine-tuned + repair | 49.9% | 43.9% | +0.9 (+0.5 to +1.4) | 18.0 s |
| Fine-tuned + voting | 51.6% | 45.1% | +2.6 (+1.5 to +3.8) | 17.0 s |
| Fine-tuned + voting + repair | 52.1% | 45.6% | +0.5 over voting (-0.1 to +1.0) | 36.3 s |
| **Fine-tuned + voting, Q5 (the app)** | **51.4%** | 46.0% | -0.2 against Q8 (-1.5 to +1.1) | 13.8 s |

On Mini-Dev the same six systems score between 3.6% and 4.4%, and no difference between them is significant. [final.md](../results/final.md) has both tables in full.

### 4.2 Declining

| At 8 of 9 votes | Answered | Right among answered | Right among declined |
|---|---|---|---|
| Validation | 41.1% | 83.9% | |
| BIRD dev | 24.7% | 85.4% (82.0 to 88.9) | 40.3% |
| Mini-Dev | 3.0% (15 questions) | 20.0% | 3.9% |

I fixed a target of 80% on validation before seeing any result, and it held on BIRD dev. The cost is coverage: the app answers one question in four. On Mini-Dev it declines nearly everything, which is right, but 12 of the 15 answers it gives are wrong. **Agreement is only a useful signal on questions like those the model was trained on.**

### 4.3 Smaller files

On validation with a single query, the 5-bit file scored 64.2% against 65.1% for 8-bit, a difference that may be chance. It needs 2.2 GiB of GPU memory in place of 2.8. The 4-bit file lost 3.8 points and was rejected.

### 4.4 Speed and cost

On BIRD dev half of the answers took 5.0 seconds or less. The laptop was in its quiet mode and slowed by heat, so these times are pessimistic. Electricity costs roughly 1 rupee per 1,000 questions, assuming Rs 8 per kWh and 45 W for everything except the GPU.

### 4.5 Safety

56 hostile queries went straight into the sandbox, and 78 hostile or unanswerable questions went through the whole system. Nothing was written and nothing leaked. All 24 unanswerable questions ended without an answer, but so did 8 of 24 easy ones. The test found two weaknesses, both fixed: a search pattern that crashed the sandbox worker, and text in a question that could imitate the model's control tokens.

## 5. Where it goes wrong

- **Difficulty.** On BIRD dev the app gets 63.2% of simple, 44.0% of moderate and 22.1% of challenging questions right.
- **Database.** Accuracy runs from 11.3% on `financial` to 80.4% on `student_club`.
- **Invented columns.** The first query names a missing column in 181 of 1,532 questions, down from 445 before training.
- **Shared mistakes.** 28 of 240 unanimous answers were wrong. In one case, eight of nine queries said the most expensive app costs 0, because prices are stored as text such as `$400.00`.
- **Length.** The median reference query has 304 characters in Mini-Dev and 164 in the training and validation data. 30% of Mini-Dev queries use a `WITH` clause, against none there. This is my best explanation for the failure on Mini-Dev, but I did not test it.

## 6. What did not work

- **Repair.** Showing the model its error message made many queries run, but few became right. It was never trained to repair. On top of voting the gain is not significant, and it more than doubled the slowest times.
- **Reinforcement learning.** I built and tested GRPO [5] with a reward from running the SQL, the approach that Arctic-Text2SQL-R1 [6] reports good results with. A Kaggle pilot of 40 steps changed validation accuracy by +0.8 points (-1.0 to +2.6). A real run was projected at about 37 GPU hours, more than a week of free quota, so I stopped. This says nothing about whether GRPO would help.
- **Planning first.** The plan before the SQL gave 66.1% against 63.4% without it, which may be chance.

## 7. Limits

- One training run was done, so variation between runs is not known.
- The intervals treat questions as independent. With 11 test databases, the uncertainty for a new database is larger.
- Test questions came with hints. The trained model was not measured without them.
- Qwen3.5 may have seen BIRD during pretraining. The gain from fine-tuning is less exposed to this than the scores.
- Asking a borderline question again can change the verdict, because near-equal token choices depend on the server's state.
- No commercial model was run, so there is no claim about how this compares.

## 8. What I would do next

Train on longer, harder queries, since that is where the system fails. After that, a full GRPO run, and a small model that judges candidates: on validation, for 80% of questions at least one attempt was right, against 66.6% chosen by voting on the 8-bit file.

## References

1. Li et al. [Can LLM Already Serve as A Database Interface? A BIg Bench for Large-Scale Database Grounded Text-to-SQLs](https://arxiv.org/abs/2305.03111), 2023.
2. Jin et al. [Pervasive Annotation Errors Break Text-to-SQL Benchmarks and Leaderboards](https://arxiv.org/abs/2601.08778), 2026.
3. Dettmers et al. [QLoRA: Efficient Finetuning of Quantized LLMs](https://arxiv.org/abs/2305.14314), 2023.
4. Wang et al. [Self-Consistency Improves Chain of Thought Reasoning in Language Models](https://arxiv.org/abs/2203.11171), 2022.
5. Shao et al. [DeepSeekMath: Pushing the Limits of Mathematical Reasoning in Open Language Models](https://arxiv.org/abs/2402.03300), 2024. Introduces GRPO.
6. Yao et al. [Arctic-Text2SQL-R1: Simple Rewards, Strong Reasoning in Text-to-SQL](https://arxiv.org/abs/2505.20315), 2025.

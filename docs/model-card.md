---
license: apache-2.0
base_model: Qwen/Qwen3.5-2B
base_model_relation: finetune
datasets:
  - birdsql/bird23-train-filtered
language: en
tags: [text-to-sql, qlora, gguf]
---

# QueryProof sft-plan (Q5_K_M)

A 2B model that writes SQLite queries for questions in English. It is a QLoRA fine-tune of [Qwen3.5-2B](https://huggingface.co/Qwen/Qwen3.5-2B), stored as a 1.4 GB GGUF file for [llama.cpp](https://github.com/ggml-org/llama.cpp).

## Intended use

Drafting SQL over a known SQLite schema, inside a system that runs queries read-only and shows the SQL to a person. It was built and tested with the QueryProof agent, which asks for nine queries and answers only if at least eight give the same result.

Do not use a single reply unchecked for decisions, and do not run its output on a database that can be changed. When asked to delete data, it does write `DELETE` and `DROP` queries. The sandbox around it stops them, not the model.

## How to use it

The easiest way is the [QueryProof app](https://github.com/AustinPERCEVAL/queryproof#run-it), which includes the sandbox and the voting. To use the model alone, run it with `--reasoning off`. The prompt format must match training, so use `build_prompt` from the [QueryProof repository](https://github.com/AustinPERCEVAL/queryproof). The model replies with a short plan, then one query in a SQL code block.

## Training

| | |
|---|---|
| Data | 5,972 questions over 54 databases, from BIRD's filtered training set |
| Target | A rule-based plan (tables, joins, filters), then the reference SQL |
| Method | QLoRA, rank 16, alpha 32, 4-bit base, learning rate 1e-4, 2 epochs, 748 steps |
| Hardware | Two T4 GPUs on Kaggle, about 9 hours |

No database is shared between training, validation and test.

## Results

Share of questions whose result matches the reference (BIRD's execution accuracy), with 95% intervals. Hints were included.

| Data | Base model, one query | This model with voting | Right when it chooses to answer |
|---|---|---|---|
| Validation, 604 questions, used for choices | 37.6% | 65.7% | 83.9% of 41.1% |
| BIRD dev, 1,532 questions | 29.8% (27.5 to 32.0) | 51.4% (49.0 to 53.9) | 85.4% of 24.7% |
| BIRD Mini-Dev 2026, 500 questions | 4.0% (2.4 to 5.8) | 4.4% (2.6 to 6.2) | 20.0% of 3.0% |

The 4-bit version lost 3.8 points on validation and was rejected.

## Limitations

- On long questions that need complex SQL (Mini-Dev), it is no better than the base model.
- It often invents column names on large or oddly named schemas. The weakest test database was `financial`, at 11.3%.
- It is trained on English and SQLite only, with hints in most questions. Accuracy of this model without hints is not measured.
- Qwen3.5 may have seen BIRD during its own training. That would raise both the base and the trained scores.
- Only one training run was done, so differences between runs are not known.

## Licence

The weights are released under Apache 2.0, like the base model. The training data is from [BIRD](https://bird-bench.github.io), CC BY-SA 4.0.

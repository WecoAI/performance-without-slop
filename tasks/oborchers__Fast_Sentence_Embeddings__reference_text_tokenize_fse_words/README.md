# oborchers/Fast_Sentence_Embeddings: run time of `tokenize_fse_words`

Improve the run time (lower is better) of the code in `src/fse/_reference_text.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [oborchers/Fast_Sentence_Embeddings](https://github.com/oborchers/Fast_Sentence_Embeddings)
- **Original pull request:** [#166](https://github.com/oborchers/Fast_Sentence_Embeddings/pull/166): perf(_reference_text): 1.4x faster fse_words reference tokenizer
- **Base commit:** [`84176528eaf6`](https://github.com/oborchers/Fast_Sentence_Embeddings/commit/84176528eaf6bdf17bec1c3fdd3230177c36ce70)
- **Scored files:** `src/fse/_reference_text.py`
- **Functions the pull request changed** (a hint): `tokenize_fse_words`, `simple_lower`, `_token_chars`, `_runs`, `_parts`
- **Gain of the merged pull request on this task's workload:** 1.39x
- **Task sets:** `pws-full`
- **Licence:** GPL-3.0-only (the project's licence at this base commit). The project's licence files are in this folder (`LICENSE`, `NOTICE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.

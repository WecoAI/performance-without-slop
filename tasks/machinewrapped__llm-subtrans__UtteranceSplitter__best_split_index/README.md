# machinewrapped/llm-subtrans: run time of `UtteranceSplitter._best_split_index`

Improve the run time (lower is better) of the code in `PySubtrans/Transcription/UtteranceSplitter.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [machinewrapped/llm-subtrans](https://github.com/machinewrapped/llm-subtrans)
- **Original pull request:** [#552](https://github.com/machinewrapped/llm-subtrans/pull/552): perf(transcription): 11x faster _best_split_index for long utterances
- **Base commit:** [`e82a058993f4`](https://github.com/machinewrapped/llm-subtrans/commit/e82a058993f40e5c9e0f1ab1fb4539bbfba4426a)
- **Scored files:** `PySubtrans/Transcription/UtteranceSplitter.py`
- **Functions the pull request changed** (a hint): `UtteranceSplitter._best_split_index`
- **Gain of the merged pull request on this task's workload:** 10.81x
- **Task sets:** `pws-full`
- **Licence:** MIT. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.

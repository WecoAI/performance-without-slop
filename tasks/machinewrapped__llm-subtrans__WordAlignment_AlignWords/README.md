# machinewrapped/llm-subtrans: run time of `AlignWords`

Improve the run time (lower is better) of the code in `PySubtrans/Transcription/WordAlignment.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [machinewrapped/llm-subtrans](https://github.com/machinewrapped/llm-subtrans)
- **Original pull request:** [#549](https://github.com/machinewrapped/llm-subtrans/pull/549): perf(transcription): 12.9x faster AlignWords on 10 min transcript chunks
- **Base commit:** [`e82a058993f4`](https://github.com/machinewrapped/llm-subtrans/commit/e82a058993f40e5c9e0f1ab1fb4539bbfba4426a)
- **Scored files:** `PySubtrans/Transcription/WordAlignment.py`
- **Functions the pull request changed** (a hint): `AlignWords`
- **Gain of the merged pull request on this task's workload:** 12.72x
- **Task sets:** `pws` (the main set) and `pws-full`
- **Difficulty:** hard
- **Licence:** MIT. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.

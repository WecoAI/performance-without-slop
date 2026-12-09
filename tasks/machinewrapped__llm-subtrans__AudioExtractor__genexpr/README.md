# machinewrapped/llm-subtrans: run time of `AudioExtractor.IsSilent`

Improve the run time (lower is better) of the code in `PySubtrans/Transcription/AudioExtractor.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [machinewrapped/llm-subtrans](https://github.com/machinewrapped/llm-subtrans)
- **Original pull request:** [#548](https://github.com/machinewrapped/llm-subtrans/pull/548): perf(transcription): 1.47x faster IsSilent peak scan (silence gate test)
- **Base commit:** [`10687712bea2`](https://github.com/machinewrapped/llm-subtrans/commit/10687712bea2e8b77511584b0bf14a674cd3eed7)
- **Scored files:** `PySubtrans/Transcription/AudioExtractor.py`
- **Functions the pull request changed** (a hint): `AudioExtractor.IsSilent`, `_read_pcm16`
- **Gain of the merged pull request on this task's workload:** 1.56x
- **Task sets:** `pws-full`
- **Licence:** MIT. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.

# lhotse-speech/lhotse: peak allocated memory of `LilcomChunkyReader.read`

Improve the peak allocated memory (lower is better) of the code in `lhotse/features/io.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [lhotse-speech/lhotse](https://github.com/lhotse-speech/lhotse)
- **Original pull request:** [#1661](https://github.com/lhotse-speech/lhotse/pull/1661): perf(features): stream lilcom chunks -- 10.5% less peak memory
- **Base commit:** [`3a4f0971f4f0`](https://github.com/lhotse-speech/lhotse/commit/3a4f0971f4f05c3d012e36b85097ddb5cb235c33)
- **Scored files:** `lhotse/features/io.py`
- **Functions the pull request changed** (a hint): `LilcomChunkyReader.read`
- **Gain of the merged pull request on this task's workload:** 1.12x
- **Task sets:** `pws-full`
- **Licence:** Apache-2.0. The project's licence files are in this folder (`LICENSE`, `NOTICE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.

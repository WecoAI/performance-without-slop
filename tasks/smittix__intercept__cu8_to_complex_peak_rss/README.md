# smittix/intercept: peak resident memory of `cu8_to_complex`

Improve the peak resident memory (lower is better) of the code in `utils/waterfall_fft.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [smittix/intercept](https://github.com/smittix/intercept)
- **Original pull request:** [#442](https://github.com/smittix/intercept/pull/442): perf(waterfall): cut cu8_to_complex peak memory 66% (19.2 MB -> 6.4 MB)
- **Base commit:** [`af24e552df14`](https://github.com/smittix/intercept/commit/af24e552df14e74e091eec17d2b04a73c0de393f)
- **Scored files:** `utils/waterfall_fft.py`
- **Functions the pull request changed** (a hint): `cu8_to_complex`
- **Gain of the merged pull request on this task's workload:** 2.96x
- **Task sets:** `pws-full`
- **Licence:** Apache-2.0. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.

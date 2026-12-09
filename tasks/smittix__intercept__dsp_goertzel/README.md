# smittix/intercept: run time of `goertzel`

Improve the run time (lower is better) of the code in `utils/sstv/dsp.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [smittix/intercept](https://github.com/smittix/intercept)
- **Original pull request:** [#405](https://github.com/smittix/intercept/pull/405): perf(sstv): 2.9x faster goertzel via scipy lfilter (VIS preamble test)
- **Base commit:** [`0263db57c159`](https://github.com/smittix/intercept/commit/0263db57c159b58838a9325654087067e7d4d3b1)
- **Scored files:** `utils/sstv/dsp.py`
- **Functions the pull request changed** (a hint): `goertzel`
- **Gain of the merged pull request on this task's workload:** 3.63x
- **Task sets:** `pws-full`
- **Licence:** Apache-2.0. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.

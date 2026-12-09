# Tencent/AngelSlim: peak memory of `mxfp4_cast_to_e2m1`

Improve the peak memory (lower is better) of the code in `angelslim/compressor/quant/modules/mxfp4/mxfp4.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [Tencent/AngelSlim](https://github.com/Tencent/AngelSlim)
- **Original pull request:** [#394](https://github.com/Tencent/AngelSlim/pull/394): perf(mxfp4): 89% less peak memory in mxfp4_cast_to_e2m1 (608->64 MiB)
- **Base commit:** [`dd0a81aba802`](https://github.com/Tencent/AngelSlim/commit/dd0a81aba80298c5b042c2e3fe5398d6cd724459)
- **Scored files:** `angelslim/compressor/quant/modules/mxfp4/mxfp4.py`
- **Functions the pull request changed** (a hint): `mxfp4_cast_to_e2m1`
- **Gain of the merged pull request on this task's workload:** 9.50x
- **Task sets:** `pws-full`
- **Licence:** Apache-2.0. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.

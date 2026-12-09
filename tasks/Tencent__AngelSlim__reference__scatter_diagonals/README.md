# Tencent/AngelSlim: run time of `_scatter_diagonals`

Improve the run time (lower is better) of the code in `angelslim/compressor/sparsity/algorithms/minference/reference.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [Tencent/AngelSlim](https://github.com/Tencent/AngelSlim)
- **Original pull request:** [#393](https://github.com/Tencent/AngelSlim/pull/393): perf(minference): 4.1x faster vertical_and_slash slash-diagonal mask
- **Base commit:** [`44a066419a5d`](https://github.com/Tencent/AngelSlim/commit/44a066419a5d6293143092dfb08b3147e0b50ac2)
- **Scored files:** `angelslim/compressor/sparsity/algorithms/minference/reference.py`
- **Functions the pull request changed** (a hint): `_scatter_diagonals`, `vertical_and_slash_attention`
- **Gain of the merged pull request on this task's workload:** 4.39x
- **Task sets:** `pws` (the main set) and `pws-full`
- **Difficulty:** easy
- **Licence:** Apache-2.0. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.

# deeptime-ml/deeptime: peak resident memory of `*`

Improve the peak resident memory (lower is better) of the code in `src/deeptime/covariance/util/_moments.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [deeptime-ml/deeptime](https://github.com/deeptime-ml/deeptime)
- **Original pull request:** [#346](https://github.com/deeptime-ml/deeptime/pull/346): perf(covariance): weighted moments_XX peak memory 128 MB -> 0.8 MB
- **Base commit:** [`21789bd3d380`](https://github.com/deeptime-ml/deeptime/commit/21789bd3d3808c5c7c91a208302c22840ac82206)
- **Scored files:** `src/deeptime/covariance/util/_moments.py`
- **Functions the pull request changed** (a hint): `*`
- **Gain of the merged pull request on this task's workload:** 7.91x
- **Task sets:** `pws-full`
- **Licence:** LGPL-3.0. The project's licence files are in this folder (`LICENSE.txt`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.

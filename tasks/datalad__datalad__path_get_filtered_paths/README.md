# datalad/datalad: run time of `get_filtered_paths_`

Improve the run time (lower is better) of the code in `datalad/support/path.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [datalad/datalad](https://github.com/datalad/datalad)
- **Original pull request:** [#7986](https://github.com/datalad/datalad/pull/7986): perf(path): 3.4x faster get_filtered_paths_ (8000 paths, 20 filters)
- **Base commit:** [`3e10c97bca16`](https://github.com/datalad/datalad/commit/3e10c97bca1668b015f9a97b0aa17135f13eb927)
- **Scored files:** `datalad/support/path.py`
- **Functions the pull request changed** (a hint): `get_filtered_paths_`
- **Gain of the merged pull request on this task's workload:** 3.42x
- **Task sets:** `pws` (the main set) and `pws-full`
- **Difficulty:** medium
- **Licence:** MIT. The project's licence files are in this folder (`COPYING`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.

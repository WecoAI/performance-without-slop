# trailofbits/graphtage: run time of `_scan`

Improve the run time (lower is better) of the code in `graphtage/batch_distance.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [trailofbits/graphtage](https://github.com/trailofbits/graphtage)
- **Original pull request:** [#218](https://github.com/trailofbits/graphtage/pull/218): perf(batch_distance): reduce scan work -- 60% less time
- **Base commit:** [`afa9b34ce093`](https://github.com/trailofbits/graphtage/commit/afa9b34ce09327bcd37bb40e9e61ca97c1baa80d)
- **Scored files:** `graphtage/batch_distance.py`
- **Functions the pull request changed** (a hint): `_scan`
- **Gain of the merged pull request on this task's workload:** 2.50x
- **Task sets:** `pws` (the main set) and `pws-full`
- **Difficulty:** medium
- **Licence:** LGPL-3.0. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.

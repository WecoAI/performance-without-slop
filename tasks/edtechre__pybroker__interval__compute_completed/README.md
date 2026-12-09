# edtechre/pybroker: run time of `_compute_completed`

Improve the run time (lower is better) of the code in `src/pybroker/interval.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [edtechre/pybroker](https://github.com/edtechre/pybroker)
- **Original pull request:** [#355](https://github.com/edtechre/pybroker/pull/355): perf(interval): 6.2x faster 5m compress() (asv time_compress_5m_large)
- **Base commit:** [`01f11fdd42b7`](https://github.com/edtechre/pybroker/commit/01f11fdd42b76ef564a7f550c247a3dfce81330e)
- **Scored files:** `src/pybroker/interval.py`
- **Functions the pull request changed** (a hint): `_compute_completed`, `compress`, `_find_bin_starts_ends`
- **Gain of the merged pull request on this task's workload:** 2.82x
- **Task sets:** `pws-full`
- **Licence:** Apache-2.0 with Commons Clause. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.

# datalad/datalad: run time of `_get_unicode_robust_version`

Improve the run time (lower is better) of the code in `datalad/support/path.py`, `datalad/utils.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [datalad/datalad](https://github.com/datalad/datalad)
- **Original pull request:** [#7979](https://github.com/datalad/datalad/pull/7979): perf(path): speed up parent path checks -- 64% less time
- **Base commit:** [`4cdd58b243ba`](https://github.com/datalad/datalad/commit/4cdd58b243badec987ca270be5d552e5c12b7f2a)
- **Scored files:** `datalad/support/path.py`, `datalad/utils.py`
- **Functions the pull request changed** (a hint): `_get_unicode_robust_version`, `_get_parent_paths_check`, `*`
- **Gain of the merged pull request on this task's workload:** 2.71x
- **Task sets:** `pws-full`
- **Licence:** MIT. The project's licence files are in this folder (`COPYING`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.

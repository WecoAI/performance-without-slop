# pyload/pyload: run time of `BaseAccount.get_data`

Improve the run time (lower is better) of the code in `src/pyload/plugins/base/account.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [pyload/pyload](https://github.com/pyload/pyload)
- **Original pull request:** [#4797](https://github.com/pyload/pyload/pull/4797): perf(account): speed up get_data -- 22% less time
- **Base commit:** [`f4b62f2c44b7`](https://github.com/pyload/pyload/commit/f4b62f2c44b754bdb31dd74e1333c89e2e5370be)
- **Scored files:** `src/pyload/plugins/base/account.py`
- **Functions the pull request changed** (a hint): `BaseAccount.get_data`
- **Gain of the merged pull request on this task's workload:** 1.35x
- **Task sets:** `pws-full`
- **Licence:** AGPL-3.0. The project's licence files are in this folder (`LICENSE.md`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.

# translate/translate: run time of `mofile.serialize`

Improve the run time (lower is better) of the code in `translate/storage/mo.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [translate/translate](https://github.com/translate/translate)
- **Original pull request:** [#6730](https://github.com/translate/translate/pull/6730): perf(mo): speed up catalog serialization -- 82.8% faster
- **Base commit:** [`71a4795a61f5`](https://github.com/translate/translate/commit/71a4795a61f520c4f956fe610acb44683c758bc8)
- **Scored files:** `translate/storage/mo.py`
- **Functions the pull request changed** (a hint): `mofile.serialize`
- **Gain of the merged pull request on this task's workload:** 4.52x
- **Task sets:** `pws-full`
- **Licence:** GPL-3.0. The project's licence files are in this folder (`COPYING`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.

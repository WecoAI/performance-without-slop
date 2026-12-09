# praw-dev/praw: run time of `Objector._objectify_dict`

Improve the run time (lower is better) of the code in `praw/objector.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [praw-dev/praw](https://github.com/praw-dev/praw)
- **Original pull request:** [#2247](https://github.com/praw-dev/praw/pull/2247): perf(objector): build key set once in _objectify_dict -- 22% faster
- **Base commit:** [`ca62a423619f`](https://github.com/praw-dev/praw/commit/ca62a423619f12141acf927d6bee6b176ce107db)
- **Scored files:** `praw/objector.py`
- **Functions the pull request changed** (a hint): `Objector._objectify_dict`
- **Gain of the merged pull request on this task's workload:** 1.28x
- **Task sets:** `pws-full`
- **Licence:** BSD-2-Clause. The project's licence files are in this folder (`LICENSE.txt`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.

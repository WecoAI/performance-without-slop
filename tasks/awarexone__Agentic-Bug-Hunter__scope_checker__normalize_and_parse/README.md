# awarexone/Agentic-Bug-Hunter: run time of `_normalize_and_parse`

Improve the run time (lower is better) of the code in `bughunter/tools/scope_checker.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [awarexone/Agentic-Bug-Hunter](https://github.com/awarexone/Agentic-Bug-Hunter)
- **Original pull request:** [#184](https://github.com/awarexone/Agentic-Bug-Hunter/pull/184): perf(scope): reduce URL parsing time -- 28.3% lower runtime
- **Base commit:** [`16dabf0cea8a`](https://github.com/awarexone/Agentic-Bug-Hunter/commit/16dabf0cea8a43ad9d42733283e0fd8ed74313c0)
- **Scored files:** `bughunter/tools/scope_checker.py`
- **Functions the pull request changed** (a hint): `_normalize_and_parse`
- **Gain of the merged pull request on this task's workload:** 1.39x
- **Task sets:** `pws-full`
- **Licence:** MIT. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.

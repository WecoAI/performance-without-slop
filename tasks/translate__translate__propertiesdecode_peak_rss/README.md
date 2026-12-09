# translate/translate: peak resident memory of `propertiesdecode`

Improve the peak resident memory (lower is better) of the code in `translate/misc/quote.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [translate/translate](https://github.com/translate/translate)
- **Original pull request:** [#6692](https://github.com/translate/translate/pull/6692): perf(quote): copy text runs in propertiesdecode, 99.98% less peak memory
- **Base commit:** [`2d12e280cee7`](https://github.com/translate/translate/commit/2d12e280cee722a8aacf758a8a4066859e06a80a)
- **Scored files:** `translate/misc/quote.py`
- **Functions the pull request changed** (a hint): `propertiesdecode`
- **Gain of the merged pull request on this task's workload:** 4.11x
- **Task sets:** `pws-full`
- **Licence:** GPL-3.0. The project's licence files are in this folder (`COPYING`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.

# UKGovernmentBEIS/inspect_ai: run time of `src/inspect_ai/model/_model.py`

Improve the run time (lower is better) of the code in `src/inspect_ai/model/_model.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [UKGovernmentBEIS/inspect_ai](https://github.com/UKGovernmentBEIS/inspect_ai)
- **Original pull request:** [#4628](https://github.com/UKGovernmentBEIS/inspect_ai/pull/4628): perf(model): make tool-result media extraction linear in conversation length
- **Base commit:** [`1ad13560866f`](https://github.com/UKGovernmentBEIS/inspect_ai/commit/1ad13560866fbe70eb78bedbd09665612b4e096e)
- **Scored files:** `src/inspect_ai/model/_model.py`
- **Gain of the merged pull request on this task's workload:** 1.40x
- **Task sets:** `pws-full`
- **Licence:** MIT. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.

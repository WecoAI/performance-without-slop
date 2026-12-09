# domokane/FinancePy: run time of `Calendar.holiday_target`

Improve the run time (lower is better) of the code in `financepy/utils/calendar.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [domokane/FinancePy](https://github.com/domokane/FinancePy)
- **Original pull request:** [#448](https://github.com/domokane/FinancePy/pull/448): perf(calendar): TARGET holiday check without Date builds -- 2.7x faster
- **Base commit:** [`0b0dc17ab3bc`](https://github.com/domokane/FinancePy/commit/0b0dc17ab3bcdaa0a21ae73b734f2641c9e5cf41)
- **Scored files:** `financepy/utils/calendar.py`
- **Functions the pull request changed** (a hint): `Calendar.holiday_target`, `Calendar.easter_monday`
- **Gain of the merged pull request on this task's workload:** 2.61x
- **Task sets:** `pws-full`
- **Licence:** GPL-3.0. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.

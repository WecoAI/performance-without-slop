# domokane/FinancePy: run time of `vectorisation_helper`

Improve the run time (lower is better) of the code in `financepy/utils/date.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [domokane/FinancePy](https://github.com/domokane/FinancePy)
- **Original pull request:** [#432](https://github.com/domokane/FinancePy/pull/432): perf(date): skip Iterable check for Date operands (28% faster bonds)
- **Base commit:** [`d937b34748cf`](https://github.com/domokane/FinancePy/commit/d937b34748cf508344195d77e0fe7cb8bbb771c5)
- **Scored files:** `financepy/utils/date.py`
- **Functions the pull request changed** (a hint): `vectorisation_helper`, `Date.__gt__`, `Date.__lt__`, `Date.__ge__`, `Date.__le__`, `Date.__sub__`, `Date.__rsub__`, `Date.__eq__`
- **Gain of the merged pull request on this task's workload:** 1.43x
- **Task sets:** `pws-full`
- **Licence:** GPL-3.0. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.

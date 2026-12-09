# lululu811/zettaranc-skill: run time of `calculate_brick_value`

Improve the run time (lower is better) of the code in `modules/indicators/price_patterns/brick.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [lululu811/zettaranc-skill](https://github.com/lululu811/zettaranc-skill)
- **Original pull request:** [#36](https://github.com/lululu811/zettaranc-skill/pull/36): perf(brick): 2.3x faster calculate_brick_value (detect_all_strategies)
- **Base commit:** [`338c2b3e203f`](https://github.com/lululu811/zettaranc-skill/commit/338c2b3e203f906705556b1de3e0a932d8cfa0b7)
- **Scored files:** `modules/indicators/price_patterns/brick.py`
- **Functions the pull request changed** (a hint): `calculate_brick_value`
- **Gain of the merged pull request on this task's workload:** 2.28x
- **Task sets:** `pws-full`
- **Licence:** MIT. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.

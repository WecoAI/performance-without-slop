# LongxingTan/Time-series-prediction: run time of `EagerTrainer`

Improve the run time (lower is better) of the code in `tfts/training/trainer.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [LongxingTan/Time-series-prediction](https://github.com/LongxingTan/Time-series-prediction)
- **Original pull request:** [#97](https://github.com/LongxingTan/Time-series-prediction/pull/97): perf(trainer): compile EagerTrainer step -- 1.5x faster train loop
- **Base commit:** [`b4244b99e8c8`](https://github.com/LongxingTan/Time-series-prediction/commit/b4244b99e8c8672e9f9fa4bfaf3c0379ef79ac1b)
- **Scored files:** `tfts/training/trainer.py`
- **Functions the pull request changed** (a hint): `EagerTrainer`, `_output_tensor`
- **Gain of the merged pull request on this task's workload:** 1.47x
- **Task sets:** `pws-full`
- **Licence:** MIT. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.

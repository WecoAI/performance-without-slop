# hildensia/bayesian_changepoint_detection: run time of `online_changepoint_detection`

Improve the run time (lower is better) of the code in `bayesian_changepoint_detection/bayesian_models.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [hildensia/bayesian_changepoint_detection](https://github.com/hildensia/bayesian_changepoint_detection)
- **Original pull request:** [#114](https://github.com/hildensia/bayesian_changepoint_detection/pull/114): perf(online): fill the posterior by rows and transpose in place
- **Base commit:** [`5b7edb662e8c`](https://github.com/hildensia/bayesian_changepoint_detection/commit/5b7edb662e8cdc94a53a05b30959c8296fcbfe07)
- **Scored files:** `bayesian_changepoint_detection/bayesian_models.py`
- **Functions the pull request changed** (a hint): `online_changepoint_detection`
- **Gain of the merged pull request on this task's workload:** 1.06x
- **Task sets:** `pws-full`
- **Licence:** MIT. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.

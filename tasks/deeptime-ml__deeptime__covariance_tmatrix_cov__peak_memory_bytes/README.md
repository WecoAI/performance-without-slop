# deeptime-ml/deeptime: peak allocated memory of `tmatrix_cov`

Improve the peak allocated memory (lower is better) of the code in `src/deeptime/markov/tools/estimation/dense/covariance.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [deeptime-ml/deeptime](https://github.com/deeptime-ml/deeptime)
- **Original pull request:** [#347](https://github.com/deeptime-ml/deeptime/pull/347): perf(markov): normalize tmatrix_cov in place -- 49% less peak memory
- **Base commit:** [`b1b7006ad3db`](https://github.com/deeptime-ml/deeptime/commit/b1b7006ad3dbc502a305dc8f53d29d8a26d1ca2f)
- **Scored files:** `src/deeptime/markov/tools/estimation/dense/covariance.py`
- **Functions the pull request changed** (a hint): `tmatrix_cov`, `dirichlet_covariance`
- **Gain of the merged pull request on this task's workload:** 1.96x
- **Task sets:** `pws-full`
- **Licence:** LGPL-3.0. The project's licence files are in this folder (`LICENSE.txt`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.

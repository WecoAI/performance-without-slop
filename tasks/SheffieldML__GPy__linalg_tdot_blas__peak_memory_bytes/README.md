# SheffieldML/GPy: peak allocated memory of `tdot_blas`

Improve the peak allocated memory (lower is better) of the code in `GPy/util/linalg.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [SheffieldML/GPy](https://github.com/SheffieldML/GPy)
- **Original pull request:** [#1301](https://github.com/SheffieldML/GPy/pull/1301): perf(linalg): reduce Gram buffer copies -- 49.9% less peak memory
- **Base commit:** [`b616c842cd4a`](https://github.com/SheffieldML/GPy/commit/b616c842cd4a4d2ef91ae3d05eacabcd0069ded5)
- **Scored files:** `GPy/util/linalg.py`
- **Functions the pull request changed** (a hint): `tdot_blas`
- **Gain of the merged pull request on this task's workload:** 2.00x
- **Task sets:** `pws-full`
- **Licence:** BSD-3-Clause. The project's licence files are in this folder (`LICENSE.txt`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.

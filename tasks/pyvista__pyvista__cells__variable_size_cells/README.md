# pyvista/pyvista: run time of `_variable_size_cells`

Improve the run time (lower is better) of the code in `pyvista/core/utilities/cells.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [pyvista/pyvista](https://github.com/pyvista/pyvista)
- **Original pull request:** [#9478](https://github.com/pyvista/pyvista/pull/9478): perf(cells): Optimize ragged cell validation -- 2.1x faster
- **Base commit:** [`fbc11b5330a8`](https://github.com/pyvista/pyvista/commit/fbc11b5330a88ca7fbdf5806ede7edbb97de6157)
- **Scored files:** `pyvista/core/utilities/cells.py`
- **Functions the pull request changed** (a hint): `_variable_size_cells`
- **Gain of the merged pull request on this task's workload:** 2.14x
- **Task sets:** `pws-full`
- **Licence:** MIT. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.

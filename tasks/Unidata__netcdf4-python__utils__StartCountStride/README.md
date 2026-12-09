# Unidata/netcdf4-python: run time of `_StartCountStride`

Improve the run time (lower is better) of the code in `src/netCDF4/utils.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [Unidata/netcdf4-python](https://github.com/Unidata/netcdf4-python)
- **Original pull request:** [#1524](https://github.com/Unidata/netcdf4-python/pull/1524): perf(utils): 2-3x faster _StartCountStride (21% on MFDataset reads)
- **Base commit:** [`ca6f424b93c2`](https://github.com/Unidata/netcdf4-python/commit/ca6f424b93c2a1aafb4d7b620e12a7e5a6587574)
- **Scored files:** `src/netCDF4/utils.py`
- **Functions the pull request changed** (a hint): `_StartCountStride`
- **Gain of the merged pull request on this task's workload:** 1.25x
- **Task sets:** `pws` (the main set) and `pws-full`
- **Difficulty:** hard
- **Licence:** MIT. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.

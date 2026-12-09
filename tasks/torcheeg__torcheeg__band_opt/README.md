# torcheeg/torcheeg: run time of `BandSkewness.opt`

Improve the run time (lower is better) of the code in `torcheeg/transforms/numpy/band.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [torcheeg/torcheeg](https://github.com/torcheeg/torcheeg)
- **Original pull request:** [#322](https://github.com/torcheeg/torcheeg/pull/322): perf(BandSkewness): compute moments with numpy -- 19% faster test_concat
- **Base commit:** [`776f28680d2d`](https://github.com/torcheeg/torcheeg/commit/776f28680d2d54f09bcd0d37e1d96669e4393e00)
- **Scored files:** `torcheeg/transforms/numpy/band.py`
- **Functions the pull request changed** (a hint): `BandSkewness.opt`
- **Gain of the merged pull request on this task's workload:** 1.24x
- **Task sets:** `pws-full`
- **Licence:** MIT. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.

# chardet/chardet: run time of `_idf_table`

Improve the run time (lower is better) of the code in `src/chardet/models/_format.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [chardet/chardet](https://github.com/chardet/chardet)
- **Original pull request:** [#415](https://github.com/chardet/chardet/pull/415): perf(models): skip unused IDF entries -- 42% less roundtrip time
- **Base commit:** [`865f09baa683`](https://github.com/chardet/chardet/commit/865f09baa68378850af723db73707fb1bf3e084d)
- **Scored files:** `src/chardet/models/_format.py`
- **Functions the pull request changed** (a hint): `_idf_table`
- **Gain of the merged pull request on this task's workload:** 1.73x
- **Task sets:** `pws-full`
- **Licence:** 0BSD. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.

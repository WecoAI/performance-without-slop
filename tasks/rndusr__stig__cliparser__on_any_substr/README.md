# rndusr/stig: run time of `_on_any_substr`

Improve the run time (lower is better) of the code in `stig/utils/cliparser.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [rndusr/stig](https://github.com/rndusr/stig)
- **Original pull request:** [#298](https://github.com/rndusr/stig/pull/298): perf(cliparser): 1.46x faster _parse on mixed-quote command lines
- **Base commit:** [`b8a373d76e8d`](https://github.com/rndusr/stig/commit/b8a373d76e8d8b9d3c502f2e2936ebd334437a5c)
- **Scored files:** `stig/utils/cliparser.py`
- **Functions the pull request changed** (a hint): `_on_any_substr`, `_parse`
- **Gain of the merged pull request on this task's workload:** 1.56x
- **Task sets:** `pws` (the main set) and `pws-full`
- **Difficulty:** easy
- **Licence:** GPL-3.0. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.

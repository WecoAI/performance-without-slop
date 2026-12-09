# algorithmicsuperintelligence/openevolve: run time of `ProgramDatabase.save`

Improve the run time (lower is better) of the code in `openevolve/database.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [algorithmicsuperintelligence/openevolve](https://github.com/algorithmicsuperintelligence/openevolve)
- **Original pull request:** [#478](https://github.com/algorithmicsuperintelligence/openevolve/pull/478): perf(database): create the checkpoint programs directory once per save
- **Base commit:** [`411fb59c886c`](https://github.com/algorithmicsuperintelligence/openevolve/commit/411fb59c886c18704caaffb611e17cf9e7d824d2)
- **Scored files:** `openevolve/database.py`
- **Functions the pull request changed** (a hint): `ProgramDatabase.save`, `ProgramDatabase._save_program`
- **Gain of the merged pull request on this task's workload:** 1.42x
- **Task sets:** `pws-full`
- **Licence:** Apache-2.0. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.

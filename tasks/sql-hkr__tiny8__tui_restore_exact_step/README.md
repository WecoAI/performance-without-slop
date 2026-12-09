# sql-hkr/tiny8: run time of `CheckpointManager.restore_exact_step`

Improve the run time (lower is better) of the code in `src/tiny8/tui.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [sql-hkr/tiny8](https://github.com/sql-hkr/tiny8)
- **Original pull request:** [#46](https://github.com/sql-hkr/tiny8/pull/46): perf(tui): restore steps -- 8.8% less time
- **Base commit:** [`6b1967776c31`](https://github.com/sql-hkr/tiny8/commit/6b1967776c31837754c9a2607bc2a6c50fe1febf)
- **Scored files:** `src/tiny8/tui.py`
- **Functions the pull request changed** (a hint): `CheckpointManager.restore_exact_step`, `CheckpointManager.detect_loop`, `CheckpointManager.record`
- **Gain of the merged pull request on this task's workload:** 1.10x
- **Task sets:** `pws-full`
- **Licence:** MIT. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.

# datajuicer/data-juicer: run time of `ExpandMacroMapper`

Improve the run time (lower is better) of the code in `data_juicer/ops/mapper/expand_macro_mapper.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [datajuicer/data-juicer](https://github.com/datajuicer/data-juicer)
- **Original pull request:** [#1170](https://github.com/datajuicer/data-juicer/pull/1170): perf(expand_macro_mapper): process_batched 2.9x faster (592->202 ms)
- **Base commit:** [`687f71e0afa8`](https://github.com/datajuicer/data-juicer/commit/687f71e0afa8d62807c26ae9c1aa96dd46581eab)
- **Scored files:** `data_juicer/ops/mapper/expand_macro_mapper.py`
- **Functions the pull request changed** (a hint): `ExpandMacroMapper`
- **Gain of the merged pull request on this task's workload:** 2.92x
- **Task sets:** `pws` (the main set) and `pws-full`
- **Difficulty:** hard
- **Licence:** Apache-2.0. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.

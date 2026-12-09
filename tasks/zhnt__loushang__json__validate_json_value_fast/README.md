# zhnt/loushang: run time of `_validate_json_value_fast`

Improve the run time (lower is better) of the code in `src/loushang/foundation/json.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [zhnt/loushang](https://github.com/zhnt/loushang)
- **Original pull request:** [#864](https://github.com/zhnt/loushang/pull/864): perf(json): check scalars inline -- 23% faster journal decode
- **Base commit:** [`06a8033d6620`](https://github.com/zhnt/loushang/commit/06a8033d6620efe2effba4c3a87eac9cb8384025)
- **Scored files:** `src/loushang/foundation/json.py`
- **Functions the pull request changed** (a hint): `_validate_json_value_fast`, `validate_json_value`, `_JsonRejection`
- **Gain of the merged pull request on this task's workload:** 1.29x
- **Task sets:** `pws-full`
- **Licence:** Apache-2.0. The project's licence files are in this folder (`LICENSE`, `NOTICE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.

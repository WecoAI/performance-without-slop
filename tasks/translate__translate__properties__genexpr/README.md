# translate/translate: run time of `validate_property_key`

Improve the run time (lower is better) of the code in `translate/storage/properties.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [translate/translate](https://github.com/translate/translate)
- **Original pull request:** [#6688](https://github.com/translate/translate/pull/6688): perf(properties): regex control-char check, 28% faster validate_id
- **Base commit:** [`bfad85f13ad2`](https://github.com/translate/translate/commit/bfad85f13ad264c6c20baaaf47856d72d44d757f)
- **Scored files:** `translate/storage/properties.py`
- **Functions the pull request changed** (a hint): `validate_property_key`, `is_line_continuation`
- **Gain of the merged pull request on this task's workload:** 1.39x
- **Task sets:** `pws-full`
- **Licence:** GPL-3.0. The project's licence files are in this folder (`COPYING`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.

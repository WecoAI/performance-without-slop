# vgrem/office365-rest-python-client: run time of `Value`

Improve the run time (lower is better) of the code in `office365/sharepoint/listitems/caml/values.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [vgrem/office365-rest-python-client](https://github.com/vgrem/office365-rest-python-client)
- **Original pull request:** [#1074](https://github.com/vgrem/office365-rest-python-client/pull/1074): perf(caml): faster Value.to_xml -- 62% less time on large In filters
- **Base commit:** [`8d75256733dd`](https://github.com/vgrem/office365-rest-python-client/commit/8d75256733dd752af6eec71362e0a8974c671c4b)
- **Scored files:** `office365/sharepoint/listitems/caml/values.py`
- **Functions the pull request changed** (a hint): `Value`, `to_xml`, `_format`, `value_type`, `infer_value_type`
- **Gain of the merged pull request on this task's workload:** 1.70x
- **Task sets:** `pws-full`
- **Licence:** MIT. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.

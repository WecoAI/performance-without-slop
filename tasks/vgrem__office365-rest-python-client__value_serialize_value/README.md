# vgrem/office365-rest-python-client: run time of `serialize_value`

Improve the run time (lower is better) of the code in `office365/runtime/converters/value.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [vgrem/office365-rest-python-client](https://github.com/vgrem/office365-rest-python-client)
- **Original pull request:** [#1069](https://github.com/vgrem/office365-rest-python-client/pull/1069): perf(serialize_value): return built-in scalars early -- 62% less time
- **Base commit:** [`5b7698399e79`](https://github.com/vgrem/office365-rest-python-client/commit/5b7698399e7998db4f060ed7bf502c7822bf40bb)
- **Scored files:** `office365/runtime/converters/value.py`
- **Functions the pull request changed** (a hint): `serialize_value`
- **Gain of the merged pull request on this task's workload:** 3.04x
- **Task sets:** `pws-full`
- **Licence:** MIT. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.

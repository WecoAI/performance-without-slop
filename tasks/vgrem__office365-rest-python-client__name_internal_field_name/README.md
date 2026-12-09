# vgrem/office365-rest-python-client: run time of `internal_field_name`

Improve the run time (lower is better) of the code in `office365/sharepoint/fields/name.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [vgrem/office365-rest-python-client](https://github.com/vgrem/office365-rest-python-client)
- **Original pull request:** [#1071](https://github.com/vgrem/office365-rest-python-client/pull/1071): perf(fields): cache internal_field_name, 6.3x faster import key mapping
- **Base commit:** [`47b11ef7b029`](https://github.com/vgrem/office365-rest-python-client/commit/47b11ef7b0299ec9568ef65cfe1019dd5b835951)
- **Scored files:** `office365/sharepoint/fields/name.py`
- **Functions the pull request changed** (a hint): `internal_field_name`, `_RESERVED_FIELD_TITLES`
- **Gain of the merged pull request on this task's workload:** 6.13x
- **Task sets:** `pws-full`
- **Licence:** MIT. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.

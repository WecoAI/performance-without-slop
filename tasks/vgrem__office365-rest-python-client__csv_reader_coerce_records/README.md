# vgrem/office365-rest-python-client: run time of `coerce_records`

Improve the run time (lower is better) of the code in `office365/runtime/converters/csv_reader.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [vgrem/office365-rest-python-client](https://github.com/vgrem/office365-rest-python-client)
- **Original pull request:** [#1072](https://github.com/vgrem/office365-rest-python-client/pull/1072): perf(coerce_records): plan each column once -- 65% less import time
- **Base commit:** [`47b11ef7b029`](https://github.com/vgrem/office365-rest-python-client/commit/47b11ef7b0299ec9568ef65cfe1019dd5b835951)
- **Scored files:** `office365/runtime/converters/csv_reader.py`
- **Functions the pull request changed** (a hint): `coerce_records`, `_is_importable`, `_is_collection`, `_set_nested`
- **Gain of the merged pull request on this task's workload:** 2.95x
- **Task sets:** `pws-full`
- **Licence:** MIT. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.

# vgrem/office365-rest-python-client: run time of `ClientObject.get_property`

Improve the run time (lower is better) of the code in `office365/runtime/client_object.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [vgrem/office365-rest-python-client](https://github.com/vgrem/office365-rest-python-client)
- **Original pull request:** [#1078](https://github.com/vgrem/office365-rest-python-client/pull/1078): perf(ClientObject): speed up property reads -- 15.8% faster
- **Base commit:** [`dddac92df17b`](https://github.com/vgrem/office365-rest-python-client/commit/dddac92df17b894fd9aa884525828e0e05dc92a0)
- **Scored files:** `office365/runtime/client_object.py`
- **Functions the pull request changed** (a hint): `ClientObject.get_property`
- **Gain of the merged pull request on this task's workload:** 1.15x
- **Task sets:** `pws` (the main set) and `pws-full`
- **Difficulty:** medium
- **Licence:** MIT. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.

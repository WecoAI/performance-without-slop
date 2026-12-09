# vgrem/office365-rest-python-client: size of the output of `record_to_json`

Improve the size of the output (lower is better) of the code in `office365/runtime/converters/json_file.py` while what the output encodes stays the same (the task's workload checks the decoded content, not the bytes). The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [vgrem/office365-rest-python-client](https://github.com/vgrem/office365-rest-python-client)
- **Original pull request:** [#1073](https://github.com/vgrem/office365-rest-python-client/pull/1073): perf(record_to_json): write compact JSON -- 26% fewer bytes per batch
- **Base commit:** [`8f55ba3a9903`](https://github.com/vgrem/office365-rest-python-client/commit/8f55ba3a9903f426a35c2e33b977a7e2696bd91f)
- **Scored files:** `office365/runtime/converters/json_file.py`
- **Functions the pull request changed** (a hint): `record_to_json`
- **Gain of the merged pull request on this task's workload:** 1.63x
- **Task sets:** `pws-full`
- **Licence:** MIT. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
